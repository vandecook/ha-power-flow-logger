import csv
import os
from datetime import datetime, timedelta, timezone

from adapters.ha_ws import StateCache
from core.config import parse_config
from main import Logger, expired
from test_config import BASE


def test_tick_writes_from_cache(tmp_path):
    cfg = parse_config(dict(BASE, log_dir=str(tmp_path)))
    cache = StateCache(cfg.entities())
    cache.apply_event({"a": {"sensor.shelly_total_power": {"s": "100", "lc": 1765540800.0},
                             "sensor.hm1600": {"s": "50", "lc": 1765540799.0}}})
    lg = Logger(cfg, cache, clock=lambda: 1765540801.0, mono=lambda: 0.0)
    p = lg.tick()
    with open(p, newline="") as f:
        rows = list(csv.reader(f))
    row = dict(zip(rows[0], rows[1]))
    assert row["hausanschluss"] == "100.0"
    assert row["hausanschluss_age_s"] == "1.0"
    assert row["hm1600_age_s"] == "2.0"
    assert row["verbrauch_w"] == "150.0"
    assert row["amis_in"] == "" and row["netz_amis_w"] == ""
    assert row["herd_detect"] == "0"


def test_expired(tmp_path):
    now = datetime(2026, 12, 12, tzinfo=timezone.utc)
    assert expired(str(tmp_path), None, now) is False
    assert expired(str(tmp_path), 14, now) is False
    assert os.path.exists(tmp_path / ".lastlog_start")
    assert expired(str(tmp_path), 14, now + timedelta(days=13)) is False
    assert expired(str(tmp_path), 14, now + timedelta(days=14)) is True


def test_cleanup_due(tmp_path):
    cfg = parse_config(dict(BASE, log_dir=str(tmp_path)))
    t = {"v": datetime(2026, 12, 12, 23, 0).timestamp()}
    lg = Logger(cfg, StateCache([]), clock=lambda: t["v"])
    assert lg.cleanup_due() is True      # beim Start
    assert lg.cleanup_due() is False
    t["v"] = datetime(2026, 12, 13, 0, 2).timestamp()
    assert lg.cleanup_due() is False     # vor 00:05
    t["v"] = datetime(2026, 12, 13, 0, 5).timestamp()
    assert lg.cleanup_due() is True
    assert lg.cleanup_due() is False
