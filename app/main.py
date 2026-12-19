from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.config import ROOT, Config
from app.dependencies import build_repository
from app.repositories.base import StorageError
from app.routers.dashboard import router


from app.routers.catalog import router as catalog_router
from app.routers.operations import router as operations_router
from app.services.catalog import Invalid


def create_app(config: Config):
    application = FastAPI(title=config.app_name)
    application.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
    application.state.config = config
    application.state.repository = build_repository(config)
    application.mount("/static", StaticFiles(directory=ROOT / "app/static"), name="static")
    application.include_router(router)

    application.include_router(catalog_router)
    application.include_router(operations_router)

    @application.exception_handler(Invalid)
    async def invalid_input(request: Request, exc: Invalid):
        return JSONResponse({"detail": str(exc)}, status_code=422)

    @application.exception_handler(StorageError)
    async def storage_error(request: Request, exc: StorageError):
        return JSONResponse({"detail": str(exc)}, status_code=503)

    return application


app = create_app(Config.load())
