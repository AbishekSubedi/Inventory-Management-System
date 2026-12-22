from copy import deepcopy
from decimal import Decimal
from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.config import Config
from app.main import create_app
from app.permissions import Role
from app.repositories.base import StorageError
from app.schemas.database import HEADERS, ORIGINAL_HEADERS, LOCATION
from app.services.balances import ADJUSTMENTS, REQUESTS, read_view
from conftest import signed_client
from test_permissions import staff
from scripts.migrate_rbac import migrate


@pytest.fixture
def shop4():
    app = create_app(Config())
    admin = signed_client(app)
    manager = staff(app, Role.MANAGER, "lee")
    ops = staff(app, Role.OPERATIONS_MANAGER, "jo")
    repo = app.state.repository
    data = repo.data
    supplier = data["Suppliers"][0]["supplier_id"]
    item = dict(item_name="Rice", category_id=data["Categories"][0]["category_id"],
                unit_id=data["Units"][0]["unit_id"], preferred_supplier_id=supplier,
                storage_area="Dry storage", par_level="20")
    key = admin.post("/api/inventory", json=item).json()["item_id"]
    invoice = dict(submission_id=str(uuid4()), invoice_number="GA-102", purchase_date="2026-01-01",
                   supplier_id=supplier, lines=[dict(item_id=key, purchase_quantity=10,
                   purchase_unit="case", conversion_factor=4, unit_price=8)])
    for _ in range(2):
        assert manager.post("/api/purchases", json=invoice).is_success
    sid = manager.post("/api/counts", json=dict(submission_id=str(uuid4()), count_date="2026-01-02")).json()["id"]
    assert ops.put("/api/counts/"+sid, json={"quantities": {key: 10}}).is_success
    assert ops.post("/api/counts/"+sid+"/complete").is_success
    assert manager.post("/api/waste", json=dict(submission_id=str(uuid4()), item_id=key,
                        waste_date="2026-01-03", quantity=3, reason="Spillage")).is_success
    return admin, manager, ops, repo, key


def request_for(repo, table, qty):
    return dict(submission_id=str(uuid4()), entity_type=table,
                entity_id=repo.data[table][0][HEADERS[table][0]], quantity=qty, reason="Transcription error")


def decide(client, payload, status="Approved"):
    return client.post("/api/corrections/"+payload["submission_id"]+"/review",
                       json=dict(status=status, resolution_notes="Checked source document"))


def test_purchase_and_duplicate_approval(shop4):
    admin, manager, ops, repo, key = shop4
    original, = deepcopy(repo.data["Purchases"])
    assert original["created_by"] == repo.data["Users"][1]["user_id"]
    assert original["location_id"] == LOCATION and original["unit_snapshot"] == "lb"
    payload = request_for(repo, "Purchases", 5)
    assert manager.post("/api/corrections", json=payload).status_code == 201
    for duplicate in (payload, request_for(repo, "Purchases", 4)):
        assert manager.post("/api/corrections", json=duplicate).status_code == 409
    assert "Transcription error" in ops.get("/corrections").text
    assert "Transcription error" not in staff(manager.app, Role.MANAGER, "max").get("/corrections").text
    for client in (ops, manager):
        assert decide(client, payload).status_code == 403
        assert client.get("/audit").status_code == 403
    assert decide(admin, payload).is_success
    assert decide(admin, payload).status_code == 409
    assert repo.data["Purchases"] == [original]
    a, = repo.data[ADJUSTMENTS]
    assert a["reference_id"] == payload["submission_id"] and Decimal(a["adjustment_quantity"]) == -20
    assert a["created_by"] == repo.data["Users"][0]["user_id"]
    view, = read_view(repo, "Purchases")["Purchases"]
    assert Decimal(view["base_quantity"]) == 20 and view["total_cost"] == "40.00"
    assert "40.00" in ops.get("/reports/spending.csv?start=2026-01-01&end=2026-01-01").text
    assert "Lee Staff" in admin.get("/purchases").text
    for qty in (0, 8):
        new = request_for(repo, "Purchases", qty)
        assert manager.post("/api/corrections", json=new).is_success
        assert decide(admin, new).is_success
        assert admin.get("/purchases").is_success
        assert repo.data["Items"][0]["latest_unit_cost"] == (original["base_unit_cost"] if qty else "")
        assert Decimal(read_view(repo, "Purchases")["Purchases"][0]["total_cost"]) == 8 * qty


def test_count_waste_and_rejection(shop4):
    admin, manager, ops, repo, key = shop4
    originals = repo.read("Count_Items", "Count_Sessions", "Waste")
    session, = originals["Count_Sessions"]
    assert session["created_by"] == repo.data["Users"][1]["user_id"]
    assert session["completed_by"] == repo.data["Users"][2]["user_id"]
    assert "Jo Staff" in manager.get("/counts/"+session["session_id"]).text
    rejected = request_for(repo, "Waste", 1)
    assert ops.post("/api/corrections", json=rejected).is_success
    assert decide(admin, rejected, "Rejected").is_success
    assert decide(admin, rejected).status_code == 409
    assert not repo.data[ADJUSTMENTS]
    for table, qty in (("Count_Items", 6), ("Waste", 1)):
        payload = request_for(repo, table, qty)
        assert manager.post("/api/corrections", json=payload).is_success
        assert decide(admin, payload).is_success
    assert originals == repo.read(*originals)
    result = read_view(repo, "Count_Items", "Waste")
    assert result["Count_Items"][0]["inventory_value"] == "12.00"
    assert result["Waste"][0]["estimated_loss"] == "2.00"
    assert "Rice,6,20,14" in manager.get("/reorder.csv").text
    assert "Corrected" in manager.get("/waste").text
    assert [r["adjustment_quantity"] for r in repo.data[ADJUSTMENTS]] == ["-4", "2"]


def test_adjustments_and_new_count(shop4):
    admin, manager, ops, repo, key = shop4
    payload = dict(submission_id=str(uuid4()), item_id=key, quantity=-2, reason="Breakage")
    for client in (manager, ops):
        assert client.post("/api/adjustments", json=payload).status_code == 403
    assert admin.post("/api/adjustments", json=dict(payload, quantity=-11)).status_code == 422
    assert admin.post("/api/adjustments", json=payload).is_success
    assert admin.post("/api/adjustments", json=payload).status_code == 409
    assert "Rice,8,20,12" in manager.get("/reorder.csv").text
    assert repo.data["Count_Items"][0]["counted_quantity"] == "10"
    from datetime import date, timedelta
    sid = manager.post("/api/counts", json=dict(submission_id=str(uuid4()),
                      count_date=str(date.today()+timedelta(days=2)))).json()["id"]
    bad = dict(request_for(repo,"Count_Items",4), entity_id=sid+"/"+key)
    assert manager.post("/api/corrections", json=bad).status_code == 422
    assert manager.put("/api/counts/"+sid, json={"quantities": {key: 15}}).is_success
    assert manager.post("/api/counts/"+sid+"/complete").is_success
    assert "Rice,15,20,5" in manager.get("/reorder.csv").text


def test_suggestions_and_filters(shop4):
    admin, manager, ops, repo, key = shop4
    obj = dict(submission_id=str(uuid4()), entity_type="Configuration", details="Raise par", reason="Events")
    assert manager.post("/api/corrections", json=obj).status_code == 403
    assert ops.post("/api/corrections", json=obj).is_success
    assert decide(admin, obj).is_success
    assert not repo.data[ADJUSTMENTS]
    assert manager.post("/api/corrections", json=dict(obj, entity_type="New item",
                                                      submission_id=str(uuid4()))).is_success
    assert "Raise par" in admin.get("/corrections").text
    logs = repo.data["Audit_Log"]
    assert len([r for r in logs if r["action"] == "purchase_submitted"]) == 1
    user = repo.data["Users"][1]["user_id"]
    result = admin.get(f"/audit?role=MANAGER&entity=Purchases&action=purchase_submitted&user={user}")
    assert result.is_success and "1 event" in result.text and "GA-102" in result.text
    assert "GA-102" not in admin.get("/audit?end=2000-01-01").text
    assert admin.get("/audit?start=invalid").status_code == 422
    assert "argon2" not in admin.get("/audit").text
    assert admin.get("/audit?entity=Waste").is_success


def test_failed_write_or_missing_link(shop4, monkeypatch):
    admin, manager, ops, repo, key = shop4
    payload = request_for(repo, "Waste", 0)
    assert manager.post("/api/corrections", json=payload).is_success
    with monkeypatch.context() as patch:
        patch.setattr(repo, "save", Mock(side_effect=StorageError("timeout")))
        assert decide(admin, payload).status_code == 503
    assert repo.data[REQUESTS][0]["status"] == "Pending"
    assert decide(admin, payload).is_success
    repo.data[ADJUSTMENTS].clear()
    assert manager.get("/waste").status_code == 503


def test_operational_migration_repeat():
    repo = Mock(config=Config())
    book = repo.book
    book.title = "Test database"
    sheets = {t:[cols.copy()] for t,cols in ORIGINAL_HEADERS.items()}
    sheets["Items"].append(["item-id", "Rice", "", "unit-id"])
    sheets["Units"].append(["unit-id","Pound","lb"])
    sheets["Purchases"].append(["invoice/0","INV","2026-01-01","vendor","item-id",5])
    sheets["Waste"].append(["waste-id", "2026-01-01", "item-id",2,1,2,"Spillage","Lee"])
    old = deepcopy(sheets)
    book.worksheets.side_effect = lambda: [Mock(id=i, title=t) for i,t in enumerate(sheets)]
    book.values_batch_get.side_effect = lambda ranges, params: {"valueRanges":[
        {"values":sheets[r.strip("'")]} for r in ranges]}
    def batch(body):
        ids = dict(enumerate(sheets))
        for step in body["requests"]:
            if "addSheet" in step:
                spec = step["addSheet"]["properties"]
                ids[spec["sheetId"]] = spec["title"]
                sheets[spec["title"]] = []
                continue
            block = step["updateCells"]
            start = block["start"]
            rows = sheets[ids[start["sheetId"]]]
            while len(rows) <= start["rowIndex"]:
                rows.append([])
            row = rows[start["rowIndex"]]
            for i,cell in enumerate(block["rows"][0]["values"], start["columnIndex"]):
                while len(row) <= i:
                    row.append("")
                assert not row[i]
                row[i] = cell["userEnteredValue"]["stringValue"]
    book.batch_update.side_effect = batch
    migrate(repo)
    assert sheets == old
    migrate(repo, True)
    migrate(repo, True)
    assert book.batch_update.call_count == 1
    assert all(sheets[t][0] == cols for t,cols in HEADERS.items())
    for table, rows in old.items():
        for i,row in enumerate(rows):
            assert sheets[table][i][:len(row)] == row
    purchase = dict(zip(HEADERS["Purchases"], sheets["Purchases"][1]))
    assert purchase["location_id"] == LOCATION and purchase["unit_snapshot"] == "lb"
    assert not purchase["created_by"]


def test_catalog_history_and_redaction(shop4):
    admin, manager, ops, repo, item = shop4
    unit = repo.data["Units"][0]["unit_id"]
    assert admin.put("/api/units/"+unit, json=dict(unit_name="Pound", abbreviation="lbs")).is_success
    assert "40 lb<" in manager.get("/purchases").text
    assert "Rice (lb)" in manager.get("/counts/"+repo.data["Count_Sessions"][0]["session_id"]).text
    assert "3 lb<" in manager.get("/waste").text
    url = "/api/inventory/" + item
    assert admin.post(url+"/archive").is_success
    assert ops.post(url+"/reactivate").status_code == 403
    assert admin.post(url+"/reactivate").is_success
    assert admin.post("/api/suppliers", json=dict(supplier_name="Test vendor", notes="private-note",
                                                   email="private@example.com")).is_success
    events = repo.data["Audit_Log"]
    assert {"unit_updated","record_archived","record_reactivated","supplier_created"} <= {e["action"] for e in events}
    assert "private-note" not in str(events) and "private@example.com" not in str(events)


def test_corrections_change_movement_estimate(shop4):
    from app.services.balances import movement_estimates
    from app.services.catalog import inventory_rows
    admin, manager, ops, repo, key = shop4
    supplier = repo.data["Suppliers"][0]["supplier_id"]
    invoice = dict(submission_id=str(uuid4()), invoice_number="after", purchase_date="2026-01-04",
                   supplier_id=supplier, lines=[dict(item_id=key, purchase_quantity=5, purchase_unit="lb", unit_price=3)])
    assert manager.post("/api/purchases", json=invoice).is_success

    def estimate():
        data = read_view(repo, "Purchases", "Waste", "Items", "Count_Items", "Count_Sessions")
        rows, latest = inventory_rows(data)
        movement_estimates(data, rows, latest, "2026-01-05")
        return Decimal(rows[0]["estimated_stock"])

    assert estimate() == 12
    payload = dict(request_for(repo,"Purchases",2), entity_id=invoice["submission_id"]+"/0")
    assert manager.post("/api/corrections", json=payload).is_success
    assert decide(admin, payload).is_success
    assert estimate() == 9
    assert manager.post("/api/purchases", json=invoice).is_success
    assert estimate() == 9
    payload = request_for(repo, "Waste", 0)
    assert manager.post("/api/corrections", json=payload).is_success
    assert decide(admin, payload).is_success
    assert estimate() == 12
