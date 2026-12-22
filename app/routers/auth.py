import hmac
import secrets

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as FormError

from app.permissions import can
from app.repositories.base import StorageError
from app.routers.dashboard import templates
from app.services import auth

router = APIRouter()
COOKIE = "gaia_session"
NONCE = "gaia_login"
DOCS = {"/docs", "/docs/oauth2-redirect", "/redoc"}


def csrf(request, value):
    return hmac.digest(request.app.state.csrf_key, value.encode(), "sha256").hex()


def valid(request, value):
    return isinstance(value, str) and value.isascii() and hmac.compare_digest(request.state.csrf, value)


def cookie(request, response, name, value, seconds):
    response.set_cookie(name, value, max_age=seconds, httponly=True, samesite="lax",
                        secure=request.url.scheme == "https")


def failure(message, status):
    return JSONResponse({"detail": message}, status_code=status, headers={"Cache-Control": "no-store"})


async def guard(request: Request, call_next):
    path = request.url.path
    if path.startswith("/static/"):
        return await call_next(request)
    api = path.startswith("/api/")
    request.state.names = {}
    token = request.cookies.get(COOKIE, "")
    try:
        user = await run_in_threadpool(auth.resolve, request.app.state.repository, token, request.state.names) if token else None
    except StorageError:
        return failure("Database unavailable. Check storage before retrying.", 503)
    request.state.user = user
    login_page = path == "/login"
    if not user and not login_page:
        if api or request.method != "GET":
            return failure("Sign in required.", 401)
        return RedirectResponse("/login", 303)
    if user and login_page:
        return RedirectResponse("/", 303)
    if user and user["must_change_password"] != "FALSE" and path not in ("/password", "/logout"):
        if api or request.method != "GET":
            return failure("Change password first.", 403)
        return RedirectResponse("/password", 303)
    if (path in DOCS or path == "/openapi.json") and not can(user, "system.inspect"):
        return failure("Access denied.", 403)
    nonce = request.cookies.get(NONCE) or secrets.token_urlsafe(32)
    request.state.csrf = csrf(request, "login:" + nonce if login_page else "session:" + token)
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        if path in ("/login", "/password", "/logout"):
            try:
                async with request.form(max_files=0, max_fields=5) as form:
                    request.state.fields = dict(form)
            except FormError:
                return failure("Invalid authentication form.", 400)
            supplied = request.state.fields.get("csrf")
        else:
            supplied = request.headers.get("x-csrf-token")
        if not valid(request, supplied):
            return failure("Invalid form token. Reload the page.", 403)
    response = await call_next(request)
    if login_page and request.method == "GET":
        cookie(request, response, NONCE, nonce, 900)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if path not in DOCS:
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; "
            "object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
    return response


def page(request, message="", status=200):
    return templates.TemplateResponse(request=request, name="auth.html", status_code=status,
                                      context={"change": request.url.path == "/password", "message": message})


@router.get("/login")
@router.get("/password")
def show(request: Request):
    return page(request)


@router.post("/login")
def login(request: Request):
    state = request.app.state
    fields = request.state.fields
    if not state.limit.allow():
        return page(request, "Too many attempts. Try again in a minute.", 429)
    hours = state.config.session_hours
    token = auth.login(state.repository, fields.get("username", ""), fields.get("password", ""), hours)
    if not token:
        return page(request, "Invalid username or password.", 401)
    response = RedirectResponse("/", 303)
    response.delete_cookie(NONCE)
    cookie(request, response, COOKIE, token, hours * 3600)
    return response


@router.post("/password")
@router.post("/logout")
def end_session(request: Request):
    repo = request.app.state.repository
    token = request.cookies[COOKIE]
    if request.url.path == "/logout":
        auth.logout(repo, token, request.state.user)
    else:
        fields = request.state.fields
        if not request.app.state.limit.allow():
            return page(request, "Try again in a minute.", 429)
        try:
            auth.change_password(repo, token, fields.get("current", ""),
                                 fields.get("password", ""), fields.get("confirmation", ""))
        except ValueError as exc:
            return page(request, str(exc), 422)
    response = RedirectResponse("/login", 303)
    response.delete_cookie(COOKIE)
    return response
