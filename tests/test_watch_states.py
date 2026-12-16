"""watch_states (SDK 0.32.0): each Z-Wave device whose shown state changes, from Z-Wave JS's events."""

import asyncio
import json

import device_families.zwave.zwave_service as svc
from device_families.zwave.protocol import ZWaveProtocol
from device_families.zwave.zwave_service import ZWaveService

DIMMER = {"nodeId": 2, "name": "Hall dimmer", "deviceClass": {"generic": {"key": 17}},
          "values": [{"commandClass": 38, "endpoint": 0, "property": "currentValue", "value": 0},
                     {"commandClass": 50, "endpoint": 0, "property": "value", "propertyKey": 66049, "value": 3.1}]}


def updated(node_id, cc, prop, new, key=None):
    args = {"commandClass": cc, "endpoint": 0, "property": prop, "newValue": new}
    if key is not None:
        args["propertyKey"] = key
    return {"type": "event", "event": {"source": "node", "event": "value updated", "nodeId": node_id, "args": args}}


class _FakeZWaveJS:
    """The version greeting, initialize and start_listening (the nodes), then events, then a drop."""

    def __init__(self, events):
        self._out = [json.dumps({"type": "version", "serverVersion": "1.40", "maxSchemaVersion": 35})]
        self._events = events

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def send(self, raw):
        msg = json.loads(raw)
        result = {"state": {"nodes": [json.loads(json.dumps(DIMMER))]}} if msg["command"] == "start_listening" else {}
        self._out.append(json.dumps({"type": "result", "messageId": msg["messageId"], "success": True, "result": result}))
        if msg["command"] == "start_listening":
            self._out.extend(json.dumps(e) for e in self._events)

    async def recv(self):
        if not self._out:
            raise ConnectionError("dropped")
        return self._out.pop(0)


def _watch(monkeypatch, connections, want):
    import websockets

    monkeypatch.setattr(ZWaveService, "_get_url", staticmethod(lambda: "ws://zwave.test:3000"))
    monkeypatch.setattr(svc, "_WATCH_RETRY_SECONDS", 0)
    plays = iter(connections)
    monkeypatch.setattr(websockets, "connect", lambda *a, **k: _FakeZWaveJS(next(plays)))

    async def run():
        got = []
        gen = ZWaveProtocol().watch_states()
        async for entity_id in gen:
            got.append(entity_id)
            if len(got) == want:
                await gen.aclose()
        return got

    return asyncio.run(asyncio.wait_for(run(), 5))


def test_only_a_change_get_state_shows_counts(monkeypatch):
    got = _watch(monkeypatch, [[
        updated(2, 50, "value", 3.4, key=66049),  # power meter: not shown for a light
        updated(2, 38, "currentValue", 0),  # no change
        updated(2, 38, "currentValue", 99),  # on
        {"type": "event", "event": {"source": "controller", "event": "inclusion started"}},
        updated(7, 38, "currentValue", 50),  # a node it doesn't know
        updated(2, 38, "currentValue", 40),  # dimmed
    ]], want=3)
    assert got == ["hall_dimmer_2"] * 3  # its state on connect, on, dimmed


def test_it_reconnects_after_a_drop(monkeypatch):
    got = _watch(monkeypatch, [[updated(2, 38, "currentValue", 99)], [updated(2, 38, "currentValue", 10)]], want=3)
    assert got == ["hall_dimmer_2"] * 3  # off (dump), on; after the reconnect the dump says off again
