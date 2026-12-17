# Waydroid MCP server

Official Python [`mcp`](https://github.com/modelcontextprotocol/python-sdk) FastMCP server. Tools call [`control/driver.py`](../control/driver.py) directly (no HTTP hop).

## Transports

| Transport | Default | Auth |
|-----------|---------|------|
| Streamable HTTP | `127.0.0.1:8766` (`/mcp`) | **Required** `Authorization: Bearer <WAYDROID_MCP_TOKEN>` (fail closed) |
| stdio | `--transport stdio` | none (local process) |

Disable HTTP auth only for local experiments: `--no-auth` or `WAYDROID_MCP_AUTH_DISABLED=1`.

```bash
pip install -e '.[dev]'
export WAYDROID_MCP_TOKEN=...   # required for HTTP
python -m mcp_server --transport streamable-http --host 127.0.0.1 --port 8766
python -m mcp_server --transport stdio
```

## Tools

**Observe:** `health`, `device_state`, `screenshot(format="jpeg", max_width=720, quality=80)` (always kept under the 1 MiB Streamable HTTP SSE limit), `ui_tree(interactive_only=True)`

**Act** (optional `settle_ms`, `return_screenshot`): `tap`, `long_press`, `tap_element`, `swipe`, `drag`, `scroll`, `type_text`, `keyevent`

**Lifecycle:** `list_apps`, `launch_app`, `force_stop`, `open_url`, `install_apk`, `uninstall_app`, `clipboard_get`, `clipboard_set`, `logcat`, `recover`

`screenshot` returns MCP image content plus JSON metadata (`wm_width` / `wm_height` from `wm size`, never Weston output size). `ui_tree` / clipboard / Unicode typing need the helper APK; `uiautomator` is not used.
