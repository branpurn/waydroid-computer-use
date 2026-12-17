from __future__ import annotations

import pytest

from control.validate import ActionValidationError, validate_action


def test_tap_ok() -> None:
    assert validate_action({"op": "tap", "x": 1, "y": 2}) == {"op": "tap", "x": 1, "y": 2}


def test_rejects_negative_coords() -> None:
    with pytest.raises(ActionValidationError) as e:
        validate_action({"op": "tap", "x": -1, "y": 0})
    assert e.value.error == "invalid_value"


def test_rejects_non_integer_coords() -> None:
    with pytest.raises(ActionValidationError) as e:
        validate_action({"op": "tap", "x": 1.5, "y": 2})
    assert e.value.error == "invalid_type"
    with pytest.raises(ActionValidationError):
        validate_action({"op": "tap", "x": True, "y": 2})


def test_rejects_empty_text() -> None:
    with pytest.raises(ActionValidationError) as e:
        validate_action({"op": "type", "text": ""})
    assert e.value.error == "invalid_value"


def test_rejects_unknown_op() -> None:
    with pytest.raises(ActionValidationError) as e:
        validate_action({"op": "explode"})
    assert e.value.error == "unknown_op"


def test_swipe_default_duration() -> None:
    out = validate_action({"op": "swipe", "x1": 0, "y1": 0, "x2": 1, "y2": 1})
    assert out["duration_ms"] == 300


def test_rejects_extra_fields() -> None:
    with pytest.raises(ActionValidationError) as e:
        validate_action({"op": "screenshot", "x": 1})
    assert e.value.error == "unexpected_field"
