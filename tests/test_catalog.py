from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.config import Config
from app.main import create_app


@pytest.fixture
def client():
    return TestClient(create_app(Config()), base_url="http://localhost")


def rows(client, table):
    return client.app.state.repository.read(table)[table]


def item_data(client):
    return dict(item_name="Basmati rice", category_id=rows(client,"Categories")[6]["category_id"],
                unit_id=rows(client,"Units")[0]["unit_id"],
                preferred_supplier_id=rows(client,"Suppliers")[0]["supplier_id"],
                storage_area="Dry storage", par_level="20")


def invoice_data(client):
    item = client.post("/api/inventory", json=item_data(client)).json()
    return dict(submission_id=str(uuid4()), purchase_date="2026-12-12", invoice_number="INV-18",
                supplier_id=item["preferred_supplier_id"], lines=[dict(item_id=item["item_id"],
                purchase_quantity="2", purchase_unit="Case", conversion_factor="40", total_cost="160")])


def test_inventory_lifecycle(client):
    data = item_data(client)
    response = client.post("/api/inventory",json=data)
    assert response.status_code == 201
    url = "/api/inventory/" + response.json()["item_id"]
    assert client.post("/api/inventory",json={**data,"item_name":" BASMATI   rice "}).status_code == 422
    assert client.put(url,json={**data,"par_level":"0"}).json()["par_level"] == "0"
    assert client.put(url,json={**data,"unit_id":rows(client,"Units")[1]["unit_id"]}).status_code == 422
    assert "Not counted" in client.get("/inventory").text
    assert client.post(url+"/archive").is_success
    assert rows(client,"Items")[0]["active"] == "FALSE"


@pytest.mark.parametrize("path,payload,label", [
    ("categories", {"category_name":"Herbs"}, "category_name"),
    ("units", {"unit_name":"Tray","abbreviation":"tr"}, "unit_name"),
    ("suppliers", {"supplier_name":"Local farm","phone":"555"}, "supplier_name"),
])
def test_reference_lifecycle(client,path,payload,label):
    created = client.post("/api/"+path,json=payload)
    assert created.status_code == 201
    key = next(v for k,v in created.json().items() if k.endswith("_id"))
    url = f"/api/{path}/{key}"
    assert client.put(url,json={**payload,label:"Renamed"}).is_success
    assert "Renamed" in client.get("/"+path).text
    assert client.post(url+"/archive").is_success


def test_invoice_conversion_atomicity_and_history(client):
    invoice = invoice_data(client)
    line = invoice["lines"][0]
    invoice["lines"].append({**line,"item_id":"unknown"})
    assert client.post("/api/purchases",json=invoice).status_code == 422
    assert not rows(client,"Purchases")
    invoice["lines"][1] = {**line,"total_cost":"240"}
    for _ in range(2):
        assert client.post("/api/purchases",json=invoice).json() == {"saved_lines":2}
    first, second = rows(client,"Purchases")
    assert (Decimal(first["base_quantity"]),Decimal(first["base_unit_cost"])) == (80,2)
    assert Decimal(rows(client,"Items")[0]["latest_unit_cost"]) == 3
    assert client.post("/api/purchases",json={**invoice,"invoice_number":"Conflict"}).status_code == 422
    earlier = {**invoice,"submission_id":str(uuid4()),"purchase_date":"2026-12-01","lines":[line]}
    assert client.post("/api/purchases",json=earlier).is_success
    assert rows(client,"Purchases")[0] == first
    assert Decimal(rows(client,"Items")[0]["latest_unit_cost"]) == 3
    assert "USD 400.00" in client.get("/purchases?start=2026-12-12&invoice=INV").text
    assert "USD 0.00" in client.get("/purchases?end=2026-11-30").text
    assert "USD 560.00" in client.get("/suppliers").text


@pytest.mark.parametrize("change", [{"conversion_factor":"0"},{"purchase_quantity":"-1"},{"total_cost":"-1"},{"purchase_unit":"lb"}])
def test_invalid_purchase(client,change):
    invoice = invoice_data(client)
    invoice["lines"][0].update(change)
    assert client.post("/api/purchases",json=invoice).status_code == 422
    assert not rows(client,"Purchases")


def test_unknown_par_is_distinct_from_zero(client):
    from app.services.catalog import inventory_rows

    payload = item_data(client)
    del payload["par_level"]
    item = client.post("/api/inventory", json=payload).json()
    assert item["par_level"] == ""
    data = {"Items": [item], "Count_Sessions": [{"session_id": "s", "status": "Completed",
            "count_date": "2026-12-01", "completed_at": "2026-12-01"}],
            "Count_Items": [{"item_id": item["item_id"], "session_id": "s", "counted_quantity": "0"}]}
    assert inventory_rows(data)[0][0]["status"] == "Par not set"
    item["par_level"] = "0"
    assert inventory_rows(data)[0][0]["status"] == "At par"


def test_variable_case_purchase(client):
    invoice = invoice_data(client)
    line = invoice["lines"][0]
    del line["conversion_factor"], line["total_cost"]
    line.update(purchase_quantity="3", received_quantity="101", unit_price="12.345")
    for _ in range(2):
        assert client.post("/api/purchases", json=invoice).is_success
    row, = rows(client, "Purchases")
    assert row["base_quantity"] == "101"
    assert row["total_cost"] == "37.04"
    assert Decimal(row["base_unit_cost"]) == Decimal("37.04") / 101
    assert "USD 37.04" in client.get("/purchases").text


@pytest.mark.parametrize("unit,base,cost", [("Case", "", ""), ("lb", "2", "30.00")])
def test_invoice_without_receiving_measurements(client, unit, base, cost):
    invoice = invoice_data(client)
    line = invoice["lines"][0]
    del line["conversion_factor"], line["total_cost"]
    line.update(purchase_unit=unit, unit_price="30")
    page = client.get("/purchases").text
    assert '<select name="item_id" required>' in page and "Basmati rice" in page
    assert 'name="received_quantity"' not in page
    assert client.post("/api/purchases", json=invoice).is_success
    row, = rows(client, "Purchases")
    assert (row["total_cost"], row["base_quantity"], row["base_unit_cost"]) == ("60.00", base, cost)
