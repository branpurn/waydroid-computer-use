#!/usr/bin/env bash
# Headless Weston (pixman) for a Waydroid session. Socket/size via env.
set -euo pipefail
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
WIDTH="${WESTON_WIDTH:-1080}"
HEIGHT="${WESTON_HEIGHT:-1920}"
SOCKET="${WAYLAND_DISPLAY:-wayland-waydroid}"
BACKEND="${WESTON_BACKEND:-headless}"
RENDERER="${WESTON_RENDERER:-pixman}"
exec weston --backend="$BACKEND" --renderer="$RENDERER" \
  --width="$WIDTH" --height="$HEIGHT" --socket="$SOCKET"
