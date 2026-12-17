#!/usr/bin/env python3
"""Waydroid computer-use control HTTP API (ADB-backed via control.driver).

Env:
  CONTROL_HOST        bind address (default 127.0.0.1)
  CONTROL_PORT        port (default 8765)
  CONTROL_CORS        origin for CORS (default *)
  ADB / ADB_SERIAL    forwarded to WaydroidDriver
  ADB_TIMEOUT, ADB_HEALTH_TIMEOUT, ADB_FRAME_TIMEOUT
  WAYDROID_STATUS_CMD, WAYDROID_CGROUP_FREEZE
"""
from __future__ import annotations

import json
import os
import sys
import time
import uuid
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from control.driver import (  # noqa: E402
    AdbNotFound,
    AdbTimeout,
    AdbUnauthorized,
    DriverError,
    WaydroidDriver,
    png_dimensions,
)
from control.validate import ActionValidationError, validate_action  # noqa: E402

HOST = os.environ.get("CONTROL_HOST", "127.0.0.1")
PORT = int(os.environ.get("CONTROL_PORT", "8765"))
CORS = os.environ.get("CONTROL_CORS", "*")

RECENT: deque[dict[str, Any]] = deque(maxlen=50)

CATALOG = [
    {"op": "screenshot"},
    {"op": "tap", "x": 0, "y": 0},
    {"op": "swipe", "x1": 0, "y1": 0, "x2": 0, "y2": 0, "duration_ms": 300},
    {"op": "type", "text": "hello"},
    {"op": "keyevent", "code": 0},
]

DRIVER = WaydroidDriver()


def record_action(evt: dict[str, Any], *, source: str = "system") -> dict[str, Any]:
    recorded = {
        "id": uuid.uuid4().hex[:12],
        "ts": int(time.time() * 1000),
        "source": source,
        **evt,
    }
    RECENT.append(recorded)
    return recorded


def _error_status(exc: BaseException) -> int:
    if isinstance(exc, ActionValidationError):
        return 400
    if isinstance(exc, AdbTimeout):
        return 504
    if isinstance(exc, (AdbNotFound, AdbUnauthorized)):
        return 503
    if isinstance(exc, DriverError):
        if exc.code in {"adb_unauthorized", "adb_not_found", "adb_offline", "adb_none", "adb_unknown"}:
            return 503
        return 502
    return 500


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    driver: WaydroidDriver = DRIVER

    def log_message(self, fmt: str, *args: object) -> None:
        print(f"[control] {self.address_string()} {fmt % args}", file=sys.stderr)

    def _cors(self) -> None:
        self.send_header("Access-Control-Allow-Origin", CORS)
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Action-Source")

    def _json(self, code: int, body: dict[str, Any]) -> None:
        data = json.dumps(body).encode()
        self.send_response(code)
        self._cors()
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _bytes(self, code: int, data: bytes, content_type: str, extra: dict[str, str] | None = None) -> None:
        self.send_response(code)
        self._cors()
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        if extra:
            for k, v in extra.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/health":
            try:
                health = self.driver.health()
                code = 200 if health.ok else 503
                self._json(code, health.as_dict())
            except AdbNotFound:
                self._json(503, {"ok": False, "error": "adb_not_found", "adb": "adb_not_found"})
            except AdbTimeout:
                self._json(504, {"ok": False, "error": "adb_timeout", "adb": "timeout"})
            return
        if path == "/actions":
            qs = parse_qs(parsed.query)
            try:
                limit = max(1, min(50, int(qs.get("limit", ["20"])[0])))
            except ValueError:
                limit = 20
            recent = list(RECENT)[-limit:]
            recent.reverse()
            # Viewer expects `{actions: [{id, ts, op, ...}]}`. Keep catalog too.
            self._json(200, {"actions": recent, "catalog": CATALOG, "recent": recent})
            return
        if path == "/frame":
            try:
                shot = self.driver.screenshot(format="png")
                dims = png_dimensions(shot.data)
                extra = {
                    "X-Frame-Width": str(shot.width if shot.width else (dims[0] if dims else 0)),
                    "X-Frame-Height": str(shot.height if shot.height else (dims[1] if dims else 0)),
                    "X-Frame-Ts": str(int(time.time() * 1000)),
                    "X-Wm-Width": str(shot.wm_width),
                    "X-Wm-Height": str(shot.wm_height),
                }
                self._bytes(200, shot.data, "image/png", extra)
            except AdbTimeout:
                self._json(504, {"ok": False, "error": "adb_timeout", "op": "frame"})
            except AdbNotFound:
                self._json(503, {"ok": False, "error": "adb_not_found"})
            except AdbUnauthorized as e:
                self._json(503, {"ok": False, "error": "adb_unauthorized", "detail": str(e)})
            except DriverError as e:
                code = 503 if e.code.startswith("adb_") else 502
                self._json(code, {"ok": False, "error": e.code, "detail": str(e)})
            return
        self._json(404, {"ok": False, "error": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path != "/action":
            self._json(404, {"ok": False, "error": "not_found"})
            return
        length = int(self.headers.get("Content-Length", "0") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            body = json.loads(raw.decode() or "{}")
        except json.JSONDecodeError:
            self._json(400, {"ok": False, "error": "invalid_json"})
            return
        try:
            action = validate_action(body)
        except ActionValidationError as e:
            self._json(400, {"ok": False, "error": e.error, "detail": e.detail, "op": body.get("op") if isinstance(body, dict) else None})
            return

        source = self.headers.get("X-Action-Source", "system")
        op = action["op"]
        try:
            if op == "screenshot":
                shot = self.driver.screenshot(format="png")
                evt = record_action({"op": "screenshot", "bytes": len(shot.data)}, source=source)
                self._json(200, {"ok": True, **evt, "bytes": len(shot.data)})
                return
            if op == "tap":
                result = self.driver.tap(action["x"], action["y"])
                evt = record_action(result, source=source)
                self._json(200, {"ok": True, **evt})
                return
            if op == "swipe":
                result = self.driver.swipe(
                    action["x1"],
                    action["y1"],
                    action["x2"],
                    action["y2"],
                    duration_ms=int(action.get("duration_ms", 300)),
                )
                evt = record_action(result, source=source)
                self._json(200, {"ok": True, **evt})
                return
            if op == "type":
                result = self.driver.type_text(str(action["text"]))
                evt = record_action({"op": "type", "text": action["text"], **{k: v for k, v in result.items() if k != "ok"}}, source=source)
                self._json(200, {"ok": True, **evt})
                return
            if op == "keyevent":
                result = self.driver.keyevent(int(action["code"]))
                evt = record_action({"op": "keyevent", "code": int(action["code"]), **result}, source=source)
                self._json(200, {"ok": True, **evt})
                return
            self._json(400, {"ok": False, "error": "unknown_op", "op": op})
        except ActionValidationError as e:
            self._json(400, {"ok": False, "error": e.error, "detail": e.detail, "op": op})
        except (AdbTimeout, AdbNotFound, AdbUnauthorized, DriverError) as e:
            payload = {"ok": False, "error": getattr(e, "code", "error"), "detail": str(e), "op": op}
            self._json(_error_status(e), payload)


def make_server(
    host: str = HOST,
    port: int = PORT,
    driver: WaydroidDriver | None = None,
) -> ThreadingHTTPServer:
    Handler.driver = driver or DRIVER
    return ThreadingHTTPServer((host, port), Handler)


def main() -> None:
    server = make_server(HOST, PORT, DRIVER)
    print(f"control listening on http://{HOST}:{PORT}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
