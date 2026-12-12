from core.detect import HerdDetector, find_events


def run(det, loads, t0=0):
    return [det.update(t0 + i, v) for i, v in enumerate(loads)]


def test_step_detected_with_delay():
    det = HerdDetector()
    states = run(det, [400] * 10 + [1200, 2300, 2300])
    # Sprung 400 -> 2300 (1900 W) innerhalb von 2 s
    assert not states[10].active
    assert states[11].active
    assert states[11].step_w == 1900.0 and states[11].since_s == 0.0
    assert states[12].since_s == 1.0


def test_slow_ramp_not_detected():
    det = HerdDetector()
    # +200 W pro Sekunde: im 6-s-Fenster nur 1200 W Anstieg
    states = run(det, [400 + 200 * i for i in range(30)])
    assert not any(s.active for s in states)


def test_below_threshold_not_detected():
    det = HerdDetector()
    states = run(det, [400] * 5 + [1850] * 5)  # 1450 W < 1500
    assert not any(s.active for s in states)


def test_release_with_tail():
    det = HerdDetector(hold_tail_s=30)
    loads = [300] * 6 + [2300] * 20 + [500] * 40
    states = run(det, loads)
    assert states[6].active
    # ab Index 26 unter 300 + 600; Nachlauf 30 s -> bei 26 + 30 = 56 aus
    assert states[55].active
    assert not states[56].active


def test_tail_cancelled_when_load_rises_again():
    det = HerdDetector(hold_tail_s=30)
    loads = [300] * 6 + [2300] * 5 + [500] * 20 + [2300] * 5 + [500] * 31
    states = run(det, loads)
    first_off = next(i for i, s in enumerate(states) if i > 6 and not s.active)
    # Nachlauf neu ab Index 36 -> aus bei 66
    assert first_off == 66


def test_hold_max():
    det = HerdDetector(hold_max_s=600)
    states = run(det, [300] * 6 + [2500] * 700)
    assert states[6].active
    assert states[605].active and states[605].since_s == 599.0
    assert not states[606].active
    # bleibt aus, solange kein neuer Sprung kommt
    assert not any(s.active for s in states[606:])


def test_retrigger_after_hold_max_on_new_step():
    det = HerdDetector(hold_max_s=20, hold_tail_s=5)
    states = run(det, [300] * 6 + [2000] * 30 + [3600] * 3)
    assert not states[30].active
    assert states[36].active and states[36].step_w == 1600.0


def test_missing_values_keep_state():
    det = HerdDetector()
    states = run(det, [300] * 6 + [2300, None, None, 2300])
    assert states[6].active and states[7].active and states[8].active
    assert states[8].since_s == 2.0
    det2 = HerdDetector()
    assert not any(s.active for s in run(det2, [None] * 10))


def test_window_uses_only_recent_values():
    det = HerdDetector(window_s=6)
    # Tiefer Wert liegt 8 s zurueck -> zaehlt nicht
    states = run(det, [100] + [1000] * 7 + [2400])
    assert not states[-1].active


def test_find_events():
    det = HerdDetector(hold_tail_s=2)
    pts = list(enumerate([300] * 6 + [2300] * 5 + [300] * 5))
    ev = find_events(pts, det)
    assert ev == [(6, 13, 2000.0)]
