"""Create demo users and a demo client. Safe to run repeatedly. Passwords come from SEED_PASSWORD."""

from sqlalchemy import select

from app.config import get_settings
from app.database.session import session_scope
from app.models import Client, ClientMember, User
from app.utils.security import hash_password

USERS = [
    ("admin@agency.example.com", "Demo Admin", "admin"),
    ("manager@agency.example.com", "Demo Manager", "manager"),
    ("viewer@agency.example.com", "Demo Viewer", "viewer"),
]


def seed() -> None:
    settings = get_settings()
    if settings.environment == "production":
        raise SystemExit("Refusing to create demo users in production. Use: python -m app.create_admin")
    if not settings.seed_password:
        raise SystemExit("Set SEED_PASSWORD in backend/.env")
    with session_scope() as db:
        client = db.scalar(select(Client).where(Client.name == "Aurora Threads (demo)"))
        if not client:
            client = Client(name="Aurora Threads (demo)", industry="Sustainable fashion", brand_voice="Warm, plain-spoken and respectful of creators' time.")
            db.add(client)
            db.flush()
        for email, name, role in USERS:
            user = db.scalar(select(User).where(User.email == email))
            if not user:
                user = User(email=email, full_name=name, role=role, password_hash=hash_password(settings.seed_password))
                db.add(user)
                db.flush()
            if role != "admin" and not db.get(ClientMember, (client.id, user.id)):
                db.add(ClientMember(client_id=client.id, user_id=user.id))
    print("Demo users ready:", ", ".join(u[0] for u in USERS))


if __name__ == "__main__":
    seed()
