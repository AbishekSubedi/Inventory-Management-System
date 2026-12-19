from datetime import date

from fastapi import HTTPException


def date_range(start: str = "", end: str = "") -> tuple[date | None, date | None]:
    """An empty HTML date input means the corresponding boundary is open."""
    try:
        first = date.fromisoformat(start) if start else None
        last = date.fromisoformat(end) if end else None
    except ValueError as exc:
        raise HTTPException(422, "Enter a valid calendar date for each date filter.") from exc
    if first and last and first > last:
        raise HTTPException(422, "Choose an end date on or after the start date.")
    return first, last
