import csv
from datetime import date
from decimal import Decimal
from io import StringIO
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.config import Config
from app.main import create_app
from app.services.reporting import Ledger, REPORTS
from app.schemas.database import HEADERS


@pytest.fixture
def kitchen():
    app = create_app(Config())
    client = TestClient(app, base_url="http://localhost")
    repo = app.state.repository
    data = repo.read("Categories","Units","Suppliers")
    supplier = data["Suppliers"][0]["supplier_id"]
    def item(name, category):
        return client.post("/api/inventory",json=dict(item_name=name,category_id=next(
            c["category_id"] for c in data["Categories"] if c["category_name"]==category),
            unit_id=data["Units"][0]["unit_id"],preferred_supplier_id=supplier,
            storage_area="Dry storage",par_level="40")).json()["item_id"]
    rice, bags = item("Rice","Rice and Grains"), item("Bags","Packaging")
    def buy(day,key,qty,price,unit="lb"):
        assert client.post("/api/purchases",json=dict(submission_id=str(uuid4()),purchase_date=day,
            invoice_number="001",supplier_id=supplier,lines=[dict(item_id=key,purchase_unit=unit,
            purchase_quantity=qty,unit_price=price)])).is_success
    def count(day,qty):
        key = client.post("/api/counts",json=dict(submission_id=str(uuid4()),count_date=day,counted_by="Jo")).json()["id"]
        assert client.put("/api/counts/"+key,json={"quantities":{rice:qty,bags:"10"}}).is_success
        assert client.post("/api/counts/"+key+"/complete").is_success
    buy("2026-12-06",rice,"100","2")
    buy("2026-12-06",bags,"10","1")
    count("2026-12-06","50")
    buy("2026-12-13",rice,"100","3")
    buy("2026-12-13",bags,"5","1")
    count("2026-12-13","30")
    for day in ("2026-12-06","2026-12-13"):
        assert client.post("/api/waste",json=dict(submission_id=str(uuid4()),waste_date=day,item_id=rice,
            quantity="5",reason="Spillage",recorded_by="Jo")).is_success
    buy("2026-12-14",rice,"1","9")
    return client,repo,buy,rice


def test_cutoffs_and_estimates(kitchen):
    client,repo,_,_ = kitchen
    ledger = Ledger(repo.read(*HEADERS))
    reports = ledger.period("2026-12-06","2026-12-13")
    rice = next(row for row in reports["depletion"] if row[2]=="Rice")
    assert rice[4:10] == (50,100,30,120,5,115)
    food, packaging = reports["cogs"]
    assert food[2:] == ("Food and beverage",100,300,90,310)
    assert packaging[2:] == ("Non-food",10,5,10,5)
    assert sum(row[-1] for row in reports["spending"]) == 515
    assert sum(row[-1] for row in reports["waste"]) == 25
    assert reports["prices"][2][-1] == 1
    stats = ledger.dashboard(date(2026,12,13))
    assert (stats["week_spend"],stats["month_spend"],stats["waste"]) == (305,515,25)
    assert stats["value"] == 100 and stats["days"] == 0 and len(stats["low"]) == 2
    assert client.get("/").is_success


def test_missing_conversion_and_negative_depletion(kitchen):
    _,repo,buy,rice = kitchen
    buy("2026-12-12",rice,"2","7","Case")
    data = repo.read(*HEADERS)
    # A positive unexplained count increase in another item.
    data["Count_Items"][-1]["counted_quantity"] = "100"
    report = Ledger(data).period("2026-12-06","2026-12-13")
    bags, rice_row = report["depletion"]
    assert bags[7] < 0 and "Negative depletion" in bags[-1]
    assert rice_row[7] is None and "conversion" in rice_row[-1]
    assert report["cogs"][0][-1] == 324


def test_unknown_valuation_and_missing_endpoint(kitchen):
    _,repo,_,_ = kitchen
    data = repo.read(*HEADERS)
    data["Count_Items"][0]["inventory_value"] = ""
    data["Count_Items"].pop()
    report = Ledger(data).period("2026-12-06","2026-12-13")
    assert all(row[-1] is None for row in report["cogs"])
    assert "Missing count" in report["depletion"][0][-1]


def test_report_pages_exports_and_filters(kitchen):
    client,_,_,_ = kitchen
    period = "start=2026-12-06&end=2026-12-13"
    for key, (title, headers) in REPORTS.items():
        page = client.get(f"/reports?report={key}&{period}")
        assert page.is_success and title in page.text
        export = client.get(f"/reports/{key}.csv?{period}")
        rows = list(csv.reader(StringIO(export.text)))
        assert rows[0] == [*headers,"Currency"] and rows[1][-1] == "USD"
    prices = client.get(f"/reports/prices.csv?{period}&item=Rice")
    assert "Bags" not in prices.text and "Rice" in prices.text
    assert client.get("/reports?start=2026-12-19&end=2026-12-01").status_code == 422
    assert "two different dates" in client.get("/reports?report=cogs&start=2026-12-13&end=2026-12-13").text
