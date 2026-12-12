import json
from datetime import datetime, timezone

import pytest

from adapters.ha_ws import HAWebSocket, StateCache, _is_timeout


def ts(x):
    return datetime.fromtimestamp(x, tz=timezone.utc)


def test_cache_full_and_diff():
    c = StateCache(["sensor.a", "sensor.b"])
    c.apply_event({"a": {
        "sensor.a": {"s": "100", "a": {}, "c": "x", "lc": 1000.0},
        "sensor.b": {"s": "5", "a": {}, "c": "y", "lc": 900.0, "lu": 950.0},
        "sensor.other": {"s": "1", "lc": 1.0},
    }})
    s = c.snapshot()
    assert s["sensor.a"] == ("100", ts(1000.0))
    assert s["sensor.b"] == ("5", ts(950.0))
    assert "sensor.other" not in s
    # Zustand geaendert: lc neu, lu = lc
    c.apply_event({"c": {"sensor.a": {"+": {"s": "120", "lc": 1001.0, "c": "z"}}}})
    assert c.snapshot()["sensor.a"] == ("120", ts(1001.0))
    # nur Attribute geaendert: lu neu, Zustand bleibt
    c.apply_event({"c": {"sensor.a": {"+": {"lu": 1002.5, "a": {"x": 1}}}}})
    assert c.snapshot()["sensor.a"] == ("120", ts(1002.5))
    c.apply_event({"r": ["sensor.a"]})
    assert "sensor.a" not in c.snapshot()
    c.clear()
    assert c.snapshot() == {}


class FakeWS:
    def __init__(self, incoming):
        self.incoming = list(incoming)
        self.sent = []

    def recv(self):
        if not self.incoming:
            return ""
        item = self.incoming.pop(0)
        if isinstance(item, Exception):
            raise item
        return json.dumps(item)

    def send(self, data):
        self.sent.append(json.loads(data))


class WebSocketTimeoutException(Exception):
    pass


def test_session_auth_subscribe_and_events():
    cache = StateCache(["sensor.a"])
    ws = FakeWS([
        {"type": "auth_required"},
        {"type": "auth_ok", "ha_version": "2026.12.0"},
        {"id": 1, "type": "result", "success": True},
        {"id": 1, "type": "event", "event": {"a": {"sensor.a": {"s": "7", "lc": 10.0}}}},
        {"id": 99, "type": "event", "event": {"a": {"sensor.a": {"s": "x", "lc": 1.0}}}},
    ])
    client = HAWebSocket(cache, "tok")
    with pytest.raises(ConnectionError):
        client.session(ws)
    assert ws.sent[0] == {"type": "auth", "access_token": "tok"}
    assert ws.sent[1] == {"id": 1, "type": "subscribe_entities", "entity_ids": ["sensor.a"]}
    # nur lesende Nachrichten
    assert {m["type"] for m in ws.sent} <= {"auth", "subscribe_entities", "ping"}
    assert cache.snapshot()["sensor.a"] == ("7", ts(10.0))


def test_session_auth_invalid():
    ws = FakeWS([{"type": "auth_required"}, {"type": "auth_invalid", "message": "bad"}])
    with pytest.raises(PermissionError, match="bad"):
        HAWebSocket(StateCache([]), "tok").session(ws)


def test_session_subscription_rejected():
    ws = FakeWS([{"type": "auth_required"}, {"type": "auth_ok"},
                 {"id": 1, "type": "result", "success": False, "error": {"code": "x"}}])
    with pytest.raises(RuntimeError, match="abgelehnt"):
        HAWebSocket(StateCache([]), "tok").session(ws)


def test_session_ping_on_timeout_then_reconnect():
    ws = FakeWS([{"type": "auth_required"}, {"type": "auth_ok"},
                 WebSocketTimeoutException(), {"id": 2, "type": "pong"},
                 WebSocketTimeoutException(), WebSocketTimeoutException()])
    with pytest.raises(ConnectionError, match="Ping"):
        HAWebSocket(StateCache([]), "tok").session(ws)
    assert [m["type"] for m in ws.sent].count("ping") == 2


def test_run_clears_cache_on_disconnect():
    cache = StateCache(["sensor.a"])
    calls = []

    def connect(url):
        calls.append(url)
        if len(calls) > 1:
            client.stop()
            raise OSError("weg")
        return FakeWS([{"type": "auth_required"}, {"type": "auth_ok"},
                       {"id": 1, "type": "event", "event": {"a": {"sensor.a": {"s": "1", "lc": 1.0}}}}])

    ws_obj = []

    class Wrapped(FakeWS):
        def settimeout(self, t):
            pass

        def close(self):
            ws_obj.append(self)

    def connect2(url):
        w = connect(url)
        w.__class__ = Wrapped
        return w

    client = HAWebSocket(cache, "tok", url="ws://test", connect=connect2)
    client._stop.wait = lambda t: None
    client.run()
    assert calls == ["ws://test", "ws://test"]
    assert cache.snapshot() == {}
    assert ws_obj  # Verbindung geschlossen


def test_is_timeout():
    assert _is_timeout(TimeoutError())
    assert _is_timeout(WebSocketTimeoutException())
    assert not _is_timeout(OSError())
