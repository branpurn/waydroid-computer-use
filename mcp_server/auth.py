"""Bearer-token gate for Streamable HTTP. Fail closed unless explicitly disabled."""

from __future__ import annotations

import hmac
import os
from typing import Any


class AuthConfigError(RuntimeError):
    """MCP HTTP auth is misconfigured (fail closed)."""


def auth_disabled_from_env() -> bool:
    raw = os.environ.get("WAYDROID_MCP_AUTH_DISABLED", "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def resolve_http_token(*, token: str | None, disabled: bool) -> str | None:
    """Return the required bearer token, or None if auth is disabled.

    Raises AuthConfigError when HTTP auth is required but the token is empty.
    """
    if disabled:
        return None
    value = (token or "").strip()
    if not value:
        raise AuthConfigError(
            "WAYDROID_MCP_TOKEN is required for Streamable HTTP. "
            "Set it in the environment, or pass --no-auth / "
            "WAYDROID_MCP_AUTH_DISABLED=1 for local development only."
        )
    return value


def bearer_ok(authorization: str, token: str) -> bool:
    prefix = "Bearer "
    if not authorization.startswith(prefix):
        return False
    got = authorization[len(prefix) :]
    if len(got) != len(token):
        return False
    return hmac.compare_digest(got, token)


class BearerAuthMiddleware:
    """ASGI middleware requiring ``Authorization: Bearer <token>`` on HTTP."""

    def __init__(self, app: Any, token: str) -> None:
        self.app = app
        self.token = token

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        if scope.get("method") == "OPTIONS":
            await self.app(scope, receive, send)
            return
        headers = {
            k.decode("latin1").lower(): v.decode("latin1")
            for k, v in (scope.get("headers") or [])
        }
        auth = headers.get("authorization", "")
        if not bearer_ok(auth, self.token):
            body = b'{"error":"unauthorized","detail":"Authorization Bearer token required"}'
            await send(
                {
                    "type": "http.response.start",
                    "status": 401,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode("ascii")),
                        (b"www-authenticate", b'Bearer realm="waydroid-mcp"'),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})
            return
        await self.app(scope, receive, send)
