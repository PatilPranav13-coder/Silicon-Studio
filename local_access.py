"""Browser boundary for a loopback-only API. Local processes still need trust."""

from fastapi import Request, HTTPException
from auth_routes import authorize
from fastapi.responses import JSONResponse

LOOPBACK = ("localhost", "127.0.0.1", "[::1]")
API_HOSTS = {f"{name}:8010" for name in LOOPBACK}
UI_ORIGINS = {f"http://{name}:3000" for name in LOOPBACK}


def allowed(request: Request) -> bool:
    # Do not use URL parsing, forwarded host headers, suffixes or DNS resolution
    # to decide trust. The browser sends one authority and at most one origin.
    hosts = request.headers.getlist("host")
    origins = request.headers.getlist("origin")
    sites = request.headers.getlist("sec-fetch-site")
    if len(hosts) != 1 or hosts[0].lower() not in API_HOSTS:
        return False
    if sites and sites not in (["same-origin"], ["none"]):
        return False
    if not origins:
        return True  # Same-origin GET or a non-browser client.
    return len(origins) == 1 and origins[0].lower() in UI_ORIGINS | {
        "http://" + hosts[0].lower()
    }


async def local_only(request: Request, call_next):
    if not allowed(request):
        return JSONResponse({"detail": "Local requests only"}, status_code=403)
    try:
        await authorize(request)
        response = await call_next(request)
    except HTTPException as error:
        response = JSONResponse({"detail": error.detail}, status_code=error.status_code)
    response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Cache-Control"] = "no-store"
    return response


class RequestSizeLimit:
    """Bound JSON before parsing, including streaming requests without a declared length."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in ("PUT", "POST"):
            return await self.app(scope, receive, send)
        limit = 4096 if scope["path"].startswith("/api/auth/") else 2 * 1024**2
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message["body"]
            if len(body) + len(chunk) > limit:
                response = JSONResponse(
                    {"detail": "Request body too large"}, status_code=413
                )
                return await response(scope, receive, send)
            body.extend(chunk)
            if not message.get("more_body", False):
                break

        async def replay():
            nonlocal body
            if body is None:
                return await receive()
            data, body = bytes(body), None
            return {"type": "http.request", "body": data, "more_body": False}

        await self.app(scope, replay, send)
