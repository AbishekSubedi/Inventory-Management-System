"""Account and session writes share the inventory repository's single-process lock."""
import hashlib
import re
import secrets
from collections import deque
from datetime import UTC, datetime, timedelta
from threading import Lock
from time import monotonic
from uuid import uuid4

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from argon2.low_level import Type

from app.permissions import ROLE_PERMISSIONS, Role
from app.repositories.base import StorageError
from app.schemas.database import HEADERS, LOCATION


hasher = PasswordHasher(type=Type.ID)
DUMMY = hasher.hash(secrets.token_urlsafe(32))


def password_hash(password, confirmation):
    if password != confirmation:
        raise ValueError("Passwords do not match.")
    if not 15 <= len(password.strip()) <= 256 or len(password) > 256 or len(set(password)) < 6:
        raise ValueError("Use 15–256 characters with at least six distinct characters.")
    return hasher.hash(password)


def matches(encoded, password):
    try:
        return hasher.verify(encoded, password[:257]) and len(password) <= 256
    except (InvalidHashError, VerificationError):
        return False


def digest(token, role):
    # Bind sessions to the grant in effect when issued, including after a restart.
    return hashlib.sha256(f"{role}:{token}".encode()).hexdigest()


def audit(action, user=None):
    user = user or {}
    row = dict.fromkeys(HEADERS["Audit_Log"], "")
    row.update(audit_id=str(uuid4()), timestamp=datetime.now(UTC).isoformat(),
               action=action, entity_type="User", entity_id=user.get("user_id", ""),
               description=action.replace("_", " ").capitalize(), request_id=str(uuid4()),
               location_id=LOCATION)
    for field in ("user_id", "username", "role"):
        row[field] = user.get(field, "")
    return [row]


def location(data):
    return next((r for r in data["Locations"] if r["location_id"] == LOCATION
                 and r["is_active"] == "TRUE"), None)


def profile(full_name, username, email):
    username, email, full_name = username.strip().lower(), email.strip().casefold(), full_name.strip()
    if not re.fullmatch(r"[a-z0-9_.-]{1,64}", username) or not 1 <= len(full_name) <= 150:
        raise ValueError("Enter a name and a valid username (letters, numbers, dot, dash, underscore).")
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ValueError("Invalid email address.")
    return dict(full_name=full_name, username=username, email=email)


def check_unique(users, fields, exclude=None):
    for row in users:
        if row["user_id"] == exclude:
            continue
        if row["username"].strip().casefold() == fields["username"] or (
                fields["email"] and row["email"].strip().casefold() == fields["email"]):
            raise ValueError("Duplicate username or email.")


def bootstrap(repo, full_name, username, email, password, confirmation):
    fields = profile(full_name, username, email)
    encoded = password_hash(password, confirmation)
    with repo.lock:
        data = repo.read("Users", "Locations")
        if not location(data):
            raise ValueError("Missing or inactive Longmont location. Check migration.")
        for row in data["Users"]:
            if row["role"] == Role.ADMIN:
                raise ValueError("Initial administrator already exists.")
        check_unique(data["Users"], fields)
        now = datetime.now(UTC).isoformat()
        user = dict(user_id=str(uuid4()), **fields,
                    password_hash=encoded, role=Role.ADMIN.value, location_id=LOCATION,
                    is_active="TRUE", must_change_password="FALSE", created_at=now,
                    updated_at=now, created_by="", last_login="")
        repo.save({"Users": [user], "Audit_Log": audit("administrator_created", user)})


class LoginLimit:
    """Bound total Argon2 work on this single loopback server."""
    def __init__(self):
        self.times = deque()
        self.lock = Lock()

    def allow(self):
        with self.lock:
            now = monotonic()
            while self.times and self.times[0] <= now - 60:
                self.times.popleft()
            if len(self.times) >= 10:
                return False
            self.times.append(now)
            return True


def enabled(user, data):
    return (user and user["is_active"] == "TRUE" and user["role"] in ROLE_PERMISSIONS
            and user["location_id"] == LOCATION and location(data))


def login(repo, username, password, hours):
    with repo.lock:
        data = repo.read("Users", "Locations")
        user = next((u for u in data["Users"]
                     if u["username"].casefold() == username.strip().casefold()), None)
        if not matches(user["password_hash"] if user else DUMMY, password) or not enabled(user, data):
            repo.save({"Audit_Log": audit("login_failed", user)})
            return None
        now = datetime.now(UTC)
        token = secrets.token_urlsafe(32)
        user["last_login"] = now.isoformat()
        session = dict(session_id=str(uuid4()), user_id=user["user_id"],
                       session_token_hash=digest(token, user["role"]), created_at=now.isoformat(),
                       expires_at=(now + timedelta(hours=hours)).isoformat(),
                       last_activity_at=now.isoformat(), revoked_at="")
        repo.save({"Users": [user], "Sessions": [session], "Audit_Log": audit("login_success", user)})
        return token


def resolve(repo, token, names=None):
    with repo.lock:
        data = repo.read("Sessions", "Users", "Locations")
        hashes = {digest(token, role): role for role in ROLE_PERMISSIONS}
        session = next((s for s in data["Sessions"] if not s["revoked_at"]
                        and s["session_token_hash"] in hashes), None)
        if not session:
            return None
        user = next((u for u in data["Users"] if u["user_id"] == session["user_id"]), None)
        now = datetime.now(UTC)
        try:
            expired = datetime.fromisoformat(session["expires_at"]) <= now
            stale = datetime.fromisoformat(session["last_activity_at"]) <= now - timedelta(minutes=5)
        except (ValueError, TypeError):
            raise StorageError("Invalid session timestamps.") from None
        if expired or not enabled(user, data) or user["role"] != hashes[session["session_token_hash"]]:
            session["revoked_at"] = now.isoformat()
            repo.save({"Sessions": [session]})
            return None
        if stale:
            session["last_activity_at"] = now.isoformat()
            repo.save({"Sessions": [session]})
        if names is not None:
            names.update({u["user_id"]: u["full_name"] for u in data["Users"]
                          if u["location_id"] == user["location_id"]})
        return {k: user[k] for k in ("user_id", "full_name", "username", "role", "location_id",
                                     "must_change_password")} | {"location": location(data)["location_name"]}


def logout(repo, token, user):
    with repo.lock:
        sessions = repo.read("Sessions")["Sessions"]
        for session in sessions:
            if session["session_token_hash"] == digest(token, user["role"]) and not session["revoked_at"]:
                session["revoked_at"] = datetime.now(UTC).isoformat()
                repo.save({"Sessions": [session], "Audit_Log": audit("logout", user)})
                return


def change_password(repo, token, current, password, confirmation):
    with repo.lock:
        actor = resolve(repo, token)
        if not actor:
            raise ValueError("Sign in again.")
        data = repo.read("Users", "Sessions")
        user = next(u for u in data["Users"] if u["user_id"] == actor["user_id"])
        if not matches(user["password_hash"], current) or current == password:
            raise ValueError("Check your current password and choose a different new password.")
        now = datetime.now(UTC).isoformat()
        user.update(password_hash=password_hash(password, confirmation),
                    updated_at=now, must_change_password="FALSE")
        sessions = [s for s in data["Sessions"] if s["user_id"] == user["user_id"] and not s["revoked_at"]]
        for session in sessions:
            session["revoked_at"] = now
        repo.save({"Users": [user], "Sessions": sessions, "Audit_Log": audit("password_changed", user)})
