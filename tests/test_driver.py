from __future__ import annotations

import pytest

from control.driver import (
    AdbNotFound,
    AdbState,
    AdbUnauthorized,
    DriverConfig,
    DriverError,
    HelperUnavailable,
    SCREENSHOT_SSE_MAX_RAW_BYTES,
    WaydroidDriver,
    encode_adb_text,
    flatten_ui_nodes,
    map_screenshot_coords,
    parse_launcher_component,
    png_dimensions,
    resolve_key,
)
from tests.conftest import FakeHelper, FakeProc, FakeRunner, make_noise_png, make_png


def test_png_dimensions() -> None:
    data = make_png(1080, 1888)
    assert png_dimensions(data) == (1080, 1888)


def test_map_screenshot_coords_scales_to_wm() -> None:
    x, y = map_screenshot_coords(
        100,
        200,
        image_width=540,
        image_height=944,
        wm_width=1080,
        wm_height=1888,
    )
    assert (x, y) == (200, 400)


def test_resolve_key_friendly_and_numeric() -> None:
    assert resolve_key("HOME") == "3"
    assert resolve_key("KEYCODE_BACK") == "4"
    assert resolve_key(66) == "66"
    assert resolve_key("enter") == "66"


def test_encode_adb_text_spaces_and_rejects_unicode() -> None:
    assert encode_adb_text("hello world") == "hello%sworld"
    with pytest.raises(DriverError) as e:
        encode_adb_text("café")
    assert e.value.code == "unsafe_adb_text"


def test_adb_state_unauthorized(fake_runner: FakeRunner) -> None:
    fake_runner.devices_text = "List of devices attached\n192.0.2.10:5555\tunauthorized\n"
    fake_runner.get_state = "unauthorized\n"
    drv = WaydroidDriver(
        DriverConfig(serial="192.0.2.10:5555", freeze_path="/nope"),
        runner=fake_runner,
    )
    assert drv.adb_state() is AdbState.UNAUTHORIZED
    health = drv.health()
    assert health.ok is False
    assert health.reason == "adb_unauthorized"
    with pytest.raises(AdbUnauthorized):
        drv.require_device()


def test_adb_state_offline_and_missing(fake_runner: FakeRunner) -> None:
    fake_runner.devices_text = "List of devices attached\n192.0.2.10:5555\toffline\n"
    drv = WaydroidDriver(DriverConfig(serial="192.0.2.10:5555"), runner=fake_runner)
    assert drv.adb_state() is AdbState.OFFLINE
    fake_runner.missing_adb = True
    assert drv.adb_state() is AdbState.ADB_NOT_FOUND


def test_health_ok(driver: WaydroidDriver) -> None:
    h = driver.health()
    assert h.ok is True
    assert h.adb == "device"
    assert h.serial == "192.0.2.10:5555"


def test_health_autodetects_serial_when_unset(fake_runner: FakeRunner) -> None:
    fake_runner.devices_text = "List of devices attached\n192.0.2.10:5555\tdevice\n"
    drv = WaydroidDriver(DriverConfig(serial="", freeze_path="/nope"), runner=fake_runner)
    assert drv.serial == "192.0.2.10:5555"
    h = drv.health()
    assert h.ok is True
    assert h.serial == "192.0.2.10:5555"
    state = drv.device_state()
    assert state["serial"] == "192.0.2.10:5555"


def test_health_honors_explicit_serial(fake_runner: FakeRunner) -> None:
    fake_runner.devices_text = (
        "List of devices attached\n"
        "192.0.2.10:5555\tdevice\n"
        "192.0.2.99:5555\tdevice\n"
    )
    drv = WaydroidDriver(
        DriverConfig(serial="192.0.2.99:5555", freeze_path="/nope"),
        runner=fake_runner,
    )
    assert drv.serial == "192.0.2.99:5555"
    h = drv.health()
    assert h.serial == "192.0.2.99:5555"


def test_health_prefers_device_state_serial(fake_runner: FakeRunner) -> None:
    fake_runner.devices_text = (
        "List of devices attached\n"
        "emulator-5554\toffline\n"
        "192.0.2.10:5555\tdevice\n"
        "emulator-5556\tunauthorized\n"
    )
    drv = WaydroidDriver(DriverConfig(serial="", freeze_path="/nope"), runner=fake_runner)
    assert drv.serial == "192.0.2.10:5555"
    h = drv.health()
    assert h.serial == "192.0.2.10:5555"


def test_health_serial_none_when_no_device(fake_runner: FakeRunner) -> None:
    fake_runner.devices_text = "List of devices attached\n"
    fake_runner.get_state = "unknown\n"
    drv = WaydroidDriver(DriverConfig(serial="", freeze_path="/nope"), runner=fake_runner)
    assert drv.serial is None
    h = drv.health()
    assert h.serial is None
    assert h.ok is False


def test_health_frozen_from_status(fake_runner: FakeRunner) -> None:
    fake_runner.waydroid_status = "Session:\tRUNNING\nContainer:\tFROZEN\nIP address:\t192.0.2.10\n"
    drv = WaydroidDriver(
        DriverConfig(serial="192.0.2.10:5555", freeze_path="/nope"),
        runner=fake_runner,
    )
    h = drv.health()
    assert h.ok is False
    assert h.reason == "container_frozen"


def test_wm_size_prefers_physical(driver: WaydroidDriver) -> None:
    assert driver.wm_size() == (1080, 1888)
    assert driver.wm_density() == 180


def test_wm_size_override(fake_runner: FakeRunner) -> None:
    fake_runner.set_shell(
        "wm",
        "size",
        stdout="Physical size: 1080x1888\nOverride size: 720x1280\n",
    )
    drv = WaydroidDriver(DriverConfig(serial="192.0.2.10:5555"), runner=fake_runner)
    assert drv.wm_size() == (720, 1280)


def test_foreground_from_dumpsys(driver: WaydroidDriver) -> None:
    fg = driver.foreground()
    assert fg["package"] == "com.android.settings"
    assert fg["activity"] == "com.android.settings.Settings"


def test_screenshot_png(driver: WaydroidDriver) -> None:
    shot = driver.screenshot()
    assert shot.format == "png"
    assert shot.data.startswith(b"\x89PNG")
    assert shot.wm_width == 1080
    assert shot.wm_height == 1888
    assert shot.width == 1080
    assert shot.height == 1888


def test_screenshot_max_bytes_reencodes_noise_as_jpeg(
    driver: WaydroidDriver, fake_runner: FakeRunner
) -> None:
    noise = make_noise_png(800, 800)
    assert len(noise) > 1_000_000
    fake_runner.exec_out["screencap -p"] = FakeProc(noise)
    shot = driver.screenshot(format="png", max_width=None, max_bytes=SCREENSHOT_SSE_MAX_RAW_BYTES)
    assert len(shot.data) <= SCREENSHOT_SSE_MAX_RAW_BYTES
    assert shot.format == "jpeg"
    assert shot.mime == "image/jpeg"
    assert shot.data[:2] == b"\xff\xd8"
    assert shot.width > 0
    assert shot.height > 0
    assert shot.wm_width == 1080
    assert shot.wm_height == 1888


def test_scale_tap_uses_last_screenshot(driver: WaydroidDriver) -> None:
    driver._last_screenshot = type(driver.screenshot())(
        data=b"",
        format="png",
        mime="image/png",
        width=540,
        height=944,
        wm_width=1080,
        wm_height=1888,
        density=180,
        scale=0.5,
    )
    assert driver.scale_tap(10, 20) == (20, 40)


def test_input_primitives_issue_adb(driver: WaydroidDriver, fake_runner: FakeRunner) -> None:
    fake_runner.set_shell("input", "tap", "10", "20")
    fake_runner.set_shell("input", "swipe", "1", "2", "3", "4", "300")
    fake_runner.set_shell("input", "swipe", "5", "6", "5", "6", "700")
    fake_runner.set_shell("input", "draganddrop", "1", "2", "3", "4", "400")
    fake_runner.set_shell("input", "keyevent", "3")
    fake_runner.set_shell("input", "keyevent", "--longpress", "4")
    fake_runner.set_shell("input", "keyevent", "--doubletap", "3")
    fake_runner.set_shell("input", "text", "hello%sworld")
    assert driver.tap(10, 20)["ok"]
    assert driver.swipe(1, 2, 3, 4)["duration_ms"] == 300
    assert driver.long_press(5, 6, duration_ms=700)["duration_ms"] == 700
    assert driver.drag(1, 2, 3, 4)["op"] == "drag"
    assert driver.keyevent("HOME")["key"] == "3"
    assert driver.keyevent("BACK", longpress=True)["longpress"] is True
    assert driver.keyevent("HOME", doubletap=True)["doubletap"] is True
    # helper is active so type_text uses helper
    out = driver.type_text("hello world")
    assert out["via"] == "helper"


def test_type_text_falls_back_to_ascii_adb(fake_runner: FakeRunner) -> None:
    helper = FakeHelper()
    helper.fail = True
    fake_runner.set_shell("input", "text", "hello%sworld")
    drv = WaydroidDriver(
        DriverConfig(serial="192.0.2.10:5555", freeze_path="/nope"),
        runner=fake_runner,
        helper_opener=helper,
    )
    out = drv.type_text("hello world")
    assert out["via"] == "adb"
    joined = [" ".join(c) for c in fake_runner.calls]
    assert any("input text hello%sworld" in j for j in joined)


def test_scroll_uses_wm_size(driver: WaydroidDriver, fake_runner: FakeRunner) -> None:
    fake_runner.set_shell("input", "swipe", "540", "1510", "540", "377", "400")
    out = driver.scroll("down", distance=0.6)
    assert out["direction"] == "down"
    assert out["op"] == "scroll"


def test_parse_launcher_component() -> None:
    brief = (
        "priority=0 preferredOrder=0 userId=0 match=0x108000 specificIndex=-1 isDefault=true\n"
        "com.android.settings/.Settings\n"
    )
    assert parse_launcher_component(brief) == "com.android.settings/.Settings"
    assert parse_launcher_component("No activity found\n") is None
    assert parse_launcher_component("") is None
    assert parse_launcher_component("  \nfoo\n") is None
    last_wins = "pkg/.First\npriority=0\npkg/.Second\n"
    assert parse_launcher_component(last_wins) == "pkg/.Second"


def _shell_args(fake_runner: FakeRunner) -> list[str]:
    out: list[str] = []
    for argv in fake_runner.calls:
        if "shell" in argv:
            i = argv.index("shell")
            out.append(" ".join(argv[i + 1 :]))
    return out


def test_launch_app_package_only_via_resolve_activity(
    driver: WaydroidDriver, fake_runner: FakeRunner
) -> None:
    fake_runner.set_shell(
        "cmd",
        "package",
        "resolve-activity",
        "--brief",
        "-c",
        "android.intent.category.LAUNCHER",
        "com.android.settings",
        stdout=(
            "priority=0 preferredOrder=0 userId=0 match=0x108000 specificIndex=-1 isDefault=true\n"
            "com.android.settings/.Settings\n"
        ),
    )
    fake_runner.set_shell("am", "start", "-n", "com.android.settings/.Settings")
    out = driver.launch_app("com.android.settings")
    assert out["ok"] is True
    assert out["package"] == "com.android.settings"
    shells = _shell_args(fake_runner)
    assert any(
        s.startswith(
            "cmd package resolve-activity --brief -c android.intent.category.LAUNCHER "
            "com.android.settings"
        )
        for s in shells
    )
    assert any(s == "am start -n com.android.settings/.Settings" for s in shells)
    assert not any("monkey" in s for s in shells)


def test_launch_app_falls_back_to_am_start_main_when_resolve_fails(
    driver: WaydroidDriver, fake_runner: FakeRunner
) -> None:
    fake_runner.set_shell(
        "cmd",
        "package",
        "resolve-activity",
        "--brief",
        "-c",
        "android.intent.category.LAUNCHER",
        "com.android.settings",
        stderr="Error: failed\n",
        returncode=251,
    )
    fake_runner.set_shell(
        "am",
        "start",
        "-a",
        "android.intent.action.MAIN",
        "-c",
        "android.intent.category.LAUNCHER",
        "-p",
        "com.android.settings",
    )
    assert driver.launch_app("com.android.settings")["ok"]
    shells = _shell_args(fake_runner)
    assert any(
        s == (
            "am start -a android.intent.action.MAIN "
            "-c android.intent.category.LAUNCHER -p com.android.settings"
        )
        for s in shells
    )
    assert not any("monkey" in s for s in shells)
    assert not any("am start -n " in s for s in shells)


def test_launch_app_falls_back_when_resolve_returns_no_component(
    driver: WaydroidDriver, fake_runner: FakeRunner
) -> None:
    fake_runner.set_shell(
        "cmd",
        "package",
        "resolve-activity",
        "--brief",
        "-c",
        "android.intent.category.LAUNCHER",
        "com.missing.app",
        stdout="No activity found\n",
    )
    fake_runner.set_shell(
        "am",
        "start",
        "-a",
        "android.intent.action.MAIN",
        "-c",
        "android.intent.category.LAUNCHER",
        "-p",
        "com.missing.app",
    )
    assert driver.launch_app("com.missing.app")["ok"]
    shells = _shell_args(fake_runner)
    assert any(
        s == (
            "am start -a android.intent.action.MAIN "
            "-c android.intent.category.LAUNCHER -p com.missing.app"
        )
        for s in shells
    )
    assert not any("monkey" in s for s in shells)


def test_launch_app_explicit_activity(driver: WaydroidDriver, fake_runner: FakeRunner) -> None:
    fake_runner.set_shell("am", "start", "-n", "com.android.settings/.Settings")
    out = driver.launch_app("com.android.settings", activity=".Settings")
    assert out["ok"] is True
    assert out["activity"] == ".Settings"
    shells = _shell_args(fake_runner)
    assert any(s == "am start -n com.android.settings/.Settings" for s in shells)
    assert not any("resolve-activity" in s for s in shells)
    assert not any("monkey" in s for s in shells)

    fake_runner.calls.clear()
    fake_runner.set_shell(
        "am", "start", "-n", "com.android.settings/com.android.settings.Settings"
    )
    out = driver.launch_app(
        "com.android.settings",
        activity="com.android.settings/com.android.settings.Settings",
    )
    assert out["ok"] is True
    shells = _shell_args(fake_runner)
    assert any(
        s == "am start -n com.android.settings/com.android.settings.Settings" for s in shells
    )
    assert not any("monkey" in s for s in shells)


def test_list_and_lifecycle(driver: WaydroidDriver, fake_runner: FakeRunner) -> None:
    fake_runner.set_shell("am", "force-stop", "com.android.vending")
    fake_runner.set_shell(
        "cmd",
        "package",
        "resolve-activity",
        "--brief",
        "-c",
        "android.intent.category.LAUNCHER",
        "com.android.vending",
        stdout="com.android.vending/.AssetBrowserActivity\n",
    )
    fake_runner.set_shell("am", "start", "-n", "com.android.vending/.AssetBrowserActivity")
    fake_runner.set_shell(
        "am",
        "start",
        "-a",
        "android.intent.action.VIEW",
        "-d",
        "https://example.com",
    )
    apps = driver.list_apps(user_only=True)
    assert "com.android.vending" in apps["packages"]
    assert driver.launch_app("com.android.vending")["ok"]
    assert driver.force_stop("com.android.vending")["ok"]
    assert driver.open_url("https://example.com")["ok"]
    assert driver.install_apk("/tmp/app.apk")["ok"]
    assert driver.uninstall_app("com.example.app")["ok"]
    log = driver.logcat(lines=10, tag="Test", level="I")
    assert log["ok"]
    assert not any("monkey" in s for s in _shell_args(fake_runner))


def test_guest_ip_and_recover_reconnect(driver: WaydroidDriver) -> None:
    assert driver.guest_ip() == "192.0.2.10"
    out = driver.recover("reconnect_adb")
    assert out["action"] == "reconnect_adb"
    assert out["serial"].endswith(":5555")


def test_recover_rejects_unknown(driver: WaydroidDriver) -> None:
    with pytest.raises(DriverError) as e:
        driver.recover("explode")
    assert e.value.code == "invalid_recover"


def test_helper_ui_tree_and_tap_element(driver: WaydroidDriver, fake_runner: FakeRunner) -> None:
    fake_runner.set_shell("input", "tap", "60", "50")
    tree = driver.ui_tree()
    assert tree["ok"] is True
    nodes = flatten_ui_nodes(tree)
    assert nodes[0]["text"] == "Play Store"
    tapped = driver.tap_element(text="Play Store")
    assert tapped["matched"]["cx"] == 60
    clip = driver.clipboard_get()
    assert clip["ok"] is True
    assert clip["text"] == "clip"
    assert driver.clipboard_set("new")["ok"]
    assert driver.clipboard_get()["text"] == "new"


def _search_parent_tree() -> dict:
    return {
        "ok": True,
        "nodes": [
            {
                "text": "",
                "contentDesc": "",
                "resourceId": "search_action_bar_two_pane",
                "class": "android.view.ViewGroup",
                "clickable": True,
                "bounds": {"left": 0, "top": 40, "right": 1080, "bottom": 160},
                "cx": 540,
                "cy": 100,
            }
        ],
    }


def _search_full_tree() -> dict:
    parent = _search_parent_tree()["nodes"][0]
    child = {
        "text": "Search",
        "contentDesc": "",
        "resourceId": "",
        "class": "android.widget.TextView",
        "clickable": False,
        "bounds": {"left": 80, "top": 60, "right": 400, "bottom": 140},
        "cx": 240,
        "cy": 100,
    }
    return {
        "ok": True,
        "nodes": [
            {**parent, "children": [child]},
            child,
        ],
    }


def test_tap_element_matches_interactive_without_fallback(
    driver: WaydroidDriver, fake_runner: FakeRunner
) -> None:
    helper: FakeHelper = driver._test_helper  # type: ignore[attr-defined]
    fake_runner.set_shell("input", "tap", "60", "50")
    tapped = driver.tap_element(text="Play Store")
    assert tapped["ok"] is True
    assert tapped["matched"]["cx"] == 60
    assert helper.ui_tree_queries == [True]


def test_tap_element_falls_back_to_full_tree_for_nonclickable_label(
    driver: WaydroidDriver, fake_runner: FakeRunner
) -> None:
    helper: FakeHelper = driver._test_helper  # type: ignore[attr-defined]
    helper.tree = _search_parent_tree()
    helper.full_tree = _search_full_tree()
    helper.ui_tree_queries.clear()
    fake_runner.set_shell("input", "tap", "240", "100")
    tapped = driver.tap_element(text="Search")
    assert tapped["ok"] is True
    assert tapped["matched"]["text"] == "Search"
    assert tapped["matched"]["cx"] == 240
    assert tapped["matched"]["cy"] == 100
    assert helper.ui_tree_queries == [True, False]


def test_tap_element_not_found_when_neither_tree_matches(
    driver: WaydroidDriver,
) -> None:
    helper: FakeHelper = driver._test_helper  # type: ignore[attr-defined]
    helper.tree = _search_parent_tree()
    helper.full_tree = _search_full_tree()
    helper.ui_tree_queries.clear()
    with pytest.raises(DriverError) as e:
        driver.tap_element(text="Nope")
    assert e.value.code == "element_not_found"
    assert helper.ui_tree_queries == [True, False]


def test_clipboard_empty_text_is_ok(driver: WaydroidDriver) -> None:
    helper: FakeHelper = driver._test_helper  # type: ignore[attr-defined]
    helper.clipboard = ""
    clip = driver.clipboard_get()
    assert clip["ok"] is True
    assert clip["text"] == ""


def test_ui_tree_helper_down_message(fake_runner: FakeRunner) -> None:
    helper = FakeHelper()
    helper.fail = True
    drv = WaydroidDriver(
        DriverConfig(serial="192.0.2.10:5555", freeze_path="/nope"),
        runner=fake_runner,
        helper_opener=helper,
    )
    with pytest.raises(HelperUnavailable) as e:
        drv.ui_tree()
    assert "helper APK" in str(e.value).lower() or "not reachable" in str(e.value).lower()


def test_unauthorized_blocks_screencap(fake_runner: FakeRunner) -> None:
    fake_runner.devices_text = "List of devices attached\n192.0.2.10:5555\tunauthorized\n"
    fake_runner.get_state = "unauthorized\n"
    drv = WaydroidDriver(DriverConfig(serial="192.0.2.10:5555"), runner=fake_runner)
    with pytest.raises(AdbUnauthorized):
        drv.screenshot()


def test_adb_not_found_on_run(fake_runner: FakeRunner) -> None:
    fake_runner.missing_adb = True
    drv = WaydroidDriver(DriverConfig(serial="x"), runner=fake_runner)
    with pytest.raises(AdbNotFound):
        drv.run_adb("get-state")
