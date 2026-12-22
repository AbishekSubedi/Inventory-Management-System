from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request
from fastapi.templating import Jinja2Templates

from app.config import ROOT
from app.services.balances import read_view
from app.dependencies import repository, require_permission
from app.permissions import can
from app.repositories.base import Repository, StorageError
from app.schemas.database import INVENTORY_TABLES
from app.services.reporting import Ledger

router = APIRouter()
templates = Jinja2Templates(directory=ROOT / "app/templates")
templates.env.globals["can"] = can
NAV = [
    ("Dashboard", "/", "dashboard.view"),
    ("Inventory", "/inventory", "inventory.view"),
    ("Purchases", "/purchases", "purchases.view"),
    ("Inventory Counts", "/counts", "counts.view"),
    ("Waste Tracker", "/waste", "waste.view"),
    ("Reorder List", "/reorder", "reorder.view"),
    ("Suppliers", "/suppliers", "suppliers.catalog"),
    ("Reports", "/reports", "reports.operational.view"),
    ("Correction Requests", "/corrections", "corrections.request"),
    ("Audit Logs", "/audit", "audit.view"),
]


def named_counts(data, request):
    """Resolve IDs only in read-only views. Preserve legacy free-text names."""
    for row in data["Count_Sessions"]:
        row["counted_by"] = request.state.names.get(row["counted_by"], row["counted_by"])
    return data


@router.get("/api/health", dependencies=[Depends(require_permission("system.inspect"))])
def health(request: Request, repo: Repository = Depends(repository)):
    read_view(repo, *INVENTORY_TABLES)
    return {"status": "ready", "backend": request.app.state.config.database_backend}


@router.get("/", include_in_schema=False, dependencies=[Depends(require_permission("dashboard.view"))])
def dashboard(request: Request, repo: Repository = Depends(repository)):
    error = None
    try:
        data = named_counts(read_view(repo, *INVENTORY_TABLES), request)
    except StorageError as exc:
        data, error = {}, str(exc)
    settings = {r["setting_key"]: r["setting_value"] for r in data.get("Settings", [])}
    config = request.app.state.config
    stats = {} if error else Ledger(data).dashboard(datetime.now(ZoneInfo(settings.get("timezone", config.timezone))).date())
    return templates.TemplateResponse(request=request, name="dashboard.html", context={
        "config": request.app.state.config, "settings": settings, "nav": NAV,
        "error": error, **stats,
    }, status_code=503 if error else 200)
