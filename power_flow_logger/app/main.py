"""Belastungslog als Home-Assistant-Add-on: Schleife und Verdrahtung.

Liest ``/data/options.json``, abonniert die Entitaeten ueber den Supervisor-Proxy
und schreibt jede ``interval`` Sekunden eine Zeile aus dem Zwischenspeicher.
Rein lesend: schreibt nichts in HA, an die OpenDTU oder an Wechselrichter.
"""
import json
import logging
import os
import signal
import sys
import threading
import time
from datetime import datetime, timedelta, timezone

from core.config import ConfigError, parse_config
from core.csvlog import DailyCsv, RowBuilder, maintain
from adapters.ha_ws import DEFAULT_URL, HAWebSocket, StateCache

LOG = logging.getLogger("power_flow_logger")
OPTIONS = "/data/options.json"
START_FILE = ".lastlog_start"


def expired(log_dir, duration_days, now=None):
    """Merkt sich den Startzeitpunkt in log_dir; True, wenn duration_days ueberschritten."""
    if not duration_days:
        return False
    now = now or datetime.now(timezone.utc)
    path = os.path.join(log_dir, START_FILE)
    try:
        with open(path) as f:
            start = datetime.fromisoformat(f.read().strip())
    except (OSError, ValueError):
        start = now
        with open(path, "w") as f:
            f.write(start.isoformat())
    return now - start >= timedelta(days=duration_days)


class Logger:
    def __init__(self, cfg, cache, clock=time.time, mono=time.monotonic):
        self.cfg = cfg
        self.cache = cache
        self.rows = RowBuilder(cfg)
        self.csv = DailyCsv(cfg.log_dir, self.rows.header)
        self.clock = clock
        self.mono = mono
        self._last_cleanup = None

    def tick(self):
        """Eine Zeile schreiben. Liefert den Pfad der Datei."""
        now = datetime.fromtimestamp(self.clock(), tz=timezone.utc)
        row = self.rows.build(self.cache.snapshot(), now, mono=self.mono())
        return self.csv.write(now.astimezone().date(), row)

    def cleanup_due(self):
        """Pflege beim Start und danach einmal pro Tag ab 00:05 Uhr (lokal)."""
        local = datetime.fromtimestamp(self.clock()).astimezone()
        if self._last_cleanup is None or (
                (local.hour, local.minute) >= (0, 5) and local.date() != self._last_cleanup):
            self._last_cleanup = local.date()
            return True
        return False

    def cleanup(self):
        try:
            for action, fname in maintain(self.cfg.log_dir, datetime.now().date(),
                                          self.cfg.compress, self.cfg.retention_days):
                LOG.info("Log-Pflege: %s %s", "geloescht" if action == "delete" else "gepackt", fname)
        except OSError as exc:
            LOG.warning("Log-Pflege fehlgeschlagen: %s", exc)


def load_options(path=OPTIONS):
    with open(path) as f:
        return json.load(f)


def main():
    logging.basicConfig(level=logging.INFO, stream=sys.stdout,
                        format="%(asctime)s %(levelname)s %(message)s")
    try:
        cfg = parse_config(load_options(os.environ.get("PFL_OPTIONS", OPTIONS)))
    except (OSError, ValueError, ConfigError) as exc:
        LOG.error("Konfiguration ungueltig: %s", exc)
        return 2
    logging.getLogger().setLevel(cfg.log_level.upper())

    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        LOG.error("SUPERVISOR_TOKEN fehlt (homeassistant_api: true in config.yaml?)")
        return 2

    os.makedirs(cfg.log_dir, exist_ok=True)
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())

    if expired(cfg.log_dir, cfg.duration_days):
        LOG.warning("Aufzeichnung beendet: duration_days=%d abgelaufen (Datei %s loeschen "
                    "oder duration_days aendern, um neu zu starten)",
                    cfg.duration_days, os.path.join(cfg.log_dir, START_FILE))
        stop.wait()
        return 0

    cache = StateCache(cfg.entities())
    ws = HAWebSocket(cache, token, url=os.environ.get("PFL_WS_URL", DEFAULT_URL))
    ws.start()
    logger = Logger(cfg, cache)
    LOG.info("Belastungslog gestartet (%s s, %d Entitaeten, primaer: %s, Referenz: %s, "
             "Phasen: %s, Herd-Erkennung: %s, Ordner: %s, packen: %s, Aufbewahrung: %s, Dauer: %s)",
             cfg.interval, len(cache.entities), cfg.primary_grid, cfg.reference or "-",
             ", ".join(cfg.phases) or "-", "ja" if cfg.herd.enabled else "nein", cfg.log_dir,
             "ja" if cfg.compress else "nein",
             "%d Tage" % cfg.retention_days if cfg.retention_days else "unbegrenzt",
             "%d Tage" % cfg.duration_days if cfg.duration_days else "unbegrenzt")

    # Auf die erste Verbindung warten, damit die ersten Zeilen nicht leer sind
    ws.connected.wait(15)
    time.sleep(0.5)  # erste Zustaende ("a") abwarten

    while not stop.is_set():
        if logger.cleanup_due():
            logger.cleanup()
        if cfg.duration_days and expired(cfg.log_dir, cfg.duration_days):
            LOG.warning("Aufzeichnung beendet: duration_days=%d abgelaufen", cfg.duration_days)
            break
        try:
            logger.tick()
        except OSError as exc:
            LOG.error("Schreiben fehlgeschlagen: %s", exc)
        # bis zur naechsten vollen Intervall-Sekunde schlafen
        now = time.time()
        stop.wait(cfg.interval - (now % cfg.interval))

    ws.stop()
    if not stop.is_set():
        stop.wait()  # nach Ablauf von duration_days ruhen statt neu zu starten
    LOG.info("Belastungslog beendet")
    return 0


if __name__ == "__main__":
    sys.exit(main())
