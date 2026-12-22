"""Ordered worksheet columns. The first column is always the permanent key."""
import json
from datetime import UTC, datetime
from uuid import uuid5, NAMESPACE_URL

from app.config import Config

HEADERS = {name: columns.split() for name, columns in {
    "Items": "item_id item_name category_id unit_id preferred_supplier_id storage_area par_level latest_unit_cost active created_at updated_at",
    "Purchases": "purchase_id invoice_number purchase_date supplier_id item_id purchase_quantity purchase_unit conversion_factor base_quantity total_cost base_unit_cost notes created_at",
    "Count_Sessions": "session_id count_date counted_by status notes created_at completed_at",
    "Count_Items": "count_item_id session_id item_id counted_quantity unit_cost_snapshot inventory_value notes",
    "Waste": "waste_id waste_date item_id quantity unit_cost_snapshot estimated_loss reason recorded_by notes created_at",
    "Suppliers": "supplier_id supplier_name contact_name phone email notes active",
    "Categories": "category_id category_name active",
    "Units": "unit_id unit_name abbreviation active",
    "Settings": "setting_key setting_value",
}.items()}


ORIGINAL_HEADERS = {name: list(cols) for name, cols in HEADERS.items()}
INVENTORY_TABLES = tuple(HEADERS)
for table in ("Purchases", "Count_Sessions", "Count_Items", "Waste"):
    HEADERS[table].extend(["location_id", "created_by", "updated_by", "updated_at"])
    if table != "Count_Sessions":
        HEADERS[table].append("unit_snapshot")
HEADERS["Count_Items"].append("created_at")
HEADERS["Count_Sessions"].append("completed_by")
LOCATION = "LOC-001"
HEADERS.update({name: fields.split() for name, fields in {
    "Users": "user_id username full_name email password_hash role location_id is_active must_change_password created_at updated_at created_by last_login",
    "Locations": "location_id location_name timezone is_active created_at",
    "Sessions": "session_id user_id session_token_hash created_at expires_at last_activity_at revoked_at",
    "Correction_Requests": "request_id requested_at requested_by location_id entity_type entity_id requested_changes reason status reviewed_by reviewed_at resolution_notes",
    "Inventory_Adjustments": "adjustment_id adjustment_date location_id item_id adjustment_quantity unit reason created_by created_at reference_id",
    "Audit_Log": "audit_id timestamp user_id username role location_id action entity_type entity_id previous_values new_values description request_id",
}.items()})


def defaults(config: Config):
    data = {table: [] for table in HEADERS}
    data["Locations"] = [dict(location_id=LOCATION, location_name="Gaia Longmont",
                              timezone="America/Denver", is_active="TRUE",
                              created_at=datetime.now(UTC).isoformat())]
    groups = {
        "Suppliers": "Sysco|Costco|Restaurant Depot|Other",
        "Categories": "Meat and Poultry|Seafood|Vegetables|Dairy|Frozen Food|Dry Goods|Rice and Grains|Spices and Seasonings|Sauces and Condiments|Bread and Bakery|Beverages|Packaging|Cleaning Supplies|Other",
        "Units": "Pound|Ounce|Kilogram|Gram|Gallon|Liter|Each|Case|Bag|Box|Bottle|Pack",
    }
    abbreviations = "lb oz kg g gal L ea case bag box bottle pack".split()
    for table, names in groups.items():
        key, label = HEADERS[table][:2]
        for index, name in enumerate(names.split("|")):
            row = dict.fromkeys(HEADERS[table], "")
            row.update({key: str(uuid5(NAMESPACE_URL, f"gaia/{table}/{name}")),
                        label: name, "active": "TRUE"})
            if table == "Units":
                row["abbreviation"] = abbreviations[index]
            data[table].append(row)
    settings = {
        "restaurant_name": "Gaia Masala & Burger", "location_name": config.location_name,
        "currency": config.currency, "timezone": config.timezone,
        "inventory_count_schedule": "Sunday after closing",
        "storage_areas": json.dumps(["Walk-in cooler", "Walk-in freezer", "Dry storage",
                                     "Prep area", "Kitchen", "Beverage storage", "Packaging storage"]),
    }
    data["Settings"] = [dict(setting_key=k, setting_value=v) for k, v in settings.items()]
    return data
