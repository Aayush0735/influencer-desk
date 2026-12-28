from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, select

from app.api.auth import user_out
from app.api.deps import DB, Admin, AnyUser, Editor
from app.config import get_settings
from app.integrations.outreach import FACTORIES as OUTREACH
from app.models import AuditLog, Client, ClientMember, Suppression, User
from app.providers.registry import FACTORIES as DATA
from app.services import audit, llm, retention
from app.services.suppression import suppress
from app.utils.handles import parse_handle
from app.utils.security import hash_password

router = APIRouter(tags=["administration"])


class UserIn(BaseModel):
    email: EmailStr
    full_name: str = Field(max_length=200)
    role: Literal["admin", "manager", "viewer"]
    password: str = Field(min_length=12, max_length=72)
    client_ids: list[int] = []


class UserPatch(BaseModel):
    role: Literal["admin", "manager", "viewer"] | None = None
    is_active: bool | None = None
    client_ids: list[int] | None = None


class SuppressionIn(BaseModel):
    username: str
    reason: Annotated[str, Field(min_length=2, max_length=255)]


class PurgeIn(BaseModel):
    dry_run: bool = True


@router.get("/integrations")
def integrations(_: AnyUser) -> dict:
    s = get_settings()
    return {
        "ai": {
            "engine": llm.engine_name(),
            "live": s.use_claude,
            "note": "Claude writes and analyses text" if s.use_claude else "Offline rules engine. Set ANTHROPIC_API_KEY to use Claude.",
        },
        "data": [f().status() | {"enabled": name in s.data_provider_list} for name, f in DATA.items()],
        "outreach": [f().status() | {"enabled": name in s.outreach_provider_list} for name, f in OUTREACH.items()]
        + [
            {
                "name": "manual",
                "label": "Manual outreach",
                "configured": True,
                "enabled": True,
                "simulated": False,
                "note": "Copy the approved text, send it from the brand's account, then record it here.",
            }
        ],
        "retention_days": s.retention_days,
        "follow_up_days": s.follow_up_days,
    }


@router.get("/suppressions")
def suppressions(db: DB, _: AnyUser) -> list[dict]:
    return [
        {"id": s.id, "username": s.username, "reason": s.reason, "source": s.source, "created_at": s.created_at}
        for s in db.scalars(select(Suppression).order_by(Suppression.id.desc()))
    ]


@router.post("/suppressions", status_code=201)
def add_suppression(body: SuppressionIn, db: DB, user: Editor) -> dict:
    handle, problem = parse_handle(body.username)
    if problem:
        raise HTTPException(422, problem)
    suppress(db, handle, body.reason, "added by hand", user.id)
    audit.record(db, user.id, "suppression.added", "suppression", handle)
    return {"username": handle}


@router.delete("/suppressions/{suppression_id}", status_code=204)
def remove_suppression(suppression_id: int, db: DB, user: Admin) -> None:
    entry = db.get(Suppression, suppression_id)
    if not entry:
        raise HTTPException(404, "Entry not found.")
    audit.record(db, user.id, "suppression.removed", "suppression", entry.username)
    db.delete(entry)


@router.get("/users")
def users(db: DB, _: Admin) -> list[dict]:
    members: dict[int, list[int]] = {}
    for m in db.scalars(select(ClientMember)):
        members.setdefault(m.user_id, []).append(m.client_id)
    return [user_out(u) | {"client_ids": members.get(u.id, [])} for u in db.scalars(select(User).order_by(User.id))]


def _set_clients(db, user_id: int, client_ids: list[int]) -> None:
    known = set(db.scalars(select(Client.id).where(Client.id.in_(client_ids))))
    if known != set(client_ids):
        raise HTTPException(422, "Unknown client.")
    db.execute(delete(ClientMember).where(ClientMember.user_id == user_id))
    db.add_all(ClientMember(client_id=c, user_id=user_id) for c in known)


@router.post("/users", status_code=201)
def create_user(body: UserIn, db: DB, admin: Admin) -> dict:
    if db.scalar(select(User.id).where(User.email == body.email.lower())):
        raise HTTPException(409, "A user with this email already exists.")
    user = User(email=body.email.lower(), full_name=body.full_name, role=body.role, password_hash=hash_password(body.password))
    db.add(user)
    db.flush()
    _set_clients(db, user.id, body.client_ids)
    audit.record(db, admin.id, "user.created", "user", user.id, role=body.role)
    return user_out(user)


@router.patch("/users/{user_id}")
def update_user(user_id: int, body: UserPatch, db: DB, admin: Admin) -> dict:
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "User not found.")
    if user.id == admin.id and (body.role not in (None, "admin") or body.is_active is False):
        raise HTTPException(409, "You cannot remove your own administrator access.")
    if body.role is not None:
        user.role = body.role
    if body.is_active is not None:
        user.is_active = body.is_active
    if body.client_ids is not None:
        _set_clients(db, user.id, body.client_ids)
    audit.record(db, admin.id, "user.updated", "user", user.id, **body.model_dump(exclude_none=True))
    return user_out(user)


@router.post("/retention/purge")
def purge(body: PurgeIn, db: DB, admin: Admin) -> dict:
    days = get_settings().retention_days
    counts = retention.purge(db, days, body.dry_run)
    if not body.dry_run:
        audit.record(db, admin.id, "retention.purged", None, None, **counts)
    return {"days": days, "dry_run": body.dry_run, "counts": counts}


@router.get("/audit")
def audit_log(db: DB, _: Admin, limit: int = 200) -> list[dict]:
    rows = db.execute(select(AuditLog, User.email).outerjoin(User, User.id == AuditLog.user_id).order_by(AuditLog.id.desc()).limit(min(limit, 1000)))
    return [{"id": a.id, "at": a.created_at, "user": email, "action": a.action, "entity": a.entity, "entity_id": a.entity_id, "detail": a.detail} for a, email in rows]
