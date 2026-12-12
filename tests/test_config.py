import pytest

from core.config import ConfigError, parse_config

BASE = {
    "grids": {
        "hausanschluss": {"entity": "sensor.shelly_total_power"},
        "amis": {"in": "sensor.amis_in", "out": "sensor.amis_out"},
    },
    "primary_grid": "hausanschluss",
    "inverters": {
        "hm1600": {"entity": "sensor.hm1600", "optional": True},
        "neo": {"entity": "sensor.neo", "enabled": "input_boolean.neo"},
    },
    "others": {"wp": "sensor.wp"},
    "phases": {"shelly": {"l1": "sensor.a", "l2": "sensor.b", "l3": "sensor.c"}},
    "reference": "amis",
    "herd_detect": {"step_w": 1500, "window_s": 6, "hold_tail_s": 30, "hold_max_s": 600},
}


def cfg(**over):
    d = dict(BASE)
    d.update(over)
    return d


def test_full():
    c = parse_config(BASE)
    assert c.primary_grid == "hausanschluss"
    assert c.grids["amis"].paired and not c.grids["hausanschluss"].paired
    assert c.inverters["neo"].optional is True  # Schalter macht optional
    assert c.others["wp"].entity == "sensor.wp"
    assert c.phases["shelly"].entities == ("sensor.a", "sensor.b", "sensor.c")
    assert c.reference == "amis"
    assert c.herd.step_w == 1500 and c.herd.release_w == 600
    assert c.interval == 1 and c.log_dir == "/config/lastlog" and c.retention_days == 30
    assert c.duration_days is None
    assert "input_boolean.neo" in c.entities() and "sensor.c" in c.entities()


def test_defaults_minimal():
    c = parse_config({"grids": {"g": {"entity": "sensor.g"}}})
    assert c.primary_grid == "g" and c.phases == {} and c.reference is None
    assert c.herd.enabled is True


def test_reference_as_mapping():
    assert parse_config(cfg(reference={"grid": "amis"})).reference == "amis"
    assert parse_config(cfg(reference=None)).reference is None


@pytest.mark.parametrize("over,msg", [
    ({"grids": None}, "grids"),
    ({"grids": {"x": {"entity": "sensor.a", "in": "sensor.b", "out": "sensor.c"}}}, "entweder"),
    ({"grids": {"x": {}}}, "entweder"),
    ({"grids": {"x": {"in": "sensor.b"}}}, "grids.x.out"),
    ({"primary_grid": "nope"}, "primary_grid"),
    ({"reference": "hausanschluss"}, "in` und `out"),
    ({"reference": "nope"}, "reference"),
    ({"inverters": {"x": {"optional": True}}}, "entity"),
    ({"inverters": {"x": "kein_entity"}}, "Entitaet"),
    ({"phases": {"shelly": {"l1": "sensor.a", "l2": "sensor.b"}}}, "phases.shelly.l3"),
    ({"others": {"amis_in": "sensor.x"}}, "mehrfach"),
    ({"others": {"a-b": "sensor.x"}}, "Name"),
    ({"herd_detect": {"step_w": 500, "release_w": 600}}, "release_w"),
    ({"herd_detect": {"window_s": "x"}}, "window_s"),
    ({"interval": 0}, "interval"),
    ({"retention_days": 1.5}, "ganze Zahl"),
    ({"log_level": "laut"}, "log_level"),
])
def test_errors(over, msg):
    with pytest.raises(ConfigError, match=msg):
        parse_config(cfg(**over))


def test_duration_zero_is_unlimited():
    assert parse_config(cfg(duration_days=0)).duration_days is None
    assert parse_config(cfg(duration_days=14)).duration_days == 14
