"""Serialized account changes. Never return stored credentials to a route."""
import json
from datetime import UTC, datetime
from uuid import uuid4

from app.permissions import Role, can
from app.schemas.users import Create, Edit, Reset, Status
from app.services import auth

PROFILE = ("username", "full_name", "email", "role", "is_active")
VISIBLE = PROFILE + ("user_id", "location_id", "last_login", "created_at", "updated_at",
                     "must_change_password")


class Conflict(Exception):
    pass


class AccessDenied(Exception):
    pass


def accounts(repo, actor):
    return sorted(({k: row[k] for k in VISIBLE} for row in repo.read("Users")["Users"]
                   if row["location_id"] == actor["location_id"]),
                  key=lambda row: row["full_name"].casefold())


def event(actor, target, action, before):
    row, = auth.audit(action, actor)
    changed = [k for k in PROFILE if target[k] != before.get(k)]
    row.update(entity_id=target["user_id"], description=f"{row['description']} · {target['username']}",
               previous_values=json.dumps({k: before[k] for k in changed if k in before}),
               new_values=json.dumps({k: target[k] for k in changed}))
    return row


def administer(repo, token, command, key=None):
    with repo.lock:
        # A second administrator could have revoked this session while the request waited.
        actor = auth.resolve(repo, token)
        if not can(actor, "users.manage") or actor["must_change_password"] != "FALSE":
            raise AccessDenied
        users = repo.read("Users")["Users"]
        now = datetime.now(UTC).isoformat()
        creating = isinstance(command, Create)
        if creating:
            target = dict(user_id=str(uuid4()), location_id=actor["location_id"], is_active="TRUE",
                          created_at=now, created_by=actor["user_id"], last_login="")
            before = {}
        else:
            target = next((u for u in users if u["user_id"] == key and
                           u["location_id"] == actor["location_id"]), None)
            if not target:
                raise LookupError
            if command.updated_at != target["updated_at"]:
                raise Conflict("This account changed. Reload the page before continuing.")
            before = target.copy()

        revoke = False
        if isinstance(command, (Create, Edit)):
            if not can(actor, "roles.manage"):
                raise AccessDenied
            fields = auth.profile(command.full_name, command.username, command.email)
            auth.check_unique(users, fields, key)
            target.update(**fields, role=command.role.value)
            role_changed = not creating and before["role"] != target["role"]
            revoke = role_changed
            action = "user_created" if creating else "role_changed" if role_changed else "user_updated"
        elif isinstance(command, Status):
            target["is_active"] = "TRUE" if command.active else "FALSE"
            action = "user_activated" if command.active else "user_deactivated"
            revoke = True
        elif isinstance(command, Reset):
            if key == actor["user_id"]:
                raise ValueError("Use Change password for your own account.")
            action = "password_reset"
            revoke = True
        else:
            action = "sessions_revoked"
            revoke = True

        if isinstance(command, (Create, Reset)):
            password = command.password.get_secret_value()
            encoded = auth.password_hash(password, command.confirmation.get_secret_value())
            if not creating and auth.matches(target["password_hash"], password):
                raise ValueError("Choose a different temporary password.")
            target.update(password_hash=encoded, must_change_password="TRUE")

        if before.get("role") == Role.ADMIN and before["is_active"] == "TRUE":
            # target is the proposed row in this private repository snapshot.
            if not any(u["role"] == Role.ADMIN and u["is_active"] == "TRUE"
                       and u["location_id"] == actor["location_id"] for u in users):
                raise Conflict("Keep at least one active administrator at this location.")

        target["updated_at"] = now
        changes = {"Users": [target], "Audit_Log": [event(actor, target, action, before)]}
        if revoke:
            sessions = [s for s in repo.read("Sessions")["Sessions"]
                        if s["user_id"] == key and not s["revoked_at"]]
            for session in sessions:
                session["revoked_at"] = now
            if sessions:
                changes["Sessions"] = sessions
        repo.save(changes)
        return {"user_id": target["user_id"], "sign_out": revoke and key == actor["user_id"]}
