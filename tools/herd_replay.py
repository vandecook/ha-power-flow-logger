"""Herd-Erkennung an vorhandenen Logdateien nachspielen (nur Auswertung).

    python tools/herd_replay.py /pfad/lastlog_2026-11-19.csv.gz [weitere ...]
        [--step 1500] [--window 6] [--release 600] [--tail 30] [--max 600]

Eingang ist die Spalte ``verbrauch_w`` (Netz + WR-Erzeugung). Ausgabe: je Ereignis
Beginn, Dauer und Sprunghoehe, danach eine Zusammenfassung. Zur Plausibilitaet
mit den bekannten Kochzeiten vergleichen.
"""
import argparse
import os
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "power_flow_logger", "app"))
sys.path.insert(0, os.path.join(HERE, "..", "tests"))

from core.detect import HerdDetector  # noqa: E402
from logfiles import iter_rows  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+")
    ap.add_argument("--step", type=float, default=1500)
    ap.add_argument("--window", type=float, default=6)
    ap.add_argument("--release", type=float, default=600)
    ap.add_argument("--tail", type=float, default=30)
    ap.add_argument("--max", type=float, default=600)
    ap.add_argument("--column", default="verbrauch_w")
    a = ap.parse_args(argv)

    det = HerdDetector(a.step, a.window, a.release, a.tail, a.max)
    events, cur, last_t = [], None, None
    for path in a.files:
        for _, row in iter_rows(path):
            ts = datetime.fromisoformat(row["ts"])
            t = ts.timestamp()
            if last_t is not None and t <= last_t:
                continue
            last_t = t
            v = row.get(a.column, "")
            st = det.update(t, float(v) if v != "" else None)
            if st.active and cur is None:
                cur = [ts, None, st.step_w]
            elif not st.active and cur is not None:
                cur[1] = ts
                events.append(cur)
                cur = None
    if cur is not None:
        events.append(cur)

    print("beginn;ende;dauer_s;sprung_w")
    for start, end, step in events:
        dur = "" if end is None else int((end - start).total_seconds())
        print("%s;%s;%s;%.0f" % (start.isoformat(timespec="seconds"),
                                 "" if end is None else end.isoformat(timespec="seconds"), dur, step))
    print("# %d Ereignisse" % len(events), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
