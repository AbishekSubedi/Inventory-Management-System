from datetime import date
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Name = Annotated[str, StringConstraints(min_length=1, max_length=200)]
Quantity = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=6)]
Positive = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=6)]


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class Category(Input):
    category_name: Name


class Unit(Input):
    unit_name: Name
    abbreviation: Name


class Supplier(Input):
    supplier_name: Name
    contact_name: str = ""
    phone: str = ""
    email: str = ""
    notes: str = ""


class Item(Input):
    item_name: Name
    category_id: Name
    unit_id: Name
    preferred_supplier_id: Name
    storage_area: Name
    par_level: Quantity


class Line(Input):
    item_id: Name
    purchase_quantity: Positive
    purchase_unit: Name
    conversion_factor: Positive
    total_cost: Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]
    notes: str = ""


class Invoice(Input):
    submission_id: UUID
    invoice_number: Name
    purchase_date: date
    supplier_id: Name
    lines: list[Line] = Field(min_length=1, max_length=100)
