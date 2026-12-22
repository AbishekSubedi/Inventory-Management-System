import secrets

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler, http_exception_handler
from starlette.exceptions import HTTPException
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.config import ROOT, Config
from app.dependencies import build_repository
from app.repositories.base import StorageError
from app.routers.dashboard import NAV, router, templates
from app.routers.auth import guard, router as auth_router
from app.services.auth import LoginLimit
from app.routers.catalog import router as catalog_router
from app.routers.operations import router as operations_router
from app.routers.accountability import router as accountability_router
from app.services.corrections import Conflict
from app.routers.users import router as users_router
from app.routers.reports import router as reports_router
from app.services.catalog import Invalid
from app.services.operations import DraftDenied


def create_app(config: Config):
    application = FastAPI(title=config.app_name)
    application.state.csrf_key = secrets.token_bytes(32)
    application.state.limit = LoginLimit()
    application.middleware("http")(guard)
    application.include_router(auth_router)
    application.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
    application.state.config = config
    application.state.repository = build_repository(config)
    application.mount("/static", StaticFiles(directory=ROOT / "app/static"), name="static")
    application.include_router(router)

    application.include_router(catalog_router)
    application.include_router(operations_router)
    application.include_router(reports_router)
    application.include_router(users_router)
    application.include_router(accountability_router)

    def wants_page(request):
        return not request.url.path.startswith("/api/") and "text/html" in request.headers.get("accept", "")

    def error_response(request, detail, status):
        if wants_page(request) and getattr(request.state, "user", None):
            return templates.TemplateResponse(request=request, name="error.html", context={
                "config": config, "settings": {}, "nav": NAV, "message": detail, "status": status,
            }, status_code=status)
        return JSONResponse({"detail": detail}, status_code=status)

    @application.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        if wants_page(request):
            return error_response(request, exc.detail, exc.status_code)
        return await http_exception_handler(request, exc)

    @application.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        if request.url.path.startswith("/api/users"):
            # FastAPI's default validation response can echo submitted credentials.
            return error_response(request, "Check the account fields and confirm the action.", 422)
        if wants_page(request):
            message = " ".join(f"{err['loc'][-1]}: {err['msg']}" for err in exc.errors())
            return error_response(request, message, 422)
        return await request_validation_exception_handler(request, exc)

    @application.exception_handler(DraftDenied)
    async def forbidden_draft(request: Request, exc: DraftDenied):
        return error_response(request, "You cannot change another user's count.", 403)

    @application.exception_handler(Conflict)
    async def conflict(request: Request, exc: Conflict):
        return error_response(request, str(exc), 409)

    @application.exception_handler(Invalid)
    async def invalid_input(request: Request, exc: Invalid):
        return error_response(request, str(exc), 422)

    @application.exception_handler(StorageError)
    async def storage_error(request: Request, exc: StorageError):
        return error_response(request, str(exc), 503)

    return application


app = create_app(Config.load())
