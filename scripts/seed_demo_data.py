"""Add one fictional supplier to an initialized demo spreadsheet on explicit request."""
from uuid import NAMESPACE_URL, uuid5

from app.config import Config
from app.repositories.sheets_repository import SheetsRepository


def seed(repo):
    with repo.lock:
        suppliers = repo.read("Suppliers")["Suppliers"]
        key = str(uuid5(NAMESPACE_URL, "gaia/demo/supplier"))
        name = "Demo Produce Supplier"
        if any(r["supplier_id"] == key or r["supplier_name"].casefold() == name.casefold()
               for r in suppliers):
            return
        repo.save({"Suppliers": [dict(supplier_id=key, supplier_name=name, contact_name="",
                                      phone="", email="", notes="Fictional demo record", active="TRUE")]})


if __name__ == "__main__":
    config = Config.load()
    if config.database_backend != "sheets":
        raise SystemExit("Select an initialized demo spreadsheet with DATABASE_BACKEND=sheets.")
    seed(SheetsRepository(config))
    print("Demo supplier is ready.")
