"""A control the driver accepted shows in the next state read, not after the 15-minute refresh."""

import asyncio
import json

from device_families.zwave.protocol import ZWaveProtocol
from device_families.zwave.zwave_service import ZWaveService


class _FakeWS:
    """Z-Wave JS Server for one set_value: version, initialize, then the set's answer."""

    def __init__(self, success: bool) -> None:
        self._out = [{"type": "version", "maxSchemaVersion": 35}]
        self._success = success

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def send(self, raw: str) -> None:
        msg = json.loads(raw)
        self._out.append({"type": "result", "messageId": msg["messageId"], "success": self._success})

    async def recv(self) -> str:
        return json.dumps(self._out.pop(0))


def _run(monkeypatch, success: bool, value) -> dict:
    import websockets

    monkeypatch.setenv("ZWAVE_JS_URL", "ws://zwave.test:3000")
    monkeypatch.setattr(websockets, "connect", lambda *a, **k: _FakeWS(success))
    service = ZWaveService()
    monkeypatch.setattr(service, "_get_url", lambda: "ws://zwave.test:3000")
    service._nodes = {3: {"values": [
        {"commandClass": 38, "endpoint": 0, "property": "currentValue", "value": 0},
        {"commandClass": 38, "endpoint": 0, "property": "targetValue", "value": 0},
    ]}}
    ok, _ = asyncio.run(service.set_value(3, 38, 0, "targetValue", value))
    assert ok is success
    return asyncio.run(ZWaveProtocol().get_state(ip="", entity_id="zw6hd_3", domain="light"))


def test_an_accepted_turn_on_reads_back_as_on(monkeypatch):
    assert _run(monkeypatch, True, 99)["state"] == "on"


def test_a_refused_set_leaves_the_cached_state(monkeypatch):
    assert _run(monkeypatch, False, 99)["state"] == "off"
