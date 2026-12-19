from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request
from fastapi.templating import Jinja2Templates

from app.config import ROOT
from app.dependencies import repository
from app.repositories.base import Repository, StorageError
from app.schemas.database import HEADERS
from app.services.reporting import Ledger

router = APIRouter()
templates = Jinja2Templates(directory=ROOT / "app/templates")
NAV = ["Dashboard", "Inventory", "Purchases", "Inventory Counts", "Waste Tracker",
       "Reorder List", "Suppliers", "Reports", "Settings"]


@router.get("/api/health")
def health(request: Request, repo: Repository = Depends(repository)):
    repo.read(*HEADERS)
    return {"status": "ready", "backend": request.app.state.config.database_backend}


@router.get("/", include_in_schema=False)
def dashboard(request: Request, repo: Repository = Depends(repository)):
    error = None
    try:
        data = repo.read(*HEADERS)
    except StorageError as exc:
        data, error = {}, str(exc)
    settings = {r["setting_key"]: r["setting_value"] for r in data.get("Settings", [])}
    config = request.app.state.config
    stats = {} if error else Ledger(data).dashboard(datetime.now(ZoneInfo(settings.get("timezone", config.timezone))).date())
    return templates.TemplateResponse(request=request, name="dashboard.html", context={
        "config": request.app.state.config, "settings": settings, "data": data, "nav": NAV,
        "error": error, **stats,
    }, status_code=503 if error else 200)
