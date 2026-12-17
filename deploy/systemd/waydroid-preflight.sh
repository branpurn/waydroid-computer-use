#!/usr/bin/env bash
# Wait for guest IP, authorize ADB, connect, optionally install helper APK.
set -euo pipefail

export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
REPO="${WAYDROID_REPO:-$HOME/waydroid-computer-use}"
WAIT_SECS="${WAYDROID_IP_TIMEOUT:-90}"
ADB_CONNECT_TIMEOUT="${ADB_CONNECT_TIMEOUT:-15}"
HELPER_PKG="dev.purnell.waydroidhelper"
HELPER_SVC="${HELPER_PKG}/.HelperService"

log() { printf '[preflight] %s\n' "$*" >&2; }

# Waydroid 1.6.3 argparse treats guest flags (e.g. `sh -c`) as its own unless
# `--` separates them. On Fedora 44 hosts, `waydroid shell` often exits 1 even
# when the inner command succeeded — never let `set -e` abort on that.
waydroid_shell() {
  sudo -n waydroid shell -- "$@" || true
}

guest_ip=""
deadline=$((SECONDS + WAIT_SECS))
while (( SECONDS < deadline )); do
  guest_ip=$(waydroid status 2>/dev/null | sed -n 's/^IP address:[[:space:]]*//p' | tr -d '[:space:]')
  if [[ -n "$guest_ip" && "$guest_ip" != "UNKNOWN" ]]; then
    break
  fi
  sleep 2
done

if [[ -z "$guest_ip" || "$guest_ip" == "UNKNOWN" ]]; then
  log "guest IP unavailable after ${WAIT_SECS}s"
  exit 1
fi

SERIAL="${ADB_SERIAL:-$guest_ip:5555}"
log "guest serial $SERIAL"

ensure_adb_keys() {
  local pub_file="${HOME}/.android/adbkey.pub"
  if [[ ! -f "$pub_file" ]]; then
    log "no $pub_file; skipping adb_keys injection"
    return 0
  fi
  local pub
  pub=$(tr -d '\r\n' < "$pub_file")
  if [[ -z "$pub" ]]; then
    return 0
  fi
  if ! command -v sudo >/dev/null 2>&1; then
    log "sudo not available; cannot write guest adb_keys"
    return 0
  fi
  local existing
  existing=$(waydroid_shell cat /data/misc/adb/adb_keys 2>/dev/null)
  if printf '%s\n' "$existing" | grep -qxF "$pub"; then
    log "host adbkey.pub already in guest adb_keys"
  else
    log "appending host adbkey.pub to guest /data/misc/adb/adb_keys"
    printf '%s\n' "$pub" | waydroid_shell sh -c 'cat >> /data/misc/adb/adb_keys'
    existing=$(waydroid_shell cat /data/misc/adb/adb_keys 2>/dev/null)
    if printf '%s\n' "$existing" | grep -qxF "$pub"; then
      log "guest adb_keys now contains host adbkey.pub"
    else
      log "could not verify adb_keys write via waydroid shell; will check adb state after connect"
    fi
  fi
  waydroid_shell sh -c 'chown root:shell /data/misc/adb/adb_keys; chmod 0640 /data/misc/adb/adb_keys'
  waydroid_shell setprop ctl.restart adbd >/dev/null 2>&1
  sleep 2
}

ensure_adb_keys

timeout "$ADB_CONNECT_TIMEOUT" adb connect "$SERIAL" >/dev/null || true
timeout "$ADB_CONNECT_TIMEOUT" adb -s "$SERIAL" wait-for-device || true

state=$(adb -s "$SERIAL" get-state 2>/dev/null | tr -d '[:space:]' || true)
if [[ "$state" != "device" ]]; then
  log "adb state is '${state:-unknown}' (want device). If unauthorized, adb_keys injection may need passwordless sudo -n waydroid shell -- …"
  # Still a failure: control/MCP cannot act while unauthorized.
  exit 1
fi
log "adb state=device"

HELPER_APK="${WAYDROID_HELPER_APK:-}"
if [[ -z "$HELPER_APK" ]]; then
  for cand in \
    "$REPO/helper-apk/app/build/outputs/apk/debug/app-debug.apk" \
    "$REPO/helper-apk/app/build/outputs/apk/release/app-release.apk"; do
    if [[ -f "$cand" ]]; then
      HELPER_APK=$cand
      break
    fi
  done
fi

if [[ -n "${HELPER_APK}" && -f "$HELPER_APK" ]]; then
  log "installing helper $HELPER_APK"
  adb -s "$SERIAL" install -r -g "$HELPER_APK" >/dev/null || \
    adb -s "$SERIAL" shell pm install -r -g "$(basename "$HELPER_APK")" </dev/null || true
  adb -s "$SERIAL" shell pm grant "$HELPER_PKG" android.permission.ACCESS_RESTRICTED_SETTINGS </dev/null >/dev/null 2>&1 || true
  current=$(adb -s "$SERIAL" shell settings get secure enabled_accessibility_services </dev/null 2>/dev/null | tr -d '\r' || true)
  if printf '%s' "$current" | grep -q "$HELPER_SVC"; then
    log "AccessibilityService already enabled"
  else
    if [[ -n "$current" && "$current" != "null" ]]; then
      next="${current}:${HELPER_SVC}"
    else
      next="$HELPER_SVC"
    fi
    adb -s "$SERIAL" shell settings put secure enabled_accessibility_services "$next" </dev/null
    adb -s "$SERIAL" shell settings put secure accessibility_enabled 1 </dev/null
    log "enabled $HELPER_SVC"
  fi
  host_port="${WAYDROID_HELPER_HOST_PORT:-18768}"
  remote_port="${WAYDROID_HELPER_PORT:-8768}"
  adb -s "$SERIAL" forward "tcp:${host_port}" "tcp:${remote_port}" >/dev/null || true
else
  log "no helper APK at WAYDROID_HELPER_APK or repo build outputs; skip install"
fi

log "ok"
