#!/usr/bin/env bash
# Restart control when the listener is dead. Do not restart for adb_unauthorized
# or container_frozen — those need keys / unfreeze, not a Python bounce.
set -euo pipefail
PORT="${CONTROL_PORT:-8765}"
URL="http://127.0.0.1:${PORT}/health"
BODY="$(curl -fsS --max-time 8 "$URL" 2>/dev/null || true)"

if [[ -z "$BODY" ]]; then
  logger -t waydroid-control-healthcheck "health unreachable; restarting waydroid-control.service" || true
  systemctl --user restart waydroid-control.service || true
  exit 0
fi

if printf '%s' "$BODY" | grep -q '"ok"[[:space:]]*:[[:space:]]*true'; then
  exit 0
fi

if printf '%s' "$BODY" | grep -Eq 'adb_unauthorized|"adb"[[:space:]]*:[[:space:]]*"unauthorized"'; then
  logger -t waydroid-control-healthcheck "adb unauthorized; not restarting control. Inject adbkey.pub and re-run preflight. body=${BODY}" || true
  exit 0
fi

if printf '%s' "$BODY" | grep -q 'container_frozen'; then
  logger -t waydroid-control-healthcheck "container frozen; invoking keep-unfrozen (not restarting control). body=${BODY}" || true
  if [[ -x "${HOME}/bin/waydroid-keep-unfrozen.sh" ]]; then
    "${HOME}/bin/waydroid-keep-unfrozen.sh" || true
  fi
  exit 0
fi

logger -t waydroid-control-healthcheck "health failed; restarting waydroid-control.service body=${BODY}" || true
systemctl --user restart waydroid-control.service || true
