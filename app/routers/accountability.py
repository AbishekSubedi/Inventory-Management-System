import json
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request

from app.dependencies import repository, require_permission
from app.permissions import can
from app.routers.dashboard import NAV, templates
from app.schemas.corrections import Adjustment, Correction, Decision, Suggestion
from app.schemas.filters import date_range
from app.services import corrections
from app.services.balances import ADJUSTMENTS, REQUESTS, QUANTITY, read_view
from app.services.catalog import active

router = APIRouter()


def day(request):
    return datetime.now(ZoneInfo(request.app.state.config.timezone)).date().isoformat()


def render(request, name, **context):
    return templates.TemplateResponse(request=request, name=name + ".html", context=dict(
        config=request.app.state.config, settings={}, nav=NAV, path=name, actor=request.state.user,
        names=request.state.names, **context))


@router.post("/api/corrections", status_code=201)
def submit(command: Correction | Suggestion, actor=Depends(require_permission("corrections.request")),
           repo=Depends(repository)):
    if isinstance(command, Suggestion):
        permission = "inventory.request" if command.entity_type == "New item" else "configuration.request"
        if not can(actor, permission):
            raise HTTPException(403, "Configuration requests require operations access.")
    return corrections.submit(repo, actor, command)


@router.post("/api/corrections/{key}/review")
def review(request: Request, key: str, command: Decision, repo=Depends(repository),
           actor=Depends(require_permission("corrections.approve"))):
    return corrections.review(repo, actor, key, command, day(request))


@router.post("/api/adjustments", status_code=201)
def adjust(request: Request, command: Adjustment, repo=Depends(repository),
           actor=Depends(require_permission("inventory.adjust"))):
    return corrections.manual(repo, actor, command, day(request))


@router.get("/corrections", include_in_schema=False)
def page(request: Request, kind: str = "", key: str = "", repo=Depends(repository),
         actor=Depends(require_permission("corrections.request"))):
    data = read_view(repo, "Items", "Units", "Count_Sessions", *QUANTITY)
    items = {r["item_id"]: r for r in data["Items"]}
    units = {r["unit_id"]: r["abbreviation"] for r in data["Units"]}
    sessions = {r["session_id"]: r for r in data["Count_Sessions"]}
    options = []
    for table, field in QUANTITY.items():
        for row in reversed(data[table]):
            if row["location_id"] != actor["location_id"]:
                continue
            if table == "Count_Items":
                session = sessions[row["session_id"]]
                if session["status"] != "Completed":
                    continue
                label, ref = "Count " + session["count_date"], row["count_item_id"]
            elif table == "Purchases":
                label, ref = f"Purchase {row['purchase_date']} · {row['invoice_number']}", row["purchase_id"]
            else:
                label, ref = f"Waste {row['waste_date']} · {row['reason']}", row["waste_id"]
            unit = row.get("purchase_unit") or row["unit_snapshot"]
            title = f"{label} · {items[row['item_id']]['item_name']} · {row[field]} {unit} · {ref[:8]}…{ref[-5:]}"
            options.append((table, ref, title))
    history = []
    for row in reversed(data[REQUESTS]):
        if row["location_id"] != actor["location_id"]:
            continue
        if not can(actor, "operations.review") and row["requested_by"] != actor["user_id"]:
            continue
        history.append(dict(row, change=json.loads(row["requested_changes"])))
    adjustments = [a for a in reversed(data[ADJUSTMENTS]) if a["location_id"] == actor["location_id"]]
    return render(request, "corrections", history=history, options=options, items=items, units=units,
                  adjustments=adjustments, selected=(kind, key), active=active)


@router.get("/audit", include_in_schema=False)
def audit(request: Request, start: str = "", end: str = "", user: str = "", role: str = "",
          action: str = "", entity: str = "", actor=Depends(require_permission("audit.view")),
          repo=Depends(repository)):
    first, last = date_range(start, end)
    zone = ZoneInfo(request.app.state.config.timezone)
    rows = [r for r in reversed(repo.read("Audit_Log")["Audit_Log"])
            if r["location_id"] == actor["location_id"]]
    filters = {"role": role, "action": action, "entity_type": entity}
    choices = {field: sorted({r[field] for r in rows if r[field]}) for field in filters}
    results = []
    for row in rows:
        stamp = datetime.fromisoformat(row["timestamp"]).astimezone(zone)
        if (first and stamp.date() < first) or (last and stamp.date() > last):
            continue
        if user and row["user_id"] != user:
            continue
        if any(value and row[k] != value for k, value in filters.items()):
            continue
        results.append(dict(row, local=stamp.strftime("%Y-%m-%d %H:%M:%S")))
    return render(request, "audit", rows=results, choices=choices, q=request.query_params, zone=zone)
