"""Reine Rechenfunktionen: Netz, Verbrauch, Out/In-Nachbau, Differenzen.

Kein Zugriff auf Home Assistant. Fehlende Werte sind ``None``; fehlt ein
benoetigter Wert, ist das Ergebnis ``None`` (nichts wird geschaetzt).
"""


def to_float(value):
    """Zustand als Zahl oder None (``unavailable``, ``unknown``, leer, ...)."""
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if out != out or out in (float("inf"), float("-inf")):  # NaN, inf
        return None
    return out


def compute_grid(signed, grid_in, grid_out, invert=False):
    """Netzleistung in W (Bezug +, Einspeisung -). None, wenn Werte fehlen."""
    if signed is not None:
        return -signed if invert else signed
    if grid_in is None or grid_out is None:
        return None
    return grid_in - grid_out


def resolve_source(raw, optional, enabled_state):
    """Wert einer Quelle in W. Schalter 'off' -> 0; fehlender Wert -> 0 nur wenn optional."""
    if enabled_state is not None and str(enabled_state).lower() == "off":
        return 0.0
    if raw is None and optional:
        return 0.0
    return raw


def compute_load(grid, inverter_values):
    """Verbrauch = Netz (primaer, Bezug +) + Summe Erzeuger. None, wenn etwas fehlt."""
    if grid is None or any(v is None for v in inverter_values):
        return None
    return grid + sum(inverter_values)


def split_phases(phases):
    """Out/In-Nachbau aus Phasenleistungen (Bezug +, Einspeisung -).

    ``out`` = Summe der negativen Phasen als Betrag (>= 0), ``in`` = Summe der
    positiven Phasen. Fehlt eine Phase, sind beide None.
    """
    if not phases or any(p is None for p in phases):
        return None, None
    out = -sum(p for p in phases if p < 0)
    inn = sum(p for p in phases if p > 0)
    return out + 0.0, inn + 0.0  # +0.0 vermeidet -0.0


def diff(a, b):
    """a - b oder None."""
    if a is None or b is None:
        return None
    return a - b


def rnd(value, digits=1):
    """Runden fuer die CSV, None bleibt None."""
    return None if value is None else round(value, digits)
