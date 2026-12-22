"""Explicit grants, independent of role ordering. Unknown roles have no access."""
from enum import StrEnum


class Role(StrEnum):
    ADMIN = "ADMIN"
    OPERATIONS_MANAGER = "OPERATIONS_MANAGER"
    MANAGER = "MANAGER"


ROUTINE = frozenset({
    "dashboard.view", "inventory.view", "suppliers.view",
    "purchases.view", "purchases.create", "purchases.edit_own_draft",
    "counts.view", "counts.create", "counts.edit_own_draft", "counts.complete",
    "waste.view", "waste.create", "reorder.view", "reorder.export",
    "corrections.request", "inventory.request",
})
OVERSIGHT = ROUTINE | {
    "suppliers.catalog", "purchases.edit_all_drafts", "counts.edit_all_drafts",
    "operations.review", "configuration.request", "reports.operational.view",
    "reports.financial.view", "reports.export",
}
ROLE_PERMISSIONS = {
    Role.MANAGER: ROUTINE,
    Role.OPERATIONS_MANAGER: OVERSIGHT,
    Role.ADMIN: OVERSIGHT | {
        "inventory.create", "inventory.update", "inventory.discontinue", "inventory.adjust",
        "categories.manage", "units.manage", "suppliers.manage", "corrections.approve",
        "users.manage", "roles.manage", "settings.manage", "audit.view", "system.inspect",
    },
}


def can(user, permission):
    return bool(user and permission in ROLE_PERMISSIONS.get(user["role"], ()))


def may_edit_count(user, session):
    return can(user, "counts.edit_all_drafts") or (
        can(user, "counts.edit_own_draft") and user["user_id"] == session["counted_by"]
    )
