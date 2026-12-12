"""HA-Zugriff ueber die WebSocket-API des Supervisor-Proxys (nur lesend).

Abonniert die konfigurierten Entitaeten mit ``subscribe_entities`` und merkt sich
je Entitaet den letzten Zustand samt ``last_updated``. Es wird nichts in HA
geschrieben, keine Dienste aufgerufen und keine Entitaeten angelegt.

``subscribe_entities`` liefert ein komprimiertes Format:

* ``a``: vollstaendige Zustaende ``{entity: {"s": state, "lc": ts, "lu": ts?, ...}}``
  (``lu`` fehlt, wenn ``last_updated == last_changed``)
* ``c``: Aenderungen ``{entity: {"+": {"s"?, "lc"?, "lu"?, ...}}}``; bei geaendertem
  ``lc`` gilt ``last_updated = lc``
* ``r``: entfernte Entitaeten
"""
import json
import logging
import threading
from datetime import datetime, timezone

_LOG = logging.getLogger("power_flow_logger.ha_ws")

DEFAULT_URL = "ws://supervisor/core/websocket"


def _ts(value):
    try:
        return datetime.fromtimestamp(float(value), tz=timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


class StateCache:
    """Thread-sicherer Zwischenspeicher {entity: (state, last_updated)}."""

    def __init__(self, entities):
        self.entities = set(entities)
        self._lock = threading.Lock()
        self._data = {}

    def clear(self):
        with self._lock:
            self._data.clear()

    def snapshot(self):
        with self._lock:
            return dict(self._data)

    def apply_event(self, event):
        """Wendet ein ``subscribe_entities``-Ereignis an."""
        with self._lock:
            for entity, st in (event.get("a") or {}).items():
                if entity not in self.entities:
                    continue
                lu = st.get("lu", st.get("lc"))
                self._data[entity] = (st.get("s"), _ts(lu))
            for entity, ch in (event.get("c") or {}).items():
                if entity not in self.entities:
                    continue
                plus = ch.get("+") or {}
                state, lu = self._data.get(entity, (None, None))
                if "s" in plus:
                    state = plus["s"]
                if "lc" in plus:
                    lu = _ts(plus.get("lu", plus["lc"]))
                elif "lu" in plus:
                    lu = _ts(plus["lu"])
                self._data[entity] = (state, lu)
            for entity in event.get("r") or []:
                self._data.pop(entity, None)


class HAWebSocket:
    """Verbindung mit automatischem Neuaufbau in einem Hintergrund-Thread.

    Bei einer Trennung wird der Zwischenspeicher geleert: Die Zellen bleiben dann
    leer, bis HA nach dem Neuaufbau die aktuellen Zustaende schickt.
    """

    def __init__(self, cache, token, url=DEFAULT_URL, connect=None):
        self.cache = cache
        self.token = token
        self.url = url
        self._connect = connect  # fuer Tests: Funktion url -> Verbindungsobjekt
        self._stop = threading.Event()
        self._thread = None
        self.connected = threading.Event()
        self._msg_id = 0
        self.recv_timeout = 30

    def _open(self):
        if self._connect:
            return self._connect(self.url)
        import websocket  # websocket-client, reines Python
        return websocket.create_connection(self.url, timeout=30, enable_multithread=True)

    def _next_id(self):
        self._msg_id += 1
        return self._msg_id

    def session(self, ws):
        """Ein Verbindungsdurchlauf: Anmelden, abonnieren, Ereignisse lesen."""
        msg = json.loads(ws.recv())
        if msg.get("type") != "auth_required":
            raise RuntimeError("Unerwartete Begruessung: %s" % msg.get("type"))
        ws.send(json.dumps({"type": "auth", "access_token": self.token}))
        msg = json.loads(ws.recv())
        if msg.get("type") != "auth_ok":
            raise PermissionError("Anmeldung an HA fehlgeschlagen: %s" % msg.get("message", msg.get("type")))
        self._msg_id = 0
        sub_id = self._next_id()
        ws.send(json.dumps({"id": sub_id, "type": "subscribe_entities",
                            "entity_ids": sorted(self.cache.entities)}))
        _LOG.info("Mit Home Assistant verbunden (HA %s), %d Entitaeten abonniert",
                  msg.get("ha_version", "?"), len(self.cache.entities))
        self.connected.set()
        pending_ping = False
        while not self._stop.is_set():
            try:
                raw = ws.recv()
            except Exception as exc:  # noqa: BLE001
                if not _is_timeout(exc):
                    raise
                # Laenger nichts empfangen: einmal anpingen, beim zweiten Mal neu verbinden
                if pending_ping:
                    raise ConnectionError("keine Antwort auf Ping") from None
                ws.send(json.dumps({"id": self._next_id(), "type": "ping"}))
                pending_ping = True
                continue
            pending_ping = False
            if not raw:
                raise ConnectionError("Verbindung geschlossen")
            msg = json.loads(raw)
            if msg.get("type") == "event" and msg.get("id") == sub_id:
                self.cache.apply_event(msg.get("event") or {})
            elif msg.get("type") == "result" and msg.get("id") == sub_id and not msg.get("success"):
                raise RuntimeError("subscribe_entities abgelehnt: %s" % msg.get("error"))

    def run(self):
        delay = 1
        while not self._stop.is_set():
            ws = None
            try:
                ws = self._open()
                ws.settimeout(self.recv_timeout)
                delay = 1
                self.session(ws)
            except Exception as exc:  # noqa: BLE001 - Verbindung immer neu aufbauen
                if not self._stop.is_set():
                    _LOG.warning("HA-Verbindung unterbrochen: %s (neuer Versuch in %d s)", exc, delay)
            finally:
                self.connected.clear()
                self.cache.clear()
                if ws is not None:
                    try:
                        ws.close()
                    except Exception:  # noqa: BLE001
                        pass
            self._stop.wait(delay)
            delay = min(delay * 2, 60)

    def start(self):
        self._thread = threading.Thread(target=self.run, name="ha-ws", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()


def _is_timeout(exc):
    """Zeitueberschreitung beim Lesen (socket oder websocket-client)."""
    return isinstance(exc, TimeoutError) or "Timeout" in type(exc).__name__
