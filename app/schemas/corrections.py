from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from app.schemas.catalog import Input, Name, Quantity


class Correction(Input):
    submission_id: UUID
    entity_type: Literal["Purchases", "Waste", "Count_Items"]
    entity_id: Name
    quantity: Quantity
    reason: Name


class Suggestion(Input):
    submission_id: UUID
    entity_type: Literal["New item", "Configuration"]
    details: Name
    reason: Name


class Decision(Input):
    status: Literal["Approved", "Rejected"]
    resolution_notes: Name


class Adjustment(Input):
    submission_id: UUID
    item_id: Name
    quantity: Annotated[Decimal, Field(max_digits=14, decimal_places=6)]
    reason: Name
