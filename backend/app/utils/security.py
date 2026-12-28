import hashlib
import hmac
from datetime import timedelta

import bcrypt
import jwt
from cryptography.fernet import Fernet, InvalidToken

from app.config import get_settings
from app.utils.time import utcnow


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode()[:72], bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode()[:72], hashed.encode())


def create_token(user_id: int) -> str:
    s = get_settings()
    now = utcnow()
    return jwt.encode({"sub": str(user_id), "iat": now, "exp": now + timedelta(minutes=s.access_token_minutes)}, s.secret_key, algorithm="HS256")


def read_token(token: str) -> int | None:
    try:
        return int(jwt.decode(token, get_settings().secret_key, algorithms=["HS256"])["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None


def encrypt(value: str) -> str:
    return Fernet(get_settings().pii_encryption_key).encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    try:
        return Fernet(get_settings().pii_encryption_key).decrypt(value.encode()).decode()
    except InvalidToken:
        return "[cannot decrypt: PII_ENCRYPTION_KEY changed]"


def keyed_hash(value: str) -> str:
    return hmac.new(get_settings().pii_encryption_key.encode(), value.lower().encode(), hashlib.sha256).hexdigest()


def body_hash(body: str) -> str:
    return hashlib.sha256(body.encode()).hexdigest()


def mask(contact_type: str, value: str) -> str:
    if contact_type == "email" and "@" in value:
        name, domain = value.split("@", 1)
        return f"{name[:2]}{'•' * max(len(name) - 2, 2)}@{domain}"
    return f"{value[:3]}{'•' * max(len(value) - 5, 3)}{value[-2:]}"
