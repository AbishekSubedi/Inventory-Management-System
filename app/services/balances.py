"""Project approved changes onto detached reads. Never save projected rows."""
import json
from decimal import Decimal, ROUND_HALF_UP

from app.repositories.base import StorageError
from app.schemas.database import HEADERS, LOCATION

REQUESTS = "Correction_Requests"
ADJUSTMENTS = "Inventory_Adjustments"
QUANTITY = {"Purchases": "purchase_quantity", "Waste": "quantity", "Count_Items": "counted_quantity"}


def money(value):
    return str(value.quantize(Decimal(".01"), rounding=ROUND_HALF_UP))


def effective(data):
    """Use the last approved replacement per source line, always scaled from the original."""
    links = {}
    for a in data.get(ADJUSTMENTS, []):
        key = a["reference_id"]
        if key and a["location_id"] == LOCATION:
            if key in links:
                raise StorageError("Duplicate adjustment for request " + key)
            links[key] = a
    latest = {}
    for request in data.get(REQUESTS, []):
        table = request["entity_type"]
        if table not in QUANTITY or request["location_id"] != LOCATION:
            continue
        link = links.pop(request["request_id"], None)
        if (request["status"] == "Approved") != bool(link):
            raise StorageError("Correction and adjustment disagree. Check request " + request["request_id"])
        if link:
            identity = table, request["entity_id"]
            if identity not in latest or request["reviewed_at"] > latest[identity]["reviewed_at"]:
                latest[identity] = request
    if links:
        raise StorageError("Unmatched correction adjustment. Check the correction history.")
    for table, field in QUANTITY.items():
        for row in data.get(table, []):
            request = latest.get((table, row[HEADERS[table][0]]))
            if not request or row.get("correction_id"):
                continue
            change = json.loads(request["requested_changes"])
            qty = Decimal(change["quantity"])
            row["correction_id"] = request["request_id"]
            row["original_quantity"] = row[field]
            row[field] = change["quantity"]
            if table == "Purchases":
                original = Decimal(row["original_quantity"])
                row["total_cost"] = money(Decimal(row["total_cost"]) * qty / original)
                if row["base_quantity"]:
                    row["base_quantity"] = str(Decimal(row["base_quantity"]) * qty / original)
                if not qty:
                    row.update(base_unit_cost="", base_quantity="0")
            else:
                cost = row["unit_cost_snapshot"]
                value = money(qty * Decimal(cost)) if cost else ("0.00" if not qty else "")
                row["inventory_value" if table == "Count_Items" else "estimated_loss"] = value
    return data


def read_view(repo, *tables):
    data = repo.read(*dict.fromkeys((*tables, REQUESTS, ADJUSTMENTS)))
    return effective(data)


def adjusted(data, session, item, quantity, through=None):
    """Manual entries expire at the next physical close. Linked entries are already projected."""
    if not session or quantity == "":
        return quantity
    change = sum(Decimal(a["adjustment_quantity"]) for a in data.get(ADJUSTMENTS, [])
                 if not a["reference_id"] and a["location_id"] == LOCATION and a["item_id"] == item
                 and (a["adjustment_date"], a["created_at"]) > (session["count_date"], session["completed_at"])
                 and (not through or a["adjustment_date"] <= through))
    return str(Decimal(quantity) + change) if change else quantity


def movement_estimates(data, rows, latest, today):
    """Separate movement estimates from the count-based ordering policy."""
    if not latest:
        return
    changes = {}
    missing = set()
    for table, date, field, sign in (("Purchases", "purchase_date", "base_quantity", 1),
                                     ("Waste", "waste_date", "quantity", -1)):
        for line in data[table]:
            if latest["count_date"] < line[date] <= today:
                item = line["item_id"]
                if line[field] == "":
                    missing.add(item)
                else:
                    changes[item] = changes.get(item, Decimal(0)) + sign * Decimal(line[field])
    for row in rows:
        item = row["item_id"]
        if row["quantity"] and item not in missing and latest["count_date"] <= today:
            row["estimated_stock"] = str(Decimal(row["quantity"]) + changes.get(item, 0))
