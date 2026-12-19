from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.config import Config
from app.main import create_app


@pytest.fixture
def shop():
    client = TestClient(create_app(Config()), base_url="http://localhost")
    repo = client.app.state.repository
    refs = repo.read("Suppliers","Categories","Units")
    item = dict(item_name="Rice", category_id=refs["Categories"][0]["category_id"],
                unit_id=refs["Units"][0]["unit_id"], preferred_supplier_id=refs["Suppliers"][0]["supplier_id"],
                storage_area="Dry storage", par_level="12")
    key = client.post("/api/inventory", json=item).json()["item_id"]
    def buy(day, price):
        result = client.post("/api/purchases",json=dict(submission_id=str(uuid4()),invoice_number="test",
            purchase_date=day,supplier_id=item["preferred_supplier_id"],lines=[dict(item_id=key,
            purchase_quantity="1",purchase_unit="lb",unit_price=price)]))
        assert result.is_success
    buy("2026-12-01","2")
    buy("2026-12-14","9")
    return client,repo,key


def session(client, day="2026-12-13"):
    payload = dict(submission_id=str(uuid4()),counted_by="Manager",count_date=day)
    response = client.post("/api/counts",json=payload)
    assert response.is_success
    assert client.post("/api/counts",json=payload).json() == response.json()
    return response.json()["id"]


def test_count_lifecycle_and_reorder(shop):
    client,repo,key = shop
    sid = session(client)
    url = "/api/counts/"+sid
    assert client.get("/counts").is_success
    assert "Uncounted" in client.get("/counts/"+sid).text
    assert client.post(url+"/complete").status_code == 422
    assert client.put(url,json={"quantities":{key:"-1"}}).status_code == 422
    assert client.put(url,json={"quantities":{key:"0"}}).is_success
    review = client.get("/counts/"+sid+"?review=true")
    assert "Review count" in review.text and "0.00" in review.text
    assert client.post(url+"/complete").is_success
    assert client.post(url+"/complete").is_success
    assert client.put(url,json={"quantities":{key:"1"}}).status_code == 422
    row, = repo.read("Count_Items")["Count_Items"]
    assert (row["counted_quantity"],row["inventory_value"]) == ("0","0.00")
    assert float(row["unit_cost_snapshot"]) == 2
    assert "Below par" in client.get("/inventory").text
    assert "108.00" in client.get("/reorder").text
    assert "Sysco,Rice,0,12,12,lb,108.00,2026-12-13" in client.get("/reorder.csv").text
    next_id = session(client,"2026-12-15")
    page = client.get("/counts/"+next_id).text
    assert "Previous · 0 lb" in page and 'value="" placeholder="Uncounted"' in page


def test_waste_snapshots_and_date_summary(shop):
    client,repo,key = shop
    sid = session(client)
    client.put("/api/counts/"+sid,json={"quantities":{key:"4.25"}})
    client.post("/api/counts/"+sid+"/complete")
    before = repo.read("Count_Items","Count_Sessions")
    assert before["Count_Items"][0]["inventory_value"] == "8.50"
    entry = dict(submission_id=str(uuid4()),waste_date="2026-12-12",item_id=key,quantity="1.5",
                 reason="Spillage", recorded_by="Manager")
    for _ in range(2):
        assert client.post("/api/waste",json=entry).is_success
    row, = repo.read("Waste")["Waste"]
    assert row["estimated_loss"] == "3.00"
    assert repo.read("Count_Items","Count_Sessions") == before
    assert "USD 3.00" in client.get("/waste?start=2026-12-12&end=").text
    assert "No waste recorded" in client.get("/waste?end=2026-12-11").text
    assert client.post("/api/waste",json={**entry,"quantity":"-1"}).status_code == 422


def test_unknown_cost_and_unset_par(shop):
    client,repo,key = shop
    item, = repo.read("Items")["Items"]
    item["par_level"] = ""
    repo.save({"Items":[item]})
    sid = session(client,"2026-11-30")
    client.put("/api/counts/"+sid,json={"quantities":{key:"1"}})
    assert client.post("/api/counts/"+sid+"/complete").is_success
    assert repo.read("Count_Items")["Count_Items"][0]["inventory_value"] == ""
    assert "Known-value subtotal" in client.get("/counts/"+sid).text
    assert len(client.get("/reorder.csv").text.splitlines()) == 1
