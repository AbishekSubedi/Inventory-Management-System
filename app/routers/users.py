from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request

from app.dependencies import repository, require_permission
from app.permissions import Role
from app.routers.auth import COOKIE
from app.routers.dashboard import NAV, templates
from app.schemas.users import Create, Edit, Existing, Reset, Status
from app.services import users

router = APIRouter(dependencies=[Depends(require_permission("users.manage"))])


@router.get("/users", include_in_schema=False)
def directory(request: Request, repo=Depends(repository)):
    actor = request.state.user
    rows = users.accounts(repo, actor)
    zone = ZoneInfo(request.app.state.config.timezone)
    for row in rows:
        for field in ("last_login", "created_at"):
            if row[field]:
                row[field] = datetime.fromisoformat(row[field]).astimezone(zone).strftime("%b %d, %Y · %H:%M")
    return templates.TemplateResponse(request=request, name="users.html", context=dict(
        config=request.app.state.config, settings={}, nav=NAV, path="User management",
        accounts=rows, roles=list(Role), actor=actor))


def apply_change(request, command, key=None):
    try:
        return users.administer(repository(request), request.cookies[COOKIE], command, key)
    except users.AccessDenied:
        raise HTTPException(403, "Administrator access required.") from None
    except users.Conflict as exc:
        raise HTTPException(409, str(exc)) from None
    except LookupError:
        raise HTTPException(404, "Account not found.") from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@router.post("/api/users", status_code=201, dependencies=[Depends(require_permission("roles.manage"))])
def create(request: Request, command: Create):
    return apply_change(request, command)


@router.put("/api/users/{key}", dependencies=[Depends(require_permission("roles.manage"))])
def edit(request: Request, key: str, command: Edit):
    return apply_change(request, command, key)


@router.post("/api/users/{key}/status")
def status(request: Request, key: str, command: Status):
    return apply_change(request, command, key)


@router.post("/api/users/{key}/reset")
def reset(request: Request, key: str, command: Reset):
    return apply_change(request, command, key)


@router.post("/api/users/{key}/revoke")
def revoke(request: Request, key: str, command: Existing):
    return apply_change(request, command, key)
