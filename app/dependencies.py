from fastapi import Depends, HTTPException, Request

from app.permissions import can

from app.repositories.base import Repository
from app.repositories.memory_repository import MemoryRepository
from app.repositories.sheets_repository import SheetsRepository


def build_repository(config) -> Repository:
    if config.database_backend == "sheets":
        return SheetsRepository(config)
    return MemoryRepository(config)


def repository(request: Request) -> Repository:
    return request.app.state.repository


def get_current_user(request: Request):
    return getattr(request.state, "user", None)


def require_authenticated_user(request: Request):
    user = get_current_user(request)
    if not user:
        raise HTTPException(401, "Sign in required.")
    return user


def require_any_permission(permissions):
    def check(user=Depends(require_authenticated_user)):
        if not any(can(user, permission) for permission in permissions):
            raise HTTPException(403, "You do not have access to this action.")
        return user
    return check


def require_permission(permission):
    return require_any_permission((permission,))
