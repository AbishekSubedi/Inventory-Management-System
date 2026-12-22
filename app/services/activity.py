"""Write operational events in the same batch as their business records."""
import json
from uuid import uuid4

from app.repositories.base import StorageError
from app.services.auth import audit


AUDITED = frozenset("""
    item_name item_id active category_name category_id unit_id preferred_supplier_id storage_area
    par_level supplier_id supplier_name unit_name abbreviation invoice_number purchase_date
    purchase_quantity purchase_unit conversion_factor base_quantity total_cost base_unit_cost
    unit_snapshot count_date counted_by completed_by status lines waste_date quantity estimated_loss
    unit_cost_snapshot recorded_by adjustment_date adjustment_quantity unit reference_id
    entity_type entity_id previous
""".split())


def event(actor, action, entity, key, before=None, after=None, request_id=None):
    row, = audit(action, actor)
    previous, current = before or {}, after or {}
    # Do not duplicate arbitrary free-text notes, credentials or contact details.
    fields = (previous.keys() | current.keys()) & AUDITED
    changed = sorted(k for k in fields if previous.get(k) != current.get(k))
    def values(source):
        return json.dumps({k: source[k] for k in changed if k in source}, ensure_ascii=False)
    row.update(entity_type=entity, entity_id=key, request_id=request_id or str(uuid4()),
               previous_values=values(previous), new_values=values(current))
    if before and changed:
        row["description"] += " · " + ", ".join(k.replace("_", " ") for k in changed)
    return row


def commit(repo, changes, *events):
    try:
        repo.save({**changes, "Audit_Log": list(events)})
    except StorageError as exc:
        raise StorageError("Could not verify the transaction and audit entry. Check both before retrying.") from exc


def tracking(actor, now):
    return dict(location_id=actor["location_id"], created_by=actor["user_id"],
                updated_by=actor["user_id"], updated_at=now)
