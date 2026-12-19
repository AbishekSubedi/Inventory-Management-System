"""Ordered worksheet columns. The first column is always the permanent key."""
import json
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


def defaults(config: Config):
    data = {table: [] for table in HEADERS}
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
