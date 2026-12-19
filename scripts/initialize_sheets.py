"""Provision missing schema and reference records without replacing existing cells."""
from app.config import Config
from app.integrations.google_sheets import call
from app.repositories.base import StorageError
from app.repositories.sheets_repository import SheetsRepository
from app.schemas.database import HEADERS, defaults


def initialize(repo):
    with repo.lock:
        book = repo.book
        sheets = {ws.title: ws.id for ws in call(book.worksheets)}
        present = [t for t in HEADERS if t in sheets]
        blocks = call(lambda: book.values_batch_get(
            [f"'{t}'" for t in present], params={"valueRenderOption": "FORMULA"}
        ))["valueRanges"] if present else []
        empty = set()
        for table, block in zip(present, blocks, strict=True):
            values = block.get("values", [])
            if not values:
                empty.add(table)
            elif values[0] != HEADERS[table]:
                raise StorageError(f"Unexpected header in {table}. Existing data preserved.")
        requests = []
        next_id = max(sheets.values(), default=0) + 1
        for table, columns in HEADERS.items():
            if table not in sheets:
                sheets[table] = next_id
                next_id += 1
                requests.append({"addSheet": {"properties": {"sheetId": sheets[table], "title": table}}})
                empty.add(table)
            if table in empty:
                requests.append({"updateCells": {
                    "start": {"sheetId": sheets[table], "rowIndex": 0, "columnIndex": 0},
                    "rows": [{"values": [{"userEnteredValue": {"stringValue": col}} for col in columns]}],
                    "fields": "userEnteredValue",
                }})
        if requests:
            call(lambda: book.batch_update({"requests": requests}), retry=False)
        changes = {}
        for table, rows in defaults(repo.config).items():
            if rows:
                changes[table] = rows
        existing = repo.read(*changes)
        for table, rows in changes.items():
            key, label = HEADERS[table][:2]
            ids = {r[key] for r in existing[table]}
            names = {r[label].strip().casefold() for r in existing[table]}
            changes[table] = [r for r in rows if r[key] not in ids and
                              (table == "Settings" or r[label].casefold() not in names)]
        repo.save(changes)


if __name__ == "__main__":
    config = Config.load()
    if config.database_backend != "sheets":
        raise SystemExit("Set DATABASE_BACKEND=sheets before initializing.")
    try:
        initialize(SheetsRepository(config))
    except StorageError as exc:
        raise SystemExit(str(exc)) from exc
    print("Worksheets and reference records are ready.")
