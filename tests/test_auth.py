from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app.config import Config
from app.main import create_app
from app.repositories.base import StorageError
from app.schemas.database import HEADERS, INVENTORY_TABLES, defaults
from app.services import auth
from conftest import PASSWORD, signed_client
from scripts.migrate_rbac import migrate


def login(client, username="admin", password=PASSWORD):
    token = client.get("/login").text.split('name="csrf" value="')[1].split('"')[0]
    return client.post("/login", data=dict(username=username, password=password, csrf=token),
                       follow_redirects=False)


def test_anonymous_and_csrf():
    app = create_app(Config())
    anon = TestClient(app, base_url="http://localhost")
    for path in ["/", "/docs", "/openapi.json", "/reports/valuation.csv", "/counts", "/reorder.csv"]:
        assert anon.get(path, follow_redirects=False).headers["location"] == "/login"
    assert anon.get("/api/health").status_code == 401
    assert anon.post("/api/inventory", json={}).status_code == 401
    assert anon.post("/login", data={"username": "admin"}).status_code == 403
    client = signed_client(app)
    del client.headers["X-CSRF-Token"]
    assert client.post("/api/inventory", json={}).status_code == 403
    assert client.post("/logout").status_code == 403
    assert client.get("/api/health").is_success


def test_login_storage_audit_and_logout():
    app = create_app(Config())
    repo = app.state.repository
    auth.bootstrap(repo, "Owner", "Admin", "", PASSWORD, PASSWORD)
    client = TestClient(app, base_url="https://localhost")
    a = login(client, "unknown")
    b = login(client, password="wrong")
    assert a.status_code == b.status_code == 401 and a.text == b.text
    response = login(client, "ADMIN")
    assert response.status_code == 303
    assert all(flag in response.headers["set-cookie"] for flag in ("HttpOnly", "SameSite=lax", "Secure"))
    token = client.cookies["gaia_session"]
    assert repo.data["Sessions"][0]["session_token_hash"] == auth.digest(token, "ADMIN")
    encoded = repo.data["Users"][0]["password_hash"]
    assert encoded.startswith("$argon2id$") and auth.matches(encoded, PASSWORD)
    page = client.get("/")
    assert encoded not in page.text and token not in page.text
    csrf = page.text.split('name="csrf-token" content="')[1].split('"')[0]
    assert client.post("/logout", data={"csrf": csrf}, follow_redirects=False).status_code == 303
    assert auth.resolve(repo, token) is None
    assert [r["action"] for r in repo.data["Audit_Log"]] == [
        "administrator_created", "login_failed", "login_failed", "login_success", "logout"]
    assert encoded not in str(repo.data["Audit_Log"])
    assert PASSWORD not in str(repo.data) and token not in str(repo.data)


@pytest.mark.parametrize("condition", ["expired", "inactive", "demoted", "revoked"])
def test_invalid_session(condition):
    app = create_app(Config())
    client = signed_client(app)
    data = app.state.repository.data
    session = data["Sessions"][0]
    if condition == "expired":
        session["expires_at"] = "2000-01-01T00:00:00+00:00"
    elif condition == "inactive":
        data["Users"][0]["is_active"] = "FALSE"
    elif condition == "demoted":
        data["Users"][0]["role"] = "MANAGER"
    else:
        session["revoked_at"] = session["created_at"]
    assert client.get("/api/health").status_code == 401
    assert session["revoked_at"] or data["Sessions"][0]["revoked_at"]
    if condition == "inactive":
        assert login(client).status_code == 401


def test_change_revokes_every_session():
    app = create_app(Config())
    client = signed_client(app)
    other = TestClient(app, base_url="http://localhost")
    assert login(other).status_code == 303
    assert other.cookies["gaia_session"] != client.cookies["gaia_session"]
    app.state.repository.data["Users"][0]["must_change_password"] = "TRUE"
    assert client.get("/api/health").status_code == 403
    assert client.get("/").url.path == "/password"
    new = PASSWORD + "changed"
    result = client.post("/password", data=dict(csrf=client.headers["X-CSRF-Token"],
                         current=PASSWORD, password=new, confirmation=new))
    assert result.url.path == "/login"
    assert other.get("/api/health").status_code == 401
    assert login(client).status_code == 401
    assert login(client, password=new).status_code == 303


def test_bootstrap_and_limit():
    app = create_app(Config())
    repo = app.state.repository
    for p, confirm in [("short", "short"), (PASSWORD, "other")]:
        with pytest.raises(ValueError):
            auth.bootstrap(repo, "Owner", "admin", "", p, confirm)
    signed_client(app)
    with pytest.raises(ValueError, match="already"):
        auth.bootstrap(repo, "Owner", "admin", "", PASSWORD, PASSWORD)
    anon = TestClient(app, base_url="http://localhost")
    for _ in range(9):
        assert app.state.limit.allow()
    assert login(anon).status_code == 429


def test_migration_preview_apply_and_repeat():
    repo = Mock(config=Config())
    book = repo.book
    book.title = "Offline test"
    tables = {t: [HEADERS[t]] for t in INVENTORY_TABLES}
    tables["Items"].append(["original-item"])
    tables["Users"] = [HEADERS["Users"][:3]]
    book.worksheets.side_effect = lambda: [Mock(title=t, id=i) for i, t in enumerate(tables)]
    book.values_batch_get.side_effect = lambda ranges, params: {
        "valueRanges": [{"values": tables[r.strip("'")]} for r in ranges]}
    migrate(repo)
    book.batch_update.assert_not_called()
    migrate(repo, True)
    requests = book.batch_update.call_args.args[0]["requests"]
    writes = [q["updateCells"] for q in requests if "updateCells" in q]
    assert all(w["start"]["sheetId"] >= len(INVENTORY_TABLES) for w in writes)
    assert writes[0]["start"]["columnIndex"] == 3
    seed, = [w for w in writes if w["start"]["rowIndex"] == 1]
    assert seed["rows"][0]["values"][0]["userEnteredValue"]["stringValue"] == "LOC-001"
    tables.update({t: [cols] for t, cols in HEADERS.items() if t not in INVENTORY_TABLES})
    tables["Locations"].append(list(defaults(Config())["Locations"][0].values()))
    migrate(repo, True)
    assert book.batch_update.call_count == 1
    tables["Sessions"] = [["unexpected"]]
    with pytest.raises(StorageError):
        migrate(repo, True)
    book.title = "Longmont Master File"
    with pytest.raises(StorageError):
        migrate(repo, True)
    assert book.batch_update.call_count == 1


def test_cli_memory_bootstrap(monkeypatch, capsys):
    from scripts import create_admin
    answers = iter(["Test Owner", "test.owner", "test@example.com"])
    hidden = Mock(return_value=PASSWORD)
    serve = Mock()
    monkeypatch.setattr("sys.argv", ["create_admin"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    monkeypatch.setattr(create_admin, "getpass", hidden)
    monkeypatch.setattr(create_admin.Config, "load", lambda: Config())
    monkeypatch.setattr(create_admin.uvicorn, "run", serve)
    create_admin.main()
    assert PASSWORD not in capsys.readouterr().out
    assert hidden.call_count == 2 and serve.call_args.kwargs["host"] == "127.0.0.1"
    repo = serve.call_args.args[0].state.repository
    assert repo.data["Users"][0]["username"] == "test.owner"
    entry = repo.read("Audit_Log")["Audit_Log"][0]
    with pytest.raises(StorageError):
        repo.save({"Audit_Log": [dict(entry, action="overwrite")]})
