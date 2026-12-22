"""Add authentication and operational schema in one Sheets batch, preserving every populated cell."""
import argparse

from app.config import Config
from app.integrations.google_sheets import call
from app.repositories.base import StorageError
from app.repositories.sheets_repository import SheetsRepository
from app.schemas.database import HEADERS, ORIGINAL_HEADERS, LOCATION, defaults


def cells(sheet, row, column, values):
    return {"updateCells": {
        "start": {"sheetId": sheet, "rowIndex": row, "columnIndex": column},
        "rows": [{"values": [{"userEnteredValue": {"stringValue": v}} for v in values]}],
        "fields": "userEnteredValue",
    }}


def migrate(repo, apply=False):
    book = repo.book
    print("Target:", book.title)
    if "longmont master file" in book.title.casefold():
        raise StorageError("Refusing to migrate the master file.")
    worksheets = {ws.title: ws for ws in call(book.worksheets)}
    sheets = {name: ws.id for name, ws in worksheets.items()}
    present = [t for t in HEADERS if t in sheets]
    blocks = call(lambda: book.values_batch_get(
        [f"'{t}'" for t in present], params={"valueRenderOption": "FORMULA"}
    ))["valueRanges"] if present else []
    records = {t: b.get("values", []) for t, b in zip(present, blocks, strict=True)}

    # Validate before building lookups. Ambiguous keys must never select an owner or a unit.
    for table, rows in records.items():
        seen = set()
        for number, row in enumerate(rows[1:], 2):
            if not any(str(cell) for cell in row):
                continue
            key = str(row[0])
            if not key.strip() or key in seen:
                raise StorageError(f"Missing or duplicate ID in {table} row {number}. No writes.")
            seen.add(key)

    def lookup(table, field):
        index = HEADERS[table].index(field)
        return {r[0]: r[index] for r in records.get(table, [])[1:] if len(r) > index}

    units = lookup("Units", "abbreviation")
    items = lookup("Items", "unit_id")
    users = lookup("Users", "user_id")
    counts = lookup("Count_Sessions", "counted_by")
    dates = lookup("Count_Sessions", "created_at")
    requests = []
    next_id = max(sheets.values(), default=0) + 1
    for table, columns in HEADERS.items():
        rows = records.get(table, [])
        header = rows[0] if rows else []
        if header != columns[:len(header)] or any(len(r) > len(header) for r in rows[1:]):
            raise StorageError(f"Unexpected header or unlabelled data in {table}. No writes.")
        if table in ORIGINAL_HEADERS and len(header) < len(ORIGINAL_HEADERS[table]):
            raise StorageError(f"Initialize the inventory database first. Check {table}.")
        if table not in sheets:
            print("Create worksheet", table)
            sheets[table] = next_id
            next_id += 1
            requests.append({"addSheet": {"properties": {"sheetId": sheets[table], "title": table}}})
        if table in worksheets:
            width = worksheets[table].col_count
            if isinstance(width, int) and width < len(columns):
                print("Extend grid columns in", table, "by", len(columns) - width)
                requests.append({"appendDimension": {"sheetId": sheets[table],
                                  "dimension": "COLUMNS", "length": len(columns) - width}})
        if header != columns:
            print("Append columns to", table, *columns[len(header):])
            requests.append(cells(sheets[table], 0, len(header), columns[len(header):]))
        if table in ORIGINAL_HEADERS and "location_id" in columns:
            start = len(requests)
            for i, row in enumerate(rows[1:], 1):
                if not row or not row[0]:
                    continue
                fields = dict(zip(columns, row))
                owner = fields.get("counted_by") or fields.get("recorded_by") or counts.get(fields.get("session_id"))
                additions = {"location_id": LOCATION, "created_by": users.get(owner, ""),
                             "unit_snapshot": units.get(items.get(fields.get("item_id")), ""),
                             "created_at": dates.get(fields.get("session_id"), "") if table == "Count_Items" else ""}
                for field, value in additions.items():
                    if field in columns and value and fields.get(field, "") == "":
                        requests.append(cells(sheets[table], i, columns.index(field), [value]))
            if len(requests) > start:
                print("Fill missing tracking cells in", table, len(requests) - start)
        if table == "Locations" and not any(r and r[0] == LOCATION for r in rows[1:]):
            print("Add LOC-001 Gaia Longmont")
            if table in worksheets:
                height = worksheets[table].row_count
                if isinstance(height, int) and height <= max(1, len(rows)):
                    requests.append({"appendDimension": {"sheetId": sheets[table],
                                      "dimension": "ROWS", "length": 1}})
            seed = defaults(repo.config)["Locations"][0]
            requests.append(cells(sheets[table], max(1, len(rows)), 0, [seed[c] for c in columns]))
    if not requests:
        print("Schema already current.")
    elif apply:
        try:
            call(lambda: book.batch_update({"requests": requests}), retry=False)
        except StorageError:
            raise StorageError("Migration outcome uncertain. Run dry-run again before retrying.") from None
        print("Migration applied.")
    else:
        print("Dry run only. Review before running with --apply.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    config = Config.load()
    if config.database_backend != "sheets":
        raise SystemExit("Migration requires DATABASE_BACKEND=sheets.")
    try:
        migrate(SheetsRepository(config), args.apply)
    except StorageError as exc:
        raise SystemExit(str(exc)) from None
