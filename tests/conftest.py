import os
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient

# Tests require an explicitly named test database and never reset financial history.
if "TEST_DATABASE_URL" in os.environ:
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
os.environ["AUTH_RATE_LIMIT"] = "100000"
os.environ["RATE_LIMIT"] = "100000"
os.environ["REDIS_URL"] = ""
from app.config import settings

if "test" not in settings().database_url.rsplit("/", 1)[-1]:
    raise RuntimeError("Tests require a database with 'test' in its name")
from app.main import app
from app.database import Session
from app.models import User


@pytest.fixture
def client():
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


@pytest.fixture
def account(client):
    def create(admin=False):
        email = str(uuid4()) + "@example.test"
        password = "LedgerX-test-password"
        r = client.post(
            "/api/v1/auth/register", json={"email": email, "password": password, "full_name": "Test User"}
        )
        assert r.status_code == 201, r.text
        data = r.json()
        if admin:
            with Session.begin() as db:
                from uuid import UUID

                db.get(User, UUID(data["id"])).role = "admin"
        r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
        assert r.status_code == 200, r.text
        return {
            **data,
            "email": email,
            "password": password,
            "headers": {"Authorization": "Bearer " + r.json()["access_token"]},
        }

    return create
