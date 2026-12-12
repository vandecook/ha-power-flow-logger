"""Herd-Erkennung aus der Gesamtlast (nur Auswertung, schaltet nichts).

Eingang ist die Gesamtlast (Netz + WR-Erzeugung = ``verbrauch_w``), einmal pro
Zeile. Regeln (Werte aus ``herd_detect``):

* EIN: Last steigt innerhalb von ``window_s`` um mindestens ``step_w`` gegenueber
  dem Minimum im Fenster. Dieses Minimum ist der Vorwert.
* Der Zustand bleibt, bis die Last unter ``Vorwert + release_w`` faellt, danach
  noch ``hold_tail_s`` Nachlauf. Steigt die Last im Nachlauf wieder darueber,
  wird der Nachlauf abgebrochen.
* Hoechstens ``hold_max_s`` nach dem Einschalten ist der Zustand wieder AUS.
  Ein neuer Sprung kann ihn danach erneut setzen.

Fehlt die Last (``None``), bleibt der Zustand unveraendert und der Wert geht
nicht in das Fenster ein.
"""
from collections import deque
from dataclasses import dataclass


@dataclass
class HerdState:
    active: bool
    step_w: float = None   # Sprunghoehe beim Einschalten (nur wenn aktiv)
    since_s: float = None  # Sekunden seit dem Einschalten (nur wenn aktiv)


class HerdDetector:
    def __init__(self, step_w=1500.0, window_s=6.0, release_w=600.0,
                 hold_tail_s=30.0, hold_max_s=600.0):
        self.step_w = step_w
        self.window_s = window_s
        self.release_w = release_w
        self.hold_tail_s = hold_tail_s
        self.hold_max_s = hold_max_s
        self._hist = deque()  # (t, load)
        self._on_at = None
        self._base = None
        self._step = None
        self._below_since = None

    @classmethod
    def from_config(cls, herd):
        return cls(herd.step_w, herd.window_s, herd.release_w, herd.hold_tail_s, herd.hold_max_s)

    @property
    def active(self):
        return self._on_at is not None

    def _state(self, t):
        if self._on_at is None:
            return HerdState(False)
        return HerdState(True, round(self._step, 1), round(t - self._on_at, 1))

    def _off(self):
        self._on_at = self._base = self._step = self._below_since = None

    def update(self, t, load):
        """Neuer Messpunkt (t in s, monoton steigend). Liefert den Zustand nach dem Punkt."""
        if self._on_at is not None and t - self._on_at >= self.hold_max_s:
            self._off()
        if load is None:
            return self._state(t)

        # Fenster: Werte der letzten window_s Sekunden vor t
        while self._hist and t - self._hist[0][0] > self.window_s:
            self._hist.popleft()

        if self._on_at is None:
            if self._hist:
                base = min(v for _, v in self._hist)
                if load - base >= self.step_w:
                    self._on_at, self._base, self._step = t, base, load - base
                    self._below_since = None
        else:
            if load < self._base + self.release_w:
                if self._below_since is None:
                    self._below_since = t
                if t - self._below_since >= self.hold_tail_s:
                    self._off()
            else:
                self._below_since = None

        self._hist.append((t, load))
        return self._state(t)


def find_events(points, detector):
    """Hilfsfunktion fuer Auswertungen: [(t, load)] -> [(t_ein, t_aus|None, step_w)]."""
    events = []
    was = False
    for t, load in points:
        st = detector.update(t, load)
        if st.active and not was:
            events.append([t, None, st.step_w])
        elif was and not st.active:
            events[-1][1] = t
        was = st.active
    return [tuple(e) for e in events]
