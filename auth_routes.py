"""Cookie authentication shared by direct API requests and the Next.js proxy."""

import hmac
from fastapi import APIRouter, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool
from deployment import production
from accounts import COOKIE, COOKIE_PATH, SESSION_SECONDS, Credentials, csrf

router = APIRouter(prefix="/api/auth")


async def authorize(request):
    path = request.url.path
    if path in ("/api/auth/login", "/api/auth/register") and request.method == "POST":
        if (
            request.headers.get("content-type", "").split(";")[0].lower()
            != "application/json"
        ):
            raise HTTPException(415, "Send credentials as JSON")
        return
    accounts = request.app.state.workspace.accounts
    token = request.cookies.get(COOKIE, "")
    request.state.user = await run_in_threadpool(accounts.current, token)
    provided = request.headers.get("x-studio-csrf")
    if request.method not in ("GET", "HEAD") or provided is not None:
        if not hmac.compare_digest((provided or "").encode(), csrf(token).encode()):
            raise HTTPException(403, "Session changed. Reload and sign in again.")


def identity(user, token):
    return dict(username=user.username, admin=user.admin, id=user.id, csrf=csrf(token))


@router.post("/login")
@router.post("/register")
def login(request: Request, response: Response, data: Credentials):
    accounts = request.app.state.workspace.accounts
    token = accounts.authenticate(
        data, request.url.path.endswith("/register"), request.cookies.get(COOKIE, "")
    )
    response.set_cookie(
        COOKIE,
        token,
        max_age=SESSION_SECONDS,
        path=COOKIE_PATH,
        httponly=True,
        secure=bool(production) or request.url.scheme == "https",
        samesite="strict",
    )
    return identity(accounts.current(token), token)


@router.get("/session")
def session(request: Request):
    return identity(request.state.user, request.cookies[COOKIE])


@router.post("/logout")
def logout(request: Request, response: Response):
    request.app.state.workspace.accounts.revoke(request.cookies[COOKIE])
    response.delete_cookie(
        COOKIE,
        path=COOKIE_PATH,
        secure=bool(production),
        httponly=True,
        samesite="strict",
    )
    return {"signedOut": True}
