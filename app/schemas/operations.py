from datetime import date
from enum import StrEnum
from uuid import UUID

from app.schemas.catalog import Input, Name, Quantity


class StartCount(Input):
    submission_id: UUID
    count_date: date
    counted_by: Name | None = None
    notes: str = ""


class CountDraft(Input):
    quantities: dict[str, Quantity | None]


class Reason(StrEnum):
    SPOILAGE = "Spoilage"
    EXPIRED = "Expired product"
    OVER_PREPARATION = "Over-preparation"
    SPILLAGE = "Spillage"
    MISTAKE = "Cooking mistake"
    DAMAGED = "Damaged product"
    OTHER = "Other"


class WasteEntry(Input):
    submission_id: UUID
    waste_date: date
    item_id: Name
    quantity: Quantity
    reason: Reason
    recorded_by: Name | None = None
    notes: str = ""
