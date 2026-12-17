#!/usr/bin/env bash
# Launch the FastMCP Streamable HTTP server (Bearer token required unless disabled).
set -euo pipefail
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
REPO="${WAYDROID_REPO:-$HOME/waydroid-computer-use}"
cd "$REPO"

if [[ -z "${WAYDROID_MCP_TOKEN:-}" && "${WAYDROID_MCP_AUTH_DISABLED:-}" != "1" ]]; then
  echo "WAYDROID_MCP_TOKEN is required (or set WAYDROID_MCP_AUTH_DISABLED=1 for local dev)" >&2
  exit 1
fi

export WAYDROID_MCP_HOST="${WAYDROID_MCP_HOST:-127.0.0.1}"
export WAYDROID_MCP_PORT="${WAYDROID_MCP_PORT:-8766}"
export WAYDROID_STATUS_CMD="${WAYDROID_STATUS_CMD:-waydroid status}"

if [[ -x "$REPO/.venv/bin/python" ]]; then
  exec "$REPO/.venv/bin/python" -m mcp_server --transport streamable-http \
    --host "$WAYDROID_MCP_HOST" --port "$WAYDROID_MCP_PORT"
fi
exec python3 -m mcp_server --transport streamable-http \
  --host "$WAYDROID_MCP_HOST" --port "$WAYDROID_MCP_PORT"
