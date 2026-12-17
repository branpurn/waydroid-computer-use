from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from control.driver import WaydroidDriver
from mcp_server.auth import (
    AuthConfigError,
    BearerAuthMiddleware,
    bearer_ok,
    resolve_http_token,
)
from mcp_server.server import create_mcp, wrap_http_app
from control.driver import DriverConfig
from tests.conftest import FakeHelper, FakeRunner


EXPECTED_TOOLS = {
    "health",
    "device_state",
    "screenshot",
    "ui_tree",
    "tap",
    "long_press",
    "tap_element",
    "swipe",
    "drag",
    "scroll",
    "type_text",
    "keyevent",
    "list_apps",
    "launch_app",
    "force_stop",
    "open_url",
    "install_apk",
    "uninstall_app",
    "clipboard_get",
    "clipboard_set",
    "logcat",
    "recover",
}


def test_fail_closed_without_token() -> None:
    with pytest.raises(AuthConfigError):
        resolve_http_token(token="", disabled=False)
    with pytest.raises(AuthConfigError):
        resolve_http_token(token=None, disabled=False)
    assert resolve_http_token(token="secret", disabled=False) == "secret"
    assert resolve_http_token(token="", disabled=True) is None


def test_bearer_ok() -> None:
    assert bearer_ok("Bearer secret", "secret")
    assert not bearer_ok("Bearer no", "secret")
    assert not bearer_ok("secret", "secret")
    assert not bearer_ok("Bearer secretx", "secret")


async def _invoke_asgi(app: Any, *, authorization: str | None) -> tuple[int, bytes]:
    status_box: dict[str, int] = {}
    body = bytearray()
    headers = []
    if authorization is not None:
        headers.append((b"authorization", authorization.encode("latin1")))

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/mcp",
        "raw_path": b"/mcp",
        "query_string": b"",
        "headers": headers,
        "client": ("127.0.0.1", 1234),
        "server": ("127.0.0.1", 8766),
    }

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: dict[str, Any]) -> None:
        if message["type"] == "http.response.start":
            status_box["status"] = int(message["status"])
        elif message["type"] == "http.response.body":
            body.extend(message.get("body") or b"")

    await app(scope, receive, send)
    return status_box["status"], bytes(body)


def test_bearer_middleware_rejects_and_allows() -> None:
    async def dummy(scope: dict[str, Any], receive: Any, send: Any) -> None:
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"content-type", b"text/plain")],
            }
        )
        await send({"type": "http.response.body", "body": b"ok"})

    app = BearerAuthMiddleware(dummy, "s3cret")
    st, body = asyncio.run(_invoke_asgi(app, authorization=None))
    assert st == 401
    assert b"unauthorized" in body
    st, body = asyncio.run(_invoke_asgi(app, authorization="Bearer wrong"))
    assert st == 401
    st, body = asyncio.run(_invoke_asgi(app, authorization="Bearer s3cret"))
    assert st == 200
    assert body == b"ok"


def test_wrap_http_app_passthrough_without_token() -> None:
    sentinel = object()
    assert wrap_http_app(sentinel, None) is sentinel
    wrapped = wrap_http_app(sentinel, "tok")
    assert isinstance(wrapped, BearerAuthMiddleware)


def test_tool_surface(driver: WaydroidDriver) -> None:
    mcp = create_mcp(driver)
    names = {t.name for t in mcp._tool_manager.list_tools()}
    assert EXPECTED_TOOLS <= names


def _call(mcp: Any, name: str, arguments: dict[str, Any] | None = None) -> Any:
    async def _run() -> Any:
        fn = getattr(mcp, "call_tool", None)
        if fn is None:
            return await mcp._tool_manager.call_tool(name, arguments or {})
        try:
            return await fn(name, arguments or {})
        except TypeError:
            return await mcp._tool_manager.call_tool(name, arguments or {})

    return asyncio.run(_run())


def _as_dict(result: Any) -> dict[str, Any]:
    if isinstance(result, dict):
        if "result" in result and isinstance(result["result"], dict) and "ok" in result["result"]:
            return result["result"]
        return result
    if isinstance(result, list):
        for item in result:
            text = getattr(item, "text", None)
            if isinstance(text, str):
                try:
                    parsed = json.loads(text)
                except json.JSONDecodeError:
                    continue
                if isinstance(parsed, dict):
                    return parsed
            if isinstance(item, str):
                try:
                    parsed = json.loads(item)
                except json.JSONDecodeError:
                    continue
                if isinstance(parsed, dict):
                    return parsed
        return {"_raw": repr(result)}
    structured = getattr(result, "structured_content", None)
    if isinstance(structured, dict):
        inner = structured.get("result")
        if isinstance(inner, dict):
            return inner
        return structured
    content = getattr(result, "content", None)
    if content:
        return _as_dict(list(content))
    return {"_raw": repr(result)}


def test_health_and_unauthorized_via_mcp(driver: WaydroidDriver, fake_runner: FakeRunner) -> None:
    mcp = create_mcp(driver)
    body = _as_dict(_call(mcp, "health"))
    assert body.get("ok") is True
    assert body.get("adb") == "device"
    assert body.get("serial") == "192.0.2.10:5555"


def test_health_autodetects_serial_via_mcp(fake_runner: FakeRunner) -> None:
    drv = WaydroidDriver(DriverConfig(serial="", freeze_path="/nope"), runner=fake_runner)
    mcp = create_mcp(drv)
    body = _as_dict(_call(mcp, "health"))
    assert body.get("serial") == "192.0.2.10:5555"
    state = _as_dict(_call(mcp, "device_state"))
    assert state.get("serial") == "192.0.2.10:5555"

    fake_runner.devices_text = "List of devices attached\n192.0.2.10:5555\tunauthorized\n"
    fake_runner.get_state = "unauthorized\n"
    bad = WaydroidDriver(DriverConfig(serial="192.0.2.10:5555", freeze_path="/nope"), runner=fake_runner)
    mcp_bad = create_mcp(bad)
    body = _as_dict(_call(mcp_bad, "health"))
    assert body.get("ok") is False
    assert body.get("reason") == "adb_unauthorized" or body.get("error") == "adb_unauthorized"


def test_screenshot_returns_image_and_metadata(driver: WaydroidDriver) -> None:
    mcp = create_mcp(driver)
    result = _call(mcp, "screenshot", {"format": "png"})
    blob = result
    if hasattr(result, "content"):
        blob = list(result.content)
    assert blob, result
    texts = []
    images = 0
    seq = blob if isinstance(blob, list) else [blob]
    for item in seq:
        if getattr(item, "type", None) == "image" or item.__class__.__name__ in {"Image", "ImageContent"}:
            images += 1
        text = getattr(item, "text", None)
        if isinstance(item, str):
            texts.append(item)
        elif isinstance(text, str):
            texts.append(text)
        elif item.__class__.__name__ == "Image":
            images += 1
    meta = {}
    for t in texts:
        try:
            meta = json.loads(t)
        except json.JSONDecodeError:
            continue
    assert images >= 1 or meta.get("format") == "png"
    if meta:
        assert meta["wm_width"] == 1080
        assert meta["wm_height"] == 1888
        assert meta["width"] == 1080


def test_mutating_tools_and_helper(driver: WaydroidDriver, fake_runner: FakeRunner) -> None:
    fake_runner.set_shell("input", "tap", "10", "20")
    fake_runner.set_shell("input", "tap", "60", "50")
    fake_runner.set_shell("input", "swipe", "1", "2", "3", "4", "300")
    mcp = create_mcp(driver)
    tap = _as_dict(_call(mcp, "tap", {"x": 10, "y": 20}))
    assert tap.get("ok") is True
    el = _as_dict(_call(mcp, "tap_element", {"text": "Play Store"}))
    assert el.get("ok") is True
    tree = _as_dict(_call(mcp, "ui_tree", {"interactive_only": True}))
    assert tree.get("ok") is True
    typed = _as_dict(_call(mcp, "type_text", {"text": "hello"}))
    assert typed.get("ok") is True
    clip = _as_dict(_call(mcp, "clipboard_get"))
    assert clip.get("text") == "clip"
    assert _as_dict(_call(mcp, "clipboard_set", {"text": "from-mcp"}))["ok"] is True
    assert _as_dict(_call(mcp, "clipboard_get")).get("text") == "from-mcp"
    rec = _as_dict(_call(mcp, "recover", {"action": "unfreeze"}))
    assert rec.get("action") == "unfreeze"


def test_launch_app_package_only_via_mcp(driver: WaydroidDriver, fake_runner: FakeRunner) -> None:
    fake_runner.set_shell(
        "cmd",
        "package",
        "resolve-activity",
        "--brief",
        "-c",
        "android.intent.category.LAUNCHER",
        "com.android.settings",
        stdout=(
            "priority=0 preferredOrder=0 userId=0 match=0x108000\n"
            "com.android.settings/.Settings\n"
        ),
    )
    fake_runner.set_shell("am", "start", "-n", "com.android.settings/.Settings")
    mcp = create_mcp(driver)
    body = _as_dict(_call(mcp, "launch_app", {"package": "com.android.settings"}))
    assert body.get("ok") is True
    joined = [" ".join(c) for c in fake_runner.calls]
    assert any("cmd package resolve-activity" in j for j in joined)
    assert any("am start -n com.android.settings/.Settings" in j for j in joined)
    assert not any("monkey" in j for j in joined)


def test_ui_tree_helper_missing_message(fake_runner: FakeRunner) -> None:
    helper = FakeHelper()
    helper.fail = True
    drv = WaydroidDriver(
        DriverConfig(serial="192.0.2.10:5555", freeze_path="/nope"),
        runner=fake_runner,
        helper_opener=helper,
    )
    mcp = create_mcp(drv)
    body = _as_dict(_call(mcp, "ui_tree"))
    assert body.get("ok") is False
    assert body.get("error") == "helper_unavailable"
    msg = (body.get("message") or body.get("detail") or "").lower()
    assert "helper" in msg
