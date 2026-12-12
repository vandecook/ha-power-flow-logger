"""Parsen und Validieren der Add-on-Optionen (``/data/options.json``).

Struktur wie bei der AppDaemon-App (``grids``, ``primary_grid``, ``inverters``,
``others``), neu: ``phases``, ``reference``, ``herd_detect``. Kein HA-Zugriff.
"""
from dataclasses import dataclass, field

DEFAULT_LOG_DIR = "/config/lastlog"


class ConfigError(ValueError):
    """Fehler in der Konfiguration; die Meldung ist fuer das Add-on-Protokoll gedacht."""


@dataclass
class Grid:
    name: str
    entity: str = None
    entity_in: str = None
    entity_out: str = None
    invert: bool = False

    @property
    def paired(self):
        return self.entity is None


@dataclass
class Source:
    name: str
    entity: str
    optional: bool = False
    enabled: str = None


@dataclass
class PhaseGroup:
    name: str
    entities: tuple  # (l1, l2, l3)
    invert: bool = False


@dataclass
class HerdConfig:
    enabled: bool = True
    step_w: float = 1500.0
    window_s: float = 6.0
    release_w: float = 600.0
    hold_tail_s: float = 30.0
    hold_max_s: float = 600.0


@dataclass
class Config:
    grids: dict
    primary_grid: str
    inverters: dict = field(default_factory=dict)
    others: dict = field(default_factory=dict)
    phases: dict = field(default_factory=dict)
    reference: str = None
    herd: HerdConfig = field(default_factory=HerdConfig)
    interval: int = 1
    log_dir: str = DEFAULT_LOG_DIR
    compress: bool = True
    retention_days: int = 30
    duration_days: int = None
    log_level: str = "info"

    def entities(self):
        """Alle Entitaeten, die abonniert werden muessen (ohne Duplikate, sortiert)."""
        out = set()
        for g in self.grids.values():
            out.update(e for e in (g.entity, g.entity_in, g.entity_out) if e)
        for s in list(self.inverters.values()) + list(self.others.values()):
            out.add(s.entity)
            if s.enabled:
                out.add(s.enabled)
        for p in self.phases.values():
            out.update(p.entities)
        return sorted(out)


def _entity(value, where):
    if not isinstance(value, str) or "." not in value or not value.strip():
        raise ConfigError("%s: Entitaet erwartet (z. B. sensor.xyz), gefunden: %r" % (where, value))
    return value.strip()


def _mapping(value, where):
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ConfigError("%s: Abschnitt muss ein Mapping (name: ...) sein" % where)
    return value


def _number(value, where, default, minimum=None, integer=False):
    if value is None:
        return default
    try:
        num = int(value) if integer else float(value)
    except (TypeError, ValueError):
        raise ConfigError("%s: Zahl erwartet, gefunden: %r" % (where, value)) from None
    if isinstance(value, bool) or (integer and float(value) != num):
        raise ConfigError("%s: ganze Zahl erwartet, gefunden: %r" % (where, value))
    if minimum is not None and num < minimum:
        raise ConfigError("%s: muss >= %s sein, gefunden: %r" % (where, minimum, value))
    return num


def _name(name, where):
    if not isinstance(name, str) or not name or not all(c.isalnum() or c == "_" for c in name):
        raise ConfigError("%s: Name '%s' darf nur Buchstaben, Ziffern und _ enthalten" % (where, name))
    return name


def parse_grids(grids):
    grids = _mapping(grids, "grids")
    if not grids:
        raise ConfigError("`grids` fehlt: mindestens eine Netzquelle angeben")
    out = {}
    for name, cfg in grids.items():
        _name(name, "grids")
        cfg = _mapping(cfg, "grids.%s" % name)
        signed = cfg.get("entity")
        has_pair = cfg.get("in") is not None or cfg.get("out") is not None
        if bool(signed) == has_pair:
            raise ConfigError("Netzquelle '%s': entweder `entity` ODER `in` und `out` angeben" % name)
        if signed:
            out[name] = Grid(name, entity=_entity(signed, "grids.%s.entity" % name),
                             invert=bool(cfg.get("invert", False)))
        else:
            out[name] = Grid(name, entity_in=_entity(cfg.get("in"), "grids.%s.in" % name),
                             entity_out=_entity(cfg.get("out"), "grids.%s.out" % name))
    return out


def parse_sources(sources, section):
    """{name: entity | {entity, optional, enabled}} -> {name: Source}."""
    out = {}
    for name, cfg in _mapping(sources, section).items():
        _name(name, section)
        if isinstance(cfg, str):
            cfg = {"entity": cfg}
        cfg = _mapping(cfg, "%s.%s" % (section, name))
        if not cfg.get("entity"):
            raise ConfigError("Quelle '%s': `entity` fehlt" % name)
        enabled = cfg.get("enabled")
        out[name] = Source(name, _entity(cfg["entity"], "%s.%s.entity" % (section, name)),
                           optional=bool(cfg.get("optional", False) or enabled),
                           enabled=_entity(enabled, "%s.%s.enabled" % (section, name)) if enabled else None)
    return out


def parse_phases(phases):
    out = {}
    for name, cfg in _mapping(phases, "phases").items():
        _name(name, "phases")
        cfg = _mapping(cfg, "phases.%s" % name)
        ents = tuple(_entity(cfg.get(k), "phases.%s.%s" % (name, k)) for k in ("l1", "l2", "l3"))
        out[name] = PhaseGroup(name, ents, invert=bool(cfg.get("invert", False)))
    return out


def parse_herd(cfg):
    cfg = _mapping(cfg, "herd_detect")
    h = HerdConfig(
        enabled=bool(cfg.get("enabled", True)),
        step_w=_number(cfg.get("step_w"), "herd_detect.step_w", 1500.0, minimum=1),
        window_s=_number(cfg.get("window_s"), "herd_detect.window_s", 6.0, minimum=1),
        release_w=_number(cfg.get("release_w"), "herd_detect.release_w", 600.0, minimum=0),
        hold_tail_s=_number(cfg.get("hold_tail_s"), "herd_detect.hold_tail_s", 30.0, minimum=0),
        hold_max_s=_number(cfg.get("hold_max_s"), "herd_detect.hold_max_s", 600.0, minimum=1),
    )
    if h.release_w >= h.step_w:
        raise ConfigError("herd_detect.release_w muss kleiner als step_w sein")
    return h


def parse_config(opts):
    """Options-Dict -> Config. Wirft ConfigError mit verstaendlicher Meldung."""
    opts = _mapping(opts, "Optionen")
    grids = parse_grids(opts.get("grids"))
    primary = opts.get("primary_grid") or next(iter(grids))
    if primary not in grids:
        raise ConfigError("primary_grid '%s' nicht in `grids`" % primary)
    inverters = parse_sources(opts.get("inverters"), "inverters")
    others = parse_sources(opts.get("others"), "others")
    phases = parse_phases(opts.get("phases"))
    reference = opts.get("reference")
    if isinstance(reference, dict):  # erlaubt auch `reference: {grid: amis}`
        reference = reference.get("grid")
    if reference:
        if reference not in grids:
            raise ConfigError("reference '%s' nicht in `grids`" % reference)
        if not grids[reference].paired:
            raise ConfigError("reference '%s' braucht `in` und `out` (vorzeichenlose Sensoren)" % reference)
    else:
        reference = None

    # Spaltennamen duerfen nicht kollidieren
    names = []
    for g in grids.values():
        names += [g.name] if not g.paired else [g.name + "_in", g.name + "_out"]
    names += list(inverters) + list(others)
    dupes = sorted({n for n in names if names.count(n) > 1})
    if dupes:
        raise ConfigError("Name mehrfach vergeben: %s" % ", ".join(dupes))

    duration = _number(opts.get("duration_days"), "duration_days", None, minimum=0, integer=True)
    level = str(opts.get("log_level") or "info").lower()
    if level not in ("debug", "info", "warning", "error"):
        raise ConfigError("log_level: debug, info, warning oder error")
    return Config(
        grids=grids, primary_grid=primary, inverters=inverters, others=others,
        phases=phases, reference=reference, herd=parse_herd(opts.get("herd_detect")),
        interval=_number(opts.get("interval"), "interval", 1, minimum=1, integer=True),
        log_dir=str(opts.get("log_dir") or DEFAULT_LOG_DIR),
        compress=bool(opts.get("compress", True)),
        retention_days=_number(opts.get("retention_days"), "retention_days", 30, minimum=0, integer=True),
        duration_days=duration or None,
        log_level=level,
    )
