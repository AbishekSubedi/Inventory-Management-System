import csv
from datetime import date, datetime
from decimal import Decimal
from io import StringIO
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request, Response

from app.dependencies import repository
from app.routers.dashboard import NAV, templates
from app.schemas.operations import CountDraft, Reason, StartCount, WasteEntry
from app.services.catalog import Invalid, active, record
from app.services.operations import amount, prices_on, reorder, start, update_count, waste

router = APIRouter()


@router.post("/api/counts")
def new_count(entry: StartCount, repo=Depends(repository)):
    return {"id": start(repo, entry)}


@router.put("/api/counts/{key}")
def save_draft(key: str, draft: CountDraft, repo=Depends(repository)):
    update_count(repo, key, draft.quantities)
    return {"saved": True}


@router.post("/api/counts/{key}/complete")
def complete(key: str, repo=Depends(repository)):
    update_count(repo, key)
    return {"completed": True}


@router.post("/api/waste")
def save_waste(entry: WasteEntry, repo=Depends(repository)):
    waste(repo, entry)
    return {"saved": True}


def render(request, data, template, **context):
    settings = {r["setting_key"]: r["setting_value"] for r in data["Settings"]}
    return templates.TemplateResponse(request=request, name=template, context=dict(
        config=request.app.state.config, nav=NAV, path=request.url.path.strip("/").split("/")[0],
        settings=settings, today=datetime.now(ZoneInfo(settings["timezone"])).date(), **context))


@router.get("/counts", include_in_schema=False)
def sessions(request: Request, repo=Depends(repository)):
    data = repo.read("Settings", "Count_Sessions")
    return render(request, data, "counts.html", sessions=sorted(data["Count_Sessions"],
                  key=lambda r: (r["count_date"], r["created_at"]), reverse=True))


@router.get("/counts/{key}", include_in_schema=False)
def detail(request: Request, key: str, review: bool = False, repo=Depends(repository)):
    data = repo.read("Settings", "Count_Sessions", "Count_Items", "Items", "Units", "Purchases")
    session = record(data, "Count_Sessions", key)
    items = {r["item_id"]: r for r in data["Items"]}
    units = {r["unit_id"]: r["abbreviation"] for r in data["Units"]}
    previous = max((s for s in data["Count_Sessions"] if s["status"] == "Completed" and
                    (s["count_date"], s["completed_at"]) < (session["count_date"], session["completed_at"] or session["created_at"])),
                   key=lambda s: (s["count_date"], s["completed_at"]), default=None)
    previous_qty = {r["item_id"]: r["counted_quantity"] for r in data["Count_Items"]
                    if previous and r["session_id"] == previous["session_id"]}
    lines = [r for r in data["Count_Items"] if r["session_id"] == key]
    prices = prices_on(data["Purchases"], session["count_date"])
    for row in lines:
        item = items[row["item_id"]]
        row.update(name=item["item_name"], area=item["storage_area"], unit=units[item["unit_id"]])
        if session["status"] == "Draft":
            row["unit_cost_snapshot"] = prices.get(row["item_id"], "")
            if row["counted_quantity"] != "":
                row["inventory_value"] = amount(row["counted_quantity"], row["unit_cost_snapshot"])
    return render(request, data, "count_detail.html", session=session, lines=lines, previous=previous,
                  previous_qty=previous_qty, review=review, missing=sum(r["counted_quantity"]=="" for r in lines),
                  unknown=sum(r["inventory_value"]=="" for r in lines),
                  subtotal=sum(Decimal(r["inventory_value"]) for r in lines if r["inventory_value"]))


@router.get("/waste", include_in_schema=False)
def waste_page(request: Request, start: str = "", end: str = "", repo=Depends(repository)):
    try:
        start = date.fromisoformat(start) if start else None
        end = date.fromisoformat(end) if end else None
    except ValueError as exc:
        raise Invalid("Select valid dates for the waste history.") from exc
    if start and end and start > end:
        raise Invalid("The end date must follow the start date.")
    data = repo.read("Settings", "Items", "Categories", "Units", "Waste")
    items = {r["item_id"]: r for r in data["Items"]}
    units = {r["unit_id"]: r["abbreviation"] for r in data["Units"]}
    categories = {r["category_id"]: r["category_name"] for r in data["Categories"]}
    rows = sorted((r for r in data["Waste"] if (not start or str(start)<=r["waste_date"])
                   and (not end or str(end)>=r["waste_date"])), key=lambda r:(r["waste_date"],r["created_at"]), reverse=True)
    groups = {k:{} for k in ("Item","Category","Reason")}
    for r in rows:
        item = items[r["item_id"]]
        for field,label in zip(groups,(item["item_name"], categories[item["category_id"]], r["reason"])):
            summary = groups[field].setdefault(label, {"known":Decimal(0),"unknown":0})
            if r["estimated_loss"] == "":
                summary["unknown"] += 1
            else:
                summary["known"] += Decimal(r["estimated_loss"])
    return render(request,data,"waste.html",items=items,units=units,active=active,reasons=Reason,
                  rows=rows,groups=groups,start=start,end=end)


REORDER_TABLES = ("Settings","Items","Count_Sessions","Count_Items","Units","Suppliers")


@router.get("/reorder", include_in_schema=False)
def reorder_page(request: Request, repo=Depends(repository)):
    data = repo.read(*REORDER_TABLES)
    rows, latest = reorder(data)
    return render(request,data,"reorder.html",rows=rows,latest=latest)


@router.get("/reorder.csv")
def export_reorder(repo=Depends(repository)):
    rows, _ = reorder(repo.read(*REORDER_TABLES))
    stream = StringIO()
    writer = csv.writer(stream)
    writer.writerow(["Preferred supplier","Item","Last counted","Par","Suggested quantity","Unit","Estimated cost","Count date"])
    for row in rows:
        writer.writerow(["'"+v if v.lstrip().startswith(("=","+","-","@")) else v for v in row.values()])
    return Response(stream.getvalue(), media_type="text/csv", headers={
        "Content-Disposition": 'attachment; filename="gaia-reorder.csv"'})
