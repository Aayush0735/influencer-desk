import threading
import time

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import DB, AnyUser
from app.config import get_settings
from app.models import User
from app.services import audit, llm
from app.utils.security import create_token, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])
_failures: dict[str, list[float]] = {}
_lock = threading.Lock()
WINDOW, LIMIT = 900, 8
_DUMMY = hash_password("not-a-real-password")


class Login(BaseModel):
    email: str
    password: str


def user_out(u: User) -> dict:
    return {"id": u.id, "email": u.email, "full_name": u.full_name, "role": u.role, "is_active": u.is_active}


@router.post("/login")
def login(body: Login, request: Request, db: DB) -> dict:
    email = body.email.strip().lower()
    key = f"{email}|{request.client.host if request.client else ''}"
    with _lock:
        recent = [t for t in _failures.get(key, []) if time.monotonic() - t < WINDOW]
        _failures[key] = recent
    if len(recent) >= LIMIT:
        raise HTTPException(429, "Too many attempts. Try again in 15 minutes.")
    user = db.scalar(select(User).where(User.email == email))
    # Always run the hash, so response time does not reveal whether the account exists.
    good = verify_password(body.password, user.password_hash if user else _DUMMY)
    if not user or not good or not user.is_active:
        with _lock:
            _failures[key].append(time.monotonic())
        raise HTTPException(401, "Email or password is incorrect.")
    with _lock:
        _failures.pop(key, None)
    audit.record(db, user.id, "login")
    return {"token": create_token(user.id), "user": user_out(user)}


@router.get("/me")
def me(user: AnyUser) -> dict:
    return {"user": user_out(user), "ai_engine": llm.engine_name(), "ai_live": get_settings().use_claude}
