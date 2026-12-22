from copy import deepcopy
from threading import RLock

from app.repositories.base import Tables, ensure_append_only, validate
from app.schemas.database import HEADERS, defaults


class MemoryRepository:
    def __init__(self, config):
        self.lock = RLock()
        self.data = defaults(config)

    def read(self, *tables):
        with self.lock:
            return {t: deepcopy(self.data[t]) for t in tables}

    def save(self, changes: Tables):
        validate(changes)
        with self.lock:
            for table, rows in changes.items():
                ensure_append_only(table, rows, {row[HEADERS[table][0]] for row in self.data[table]})
            for table, rows in changes.items():
                key = HEADERS[table][0]
                indexed = {row[key]: row for row in self.data[table]}
                indexed.update({row[key]: row.copy() for row in rows})
                self.data[table] = list(indexed.values())
