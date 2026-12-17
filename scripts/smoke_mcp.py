#!/usr/bin/env python3
"""Live end-to-end smoke test for control HTTP + MCP (optional helper APK).

Exits 0 on success or when the guest is not attached (prints SKIP).
Exits 2 if a reachable stack fails a check. No lab IPs are hardcoded.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from control.driver import WaydroidDriver  # noqa: E402


def load_dotenv(path: Path) -> None:
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, _, v = s.partition("=")
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def http_json(url: str, data: dict | None = None, headers: dict[str, str] | None = None) -> tuple[int, object]:
    body = None if data is None else json.dumps(data).encode()
    hdrs = dict(headers or {})
    if body is not None:
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=body, headers=hdrs, method="POST" if body else "GET")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read()
            parsed: object
            try:
                parsed = json.loads(raw.decode() or "null")
            except json.JSONDecodeError:
                parsed = raw
            return resp.status, parsed
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            parsed = json.loads(raw.decode() or "null")
        except json.JSONDecodeError:
            parsed = raw
        return e.code, parsed
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        return 0, str(e)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--control-url", default=os.environ.get("CONTROL_BASE_URL", "http://127.0.0.1:8765"))
    p.add_argument("--mcp-url", default=os.environ.get("WAYDROID_MCP_URL", "http://127.0.0.1:8766/mcp"))
    p.add_argument("--strict", action="store_true", help="Fail if no ADB device (default: skip)")
    args = p.parse_args()
    load_dotenv(ROOT / ".env")

    drv = WaydroidDriver()
    health = drv.health(probe_helper=True)
    print("driver.health", json.dumps(health.as_dict()))
    if not health.ok:
        msg = f"SKIP: driver not ready ({health.reason or health.error or health.adb})"
        print(msg)
        return 2 if args.strict else 0

    shot = drv.screenshot(format="png")
    print(
        "screenshot",
        json.dumps(
            {
                "bytes": len(shot.data),
                "width": shot.width,
                "height": shot.height,
                "wm_width": shot.wm_width,
                "wm_height": shot.wm_height,
                "density": shot.density,
            }
        ),
    )
    if shot.wm_width <= 0 or shot.width <= 0:
        print("FAIL: wm/png size missing")
        return 2

    code, body = http_json(args.control_url.rstrip("/") + "/health")
    print("GET /health", code, body)
    if code != 200:
        print("FAIL: control /health")
        return 2

    helper = health.helper or {}
    if helper.get("ok"):
        tree = drv.ui_tree(interactive_only=True)
        n = len(tree.get("nodes") or [])
        print("helper ui_tree nodes", n)
    else:
        print("helper inactive:", helper.get("message") or helper)

    token = os.environ.get("WAYDROID_MCP_TOKEN", "").strip()
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    mcp_code, mcp_body = http_json(args.mcp_url, headers=headers)
    print("GET MCP", mcp_code, str(mcp_body)[:200])
    if token and mcp_code == 401:
        print("FAIL: MCP rejected a configured token")
        return 2
    if not token:
        print("MCP auth: WAYDROID_MCP_TOKEN unset (expected 401 if server is up)")
    print("OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
