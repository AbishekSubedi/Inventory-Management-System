"""Read-only reporting over one repository snapshot. Dates are local business dates."""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5

from app.services.balances import effective, adjusted, money
from app.services.catalog import active

D = Decimal
REPORTS = {
    "valuation": ("Inventory valuation", ("Count date", "Counted by", "Item", "Category", "Quantity", "Unit", "Snapshot unit cost", "Inventory value")),
    "spending": ("Purchase spending", ("Purchase date", "Supplier", "Invoice", "Item", "Line cost")),
    "cogs": ("Estimated COGS", ("Beginning count", "Ending count", "Group", "Beginning value", "Purchases", "Ending value", "Operational estimate")),
    "depletion": ("Inventory depletion", ("Beginning count", "Ending count", "Item", "Unit", "Beginning quantity", "Purchased", "Ending quantity", "Actual depletion", "Recorded waste", "Depletion excluding waste", "Review")),
    "waste": ("Waste cost", ("Waste date", "Item", "Category", "Reason", "Quantity", "Unit", "Snapshot unit cost", "Estimated loss")),
    "prices": ("Purchase price history", ("Purchase date", "Item", "Supplier", "Invoice", "Base unit", "Base unit cost", "Change from prior known price")),
}
FOOD = ("Meat and Poultry","Seafood","Vegetables","Dairy","Frozen Food","Dry Goods","Rice and Grains","Spices and Seasonings","Sauces and Condiments","Bread and Bakery","Beverages")
GROUPS = {str(uuid5(NAMESPACE_URL, f"gaia/Categories/{name}")): group
          for group, names in [("Food and beverage", FOOD), ("Non-food", ("Packaging","Cleaning Supplies"))]
          for name in names}


def completed(data):
    return sorted((s for s in data["Count_Sessions"] if s["status"] == "Completed"),
                  key=lambda s:(s["count_date"],s["completed_at"],s["session_id"]))


def number(value):
    return None if value == "" else D(value)


def known_sum(values):
    values = list(values)
    return None if None in values else sum(values, D(0))


class Ledger:
    def __init__(self, data):
        self.data = effective(data)
        self.items = {r["item_id"]: r for r in data["Items"]}
        self.categories = {r["category_id"]: r["category_name"] for r in data["Categories"]}
        self.units = {r["unit_id"]: r["abbreviation"] for r in data["Units"]}
        self.suppliers = {r["supplier_id"]: r["supplier_name"] for r in data["Suppliers"]}
        self.sessions = completed(data)
        self.counts = defaultdict(dict)
        for row in data["Count_Items"]:
            self.counts[row["session_id"]][row["item_id"]] = row

    def period(self, start, end):
        result = {key: [] for key in REPORTS}
        sessions = [s for s in self.sessions if start <= s["count_date"] <= end]
        for s in sessions:
            for key, row in self.counts[s["session_id"]].items():
                i = self.items[key]
                result["valuation"].append((s["count_date"], s["counted_by"], i["item_name"],
                    self.categories[i["category_id"]], number(row["counted_quantity"]), row.get("unit_snapshot") or self.units[i["unit_id"]],
                    number(row["unit_cost_snapshot"]), number(row["inventory_value"])))
        prior = {}
        purchases = sorted(self.data["Purchases"], key=lambda r:(r["purchase_date"],r["created_at"]))
        for r in purchases:
            day, key = r["purchase_date"], r["item_id"]
            i = self.items[key]
            cost = number(r["base_unit_cost"])
            if start <= day <= end:
                supplier = self.suppliers[r["supplier_id"]]
                result["spending"].append((day,supplier,r["invoice_number"],i["item_name"],D(r["total_cost"])))
                delta = cost-prior[key] if cost is not None and key in prior else None
                result["prices"].append((day,i["item_name"],supplier,r["invoice_number"],r.get("unit_snapshot") or self.units[i["unit_id"]],cost,delta))
            if cost is not None:
                prior[key] = cost
        for r in self.data["Waste"]:
            if start <= r["waste_date"] <= end:
                i = self.items[r["item_id"]]
                result["waste"].append((r["waste_date"],i["item_name"],self.categories[i["category_id"]],
                    r["reason"],D(r["quantity"]),r.get("unit_snapshot") or self.units[i["unit_id"]],number(r["unit_cost_snapshot"]),number(r["estimated_loss"])))
        # Of multiple counts on one business date only the last can represent closing stock.
        closing = list({s["count_date"]: s for s in sessions}.values())
        if len(closing) >= 2:
            self.compare(closing[0], closing[-1], result)
        return result

    def compare(self, first, last, result):
        start, end = first["count_date"], last["count_date"]
        opening, closing = self.counts[first["session_id"]], self.counts[last["session_id"]]
        purchases, waste = defaultdict(list), defaultdict(Decimal)
        for r in self.data["Purchases"]:
            if start < r["purchase_date"] <= end:
                purchases[r["item_id"]].append(r)
        for r in self.data["Waste"]:
            if start < r["waste_date"] <= end:
                waste[r["item_id"]] += D(r["quantity"])
        groups = defaultdict(list)
        for key in sorted(opening.keys() | closing.keys() | purchases.keys() | waste.keys(),
                          key=lambda k:self.items[k]["item_name"].casefold()):
            i = self.items[key]
            begin = number(opening.get(key, {}).get("counted_quantity",""))
            finish = number(closing.get(key, {}).get("counted_quantity",""))
            bought = known_sum(number(r["base_quantity"]) for r in purchases[key])
            flags = []
            if begin is None or finish is None:
                flags.append("Missing count")
            if bought is None:
                flags.append("Unknown purchase conversion")
            depletion = None if flags else begin + bought - finish
            net = None if depletion is None else depletion - waste[key]
            if depletion is not None and depletion < 0:
                flags.append("Negative depletion")
            if net is not None and net < 0:
                flags.append("Waste exceeds depletion")
            result["depletion"].append((start,end,i["item_name"],self.units[i["unit_id"]],begin,bought,
                                        finish,depletion,waste[key],net,", ".join(flags)))
            group = GROUPS.get(i["category_id"],"Unclassified")
            groups[group].append((number(opening.get(key,{}).get("inventory_value","")),
                                  sum((D(r["total_cost"]) for r in purchases[key]),D(0)),
                                  number(closing.get(key,{}).get("inventory_value",""))))
        for group, lines in sorted(groups.items()):
            begin, spent, finish = [known_sum(col) for col in zip(*lines)]
            estimate = None if begin is None or finish is None else begin + spent - finish
            result["cogs"].append((start,end,group,begin,spent,finish,estimate))

    def dashboard(self, today):
        day = today.isoformat()
        week = (today-timedelta(days=today.weekday())).isoformat()
        month = today.replace(day=1).isoformat()
        latest = next((s for s in reversed(self.sessions) if s["count_date"] <= day),None)
        counts = {}
        if latest:
            for key, source in self.counts[latest["session_id"]].items():
                qty = adjusted(self.data, latest, key, source["counted_quantity"], day)
                row = dict(source, counted_quantity=qty)
                if qty != source["counted_quantity"]:
                    cost = source["unit_cost_snapshot"]
                    row["inventory_value"] = money(D(qty) * D(cost)) if cost else ("0.00" if not D(qty) else "")
                counts[key] = row
        trend = {(today-timedelta(days=n)).isoformat(): D(0) for n in reversed(range(14))}
        suppliers, categories = defaultdict(Decimal), defaultdict(list)
        week_spend = month_spend = D(0)
        activity, low = [], []
        for r in self.data["Purchases"]:
            d, cost = r["purchase_date"], D(r["total_cost"])
            if d in trend:
                trend[d] += cost
            if week <= d <= day:
                week_spend += cost
            if month <= d <= day:
                month_spend += cost
                suppliers[self.suppliers[r["supplier_id"]]] += cost
            if d <= day:
                activity.append((r["created_at"],d,"Purchase",self.items[r["item_id"]]["item_name"]))
        for key, r in counts.items():
            i = self.items[key]
            categories[self.categories[i["category_id"]]].append(number(r["inventory_value"]))
            if active(i) and i["par_level"] and D(r["counted_quantity"]) < D(i["par_level"]):
                low.append((i["item_name"],r["counted_quantity"],i["par_level"],self.units[i["unit_id"]]))
        losses = []
        for r in self.data["Waste"]:
            if month <= r["waste_date"] <= day:
                losses.append(number(r["estimated_loss"]))
            if r["waste_date"] <= day:
                activity.append((r["created_at"],r["waste_date"],"Waste",self.items[r["item_id"]]["item_name"]))
        for s in self.sessions:
            if s["count_date"] <= day:
                activity.append((s["completed_at"],s["count_date"],"Count completed",s["counted_by"]))
        return dict(today=day,week=week,month=month,latest=latest,
                    days=(today-today.fromisoformat(latest["count_date"])).days if latest else None,
                    active_count=sum(active(i) for i in self.items.values()),low=sorted(low),
                    value=known_sum(number(r["inventory_value"]) for r in counts.values()) if latest else None,
                    week_spend=week_spend,month_spend=month_spend,waste=known_sum(losses),
                    trend=trend,suppliers=dict(suppliers),categories={k:known_sum(v) for k,v in categories.items()},
                    activity=sorted(activity,reverse=True)[:10])
