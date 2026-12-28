"""Tests run against a real PostgreSQL database (TEST_DATABASE_URL), offline and with no waiting between retries."""

import os
import time

from app.config import Settings

_url = os.environ.get("TEST_DATABASE_URL") or Settings().test_database_url
if not _url.rsplit("/", 1)[-1].split("?")[0].endswith("_test"):
    raise RuntimeError("TEST_DATABASE_URL must name a database that ends in _test, because the tests erase it")
os.environ.update(
    {
        "DATABASE_URL": _url,
        "ENVIRONMENT": "test",
        "AI_MODE": "rules",
        "ANTHROPIC_API_KEY": "",
        "RETRY_BASE_SECONDS": "0",
        "DATA_PROVIDERS": "csv,mock",
        "OUTREACH_PROVIDERS": "simulated",
        "META_ACCESS_TOKEN": "",
        "META_MESSAGING_TOKEN": "",
        "PROVIDER_RATE_PER_MINUTE": "0",
    }
)

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.config import BACKEND_DIR, get_settings  # noqa: E402
from app.database.session import Base, engine, session_scope  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Client, ClientMember, User  # noqa: E402
from app.utils.security import create_token, hash_password  # noqa: E402

SAMPLES = BACKEND_DIR.parent / "sample_data"
PASSWORD = "test-password-123"
_HASH = hash_password(PASSWORD)


@pytest.fixture(scope="session", autouse=True)
def schema():
    with engine.begin() as c:
        c.execute(text("drop schema public cascade; create schema public"))
        # Tests do not need to survive a power cut, and commits are much faster this way.
        c.execute(text(f'alter database "{c.engine.url.database}" set synchronous_commit = off'))
    engine.dispose()
    command.upgrade(Config(str(BACKEND_DIR / "alembic.ini"), attributes={"url": _url}), "head")


@pytest.fixture(scope="session")
def client(schema):
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def clean(schema):
    get_settings.cache_clear()
    with engine.begin() as c:
        c.execute(text("truncate " + ", ".join(t.name for t in Base.metadata.sorted_tables) + " restart identity cascade"))


class Api:
    """Signed-in client that fails loudly on unexpected status codes."""

    def __init__(self, client, user_id):
        self.client, self.headers = client, {"Authorization": f"Bearer {create_token(user_id)}"}

    def call(self, method, path, expect=None, **kw):
        r = self.client.request(method, "/api" + path, headers=self.headers, **kw)
        assert (r.status_code == expect) if expect else r.is_success, f"{method} {path}: {r.status_code} {r.text[:500]}"
        return r.json() if r.content and "json" in r.headers.get("content-type", "") else r

    def get(self, path, expect=None, **params):
        return self.call("GET", path, expect, **({"params": params} if params else {}))

    def post(self, path, json=None, expect=None, **kw):
        return self.call("POST", path, expect, json=json, **kw)

    def patch(self, path, json, expect=None):
        return self.call("PATCH", path, expect, json=json)

    def upload(self, name):
        with (SAMPLES / name).open("rb") as f:
            return self.call("POST", "/uploads", files={"file": (name, f)})

    def wait(self, execution_id, *statuses, timeout=40):
        end = time.time() + timeout
        while time.time() < end:
            run = self.get(f"/executions/{execution_id}")
            if run["status"] in statuses:
                return run
            assert run["status"] in ("queued", "running"), f"Run ended as {run['status']}: {run['error']}"
            time.sleep(0.05)
        raise AssertionError(f"Timed out in stage {run['current_stage']}")

    def campaign(self, name="Summer", brief="Fashion and lifestyle influencers in India with 20,000-100,000 followers and an Indian audience", **extra):
        return self.post("/campaigns", {"client_id": 1, "name": name, "brief": brief, **extra})["id"]


@pytest.fixture
def people():
    """Client 1 (manager and viewer belong to it) and client 2 (outsider belongs to it)."""
    with session_scope() as db:
        db.add_all([Client(id=1, name="Aurora Threads"), Client(id=2, name="Other Brand")])
        for n, (name, role) in enumerate([("admin", "admin"), ("manager", "manager"), ("viewer", "viewer"), ("outsider", "manager")], start=1):
            db.add(User(id=n, email=f"{name}@example.com", role=role, password_hash=_HASH))
        db.flush()
        db.add_all([ClientMember(client_id=1, user_id=2), ClientMember(client_id=1, user_id=3), ClientMember(client_id=2, user_id=4)])
        db.execute(text("select setval('clients_id_seq', 10), setval('users_id_seq', 10)"))


@pytest.fixture
def admin(client, people):
    return Api(client, 1)


@pytest.fixture
def manager(client, people):
    return Api(client, 2)


@pytest.fixture
def viewer(client, people):
    return Api(client, 3)


@pytest.fixture
def outsider(client, people):
    return Api(client, 4)
