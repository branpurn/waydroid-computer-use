# Waydroid helper APK

Companion AccessibilityService (`dev.purnell.waydroidhelper`) that exposes a **loopback-only** HTTP API inside the Android guest. The host reaches it solely via `adb forward`.

`uiautomator dump` is **not** used (broken on LineageOS 20 / SDK 33 GApps: missing `Launcher.main`).

## Endpoints (bind `127.0.0.1:8768`)

| Method | Path | Notes |
|--------|------|--------|
| GET | `/health` | Service up + whether `rootInActiveWindow` is present |
| GET | `/ui-tree?interactive_only=true\|false` | Compact node list: index, text, contentDesc, resourceId, class, clickable, editable, scrollable, checked, bounds, center `[cx,cy]` |
| POST | `/type` | JSON `{text, clear?, submit?}` → `ACTION_SET_TEXT` on the focused/editable node |
| GET | `/clipboard` | `ClipboardManager` read (falls back to a focused translucent Activity on Android 10+ background denial) |
| POST | `/clipboard` | JSON `{text}` write |

## Build

Requires Android SDK (compile/target SDK 33) and JDK 17:

```bash
# optional: echo "sdk.dir=/path/to/Android/Sdk" > local.properties
cd helper-apk
./gradlew :app:assembleDebug :app:testDebugUnitTest
```

Debug APK:

`app/build/outputs/apk/debug/app-debug.apk`

Build outputs are gitignored. If this environment has no Android SDK, build the APK on a machine that does, then point preflight at it:

```bash
export WAYDROID_HELPER_APK=/path/to/app-debug.apk
```

## Install / enable (also done by `waydroid-preflight.sh`)

```bash
adb install -r -g "$WAYDROID_HELPER_APK"
adb shell pm grant dev.purnell.waydroidhelper android.permission.ACCESS_RESTRICTED_SETTINGS || true
adb shell settings put secure enabled_accessibility_services \
  dev.purnell.waydroidhelper/dev.purnell.waydroidhelper.HelperService
adb shell settings put secure accessibility_enabled 1
adb forward tcp:18768 tcp:8768
curl -sS http://127.0.0.1:18768/health
```
