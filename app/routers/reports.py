import csv
from datetime import date, datetime
from decimal import Decimal
from io import StringIO
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.services.balances import read_view
from app.dependencies import repository, require_permission
from app.routers.dashboard import templates, NAV, named_counts
from app.schemas.database import INVENTORY_TABLES
from app.services.reporting import Ledger, REPORTS, known_sum

router = APIRouter(dependencies=[
    Depends(require_permission("reports.operational.view")),
    Depends(require_permission("reports.financial.view")),
])


def select(data, config, start, end):
    ledger = Ledger(data)
    settings = {r["setting_key"]: r["setting_value"] for r in data["Settings"]}
    today = datetime.now(ZoneInfo(settings.get("timezone", config.timezone))).date()
    end = end or today
    dates = sorted({s["count_date"] for s in ledger.sessions if s["count_date"] <= end.isoformat()})
    start = start or (date.fromisoformat(dates[-2]) if len(dates)>=2 else end.replace(day=1))
    if start > end:
        raise HTTPException(422,"Choose an end date on or after the start date.")
    return ledger.period(start.isoformat(),end.isoformat()), start, end, settings


def select_rows(result, kind, item):
    rows = result[kind]
    return [r for r in rows if r[1] == item] if kind == "prices" and item else rows


@router.get("/reports", include_in_schema=False)
def reports(request: Request, report: str="valuation", start: date | None=None,
            end: date | None=None, item: str="", repo=Depends(repository)):
    if report not in REPORTS:
        raise HTTPException(404,"Unknown report.")
    data = named_counts(read_view(repo, *INVENTORY_TABLES), request)
    config = request.app.state.config
    result,start,end,settings = select(data,config,start,end)
    rows = select_rows(result,report,item)
    total = known_sum(r[-1] for r in rows) if report in ("spending","waste") else None
    valuations = []
    if report == "valuation":
        ledger = Ledger(data)
        for s in ledger.sessions:
            if str(start)<=s["count_date"]<=str(end):
                lines = ledger.counts[s["session_id"]].values()
                vals = [r["inventory_value"] for r in lines]
                valuations.append((s,known_sum(Decimal(v) if v else None for v in vals)))
    return templates.TemplateResponse(request=request,name="reports.html",context=dict(
        config=config,settings=settings,nav=NAV,path="reports",reports=REPORTS,report=report,rows=rows,
        start=start,end=end,total=total,valuations=valuations,item=item,
        names=sorted({r["item_name"] for r in data["Items"]})))


@router.get("/reports/{report}.csv", dependencies=[Depends(require_permission("reports.export"))])
def export(request: Request, report: str, start: date | None=None, end: date | None=None,
           item: str="", repo=Depends(repository)):
    if report not in REPORTS:
        raise HTTPException(404,"Unknown report.")
    data = named_counts(read_view(repo, *INVENTORY_TABLES), request)
    result,start,end,settings = select(data,request.app.state.config,start,end)
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow((*REPORTS[report][1],"Currency"))
    for row in select_rows(result,report,item):
        writer.writerow([("'"+v if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@")) else v)
                         for v in (*row,settings["currency"])])
    return Response(output.getvalue(),media_type="text/csv",headers={
        "Content-Disposition":f'attachment; filename="gaia-{report}-{start}-{end}.csv"'})
