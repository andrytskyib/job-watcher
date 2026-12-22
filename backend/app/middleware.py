"""App-wide request checks: CSRF by strict Origin (ADR 0010 §4) and security headers (§8)."""

import logging
import re

from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import settings

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
SECURITY_HEADERS = {
    # 'unsafe-inline' for styles only: Angular adds component styles as <style> elements.
    "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; object-src 'none'; base-uri 'self'; form-action 'self'; "
    "frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


_INVITE = re.compile(r"^(/+invite/).*", re.I | re.S)


def redact_invites(record: logging.LogRecord) -> bool:
    """A filter for uvicorn's access log: /invite/<token> is a page URL that holds a secret."""
    if isinstance(record.args, tuple):
        record.args = tuple(
            _INVITE.sub(r"\1[redacted]", a) if isinstance(a, str) else a for a in record.args
        )
    return True


def _refusal(scope: Scope) -> JSONResponse | None:
    if scope["method"] in SAFE_METHODS:
        return None
    if settings.app_env == "e2e" and scope["path"].startswith("/__test__/"):
        return None  # test-only routes with their own header and loopback checks
    headers = Headers(scope=scope)
    # Runs inside TrustedHostMiddleware, so the Host in base_url is an allowed one.
    own = str(Request(scope).base_url).rstrip("/")
    if headers.get("origin") not in {*settings.cors_origins, own}:
        return JSONResponse({"detail": "Cross-origin write requests are not allowed"}, 403)
    has_body = headers.get("content-length", "0") != "0" or "transfer-encoding" in headers
    media_type = headers.get("content-type", "").split(";")[0].strip().lower()
    if has_body and media_type != "application/json":
        return JSONResponse({"detail": "The body must be application/json"}, 415)
    return None


class OriginMiddleware:
    """Every method but GET, HEAD and OPTIONS, on every path: login and logout included."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        refused = _refusal(scope) if scope["type"] == "http" else None
        await (refused or self.app)(scope, receive, send)


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        headers = dict(SECURITY_HEADERS)
        if settings.app_env == "prod":
            headers["Strict-Transport-Security"] = "max-age=31536000"
        elif scope.get("path") in {"/docs", "/redoc"}:  # not in prod; they load from a CDN
            headers["Content-Security-Policy"] = "frame-ancestors 'none'"

        async def with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message).update(headers)
            await send(message)

        await self.app(scope, receive, with_headers)
