from threading import RLock
from typing import Protocol

from app.schemas.database import HEADERS

Row = dict[str, str]
Tables = dict[str, list[Row]]


class StorageError(RuntimeError):
    """An operator-facing storage failure."""


class Repository(Protocol):
    lock: RLock  # Hold across a service's read/validate/write sequence.

    def read(self, *tables: str) -> Tables: ...
    def save(self, changes: Tables) -> None: ...


def validate(changes: Tables):
    for table, rows in changes.items():
        columns = HEADERS[table]
        keys = set()
        for row in rows:
            if set(row) != set(columns) or not all(isinstance(v, str) for v in row.values()):
                raise ValueError(f"Invalid columns or cell types in {table}")
            key = row[columns[0]]
            if not key.strip() or key in keys:
                raise ValueError(f"Missing or duplicate key in {table}")
            keys.add(key)


def ensure_append_only(table, rows, existing):
    if table in ("Audit_Log", "Inventory_Adjustments", "Purchases", "Waste"):
        if any(row[HEADERS[table][0]] in existing for row in rows):
            raise StorageError(f"Existing {table} entries cannot be changed.")
