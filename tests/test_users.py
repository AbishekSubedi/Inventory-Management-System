from unittest.mock import Mock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.config import Config
from app.main import create_app
from app.permissions import Role
from app.repositories.sheets_repository import SheetsRepository
from app.schemas.database import HEADERS
from app.services import auth
from conftest import PASSWORD, signed_client
from test_auth import login
from test_permissions import staff

TEMP = "temporary kitchen access 790"
NEW = "replacement kitchen access 279"
PROFILE = dict(username="Taylor", full_name="Taylor Cook", email="Taylor@example.com", role="MANAGER")
CREATE = dict(**PROFILE, password=TEMP, confirmation=TEMP, confirmed=True)


@pytest.fixture
def admin():
    return signed_client(create_app(Config()))


def account(client, index=1):
    return client.app.state.repository.read("Users")["Users"][index]


def change(client, user, action, **fields):
    payload = dict(confirmed=True, updated_at=user["updated_at"]) | fields
    url = "/api/users/" + user["user_id"]
    if action == "edit":
        return client.put(url, json=payload)
    return client.post(url + "/" + action, json=payload)


def test_create_and_first_sign_in(admin):
    response = admin.post("/api/users", json=CREATE)
    assert response.status_code == 201
    row = account(admin)
    assert str(UUID(response.json()["user_id"])) == row["user_id"]
    assert row["created_by"] == account(admin, 0)["user_id"]
    assert row["username"] == "taylor" and row["email"] == "taylor@example.com"
    assert row["location_id"] == "LOC-001" and row["must_change_password"] == "TRUE"
    assert auth.matches(row["password_hash"], TEMP)
    page = admin.get("/users")
    assert "Taylor Cook" in page.text and "Password change required" in page.text
    for secret in (TEMP, row["password_hash"], "password_hash"):
        assert secret not in page.text + response.text
    client = TestClient(admin.app, base_url="http://localhost")
    assert login(client, "taylor", TEMP).status_code == 303
    assert client.get("/api/health").status_code == 403
    password = client.get("/inventory")
    assert password.url.path == "/password"
    csrf = password.text.split('name="csrf" value="')[1].split('"')[0]
    result = client.post("/password", data=dict(csrf=csrf, current=TEMP, password=NEW, confirmation=NEW))
    assert result.url.path == "/login" and account(admin)["must_change_password"] == "FALSE"
    assert login(client, "taylor", TEMP).status_code == 401
    assert login(client, "taylor", NEW).status_code == 303
    assert client.get("/inventory").is_success


def test_uniqueness_validation_confirmation_and_csrf(admin):
    assert admin.post("/api/users", json=CREATE).is_success
    for patch in (dict(username=" TAYLOR ", email=""), dict(email="TAYLOR@EXAMPLE.COM", username="new"),
                  dict(username="admin", email=""), dict(confirmed=False), dict(role="ROOT"),
                  dict(created_by="other"), dict(location_id="LOC-002"), dict(email="invalid"),
                  dict(password="short", confirmation="short"), dict(confirmation="different")):
        candidate = dict(CREATE, username="worker", email="") | patch
        response = admin.post("/api/users", json=candidate)
        assert response.status_code == 422 and TEMP not in response.text
    assert admin.post("/api/users", json=dict(CREATE, username="worker", email="")).is_success
    assert change(admin, account(admin, 2), "edit", **PROFILE).status_code == 422
    assert change(admin, account(admin), "status", active=False, confirmed=False).status_code == 422
    assert admin.post("/api/users", json=CREATE, headers={"X-CSRF-Token": "bad"}).status_code == 403
    assert account(admin)["is_active"] == "TRUE"


def test_edit_revoke_role_and_audit(admin):
    client = staff(admin.app, Role.MANAGER, "taylor")
    original = account(admin)
    assert change(admin, original, "edit", **PROFILE).is_success
    assert client.get("/").is_success and account(admin)["full_name"] == PROFILE["full_name"]
    assert change(admin, original, "status", active=False).status_code == 409
    second = TestClient(admin.app, base_url="http://localhost")
    assert login(second, "taylor").status_code == 303
    assert change(admin, account(admin), "edit", **dict(PROFILE, role="OPERATIONS_MANAGER")).is_success
    assert account(admin)["user_id"] == original["user_id"]
    for browser in (client, second):
        assert browser.get("/api/health").status_code == 401
    assert login(client, "taylor").status_code == 303
    assert client.get("/reports").is_success
    assert change(admin, account(admin), "revoke").is_success
    assert client.get("/api/health").status_code == 401
    logs = admin.app.state.repository.data["Audit_Log"]
    event, = [r for r in logs if r["action"] == "role_changed"]
    assert event["user_id"] == account(admin, 0)["user_id"]
    assert event["entity_id"] == original["user_id"]
    assert "MANAGER" in event["previous_values"] and "OPERATIONS_MANAGER" in event["new_values"]
    assert logs[-1]["action"] == "sessions_revoked"


def test_reset_then_deactivate_reactivate(admin):
    client = staff(admin.app, Role.MANAGER, "taylor")
    old = account(admin)
    assert change(admin, old, "reset", password=TEMP, confirmation=TEMP).is_success
    assert client.get("/api/health").status_code == 401
    assert login(client, "taylor", PASSWORD).status_code == 401
    assert login(client, "taylor", TEMP).status_code == 303
    assert client.get("/").url.path == "/password"
    assert change(admin, account(admin), "status", active=False).is_success
    assert client.get("/api/health").status_code == 401
    assert login(client, "taylor", TEMP).status_code == 401
    assert change(admin, account(admin), "status", active=True).is_success
    assert login(client, "taylor", TEMP).status_code == 303
    assert account(admin)["user_id"] == old["user_id"]
    logs = admin.app.state.repository.data["Audit_Log"]
    assert {"password_reset", "user_activated", "user_deactivated"} <= {r["action"] for r in logs}
    for secret in (TEMP, PASSWORD, old["password_hash"], account(admin)["password_hash"],
                   client.cookies["gaia_session"]):
        assert secret not in str(logs)


def test_last_admin_and_self_actions(admin):
    owner = account(admin, 0)
    assert change(admin, owner, "status", active=False).status_code == 409
    assert change(admin, owner, "edit", **PROFILE).status_code == 409
    assert change(admin, owner, "reset", password=TEMP, confirmation=TEMP).status_code == 422
    assert account(admin, 0) == owner
    second = staff(admin.app, Role.ADMIN, "backup")
    assert change(admin, account(admin), "status", active=False).is_success
    assert change(admin, owner, "edit", **PROFILE).status_code == 409
    assert change(admin, account(admin), "status", active=True).is_success
    assert change(admin, owner, "edit", **PROFILE).json()["sign_out"]
    assert admin.get("/api/health").status_code == 401
    assert login(second, "backup").status_code == 303
    assert change(second, account(second), "status", active=False).status_code == 403
    second.headers["X-CSRF-Token"] = second.get("/").text.split('name="csrf-token" content="')[1].split('"')[0]
    assert change(second, account(second), "status", active=False).status_code == 409


@pytest.mark.parametrize("role", [Role.MANAGER, Role.OPERATIONS_MANAGER])
def test_admin_routes_forbidden(admin, role):
    client = staff(admin.app, role, "taylor")
    assert "User Management" not in client.get("/").text
    assert client.get("/users").status_code == 403
    assert client.post("/api/users", json=CREATE).status_code == 403
    for action in ("edit", "status", "reset", "revoke"):
        assert change(client, account(admin), action).status_code == 403
    anon = TestClient(admin.app, base_url="http://localhost")
    assert anon.post("/api/users", json=CREATE).status_code == 401


def test_sheets_role_change_single_batch(admin):
    staff(admin.app, Role.MANAGER, "taylor")
    data = admin.app.state.repository.data
    repo = SheetsRepository(Config())
    repo._book = Mock()
    def read(ranges, params):
        blocks = []
        for address in ranges:
            table = address.strip("'")
            cols = HEADERS[table]
            blocks.append({"values": [cols] + [[row[c] for c in cols] for row in data[table]]})
        return {"valueRanges": blocks}
    repo.book.values_batch_get.side_effect = read
    admin.app.state.repository = repo
    assert change(admin, data["Users"][1], "edit", **dict(PROFILE, role="ADMIN")).is_success
    repo.book.values_batch_update.assert_called_once()
    batch = repo.book.values_batch_update.call_args.args[0]
    assert batch["valueInputOption"] == "RAW"
    assert {r["range"].split("!")[0] for r in batch["data"]} == {"'Users'", "'Sessions'", "'Audit_Log'"}
