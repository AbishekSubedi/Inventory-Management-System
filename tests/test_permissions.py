"""Exercise actual role sessions and CSRF checks against isolated in-memory data."""
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.config import Config
from app.main import create_app
from app.permissions import ROLE_PERMISSIONS, Role, can
from app.schemas.database import HEADERS
from app.services.reporting import REPORTS
from conftest import PASSWORD, signed_client


def staff(app, role, username):
    repo = app.state.repository
    # Seed only the isolated test repository. Account administration comes later.
    account = dict(repo.data["Users"][0], user_id=str(uuid4()), role=role.value,
                   username=username, full_name=username.title() + " Staff")
    repo.save({"Users": [account]})
    client = TestClient(app, base_url="http://localhost")
    login = client.get("/login")
    csrf = login.text.split('name="csrf" value="')[1].split('"')[0]
    response = client.post("/login", data=dict(username=username, password=PASSWORD, csrf=csrf))
    assert response.url.path == "/" and response.status_code == 200
    client.headers["X-CSRF-Token"] = response.text.split('name="csrf-token" content="')[1].split('"')[0]
    return client


@pytest.fixture
def kitchen_roles():
    app = create_app(Config())
    admin = signed_client(app)
    data = app.state.repository.data
    result = admin.post("/api/inventory", json=dict(
        item_name="Rice", category_id=data["Categories"][0]["category_id"],
        unit_id=data["Units"][0]["unit_id"], storage_area="Dry storage", par_level="10",
        preferred_supplier_id=data["Suppliers"][0]["supplier_id"]))
    assert result.status_code == 201
    return {Role.ADMIN: admin, Role.MANAGER: staff(app, Role.MANAGER, "sam"),
            Role.OPERATIONS_MANAGER: staff(app, Role.OPERATIONS_MANAGER, "morgan")}


def test_explicit_grants():
    assert ROLE_PERMISSIONS[Role.MANAGER] < ROLE_PERMISSIONS[Role.OPERATIONS_MANAGER] < ROLE_PERMISSIONS[Role.ADMIN]
    assert not can({"role": "UNKNOWN"}, "dashboard.view")
    for permission in ("settings.manage", "users.manage", "roles.manage", "audit.view",
                       "inventory.adjust", "corrections.approve", "inventory.discontinue"):
        assert [r for r in Role if can({"role": r}, permission)] == [Role.ADMIN]
    for role in Role:
        assert can({"role": role}, "corrections.request")
        assert not can({"role": role}, "transactions.edit_final")


def test_navigation_and_direct_access(kitchen_roles):
    for role, client in kitchen_roles.items():
        admin = role == Role.ADMIN
        financial = role != Role.MANAGER
        for url in ("/", "/inventory", "/counts", "/purchases", "/waste", "/reorder", "/reorder.csv", "/password"):
            assert client.get(url).status_code == 200
        dashboard = client.get("/").text
        assert role.value.replace("_", " ").title() in dashboard
        assert "Gaia Longmont" in dashboard
        sidebar = dashboard.split('<aside class="rail">')[1].split("</aside>")[0]
        assert 'href="#settings"' in sidebar
        assert 'href="/users"' not in sidebar and 'href="/categories"' not in sidebar
        for link in ("/suppliers", "/reports"):
            assert (f'href="{link}"' in sidebar) == financial
        panel = dashboard.split('<dialog id="settings"')[1].split("</dialog>")[0]
        assert ('href="/users"' in panel) == admin
        assert 'href="/password"' in panel and 'action="/logout"' in panel
        assert '/categories' not in panel and '/units' not in panel
        assert ("Latest counted value" in dashboard) == financial
        assert ("chart-series" in dashboard) == financial
        for url in ("/categories", "/units", "/docs", "/docs/oauth2-redirect", "/redoc",
                    "/openapi.json", "/api/health"):
            assert client.get(url).status_code == (200 if admin else 403)
        suppliers = client.get("/suppliers")
        assert suppliers.status_code == (200 if financial else 403)
        assert ("Purchase spending" in suppliers.text) == financial
        assert ('id="editor"' in suppliers.text) == admin
        inventory = client.get("/inventory").text
        assert 'id="search"' in inventory and "Rice" in inventory
        for link in ("/categories", "/units"):
            assert (f'href="{link}"' in inventory) == admin
            if admin:
                page = client.get(link).text
                assert 'href="/inventory" aria-current="page"' in page
                assert f'href="{link}" aria-current="page"' in page
        assert ("Supplier contacts" in inventory) == (not financial)
        for element in ('id="editor"', 'class="edit"', 'class="archive"'):
            assert (element in inventory) == admin
        for report in REPORTS:
            for url in (f"/reports?report={report}", f"/reports/{report}.csv"):
                assert client.get(url).status_code == (200 if financial else 403)


def test_catalog_writes_denied_even_with_csrf(kitchen_roles):
    for role in (Role.MANAGER, Role.OPERATIONS_MANAGER):
        client = kitchen_roles[role]
        data = client.app.state.repository.data
        for path, table in (("inventory", "Items"), ("suppliers", "Suppliers"),
                            ("categories", "Categories"), ("units", "Units")):
            key = data[table][0][HEADERS[table][0]]
            base = "/api/" + path
            assert client.post(base, json={}).status_code == 403
            assert client.put(f"{base}/{key}", json={}).status_code == 403
            assert client.post(f"{base}/{key}/archive").status_code == 403
            assert data[table][0]["active"] == "TRUE"
        assert client.post("/api/purchases", json={"role": "ADMIN"}).status_code == 422


def test_draft_ownership_and_completion(kitchen_roles):
    admin = kitchen_roles[Role.ADMIN]
    manager = kitchen_roles[Role.MANAGER]
    operations = kitchen_roles[Role.OPERATIONS_MANAGER]
    other = staff(admin.app, Role.MANAGER, "lee")
    data = admin.app.state.repository.data
    item = data["Items"][0]["item_id"]
    payload = dict(submission_id=str(uuid4()), count_date="2026-11-12",
                   counted_by=data["Users"][0]["user_id"])
    key = manager.post("/api/counts", json=payload).json()["id"]
    assert data["Count_Sessions"][0]["counted_by"] == data["Users"][1]["user_id"]
    page = f"/counts/{key}"
    url = "/api" + page
    assert "Sam Staff" in other.get(page).text
    assert "Save draft" not in other.get(page).text
    assert "Complete count" not in other.get(page + "?review=true").text
    assert other.put(url, json={"quantities": {item: 1}}).status_code == 403
    for client in (manager, operations, admin):
        assert "Save draft" in client.get(page).text
        assert client.put(url, json={"quantities": {item: 0}}).is_success
    assert other.post(url + "/complete").status_code == 403
    assert manager.post(url + "/complete").is_success
    assert "Inventory value" not in manager.get(page).text
    assert "Inventory value" in operations.get(page).text
    assert "Sam Staff" in operations.get("/reports/valuation.csv?start=2026-11-12&end=2026-11-12").text
    for client in kitchen_roles.values():
        assert client.put(url, json={"quantities": {item: 5}}).status_code == 422
    assert data["Count_Items"][0]["counted_quantity"] == "0"
    legacy = dict(data["Count_Sessions"][0], session_id="old", counted_by="Sam Staff", status="Draft")
    admin.app.state.repository.save({"Count_Sessions": [legacy]})
    assert manager.put("/api/counts/old", json={"quantities": {}}).status_code == 403
    assert operations.put("/api/counts/old", json={"quantities": {}}).is_success


def test_operational_prices_and_restricted_totals(kitchen_roles):
    manager = kitchen_roles[Role.MANAGER]
    operations = kitchen_roles[Role.OPERATIONS_MANAGER]
    data = manager.app.state.repository.data
    key = data["Items"][0]["item_id"]
    for client in (manager, operations):
        invoice = dict(submission_id=str(uuid4()), invoice_number="delivery", purchase_date="2026-11-01",
                       supplier_id=data["Suppliers"][0]["supplier_id"], lines=[dict(
                           item_id=key, purchase_quantity=2, purchase_unit="lb", unit_price="4.56")])
        assert client.post("/api/purchases", json=invoice).is_success
        entry = dict(submission_id=str(uuid4()), item_id=key, quantity=3, reason="Spillage",
                     recorded_by="fake", waste_date="2026-11-02")
        assert client.post("/api/waste", json=entry).is_success
    assert data["Waste"][0]["recorded_by"] == data["Users"][1]["user_id"]
    for client in (manager, operations):
        purchases = client.get("/purchases").text
        assert "9.12" in purchases
        assert ("Total spending" in purchases) == (client is operations)
        waste = client.get("/waste").text
        assert "Sam Staff" in waste and "fake" not in waste
        for fragment in ("13.68", "Waste cost by", "Estimated loss"):
            assert (fragment in waste) == (client is operations)


def test_role_and_location_changes(kitchen_roles):
    manager = kitchen_roles[Role.MANAGER]
    data = manager.app.state.repository.data
    data["Users"][1]["role"] = "ADMIN"
    assert manager.get("/api/health").status_code == 401
    assert data["Sessions"][1]["revoked_at"]
    data["Users"][2]["location_id"] = "LOC-002"
    assert kitchen_roles[Role.OPERATIONS_MANAGER].get("/api/health").status_code == 401
