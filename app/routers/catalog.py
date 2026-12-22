from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request

from app.services.balances import movement_estimates, read_view
from app.dependencies import repository, require_permission
from app.routers.dashboard import NAV, templates
from app.schemas.catalog import Category, Invoice, Item, Supplier, Unit
from app.schemas.database import HEADERS
from app.schemas.filters import date_range
from app.services.catalog import active, archive, areas, inventory_rows, purchase, save_catalog

router = APIRouter()
TABLES = {"inventory": ("Items", Item), "categories": ("Categories", Category),
          "units": ("Units", Unit), "suppliers": ("Suppliers", Supplier)}


PAGE_ACCESS = {"inventory": "inventory.view", "categories": "categories.manage",
               "units": "units.manage", "suppliers": "suppliers.catalog", "purchases": "purchases.view"}


def catalog_permission(path, action):
    return f"inventory.{action}" if path == "inventory" else f"{path}.manage"


def catalog_routes(path, table, schema):
    def create(request: Request, payload: schema, repo=Depends(repository)):
        return save_catalog(repo, request.state.user, table, payload)

    def edit(request: Request, key: str, payload: schema, repo=Depends(repository)):
        return save_catalog(repo, request.state.user, table, payload, key)

    def retire(request: Request, key: str, repo=Depends(repository)):
        archive(repo, request.state.user, table, key)
        return {"archived": True}

    def restore(request: Request, key: str, repo=Depends(repository)):
        archive(repo, request.state.user, table, key, restore=True)
        return {"archived": False}

    def access(action):
        return [Depends(require_permission(catalog_permission(path, action)))]

    url = f"/api/{path}"
    router.add_api_route(url, create, methods=["POST"], status_code=201, dependencies=access("create"))
    router.add_api_route(url + "/{key}", edit, methods=["PUT"], dependencies=access("update"))
    router.add_api_route(url + "/{key}/reactivate", restore, methods=["POST"], dependencies=access("discontinue"))
    router.add_api_route(url + "/{key}/archive", retire, methods=["POST"], dependencies=access("discontinue"))


for path, (table, schema) in TABLES.items():
    catalog_routes(path, table, schema)


@router.post("/api/purchases", dependencies=[Depends(require_permission("purchases.create"))])
def submit(request: Request, invoice: Invoice, repo=Depends(repository)):
    return purchase(repo, request.state.user, invoice)


def page(request: Request, repo=Depends(repository)):
    path = request.url.path.strip("/")
    tables = ["Items", "Suppliers", "Categories", "Units", "Settings"]
    if path == "inventory":
        tables.extend(["Count_Sessions", "Count_Items", "Purchases", "Waste"])
    if path in {"purchases", "suppliers"}:
        tables.append("Purchases")
    data = read_view(repo, *tables)
    lookup = {t: {r[HEADERS[t][0]]: r for r in rows} for t, rows in data.items()}
    settings = {r["setting_key"]: r["setting_value"] for r in data["Settings"]}
    ctx = dict(config=request.app.state.config, nav=NAV, data=data, lookup=lookup,
               settings=settings, path=path, active=active, areas=areas(data))
    if path == "purchases":
        q = request.query_params
        start, end = date_range(q.get("start", ""), q.get("end", ""))
        rows = [r for r in data["Purchases"] if
                (not q.get("supplier") or r["supplier_id"] == q["supplier"]) and
                (not q.get("item") or r["item_id"] == q["item"]) and
                (not q.get("category") or lookup["Items"][r["item_id"]]["category_id"] == q["category"]) and
                q.get("invoice", "").casefold() in r["invoice_number"].casefold() and
                (not start or start.isoformat() <= r["purchase_date"]) and
                (not end or r["purchase_date"] <= end.isoformat())]
        for row in rows:
            row["effective_unit_price"] = "Reversed" if not Decimal(row["purchase_quantity"]) else format(Decimal(row["total_cost"]) / Decimal(row["purchase_quantity"]), ".4f").rstrip("0").rstrip(".") or "0"
        ctx.update(rows=sorted(rows, key=lambda r: (r["purchase_date"], r["created_at"]), reverse=True),
                   total=sum(Decimal(r["total_cost"]) for r in rows), q=q,
                   today=datetime.now(ZoneInfo(settings["timezone"])).date())
    else:
        table, schema = TABLES[path]
        ctx.update(manage=catalog_permission(path, "update"), table=table, fields=list(schema.model_fields), key=HEADERS[table][0],
                   rows=data[table])
        if path == "inventory":
            ctx["rows"], ctx["latest"] = inventory_rows(data)
            today = datetime.now(ZoneInfo(settings["timezone"])).date().isoformat()
            movement_estimates(data, ctx["rows"], ctx["latest"], today)
        if path == "suppliers":
            totals = {}
            for r in data["Purchases"]:
                key = r["supplier_id"]
                totals[key] = totals.get(key, 0) + Decimal(r["total_cost"])
            ctx["totals"] = totals
    return templates.TemplateResponse(request=request, name="purchases.html" if path == "purchases" else "catalog.html",
                                      context=ctx)


for path in [*TABLES, "purchases"]:
    router.add_api_route(f"/{path}", page, include_in_schema=False,
                         dependencies=[Depends(require_permission(PAGE_ACCESS[path]))])
