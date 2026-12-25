from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from fastapi.responses import JSONResponse

from .network import identify_client, is_same_origin, is_trusted

type Next = Callable[[Request], Awaitable[Response]]

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
MAX_BODY_BYTES = 64 * 1024
MAX_BACKUP_BYTES = 300_000_000
# A key file from the ETS grows with the project.
LARGER_BODIES = {
    "/api/admin/knx": 1_500_000,
    "/api/admin/knx/test": 1_500_000,
    "/api/admin/knx/import": 200_000_000,  # an ETS project
    "/api/admin/backups/upload": MAX_BACKUP_BYTES,
    "/api/setup/restore": MAX_BACKUP_BYTES,
    "/api/admin/devices": 1_500_000,  # hundreds of accepted suggestions at once
}
MAX_IMAGE_BYTES = 30_000_000
CSRF_HEADER = "x-knx-visu"

APP_CSP = (
    "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
    "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'self'"
)
# No frame-ancestors: the G1 may show the page inside a frame of the X1.
PANEL_CSP = (
    "default-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self' ws: wss:; "
    "object-src 'none'; base-uri 'none'"
)


def _refuse(status: int, detail: str) -> Response:
    return JSONResponse({"detail": detail}, status_code=status)


def _body_limit(path: str) -> int:
    if path.startswith("/api/admin/plans/"):
        if path.endswith("/image"):
            return MAX_IMAGE_BYTES
        if path.endswith("/draft"):
            return 1_500_000  # all symbols of a plan
    return LARGER_BODIES.get(path, MAX_BODY_BYTES)


def _reject_unsafe(request: Request) -> Response | None:
    length = request.headers.get("content-length")
    if length is None and "transfer-encoding" in request.headers:
        return _refuse(411, "length_required")
    limit = _body_limit(request.url.path)
    if length is not None and (not length.isdigit() or int(length) > limit):
        return _refuse(413, "body_too_large")

    # Another site can send neither a foreign Origin that matches nor, without a
    # CORS permission that we never give, a custom header.
    if not is_same_origin(request):
        return _refuse(403, "wrong_origin")
    if request.url.path.startswith("/api/") and CSRF_HEADER not in request.headers:
        return _refuse(403, "missing_csrf_header")
    return None


async def guard(request: Request, call_next: Next) -> Response:
    refusal = None if request.method in SAFE_METHODS else _reject_unsafe(request)
    settings = request.app.state.settings
    if identify_client(request, settings).via_proxy and not is_trusted(
        request.client.host if request.client else "", settings
    ):
        request.app.state.seen_proxies.note(request)
    response = refusal or await call_next(request)
    path = request.url.path
    is_panel = path == "/panel" or path.startswith("/panel/")
    response.headers["Content-Security-Policy"] = PANEL_CSP if is_panel else APP_CSP
    response.headers["X-Content-Type-Options"] = "nosniff"
    # Panel URLs carry a secret key, which must never leave in a Referer.
    response.headers["Referrer-Policy"] = "no-referrer"
    if path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response
