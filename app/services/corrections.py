import json
from decimal import Decimal

from app.schemas.corrections import Suggestion
from app.services.activity import commit, event
from app.services.balances import ADJUSTMENTS, QUANTITY, REQUESTS, read_view, adjusted
from app.services.catalog import Invalid, available, inventory_rows, record, timestamp


class Conflict(Invalid):
    pass


def source(data, table, key, actor):
    row = record(data, table, key)
    if row["location_id"] != actor["location_id"]:
        raise Invalid("Record unavailable at this location.")
    if table == "Count_Items" and record(data, "Count_Sessions", row["session_id"])["status"] != "Completed":
        raise Invalid("Edit the draft before it is completed.")
    return row


def submit(repo, actor, command):
    with repo.lock:
        table = command.entity_type
        key = str(command.submission_id)
        suggestion = isinstance(command, Suggestion)
        tables = [] if suggestion else [table, "Count_Sessions", "Items"]
        data = read_view(repo, *tables)
        if any(r["request_id"] == key for r in data[REQUESTS]):
            raise Conflict("This request was already submitted.")
        if suggestion:
            entity_id = ""
            change = {"details": command.details}
        else:
            entity_id = command.entity_id
            row = source(data, table, entity_id, actor)
            prior = row[QUANTITY[table]]
            if Decimal(prior) == command.quantity:
                raise Invalid("Enter a different quantity.")
            if any(r["entity_type"] == table and r["entity_id"] == entity_id
                   and r["status"] == "Pending" for r in data[REQUESTS]):
                raise Conflict("This record already has a pending request.")
            if table == "Count_Items":
                context = record(data, "Count_Sessions", row["session_id"])["count_date"]
            elif table == "Purchases":
                context = row["purchase_date"] + " · Invoice " + row["invoice_number"]
            else:
                context = row["waste_date"] + " · " + row["reason"]
            change = dict(previous=prior, quantity=str(command.quantity), context=context,
                          item=record(data, "Items", row["item_id"])["item_name"],
                          unit=row.get("purchase_unit") or row["unit_snapshot"])
        row = dict(request_id=key, requested_at=timestamp(), requested_by=actor["user_id"],
                   location_id=actor["location_id"], entity_type=table, entity_id=entity_id,
                   requested_changes=json.dumps(change), reason=command.reason, status="Pending",
                   reviewed_by="", reviewed_at="", resolution_notes="")
        commit(repo, {REQUESTS: [row]}, event(actor, "correction_requested", REQUESTS, key,
               after={"entity_type": table, "entity_id": entity_id, "status": "Pending", **change}, request_id=key))
        return {"request_id": key}


def adjustment(actor, item, quantity, unit, reason, day, key, reference=""):
    if not unit:
        raise Invalid("Missing unit snapshot. Check the migration before adjusting stock.")
    return dict(adjustment_id=key, adjustment_date=day, location_id=actor["location_id"],
                item_id=item, adjustment_quantity=str(quantity), unit=unit, reason=reason,
                created_by=actor["user_id"], created_at=timestamp(), reference_id=reference)


def review(repo, actor, key, decision, day):
    with repo.lock:
        data = read_view(repo, *QUANTITY, "Count_Sessions", "Items")
        request = record(data, REQUESTS, key)
        if request["location_id"] != actor["location_id"]:
            raise Invalid("Request unavailable at this location.")
        if request["status"] != "Pending":
            raise Conflict("This request has already been reviewed.")
        table = request["entity_type"]
        approved = decision.status == "Approved"
        changes = {REQUESTS: [request]}
        events = []
        if approved and table in QUANTITY:
            row = source(data, table, request["entity_id"], actor)
            change = json.loads(request["requested_changes"])
            old = Decimal(row[QUANTITY[table]])
            if old != Decimal(change["previous"]):
                raise Conflict("The original quantity changed. Reject and submit a fresh request.")
            delta = Decimal(change["quantity"]) - old
            unit = row["unit_snapshot"]
            if table == "Count_Items":
                session = record(data, "Count_Sessions", row["session_id"])
                latest = inventory_rows(data)[1]
                if latest == session and Decimal(adjusted(data, session, row["item_id"], change["quantity"])) < 0:
                    raise Invalid("The corrected count plus manual adjustments would be negative.")
            if table == "Waste":
                delta = -delta
            elif table == "Purchases":
                # A reversal can change which purchase supplies the reference cost.
                if not old or not Decimal(change["quantity"]):
                    raw = record(repo.read("Purchases"), table, row["purchase_id"])
                    row["base_unit_cost"] = raw["base_unit_cost"] if not old else ""
                    candidates = [p for p in data[table] if p["item_id"] == row["item_id"] and p["base_unit_cost"]]
                    latest = max(candidates, key=lambda p: (p["purchase_date"], p["created_at"]), default=None)
                    item = record(data, "Items", row["item_id"])
                    item.update(latest_unit_cost=latest["base_unit_cost"] if latest else "", updated_at=timestamp())
                    changes["Items"] = [item]
                if row["conversion_factor"]:
                    delta *= Decimal(row["conversion_factor"])
                else:
                    unit = row["purchase_unit"]
            entry = adjustment(actor, row["item_id"], delta, unit, request["reason"], day,
                               "correction/" + key, key)
            changes[ADJUSTMENTS] = [entry]
            events.append(event(actor, "inventory_adjusted", ADJUSTMENTS, entry["adjustment_id"],
                                after=entry, request_id=key))
        request.update(status=decision.status, reviewed_by=actor["user_id"], reviewed_at=timestamp(),
                       resolution_notes=decision.resolution_notes)
        events.append(event(actor, "correction_" + decision.status.lower(), REQUESTS, key,
                            {"status":"Pending"}, {"status":decision.status, "entity_id":request["entity_id"]}, key))
        commit(repo, changes, *events)
        return {"status": decision.status}


def manual(repo, actor, command, day):
    with repo.lock:
        data = read_view(repo, "Items", "Units", "Count_Items", "Count_Sessions")
        key = str(command.submission_id)
        if any(a["adjustment_id"] == key for a in data[ADJUSTMENTS]):
            raise Conflict("Adjustment already recorded.")
        item = available(data, "Items", command.item_id)
        rows, latest = inventory_rows(data)
        qty = next(r["quantity"] for r in rows if r["item_id"] == command.item_id)
        if not latest or qty == "" or latest["count_date"] > day:
            raise Invalid("A completed count through today is required for this item.")
        if not command.quantity or Decimal(qty) + command.quantity < 0:
            raise Invalid("Enter a nonzero change that leaves stock at or above zero.")
        unit = record(data, "Units", item["unit_id"])["abbreviation"]
        entry = adjustment(actor, command.item_id, command.quantity, unit, command.reason, day, key)
        commit(repo, {ADJUSTMENTS: [entry]}, event(actor, "inventory_adjusted", ADJUSTMENTS,
               key, after=entry, request_id=key))
        return {"adjustment_id": key}
