import csv
import gzip
import os
from datetime import date, datetime, timedelta, timezone

from core.config import parse_config
from core.csvlog import DailyCsv, RowBuilder, age_s, maintain
from test_config import BASE

NOW = datetime(2026, 12, 12, 12, 0, 0, tzinfo=timezone.utc)

# Kopfzeile, die v0.1 (AppDaemon) fuer dieselbe Konfiguration geschrieben hat
V01_HEADER = [
    "ts", "hausanschluss", "amis_in", "amis_out", "hm1600", "neo", "wp",
    "hausanschluss_age_s", "amis_in_age_s", "amis_out_age_s", "hm1600_age_s", "neo_age_s", "wp_age_s",
    "netz_hausanschluss_w", "netz_amis_w", "verbrauch_w", "diff_hausanschluss_minus_amis_w",
]
NEW_COLS = [
    "shelly_l1_w", "shelly_l2_w", "shelly_l3_w",
    "shelly_l1_age_s", "shelly_l2_age_s", "shelly_l3_age_s",
    "shelly_out_w", "shelly_in_w",
    "diff_out_shelly_minus_amis_w", "diff_in_shelly_minus_amis_w",
    "herd_detect", "herd_step_w", "herd_since_s",
]


def snap(age=1.0, **vals):
    lu = NOW - timedelta(seconds=age)
    base = {
        "sensor.shelly_total_power": "-350.0", "sensor.amis_in": "20", "sensor.amis_out": "380",
        "sensor.hm1600": "600", "sensor.neo": "unavailable", "input_boolean.neo": "on",
        "sensor.wp": "1200", "sensor.a": "400", "sensor.b": "-900", "sensor.c": "150",
    }
    base.update(vals)
    return {k: (v, lu) for k, v in base.items()}


def test_header_keeps_v01_order_and_appends_new():
    rb = RowBuilder(parse_config(BASE))
    assert rb.header[:len(V01_HEADER)] == V01_HEADER
    assert rb.header[len(V01_HEADER):] == NEW_COLS


def test_header_without_phases_and_herd_equals_v01():
    c = dict(BASE, phases=None, reference=None, herd_detect={"enabled": False})
    assert RowBuilder(parse_config(c)).header == V01_HEADER


def test_row_values():
    rb = RowBuilder(parse_config(BASE))
    row = dict(zip(rb.header, rb.build(snap(), NOW, mono=0)))
    assert row["ts"] == NOW.astimezone().isoformat(timespec="seconds")
    assert row["hausanschluss"] == -350.0
    assert row["neo"] == 0.0  # optional (Schalter), unavailable -> 0
    assert row["hausanschluss_age_s"] == 1.0
    assert row["netz_hausanschluss_w"] == -350.0
    assert row["netz_amis_w"] == -360.0
    assert row["verbrauch_w"] == 250.0  # -350 + 600 + 0
    assert row["diff_hausanschluss_minus_amis_w"] == 10.0
    assert row["shelly_l2_w"] == -900.0 and row["shelly_l3_age_s"] == 1.0
    assert row["shelly_out_w"] == 900.0 and row["shelly_in_w"] == 550.0
    assert row["diff_out_shelly_minus_amis_w"] == 520.0
    assert row["diff_in_shelly_minus_amis_w"] == 530.0
    assert row["herd_detect"] == 0 and row["herd_step_w"] is None and row["herd_since_s"] is None


def test_row_switch_off_and_missing():
    rb = RowBuilder(parse_config(BASE))
    s = snap(**{"sensor.neo": "300", "input_boolean.neo": "off", "sensor.b": "unknown"})
    del s["sensor.amis_out"]
    row = dict(zip(rb.header, rb.build(s, NOW, mono=0)))
    assert row["neo"] == 0.0
    assert row["amis_out"] is None and row["amis_out_age_s"] is None
    assert row["netz_amis_w"] is None and row["diff_hausanschluss_minus_amis_w"] is None
    assert row["shelly_out_w"] is None and row["shelly_in_w"] is None
    assert row["diff_out_shelly_minus_amis_w"] is None
    assert row["verbrauch_w"] == 250.0


def test_required_inverter_missing_leaves_load_empty():
    rb = RowBuilder(parse_config(BASE))
    row = dict(zip(rb.header, rb.build(snap(**{"sensor.hm1600": "unavailable"}), NOW, mono=0)))
    # hm1600 ist optional -> 0
    assert row["verbrauch_w"] == -350.0
    c = dict(BASE, inverters={"hm1600": "sensor.hm1600"})
    rb = RowBuilder(parse_config(c))
    row = dict(zip(rb.header, rb.build(snap(**{"sensor.hm1600": "unavailable"}), NOW, mono=0)))
    assert row["verbrauch_w"] is None


def test_phase_invert():
    c = dict(BASE, phases={"shelly": {"l1": "sensor.a", "l2": "sensor.b", "l3": "sensor.c", "invert": True}})
    rb = RowBuilder(parse_config(c))
    row = dict(zip(rb.header, rb.build(snap(), NOW, mono=0)))
    assert row["shelly_l1_w"] == -400.0 and row["shelly_out_w"] == 550.0


def test_herd_columns_follow_load():
    rb = RowBuilder(parse_config(BASE))
    rows = [rb.build(snap(**{"sensor.shelly_total_power": "-350"}), NOW, mono=t) for t in range(6)]
    rows.append(rb.build(snap(**{"sensor.shelly_total_power": "1650"}), NOW, mono=6))
    rows.append(rb.build(snap(**{"sensor.shelly_total_power": "1650"}), NOW, mono=7))
    h = rb.header
    last = dict(zip(h, rows[-1]))
    assert dict(zip(h, rows[5]))["herd_detect"] == 0
    assert dict(zip(h, rows[6]))["herd_detect"] == 1
    assert last["herd_step_w"] == 2000.0 and last["herd_since_s"] == 1.0


def test_age():
    assert age_s(None, NOW) is None
    assert age_s(NOW - timedelta(seconds=2.34), NOW) == 2.3


def read(path):
    with open(path, newline="") as f:
        return list(csv.reader(f))


def test_daily_csv_append_and_empty_cells(tmp_path):
    d = DailyCsv(str(tmp_path), ["ts", "a", "b"])
    p = d.write(date(2026, 12, 12), ["t1", 1.5, None])
    d.write(date(2026, 12, 12), ["t2", None, 2.0])
    assert os.path.basename(p) == "lastlog_2026-12-12.csv"
    assert read(p) == [["ts", "a", "b"], ["t1", "1.5", ""], ["t2", "", "2.0"]]
    p2 = d.write(date(2026, 12, 13), ["t3", 1, 2])
    assert os.path.basename(p2) == "lastlog_2026-12-13.csv"


def test_daily_csv_suffix_on_changed_header(tmp_path):
    DailyCsv(str(tmp_path), ["ts", "a"]).write(date(2026, 12, 12), ["t1", 1])
    d = DailyCsv(str(tmp_path), ["ts", "a", "b"])
    p = d.write(date(2026, 12, 12), ["t2", 1, 2])
    assert os.path.basename(p) == "lastlog_2026-12-12_2.csv"
    assert read(p)[0] == ["ts", "a", "b"]
    # Neustart mit gleicher Kopfzeile -> wieder dieselbe Datei
    p3 = DailyCsv(str(tmp_path), ["ts", "a", "b"]).write(date(2026, 12, 12), ["t3", 1, 2])
    assert p3 == p and len(read(p)) == 3
    # dritte Variante
    p4 = DailyCsv(str(tmp_path), ["ts"]).write(date(2026, 12, 12), ["t4"])
    assert os.path.basename(p4) == "lastlog_2026-12-12_3.csv"
    # alte Kopfzeile wieder -> erste Datei
    p5 = DailyCsv(str(tmp_path), ["ts", "a"]).write(date(2026, 12, 12), ["t5", 9])
    assert os.path.basename(p5) == "lastlog_2026-12-12.csv"


def test_daily_csv_does_not_reuse_packed_name(tmp_path):
    (tmp_path / "lastlog_2026-12-11.csv.gz").write_bytes(gzip.compress(b"ts\n"))
    p = DailyCsv(str(tmp_path), ["ts"]).write(date(2026, 12, 11), ["t"])
    assert os.path.basename(p) == "lastlog_2026-12-11_2.csv"


def test_maintain(tmp_path):
    for name in ["lastlog_2026-12-12.csv", "lastlog_2026-12-11.csv", "lastlog_2026-12-11_2.csv",
                 "lastlog_2026-11-01.csv.gz", "lastlog_2026-11-01_2.csv", "notes.txt"]:
        (tmp_path / name).write_text("ts\n1\n")
    acts = maintain(str(tmp_path), date(2026, 12, 12), compress=True, retention_days=30)
    assert ("compress", "lastlog_2026-12-11.csv") in acts
    assert ("compress", "lastlog_2026-12-11_2.csv") in acts
    assert ("delete", "lastlog_2026-11-01.csv.gz") in acts
    assert ("delete", "lastlog_2026-11-01_2.csv") in acts
    left = sorted(os.listdir(tmp_path))
    assert left == ["lastlog_2026-12-11.csv.gz", "lastlog_2026-12-11_2.csv.gz",
                    "lastlog_2026-12-12.csv", "notes.txt"]
    with gzip.open(tmp_path / "lastlog_2026-12-11.csv.gz", "rt") as f:
        assert f.read() == "ts\n1\n"


def test_maintain_no_compress_no_retention(tmp_path):
    (tmp_path / "lastlog_2020-01-01.csv").write_text("x")
    assert maintain(str(tmp_path), date(2026, 12, 12), compress=False, retention_days=0) == []
