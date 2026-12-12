"""Zeilenaufbau und Tagesdateien fuer den Belastungslog. Kein HA-Zugriff.

Spaltenreihenfolge (bestehende Spalten unveraendert wie in v0.1, neue am Ende):

1. ``ts``
2. Rohwerte (Netz, Erzeuger, Sonstige), danach je ``<name>_age_s``
3. ``netz_<name>_w``, ``verbrauch_w``, ``diff_<primaer>_minus_<name>_w``
4. je Phasengruppe ``<g>_l1_w`` .. ``<g>_l3_w``, ``<g>_l1_age_s`` .. ``<g>_l3_age_s``,
   ``<g>_out_w``, ``<g>_in_w`` und bei gesetzter ``reference``
   ``diff_out_<g>_minus_<ref>_w``, ``diff_in_<g>_minus_<ref>_w``
5. ``herd_detect``, ``herd_step_w``, ``herd_since_s`` (wenn ``herd_detect.enabled``)
"""
import csv
import gzip
import os
import re
import shutil
from datetime import date, timedelta

from .compute import compute_grid, compute_load, diff, resolve_source, rnd, split_phases, to_float
from .detect import HerdDetector

LOG_RE = re.compile(r"^lastlog_(\d{4})-(\d{2})-(\d{2})(?:_(\d+))?\.csv(\.gz)?$")


def age_s(last_updated, now):
    """Sekunden seit last_updated (beide tz-aware datetime) oder None."""
    if last_updated is None:
        return None
    return round((now - last_updated).total_seconds(), 1)


class RowBuilder:
    """Baut Kopfzeile und Zeilen aus einem Schnappschuss {entity: (state, last_updated)}."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.cols = []  # (Spaltenname, Entity) der Rohwerte
        for name, g in cfg.grids.items():
            if not g.paired:
                self.cols.append((name, g.entity))
            else:
                self.cols += [(name + "_in", g.entity_in), (name + "_out", g.entity_out)]
        self.cols += [(n, s.entity) for n, s in cfg.inverters.items()]
        self.cols += [(n, s.entity) for n, s in cfg.others.items()]
        self.others_diff = [n for n in cfg.grids if n != cfg.primary_grid]
        self.herd = HerdDetector.from_config(cfg.herd) if cfg.herd.enabled else None
        self.header = self._header()

    def _header(self):
        cfg = self.cfg
        h = (["ts"] + [n for n, _ in self.cols] + ["%s_age_s" % n for n, _ in self.cols]
             + ["netz_%s_w" % n for n in cfg.grids] + ["verbrauch_w"]
             + ["diff_%s_minus_%s_w" % (cfg.primary_grid, n) for n in self.others_diff])
        for g in cfg.phases:
            h += ["%s_l%d_w" % (g, i) for i in (1, 2, 3)]
            h += ["%s_l%d_age_s" % (g, i) for i in (1, 2, 3)]
            h += ["%s_out_w" % g, "%s_in_w" % g]
            if cfg.reference:
                h += ["diff_out_%s_minus_%s_w" % (g, cfg.reference),
                      "diff_in_%s_minus_%s_w" % (g, cfg.reference)]
        if self.herd:
            h += ["herd_detect", "herd_step_w", "herd_since_s"]
        return h

    def build(self, snapshot, now, mono=None):
        """snapshot: {entity: (state, last_updated)}; now: tz-aware datetime;
        mono: monotone Sekunden fuer die Herd-Erkennung (Standard: now als Zeitstempel)."""
        cfg = self.cfg

        def val(entity):
            return to_float(snapshot.get(entity, (None, None))[0])

        def state(entity):
            return snapshot.get(entity, (None, None))[0]

        def age(entity):
            return age_s(snapshot.get(entity, (None, None))[1], now)

        raw = {n: val(e) for n, e in self.cols}
        ages = {n: age(e) for n, e in self.cols}
        for name, src in list(cfg.inverters.items()) + list(cfg.others.items()):
            raw[name] = resolve_source(raw[name], src.optional,
                                       state(src.enabled) if src.enabled else None)

        net = {}
        for name, g in cfg.grids.items():
            if not g.paired:
                net[name] = compute_grid(raw[name], None, None, g.invert)
            else:
                net[name] = compute_grid(None, raw[name + "_in"], raw[name + "_out"])

        grid = net[cfg.primary_grid]
        load = compute_load(grid, [raw[n] for n in cfg.inverters])
        load = rnd(load)

        row = ([now.astimezone().isoformat(timespec="seconds")]
               + [raw[n] for n, _ in self.cols] + [ages[n] for n, _ in self.cols]
               + [rnd(net[n]) for n in cfg.grids] + [load]
               + [rnd(diff(grid, net[n])) for n in self.others_diff])

        for g in cfg.phases.values():
            ph = [val(e) for e in g.entities]
            if g.invert:
                ph = [None if p is None else -p for p in ph]
            out_w, in_w = split_phases(ph)
            row += ph + [age(e) for e in g.entities] + [rnd(out_w), rnd(in_w)]
            if cfg.reference:
                ref = cfg.grids[cfg.reference]
                row += [rnd(diff(out_w, val(ref.entity_out))), rnd(diff(in_w, val(ref.entity_in)))]

        if self.herd:
            t = mono if mono is not None else now.timestamp()
            st = self.herd.update(t, load)
            row += [1 if st.active else 0, st.step_w, st.since_s]
        return row


def _fmt(v):
    """None -> leere Zelle (Wert nicht verfuegbar)."""
    return "" if v is None else v


class DailyCsv:
    """Haengt Zeilen an ``lastlog_JJJJ-MM-TT.csv`` an.

    Passt die Kopfzeile einer vorhandenen Tagesdatei nicht (andere Spalten), wird
    eine neue Datei mit Suffix begonnen: ``lastlog_JJJJ-MM-TT_2.csv``, ``_3`` ...
    """

    def __init__(self, log_dir, header):
        self.log_dir = log_dir
        self.header = list(header)
        self._day = None
        self._path = None

    @staticmethod
    def _read_header(path):
        opener = gzip.open if path.endswith(".gz") else open
        try:
            with opener(path, "rt", newline="") as f:
                return next(csv.reader(f), None)
        except (OSError, EOFError):
            return None

    def path_for(self, day):
        """Datei fuer den Tag (date), die zur Kopfzeile passt oder neu ist."""
        n = 1
        while True:
            base = "lastlog_%s%s.csv" % (day.isoformat(), "" if n == 1 else "_%d" % n)
            path = os.path.join(self.log_dir, base)
            if os.path.exists(path):
                hdr = self._read_header(path)
                if hdr is None or hdr == self.header:
                    return path
            elif not os.path.exists(path + ".gz"):
                return path
            n += 1

    def write(self, day, row):
        if day != self._day or self._path is None or not os.path.exists(self._path):
            self._path = self.path_for(day)
            self._day = day
        new = not os.path.exists(self._path) or os.path.getsize(self._path) == 0
        with open(self._path, "a", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(self.header)
            w.writerow([_fmt(v) for v in row])
        return self._path


def maintain(log_dir, today, compress=True, retention_days=30):
    """Packt abgeschlossene Tage (aelter als heute) und loescht alte Dateien.

    Gibt eine Liste der Aktionen zurueck: ("compress"|"delete", Dateiname).
    Fasst nur Dateien mit dem Muster lastlog_JJJJ-MM-TT[_N].csv[.gz] an.
    """
    actions = []
    for fname in sorted(os.listdir(log_dir)):
        m = LOG_RE.match(fname)
        if not m:
            continue
        day = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        path = os.path.join(log_dir, fname)
        gz = bool(m.group(5))
        if retention_days and day < today - timedelta(days=retention_days):
            os.remove(path)
            actions.append(("delete", fname))
        elif compress and not gz and day < today:
            tmp = path + ".gz.tmp"
            with open(path, "rb") as src, gzip.open(tmp, "wb") as dst:
                shutil.copyfileobj(src, dst)
            os.replace(tmp, path + ".gz")
            os.remove(path)
            actions.append(("compress", fname))
    return actions
