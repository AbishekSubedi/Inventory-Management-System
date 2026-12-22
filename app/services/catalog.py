import json
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from uuid import uuid4

from app.schemas.database import HEADERS
from app.services.balances import adjusted, ADJUSTMENTS, REQUESTS, effective
from app.services.activity import commit, event, tracking


class Invalid(ValueError):
    pass


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def active(row):
    return row.get("active", "").lower() == "true"


def record(data, table, key):
    column = HEADERS[table][0]
    for row in data[table]:
        if row[column] == key:
            return row
    raise Invalid(f"Record missing from {table}.")


def available(data, table, key):
    row = record(data, table, key)
    if not active(row):
        raise Invalid(f"Choose an active record from {table}.")
    return row


def areas(data):
    return json.loads(record(data, "Settings", "storage_areas")["setting_value"])


def save_catalog(repo, actor, table, model, key=None):
    with repo.lock:
        data = repo.read("Items", "Categories", "Suppliers", "Units", "Settings")
        key_field, label = HEADERS[table][:2]
        old = record(data, table, key) if key else {}
        fields = model.model_dump(mode="json")
        def normalized(value):
            return " ".join(value.casefold().split())
        for row in data[table]:
            if row[key_field] != key and normalized(row[label]) == normalized(fields[label]):
                raise Invalid("That name already exists. Check archived records as well.")
        if old and not active(old):
            raise Invalid("Archived records are read-only.")
        if table == "Items":
            for field, source in [("category_id", "Categories"), ("unit_id", "Units"),
                                  ("preferred_supplier_id", "Suppliers")]:
                if fields[field] != old.get(field):
                    available(data, source, fields[field])
            if old and fields["unit_id"] != old["unit_id"]:
                raise Invalid("Base units are permanent. Create a new item for a different unit.")
            if fields["storage_area"] != old.get("storage_area") and fields["storage_area"] not in areas(data):
                raise Invalid("Choose a configured storage area.")
            if fields["par_level"] is None:
                fields["par_level"] = ""
            now = timestamp()
            fields.update(created_at=old.get("created_at", now), updated_at=now,
                          latest_unit_cost=old.get("latest_unit_cost", ""))
        row = {**fields, key_field: key or str(uuid4()), "active": "TRUE"}
        name = {"Items":"item", "Categories":"category", "Suppliers":"supplier", "Units":"unit"}[table]
        action = name + ("_updated" if old else "_created")
        commit(repo, {table: [row]}, event(actor, action, table, row[key_field], old, row))
        return row


def archive(repo, actor, table, key, restore=False):
    with repo.lock:
        row = record(repo.read(table), table, key)
        if active(row) == restore:
            return
        old = row.copy()
        row["active"] = "TRUE" if restore else "FALSE"
        if table == "Items":
            row["updated_at"] = timestamp()
        commit(repo, {table: [row]}, event(actor, "record_reactivated" if restore else "record_archived", table, key, old, row))


def purchase(repo, actor, invoice):
    with repo.lock:
        data = repo.read("Items", "Suppliers", "Units", "Purchases", REQUESTS, ADJUSTMENTS)
        prior = [r.copy() for r in data["Purchases"] if r["purchase_id"].startswith(f"{invoice.submission_id}/")]
        rows = []
        changed = {}
        now = timestamp()
        newest = {}
        for r in effective(data)["Purchases"]:
            if not r["base_unit_cost"]:
                continue
            newest[r["item_id"]] = max(newest.get(r["item_id"], ""), r["purchase_date"])
        if not prior:
            available(data, "Suppliers", invoice.supplier_id)
        for index, line in enumerate(invoice.lines):
            item = record(data, "Items", line.item_id)
            unit = record(data, "Units", item["unit_id"])
            same_unit = line.purchase_unit.casefold() in {unit[k].casefold() for k in ("unit_name", "abbreviation")}
            base = line.received_quantity
            if line.conversion_factor is not None:
                base = line.purchase_quantity * line.conversion_factor
            elif base is None and same_unit:
                base = line.purchase_quantity
            factor = line.conversion_factor or (base / line.purchase_quantity if base is not None else None)
            total = line.total_cost
            if line.unit_price is not None:
                total = (line.unit_price * line.purchase_quantity).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
            cost = total / base if base is not None else None
            row = {**line.model_dump(mode="json", exclude={"unit_price", "received_quantity"}),
                   "conversion_factor": str(factor) if factor is not None else "", "total_cost": str(total), "purchase_id": f"{invoice.submission_id}/{index}",
                   "invoice_number": invoice.invoice_number, "supplier_id": invoice.supplier_id,
                   "purchase_date": invoice.purchase_date.isoformat(), "base_quantity": str(base) if base is not None else "",
                   "base_unit_cost": str(cost) if cost is not None else "", "created_at": now}
            row.update(**tracking(actor, now), unit_snapshot=unit["abbreviation"])
            rows.append(row)
            if prior:
                continue
            item = available(data, "Items", line.item_id)
            if same_unit and base != line.purchase_quantity:
                raise Invalid("Use a conversion factor of 1 when buying in the item's base unit.")
            if cost is not None and row["purchase_date"] >= newest.get(line.item_id, ""):
                changed[line.item_id] = {**item, "latest_unit_cost": str(cost), "updated_at": now}
        if prior:
            def signature(records):
                return {r["purchase_id"]: {k: v for k, v in r.items() if k not in ("created_at", "updated_at", "unit_snapshot")} for r in records}
            if signature(prior) != signature(rows):
                raise Invalid("This submission was already used for a different invoice.")
            return {"saved_lines": len(rows)}
        events = [event(actor, "purchase_submitted", "Purchases", r["purchase_id"],
                        after=r, request_id=str(invoice.submission_id)) for r in rows]
        commit(repo, {"Purchases": rows, "Items": list(changed.values())}, *events)
        return {"saved_lines": len(rows)}


def inventory_rows(data):
    latest = max((s for s in data["Count_Sessions"] if s["status"] == "Completed"),
                 key=lambda s: (s["count_date"], s["completed_at"]), default=None)
    counts = {r["item_id"]: r["counted_quantity"] for r in data["Count_Items"]
              if latest and r["session_id"] == latest["session_id"]}
    result = []
    for item in data["Items"]:
        qty = adjusted(data, latest, item["item_id"], counts.get(item["item_id"], ""))
        status = "Not counted"
        if qty != "" and item["par_level"] == "":
            status = "Par not set"
        elif qty != "":
            difference = Decimal(qty) - Decimal(item["par_level"])
            status = "Below par" if difference < 0 else "Above par" if difference > 0 else "At par"
        result.append({**item, "quantity": qty, "status": status})
    return result, latest
