"""Offline checks for unsafe migration inputs and uncertain batch outcomes."""
from unittest.mock import Mock

import pytest
from requests import Timeout

from app.config import Config
from app.repositories.base import StorageError
from app.repositories.sheets_repository import SheetsRepository
from app.schemas.database import HEADERS, ORIGINAL_HEADERS
from scripts.migrate_rbac import migrate


def legacy_book():
    repo = SheetsRepository(Config())
    repo._book = Mock(title="Gaia test")
    rows = {t: [cols.copy()] for t, cols in ORIGINAL_HEADERS.items()}
    repo.book.worksheets.return_value = [
        Mock(title=t, id=i, col_count=len(cols), row_count=100)
        for i, (t, cols) in enumerate(ORIGINAL_HEADERS.items())]
    repo.book.values_batch_get.side_effect = lambda ranges, params: {
        "valueRanges": [{"values": rows[r.strip("'")]} for r in ranges]}
    return repo, rows


@pytest.mark.parametrize("invalid", [["existing", "duplicate"], ["", "no key"], ["  ", "spaces"]])
def test_ambiguous_legacy_ids_abort_before_writes(invalid):
    repo, rows = legacy_book()
    rows["Items"].extend([["existing", "Rice"], invalid])
    with pytest.raises(StorageError, match="ID"):
        migrate(repo, apply=True)
    repo.book.batch_update.assert_not_called()
    repo.book.values_batch_update.assert_not_called()


def test_trimmed_grid_expands_before_tracking_headers():
    repo, _ = legacy_book()
    migrate(repo)
    repo.book.batch_update.assert_not_called()
    migrate(repo, apply=True)
    requests = repo.book.batch_update.call_args.args[0]["requests"]
    for i, (table, cols) in enumerate(ORIGINAL_HEADERS.items()):
        extra = len(HEADERS[table]) - len(cols)
        if extra:
            step = {"appendDimension": {"sheetId": i, "dimension": "COLUMNS", "length": extra}}
            header = requests[requests.index(step)+1]["updateCells"]["start"]
            assert header == {"sheetId": i, "rowIndex": 0, "columnIndex": len(cols)}


@pytest.mark.parametrize("timeout", [False, True])
@pytest.mark.parametrize("complete", [False, True])
def test_batch_readback_checks_every_table_without_replaying(timeout, complete):
    repo = SheetsRepository(Config())
    repo._book = Mock()
    tables = ("Inventory_Adjustments", "Audit_Log")
    changes = {t: [dict.fromkeys(HEADERS[t], "sample")] for t in tables}

    def snapshot(saved):
        return {"valueRanges": [{"values": [HEADERS[t]] +
                ([list(changes[t][0].values())] if t in saved else [])} for t in tables]}

    repo.book.values_batch_get.side_effect = [snapshot([]), snapshot(tables if complete else tables[:1])]
    write = repo.book.values_batch_update
    if timeout:
        write.side_effect = Timeout()
    else:
        write.return_value = {"totalUpdatedRows": 1}
    if complete:
        repo.save(changes)
    else:
        with pytest.raises(StorageError):
            repo.save(changes)
    assert write.call_count == 1
    assert repo.book.values_batch_get.call_count == 2


def test_migration_lost_acknowledgement_is_not_retried():
    repo, _ = legacy_book()
    repo.book.batch_update.side_effect = Timeout()
    with pytest.raises(StorageError, match="uncertain"):
        migrate(repo, apply=True)
    repo.book.batch_update.assert_called_once()


def test_sheets_session_survives_restart_and_role_change_revokes_it(monkeypatch):
    """Exercise the real Sheets adapter across app instances using only a fake workbook."""
    from fastapi.testclient import TestClient

    from app.main import create_app
    from app.schemas.database import defaults
    from app.services.auth import bootstrap
    from conftest import PASSWORD
    from test_auth import login

    config = Config(database_backend="sheets", google_sheets_id="offline",
                    google_service_account_file="unused.json")
    book = Mock()
    state = {t: [HEADERS[t]] + [[r[c] for c in HEADERS[t]] for r in rows]
             for t, rows in defaults(config).items()}

    def read(ranges, params):
        assert params == {"valueRenderOption": "FORMULA"}
        return {"valueRanges": [{"values": state[r.strip("'")]} for r in ranges]}

    def write(body):
        assert body["valueInputOption"] == "RAW"
        for change in body["data"]:
            table, pos = change["range"].split("!A")
            rows = state[table.strip("'")]
            index = int(pos) - 1
            assert 0 < index <= len(rows)
            rows[index:index+1] = change["values"]
        return {"totalUpdatedRows": len(body["data"])}

    book.values_batch_get.side_effect = read
    book.values_batch_update.side_effect = write
    monkeypatch.setattr("app.repositories.sheets_repository.connect", lambda cfg: book)
    app = create_app(config)
    bootstrap(app.state.repository, "Offline Admin", "admin", "", PASSWORD, PASSWORD)
    admin = TestClient(app, base_url="http://localhost")
    assert login(admin).status_code == 303
    admin.headers["X-CSRF-Token"] = admin.get("/").text.split('name="csrf-token" content="')[1].split('"')[0]
    profile = dict(full_name="Test Manager", username="staff", role="MANAGER", confirmed=True)
    response = admin.post("/api/users", json=dict(profile, password=PASSWORD, confirmation=PASSWORD))
    assert response.status_code == 201
    client = TestClient(app, base_url="http://localhost")
    assert login(client, "staff").status_code == 303
    csrf = client.get("/password").text.split('name="csrf" value="')[1].split('"')[0]
    new = PASSWORD + " changed"
    assert client.post("/password", data=dict(current=PASSWORD, password=new, confirmation=new,
                                               csrf=csrf), follow_redirects=False).status_code == 303
    assert login(client, "staff", new).status_code == 303
    restarted = TestClient(create_app(config), base_url="http://localhost", cookies=client.cookies)
    assert restarted.get("/inventory").status_code == 200
    assert restarted.get("/reports").status_code == 403
    user = app.state.repository.read("Users")["Users"][1]
    edit = dict(profile, role="OPERATIONS_MANAGER", updated_at=user["updated_at"])
    assert admin.put("/api/users/"+user["user_id"], json=edit).is_success
    assert restarted.get("/api/health").status_code == 401
    assert login(restarted, "staff", new).status_code == 303
    assert restarted.get("/reports").status_code == 200
    assert PASSWORD not in str(state)
    assert client.cookies["gaia_session"] not in str(state)
    assert "role_changed" in str(state["Audit_Log"])
