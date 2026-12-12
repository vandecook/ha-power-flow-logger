"""Regressionstest gegen echte Logdateien der AppDaemon-App (v0.1).

Die Dateien sind privat und liegen NICHT im Repo. Zum Ausfuehren:

    mkdir -p tests/data              # ist in .gitignore
    cp /pfad/zu/lastlog_2026-11-*.csv* tests/data/
    cp /pfad/zu/options.json tests/data/   # Add-on-Optionen als JSON (grids, inverters, ...)
    python -m pytest tests/test_real_logs.py -v

Oder mit ``PFL_REAL_LOGS=/pfad``. Ohne Dateien wird der Test uebersprungen.

Geprueft wird: Aus den geloggten Rohwerten berechnet der neue Kern dieselben
Spalten ``netz_*``, ``verbrauch_w`` und ``diff_*`` wie v0.1 (Toleranz 0,05 W).
"""
import json
import os
from datetime import datetime, timedelta

import pytest

from core.config import parse_config
from core.csvlog import RowBuilder
from logfiles import find_logs, iter_rows

DATA = os.environ.get("PFL_REAL_LOGS", os.path.join(os.path.dirname(__file__), "data"))
LOGS = find_logs(DATA) if os.path.isdir(DATA) else []
OPTS = os.path.join(DATA, "options.json")

pytestmark = pytest.mark.skipif(not LOGS or not os.path.exists(OPTS),
                                reason="keine echten Logs in %s (siehe Docstring)" % DATA)

MAX_ROWS = int(os.environ.get("PFL_REAL_LOGS_MAX_ROWS", "200000"))


def _num(s):
    return None if s == "" else float(s)


@pytest.mark.parametrize("path", LOGS, ids=[os.path.basename(p) for p in LOGS])
def test_core_matches_v01(path):
    with open(OPTS) as f:
        opts = json.load(f)
    opts = dict(opts, phases=None, reference=None, herd_detect={"enabled": False})
    rb = RowBuilder(parse_config(opts))
    checked = 0
    for header, row in iter_rows(path):
        if header != rb.header:
            pytest.skip("Spalten passen nicht zu options.json: %s" % os.path.basename(path))
        now = datetime.fromisoformat(row["ts"])
        snap = {}
        for name, entity in rb.cols:
            age = row[name + "_age_s"]
            lu = None if age == "" else now - timedelta(seconds=float(age))
            snap[entity] = (row[name] or None, lu)
        got = dict(zip(rb.header, rb.build(snap, now, mono=0)))
        for col in rb.header:
            if col.startswith(("netz_", "diff_")) or col == "verbrauch_w":
                exp, val = _num(row[col]), got[col]
                assert (exp is None) == (val is None), (col, row["ts"], exp, val)
                if exp is not None:
                    assert abs(exp - val) <= 0.05, (col, row["ts"], exp, val)
        checked += 1
        if checked >= MAX_ROWS:
            break
    assert checked > 0
