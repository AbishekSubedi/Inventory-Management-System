from datetime import date
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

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
    par_level: Quantity | None = None


class Line(Input):
    item_id: Name
    purchase_quantity: Positive
    purchase_unit: Name
    received_quantity: Positive | None = None
    conversion_factor: Positive | None = None
    unit_price: Quantity | None = None
    total_cost: Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)] | None = None
    notes: str = ""


    @model_validator(mode="after")
    def validate_inputs(self):
        if self.received_quantity is not None and self.conversion_factor is not None:
            raise ValueError("Provide at most one conversion method.")
        if (self.unit_price is None) == (self.total_cost is None):
            raise ValueError("Specify either a purchase unit price or a line cost.")
        return self


class Invoice(Input):
    submission_id: UUID
    invoice_number: Name
    purchase_date: date
    supplier_id: Name
    lines: list[Line] = Field(min_length=1, max_length=100)
