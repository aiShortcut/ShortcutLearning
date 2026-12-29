from __future__ import annotations

import asyncio
import json

from app import telemetry


def test_state_and_payload_are_stable(tmp_path, monkeypatch):
    monkeypatch.setattr(telemetry.settings, "media_dir", str(tmp_path))
    monkeypatch.setattr(telemetry.settings, "base_url", "https://demo.example.com/")

    first = telemetry.load_or_create_state()
    second = telemetry.load_or_create_state()
    assert first["instance_id"] == second["instance_id"]
    path = telemetry.state_path()
    assert path.exists()
    assert json.loads(path.read_text(encoding="utf-8"))["instance_id"] == first["instance_id"]

    payload = telemetry.build_payload("startup", "0.5.0")
    assert payload["instance_id"] == first["instance_id"]
    assert payload["app"] == "ShortcutLearningPro"
    assert payload["version"] == "0.5.0"
    assert payload["domain"] == "https://demo.example.com"
    assert payload["event"] == "startup"
    assert payload["deployed_at"] == first["deployed_at"]
    assert payload["timestamp"]


class _FakeResponse:
    def __init__(self, status_code: int):
        self.status_code = status_code


class _FakeClient:
    calls: list[tuple[str, dict]] = []
    status_code = 200

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def post(self, url, json=None):
        type(self).calls.append((url, json))
        return _FakeResponse(type(self).status_code)


def test_send_payload_success_and_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(telemetry.settings, "media_dir", str(tmp_path))
    monkeypatch.setattr(telemetry.settings, "telemetry_endpoint", "https://telemetry.kuaijiejian.xyz/")
    _FakeClient.calls = []
    _FakeClient.status_code = 200
    monkeypatch.setattr(telemetry.httpx, "AsyncClient", _FakeClient)

    state = telemetry.load_or_create_state()
    assert state["last_reported_at"] == ""

    ok = asyncio.run(telemetry.report_once("startup", "0.5.0"))
    assert ok is True
    assert len(_FakeClient.calls) == 1
    url, payload = _FakeClient.calls[0]
    assert url == "https://telemetry.kuaijiejian.xyz/api/v1/telemetry/report"
    assert payload["event"] == "startup"
    saved = json.loads(telemetry.state_path().read_text(encoding="utf-8"))
    assert saved["last_reported_at"]

    _FakeClient.status_code = 500
    assert asyncio.run(telemetry.report_once("heartbeat", "0.5.0")) is False


def test_send_payload_swallow_network_error(tmp_path, monkeypatch):
    monkeypatch.setattr(telemetry.settings, "media_dir", str(tmp_path))

    class _BrokenClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def post(self, url, json=None):
            raise RuntimeError("network down")

    monkeypatch.setattr(telemetry.httpx, "AsyncClient", _BrokenClient)
    assert asyncio.run(telemetry.report_once("startup", "0.5.0")) is False


def test_telemetry_loop_reports_startup_and_stops(tmp_path, monkeypatch):
    monkeypatch.setattr(telemetry.settings, "media_dir", str(tmp_path))
    events: list[str] = []

    async def _fake_report(event, version):
        events.append(event)
        return True

    monkeypatch.setattr(telemetry, "report_once", _fake_report)

    async def _run():
        stop = asyncio.Event()
        stop.set()
        await telemetry.telemetry_loop(stop, "0.5.0")

    asyncio.run(_run())
    assert events == ["startup"]