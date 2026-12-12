import pytest

from core.compute import compute_grid, compute_load, diff, resolve_source, rnd, split_phases, to_float


def test_grid_signed_and_invert():
    assert compute_grid(500.0, None, None) == 500.0
    assert compute_grid(500.0, None, None, invert=True) == -500.0


def test_grid_pair():
    assert compute_grid(None, 300.0, 0.0) == 300.0
    assert compute_grid(None, 0.0, 450.0) == -450.0
    assert compute_grid(None, 120.0, 80.0) == 40.0  # AMIS: in und out gleichzeitig > 0


def test_grid_missing():
    assert compute_grid(None, None, 10.0) is None
    assert compute_grid(None, 10.0, None) is None
    assert compute_grid(None, None, None) is None


def test_resolve_source():
    assert resolve_source(None, True, None) == 0.0
    assert resolve_source(None, False, None) is None
    assert resolve_source(250.0, True, "off") == 0.0
    assert resolve_source(250.0, True, "OFF") == 0.0
    assert resolve_source(250.0, True, "on") == 250.0
    assert resolve_source(None, True, "unavailable") == 0.0


def test_load():
    assert compute_load(-200.0, [500.0, 100.0]) == 400.0
    assert compute_load(None, [500.0]) is None
    assert compute_load(100.0, [None]) is None
    assert compute_load(100.0, []) == 100.0


@pytest.mark.parametrize("raw,exp", [
    ("123.4", 123.4), (5, 5.0), ("unavailable", None), ("unknown", None), (None, None),
    ("", None), ("nan", None), ("inf", None), (True, None),
])
def test_to_float(raw, exp):
    assert to_float(raw) == exp


def test_split_phases():
    # L1 Bezug 300, L2 Einspeisung 500, L3 Bezug 100
    assert split_phases([300.0, -500.0, 100.0]) == (500.0, 400.0)
    assert split_phases([10.0, 20.0, 30.0]) == (0.0, 60.0)
    assert split_phases([-10.0, -20.0, -30.0]) == (60.0, 0.0)
    out, inn = split_phases([0.0, 0.0, 0.0])
    assert (out, inn) == (0.0, 0.0) and str(out) == "0.0"
    assert split_phases([1.0, None, 2.0]) == (None, None)
    assert split_phases([]) == (None, None)


def test_split_matches_net():
    ph = [812.0, -1650.5, 33.0]
    out, inn = split_phases(ph)
    assert inn - out == pytest.approx(sum(ph))


def test_diff_rnd():
    assert diff(5.0, 3.0) == 2.0
    assert diff(None, 3.0) is None
    assert rnd(1.26) == 1.3
    assert rnd(None) is None
