from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from requests import Timeout

from app.config import Config
from app.main import create_app
from app.repositories.base import StorageError
from app.repositories.memory_repository import MemoryRepository
from app.repositories.sheets_repository import SheetsRepository
from app.schemas.database import HEADERS
from scripts.initialize_sheets import initialize


def test_memory_isolated_reads_and_atomic_validation():
    repo = MemoryRepository(Config())
    row = repo.read("Suppliers")["Suppliers"][0]
    row["supplier_name"] = "Edited"
    with pytest.raises(ValueError):
        repo.save({"Suppliers": [row], "Items": [{}]})
    assert repo.read("Suppliers")["Suppliers"][0]["supplier_name"] == "Sysco"
    repo.save({"Suppliers": [row]})
    repo.save({"Suppliers": [row]})
    assert len(repo.read("Suppliers")["Suppliers"]) == 4
    assert repo.read("Suppliers")["Suppliers"][0] == row


def test_routes():
    client = TestClient(create_app(Config()), base_url="http://localhost")
    page = client.get("/")
    assert page.status_code == 200
    assert "Longmont" in page.text and "No completed physical count" in page.text
    assert client.get("/api/health").json() == {"backend": "memory", "status": "ready"}
    assert client.get("/static/css/layout.css").is_success
    assert client.get("/docs").is_success
    assert client.get("/", headers={"Host": "external.example"}).status_code == 400


def sheet_repo():
    repo = SheetsRepository(Config())
    repo._book = Mock()
    return repo


def test_raw_write_with_lost_acknowledgment():
    repo = sheet_repo()
    header = HEADERS["Settings"]
    cells = ["label", "=literal"]
    repo.book.values_batch_get.side_effect = [
        {"valueRanges": [{"values": [header]}]},
        {"valueRanges": [{"values": [header, cells]}]},
    ]
    repo.book.values_batch_update.side_effect = Timeout()
    repo.save({"Settings": [dict(zip(header, cells))]})
    repo.book.values_batch_update.assert_called_once_with({
        "valueInputOption": "RAW", "data": [{"range": "'Settings'!A2", "values": [cells]}]
    })


def test_bad_header_leaves_existing_book_untouched():
    repo = sheet_repo()
    repo.book.worksheets.return_value = [Mock(title="Items", id=1)]
    repo.book.values_batch_get.return_value = {"valueRanges": [{"values": [["unexpected"]]}]}
    with pytest.raises(StorageError, match="header"):
        initialize(repo)
    repo.book.batch_update.assert_not_called()
    repo.book.values_batch_update.assert_not_called()


def test_initializer_preserves_existing_reference_values():
    repo = sheet_repo()
    seeded = MemoryRepository(Config())
    seeded.data["Settings"][0]["setting_value"] = "Custom restaurant"
    repo.book.worksheets.return_value = [Mock(title=t, id=i) for i, t in enumerate(HEADERS)]
    def fetch(ranges, params):
        blocks = []
        for address in ranges:
            table = address.split("'")[1]
            columns = HEADERS[table]
            blocks.append({"values": [columns] + [[r[c] for c in columns] for r in seeded.data[table]]})
        return {"valueRanges": blocks}
    repo.book.values_batch_get.side_effect = fetch
    initialize(repo)
    repo.book.batch_update.assert_not_called()
    repo.book.values_batch_update.assert_not_called()


def test_initialize_blank_book():
    repo = sheet_repo()
    repo.book.worksheets.return_value = []
    repo.book.values_batch_get.side_effect = lambda ranges, params: {
        "valueRanges": [{"values": [HEADERS[address.split("'")[1]]]} for address in ranges]}
    initialize(repo)
    requests = repo.book.batch_update.call_args.args[0]["requests"]
    assert [r["addSheet"]["properties"]["title"] for r in requests if "addSheet" in r] == list(HEADERS)
    assert sum("updateCells" in r for r in requests) == 9
    assert len(repo.book.values_batch_update.call_args.args[0]["data"]) == 36
