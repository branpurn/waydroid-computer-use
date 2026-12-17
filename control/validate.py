"""Validate POST /action bodies against control/schema.json (no extra deps)."""

from __future__ import annotations

from typing import Any

KNOWN_OPS = frozenset({"screenshot", "tap", "swipe", "type", "keyevent"})

_INT_FIELDS: dict[str, tuple[str, ...]] = {
    "tap": ("x", "y"),
    "swipe": ("x1", "y1", "x2", "y2"),
    "keyevent": ("code",),
}

_OPTIONAL_INTS: dict[str, tuple[str, ...]] = {
    "swipe": ("duration_ms",),
}

_REQUIRED: dict[str, tuple[str, ...]] = {
    "screenshot": (),
    "tap": ("x", "y"),
    "swipe": ("x1", "y1", "x2", "y2"),
    "type": ("text",),
    "keyevent": ("code",),
}

_ALLOWED: dict[str, frozenset[str]] = {
    "screenshot": frozenset({"op"}),
    "tap": frozenset({"op", "x", "y"}),
    "swipe": frozenset({"op", "x1", "y1", "x2", "y2", "duration_ms"}),
    "type": frozenset({"op", "text"}),
    "keyevent": frozenset({"op", "code"}),
}


class ActionValidationError(ValueError):
    """Request body does not match control/schema.json."""

    def __init__(self, message: str, *, error: str = "invalid_action") -> None:
        super().__init__(message)
        self.error = error
        self.detail = message


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def validate_action(body: Any) -> dict[str, Any]:
    """Return a normalized action dict or raise ActionValidationError."""
    if not isinstance(body, dict):
        raise ActionValidationError("body must be a JSON object", error="invalid_json_type")

    op = body.get("op")
    if not isinstance(op, str) or not op:
        raise ActionValidationError("missing_field: op", error="missing_field")
    if op not in KNOWN_OPS:
        raise ActionValidationError(f"unknown_op: {op}", error="unknown_op")

    extra = set(body.keys()) - _ALLOWED[op]
    if extra:
        fields = ", ".join(sorted(extra))
        raise ActionValidationError(
            f"unexpected fields for op={op}: {fields}",
            error="unexpected_field",
        )

    for field in _REQUIRED[op]:
        if field not in body:
            raise ActionValidationError(f"missing_field: {field}", error="missing_field")

    for field in _INT_FIELDS.get(op, ()):
        value = body[field]
        if not _is_int(value):
            raise ActionValidationError(
                f"{field} must be an integer (got {type(value).__name__})",
                error="invalid_type",
            )
        if value < 0:
            raise ActionValidationError(f"{field} must be >= 0", error="invalid_value")

    for field in _OPTIONAL_INTS.get(op, ()):
        if field not in body:
            continue
        value = body[field]
        if not _is_int(value):
            raise ActionValidationError(
                f"{field} must be an integer (got {type(value).__name__})",
                error="invalid_type",
            )
        if value < 0:
            raise ActionValidationError(f"{field} must be >= 0", error="invalid_value")

    if op == "type":
        text = body["text"]
        if not isinstance(text, str):
            raise ActionValidationError(
                f"text must be a string (got {type(text).__name__})",
                error="invalid_type",
            )
        if text == "":
            raise ActionValidationError("text must be a non-empty string", error="invalid_value")

    normalized = dict(body)
    if op == "swipe" and "duration_ms" not in normalized:
        normalized["duration_ms"] = 300
    return normalized
