"""Inventory every registered HTTP method and exercise it with real session cookies."""
import pytest
from fastapi.testclient import TestClient

from app.config import Config
from app.main import create_app
from app.permissions import Role
from conftest import signed_client
from test_permissions import staff

PUBLIC = {"GET /login", "POST /login"}
COMMON = {
    "GET /", "GET /password", "POST /password", "POST /logout", "GET /inventory",
    "GET /purchases", "POST /api/purchases", "GET /counts", "GET /counts/{key}",
    "POST /api/counts", "PUT /api/counts/{key}", "POST /api/counts/{key}/complete",
    "GET /waste", "POST /api/waste", "GET /reorder", "GET /reorder.csv",
    "GET /corrections", "POST /api/corrections",
}
OVERSIGHT = {"GET /reports", "GET /reports/{report}.csv", "GET /suppliers"}
ADMIN = {
    "GET /categories", "GET /units", "GET /api/health", "GET /audit", "GET /users",
    "POST /api/users", "PUT /api/users/{key}", "POST /api/users/{key}/reset",
    "POST /api/users/{key}/status", "POST /api/users/{key}/revoke",
    "POST /api/adjustments", "POST /api/corrections/{key}/review",
}
for path in ("/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"):
    ADMIN.update(("GET " + path, "HEAD " + path))
for table in ("inventory", "units", "categories", "suppliers"):
    ADMIN.update({f"POST /api/{table}", f"PUT /api/{table}/{{key}}",
                  f"POST /api/{table}/{{key}}/archive", f"POST /api/{table}/{{key}}/reactivate"})
PROTECTED = COMMON | OVERSIGHT | ADMIN


def registered(routes):
    for route in routes:
        if hasattr(route, "original_router"):
            yield from registered(route.original_router.routes)
        elif route.path != "/static":
            for method in route.methods:
                yield f"{method} {route.path}"


def test_route_inventory_and_anonymous_boundary():
    app = create_app(Config())
    inventory = list(registered(app.routes))
    assert len(inventory) == len(set(inventory))
    assert set(inventory) == PUBLIC | PROTECTED
    client = TestClient(app, base_url="http://localhost", follow_redirects=False)
    assert client.get("/login").status_code == 200
    assert client.post("/login").status_code == 403
    assert client.get("/static/css/forms.css").status_code == 200
    for spec in sorted(PROTECTED):
        method, path = spec.split()
        response = client.request(method, path.format(key="test", report="valuation"))
        if method == "GET" and not path.startswith("/api/"):
            assert response.status_code == 303 and response.headers["location"] == "/login", spec
        else:
            assert response.status_code == 401, spec


@pytest.mark.parametrize("role", list(Role))
def test_every_protected_method(role):
    app = create_app(Config())
    admin = signed_client(app)
    client = admin if role == Role.ADMIN else staff(app, role, "review")
    allowed = COMMON.copy()
    if role in (Role.ADMIN, Role.OPERATIONS_MANAGER):
        allowed |= OVERSIGHT
    if role == Role.ADMIN:
        allowed |= ADMIN
    data = app.state.repository.data
    item = admin.post("/api/inventory", json=dict(
        item_name="Flour", category_id=data["Categories"][0]["category_id"],
        unit_id=data["Units"][0]["unit_id"], storage_area="Dry storage",
        preferred_supplier_id=data["Suppliers"][0]["supplier_id"])).json()["item_id"]
    sid = client.post("/api/counts", json=dict(submission_id="b8dacc30-bb98-48b8-923f-7b52c355f223",
                                             count_date="2026-01-01")).json()["id"]
    csrf = client.headers["X-CSRF-Token"]
    for spec in sorted(PROTECTED - {"POST /logout", "POST /password"}):
        method, path = spec.split()
        url = path.format(key=sid if "counts/" in path else "missing", report="valuation")
        if method in ("GET", "HEAD"):
            result = client.request(method, url, follow_redirects=False)
            assert result.status_code == (200 if spec in allowed else 403), spec
            assert result.headers["cache-control"] == "no-store", spec
        else:
            assert client.request(method, url, headers={"X-CSRF-Token": ""}, json={}).status_code == 403, spec
            # Empty bodies reach normal validation only with the grant. Dedicated
            # workflow tests exercise successful writes against real test records.
            result = client.request(method, url, json={})
            assert result.status_code == (422 if spec in allowed else 403), spec
    assert client.put("/api/counts/"+sid, json={"quantities": {item: 2}}).is_success
    assert client.post("/api/counts/"+sid+"/complete").is_success
    assert client.post("/password").status_code == 403
    assert client.post("/password", data={"csrf": csrf}).status_code == 422
    assert client.post("/logout").status_code == 403
    assert client.post("/logout", data={"csrf": csrf}, follow_redirects=False).status_code == 303
    assert client.get("/api/health").status_code == 401


def test_browser_headers_and_malformed_auth_form():
    client = signed_client(create_app(Config()))
    for url in ("/", "/users", "/password", "/audit", "/corrections"):
        headers = client.get(url).headers
        assert "frame-ancestors 'none'" in headers["content-security-policy"]
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["referrer-policy"] == "no-referrer"
    assert client.post("/password", files={"unexpected": ("file", b"test")}).status_code == 400
    assert client.get("/api/health").status_code == 200
