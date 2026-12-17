from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from collections import deque

import pytest

from control import http_server
from control.driver import WaydroidDriver
from control.driver import DriverConfig
from tests.conftest import FakeHelper, FakeRunner


def _start(driver: WaydroidDriver) -> tuple[http_server.ThreadingHTTPServer, str]:
    http_server.RECENT = deque(maxlen=50)
    http_server.Handler.driver = driver
    server = http_server.make_server("127.0.0.1", 0, driver)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[:2]
    return server, f"http://{host}:{port}"


def _json(url: str, data: dict | None = None, method: str | None = None) -> tuple[int, dict]:
    body = None if data is None else json.dumps(data).encode()
    req = urllib.request.Request(
        url,
        data=body,
        method=method or ("POST" if body is not None else "GET"),
        headers={"Content-Type": "application/json"} if body is not None else {},
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            raw = resp.read()
            parsed = json.loads(raw.decode()) if raw else {}
            return resp.status, parsed
    except urllib.error.HTTPError as e:
        raw = e.read()
        parsed = json.loads(raw.decode()) if raw else {}
        return e.code, parsed


@pytest.fixture
def live(driver: WaydroidDriver):
    server, base = _start(driver)
    try:
        yield base, driver
    finally:
        server.shutdown()
        server.server_close()


def test_health_ok(live) -> None:
    base, _ = live
    code, body = _json(f"{base}/health")
    assert code == 200
    assert body["ok"] is True
    assert body["adb"] == "device"
    assert body["runtime"] == "waydroid"


def test_health_unauthorized(fake_runner: FakeRunner) -> None:
    fake_runner.devices_text = "List of devices attached\n192.0.2.10:5555\tunauthorized\n"
    fake_runner.get_state = "unauthorized\n"
    drv = WaydroidDriver(DriverConfig(serial="192.0.2.10:5555", freeze_path="/nope"), runner=fake_runner)
    server, base = _start(drv)
    try:
        code, body = _json(f"{base}/health")
        assert code == 503
        assert body["ok"] is False
        assert body["reason"] == "adb_unauthorized"
        assert body["error"] == "adb_unauthorized"
    finally:
        server.shutdown()
        server.server_close()


def test_actions_includes_id_ts_and_matches_viewer(live, fake_runner: FakeRunner) -> None:
    base, _ = live
    fake_runner.set_shell("input", "tap", "12", "34")
    code, posted = _json(f"{base}/action", {"op": "tap", "x": 12, "y": 34})
    assert code == 200
    assert posted["ok"] is True
    assert posted["op"] == "tap"
    assert "id" in posted and posted["id"]
    assert isinstance(posted["ts"], int)
    code, listing = _json(f"{base}/actions?limit=10")
    assert code == 200
    assert "actions" in listing
    assert listing["actions"][0]["id"] == posted["id"]
    assert listing["actions"][0]["ts"] == posted["ts"]
    assert listing["actions"][0]["x"] == 12
    assert "catalog" in listing


def test_schema_validation_400(live) -> None:
    base, _ = live
    code, body = _json(f"{base}/action", {"op": "tap", "x": -1, "y": 0})
    assert code == 400
    assert body["ok"] is False
    code, body = _json(f"{base}/action", {"op": "type", "text": ""})
    assert code == 400
    code, body = _json(f"{base}/action", {"op": "nope"})
    assert code == 400
    assert body["error"] == "unknown_op"
    code, body = _json(f"{base}/action", {"op": "tap", "x": 1.2, "y": 3})
    assert code == 400


def test_frame_png_headers(live) -> None:
    base, _ = live
    req = urllib.request.Request(f"{base}/frame", headers={"Accept": "image/png"})
    with urllib.request.urlopen(req, timeout=5) as resp:
        data = resp.read()
        assert resp.status == 200
        assert resp.headers.get_content_type() == "image/png"
        assert data.startswith(b"\x89PNG")
        assert resp.headers.get("X-Frame-Width") == "1080"
        assert resp.headers.get("X-Frame-Height") == "1888"
        assert resp.headers.get("X-Wm-Width") == "1080"
        assert int(resp.headers.get("X-Frame-Ts")) > 0


def test_type_and_keyevent(live, fake_runner: FakeRunner) -> None:
    base, _ = live
    fake_runner.set_shell("input", "keyevent", "3")
    code, body = _json(f"{base}/action", {"op": "keyevent", "code": 3})
    assert code == 200
    assert body["op"] == "keyevent"
    assert body["id"]
    helper: FakeHelper = live[1]._test_helper  # type: ignore[attr-defined]
    code, body = _json(f"{base}/action", {"op": "type", "text": "hello"})
    assert code == 200
    assert helper.typed and helper.typed[-1]["text"] == "hello"
