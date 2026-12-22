from decimal import Decimal, ROUND_HALF_UP

from app.services.balances import read_view
from app.services.activity import commit, event, tracking
from app.permissions import may_edit_count
from app.services.catalog import Invalid, active, available, inventory_rows, record, timestamp


def prices_on(purchases, date):
    """Latest convertible line through restaurant close on the selected date."""
    prices = {}
    for row in sorted(purchases, key=lambda r: (r["purchase_date"], r["created_at"])):
        if row["purchase_date"] <= date and row["base_unit_cost"] != "":
            prices[row["item_id"]] = row["base_unit_cost"]
    return prices


def amount(quantity, cost):
    if Decimal(quantity) == 0:
        return "0.00"
    if cost == "":
        return ""
    return str((Decimal(quantity) * Decimal(cost)).quantize(Decimal(".01"), rounding=ROUND_HALF_UP))


def replay(rows, key, expected):
    for row in rows:
        if row[key] == expected[key]:
            if any(row[k] != v for k, v in expected.items()):
                raise Invalid("This submission already exists with different details.")
            return True
    return False


def start(repo, actor, entry):
    with repo.lock:
        data = repo.read("Items", "Count_Sessions", "Units")
        entry.counted_by = actor["user_id"]
        session = entry.model_dump(mode="json", exclude={"submission_id"})
        key = session["session_id"] = str(entry.submission_id)
        if replay(data["Count_Sessions"], "session_id", session):
            return key
        now = timestamp()
        units = {u["unit_id"]: u["abbreviation"] for u in data["Units"]}
        lines = [dict(count_item_id=f"{key}/{r['item_id']}", session_id=key, item_id=r["item_id"],
                      counted_quantity="", unit_cost_snapshot="", inventory_value="", notes="",
                      unit_snapshot=units[r["unit_id"]], created_at=now, **tracking(actor, now))
                 for r in data["Items"] if active(r)]
        if not lines:
            raise Invalid("Add an active inventory item before starting a count.")
        session.update(status="Draft", created_at=now, completed_at="", completed_by="", **tracking(actor, now))
        commit(repo, {"Count_Sessions": [session], "Count_Items": lines},
               event(actor, "count_started", "Count_Sessions", key, after=session))
        return key


class DraftDenied(Exception):
    """The authenticated actor cannot modify this session."""


def update_count(repo, key, actor, quantities=None):
    """Draft edits and final snapshots are separate, atomic saves."""
    with repo.lock:
        tables = ["Count_Sessions", "Count_Items"]
        if quantities is None:
            tables.append("Purchases")
        data = read_view(repo, *tables) if quantities is None else repo.read(*tables)
        session = record(data, "Count_Sessions", key)
        if not may_edit_count(actor, session):
            raise DraftDenied
        if session["status"] == "Completed":
            if quantities is None:
                return
            raise Invalid("Completed counts are read-only.")
        if session["status"] != "Draft":
            raise Invalid("Only draft counts can be edited.")
        lines = [r for r in data["Count_Items"] if r["session_id"] == key]
        now = timestamp()
        old = session.copy()
        session.update(updated_at=now, updated_by=actor["user_id"])
        if quantities is not None:
            if quantities.keys() - {r["item_id"] for r in lines}:
                raise Invalid("Item is outside this count.")
            changes = []
            for row in lines:
                if row["item_id"] in quantities:
                    value = quantities[row["item_id"]]
                    quantity = "" if value is None else str(value)
                    if row["counted_quantity"] != quantity:
                        row.update(counted_quantity=quantity, updated_by=actor["user_id"], updated_at=now)
                        changes.append(row)
            if changes:
                commit(repo, {"Count_Items": changes, "Count_Sessions": [session]},
                       event(actor, "count_draft_saved", "Count_Sessions", key, after={"lines": len(changes)}))
            return
        if not lines or any(r["counted_quantity"] == "" for r in lines):
            raise Invalid("Enter every quantity before completing. Enter 0 for an empty shelf.")
        prices = prices_on(data["Purchases"], session["count_date"])
        for row in lines:
            cost = prices.get(row["item_id"], "")
            row.update(updated_by=actor["user_id"], updated_at=now, unit_cost_snapshot=cost, inventory_value=amount(row["counted_quantity"], cost))
        session.update(status="Completed", completed_at=now, completed_by=actor["user_id"])
        commit(repo, {"Count_Sessions": [session], "Count_Items": lines},
               event(actor, "count_completed", "Count_Sessions", key, old, session))


def waste(repo, actor, entry):
    with repo.lock:
        data = read_view(repo, "Items", "Purchases", "Units")
        data.update(repo.read("Waste"))
        entry.recorded_by = actor["user_id"]
        row = entry.model_dump(mode="json", exclude={"submission_id"})
        row["waste_id"] = str(entry.submission_id)
        if replay(data["Waste"], "waste_id", row):
            return
        item = available(data, "Items", entry.item_id)
        row.update(**tracking(actor, timestamp()), unit_snapshot=record(data, "Units", item["unit_id"])["abbreviation"])
        cost = prices_on(data["Purchases"], row["waste_date"]).get(entry.item_id, "")
        row.update(created_at=timestamp(), unit_cost_snapshot=cost, estimated_loss=amount(row["quantity"], cost))
        commit(repo, {"Waste": [row]}, event(actor, "waste_submitted", "Waste", row["waste_id"], after=row))


def reorder(data):
    items, latest = inventory_rows(data)
    units = {r["unit_id"]: r["abbreviation"] for r in data["Units"]}
    suppliers = {r["supplier_id"]: r["supplier_name"] for r in data["Suppliers"]}
    rows = []
    for item in items:
        if active(item) and item["status"] == "Below par":
            needed = Decimal(item["par_level"]) - Decimal(item["quantity"])
            rows.append(dict(supplier=suppliers[item["preferred_supplier_id"]], item=item["item_name"],
                             counted=item["quantity"], par=item["par_level"], suggested=str(needed),
                             unit=units[item["unit_id"]], estimated_cost=amount(needed,item["latest_unit_cost"]),
                             count_date=latest["count_date"]))
    return sorted(rows, key=lambda r: (r["supplier"], r["item"].casefold())), latest
