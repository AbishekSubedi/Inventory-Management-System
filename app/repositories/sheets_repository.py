from threading import RLock

from app.integrations.google_sheets import call, connect
from app.repositories.base import StorageError, validate
from app.schemas.database import HEADERS


class SheetsRepository:
    def __init__(self, config):
        self.config = config
        self._book = None
        self.lock = RLock()

    @property
    def book(self):
        if self._book is None:
            self._book = connect(self.config)
        return self._book

    def _load(self, tables):
        """Keep physical row positions for writes while exposing only permanent IDs."""
        ranges = [f"'{t}'" for t in tables]
        result = call(lambda: self.book.values_batch_get(ranges, params={
            "valueRenderOption": "FORMULA"
        }))
        output = {}
        for table, block in zip(tables, result["valueRanges"], strict=True):
            columns = HEADERS[table]
            values = block.get("values", [])
            if not values or values[0] != columns:
                raise StorageError(f"Incorrect or missing header in {table}. Check the worksheet schema.")
            indexed = {}
            for number, cells in enumerate(values[1:], 2):
                if not any(str(v) for v in cells):
                    continue
                if len(cells) > len(columns) or not cells[0] or str(cells[0]) in indexed:
                    raise StorageError(f"Invalid record in {table} row {number}.")
                row = dict(zip(columns, map(str, cells + [""] * (len(columns) - len(cells)))))
                indexed[row[columns[0]]] = (number, row)
            output[table] = indexed
        return output

    def read(self, *tables):
        with self.lock:
            return {t: [row for _, row in records.values()]
                    for t, records in self._load(tables).items()} if tables else {}

    def save(self, changes):
        validate(changes)
        if not any(changes.values()):
            return
        with self.lock:
            current = self._load(changes)
            updates = []
            for table, rows in changes.items():
                columns = HEADERS[table]
                indexed = current[table]
                last = max((pos for pos, _ in indexed.values()), default=1)
                for row in rows:
                    existing = indexed.get(row[columns[0]])
                    if existing and existing[1] == row:
                        continue
                    if existing:
                        number = existing[0]
                    else:
                        last += 1
                        number = last
                    updates.append({"range": f"'{table}'!A{number}",
                                    "values": [[row[col] for col in columns]]})
            if not updates:
                return
            try:
                call(lambda: self.book.values_batch_update({
                    "valueInputOption": "RAW", "data": updates
                }), retry=False)
            except StorageError:
                observed = self._load(changes)
                if not all(observed[t].get(r[HEADERS[t][0]], (None, None))[1] == r
                           for t, rows in changes.items() for r in rows):
                    raise
