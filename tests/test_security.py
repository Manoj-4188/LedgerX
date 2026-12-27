import re
from uuid import uuid4, UUID
import pytest
from app.security import token, hasher, verify_password
from app.schemas import Money
from app.database import Session
from app.models import User
from tests.test_finance import pay


@pytest.mark.parametrize("amount", ["0", "-1", "1.001", "NaN", "1e3", "1000001", 1.25, "01.00"])
def test_invalid_amount(amount):
    with pytest.raises(ValueError):
        Money(amount=amount)


def test_password_hash():
    encoded = hasher.hash("very-long-secret")
    assert encoded != "very-long-secret"
    assert verify_password(encoded, "very-long-secret")
    assert not verify_password(encoded, "wrong")


def test_authentication_authorization(client, account):
    a, b = account(), account()
    assert client.get("/api/v1/wallets/me").status_code == 401
    assert client.get("/api/v1/admin/users", headers=a["headers"]).status_code == 403
    expired = {"Authorization": "Bearer " + token(UUID(a["id"]), -1)}
    assert client.get("/api/v1/wallets/me", headers=expired).status_code == 401
    assert client.get("/api/v1/wallets/me", headers={"Authorization": "Bearer invalid"}).status_code == 401
    tx = pay(client, a).json()
    assert client.get("/api/v1/transactions/" + tx["id"], headers=b["headers"]).status_code == 404
    with Session.begin() as db:
        db.get(User, UUID(a["id"])).is_active = False
    assert client.get("/api/v1/wallets/me", headers=a["headers"]).status_code == 401


def test_validation_and_sql_input(client, account):
    a = account()
    assert (
        client.post(
            "/api/v1/auth/login", json={"email": a["email"], "password": "' OR 1=1 -- password"}
        ).status_code
        == 401
    )
    assert pay(client, a, "transfer", "1.00", recipient_wallet_id="invalid").status_code == 422
    assert pay(client, a, "transfer", "1.00", recipient_wallet_id=a["wallet_id"]).status_code == 422
    assert pay(client, a, "transfer", "1.00", recipient_wallet_id=str(uuid4())).status_code == 404
    assert client.get("/api/v1/transactions?search=%27%20OR%201=1--", headers=a["headers"]).json() == []
    result = client.post(
        "/api/v1/auth/register",
        json={"email": a["email"], "password": a["password"], "full_name": "Duplicate"},
    )
    assert result.status_code == 409
    result = client.post("/api/v1/transactions/deposit", headers=a["headers"], json={"amount": "1.00"})
    assert result.status_code == 422


def test_rate_limit(client, monkeypatch):
    from app.main import limiter
    from app.config import settings

    limiter.local.clear()
    monkeypatch.setattr(settings(), "auth_rate_limit", 2)
    body = {"email": "none@example.test", "password": "wrong-password-long"}
    assert [client.post("/api/v1/auth/login", json=body).status_code for _ in range(3)] == [401, 401, 429]
    limiter.local.clear()


def test_browser_login_csrf_dashboard(client, account):
    a = account()
    page = client.get("/login")
    csrf = re.search(r'name="csrf" value="([^"]+)"', page.text).group(1)
    assert client.post("/login", data={"email": a["email"], "password": a["password"]}).status_code == 403
    response = client.post("/login", data={"csrf": csrf, "email": a["email"], "password": a["password"]})
    assert response.status_code == 200 and "Move simulated money" in response.text
    assert "HttpOnly" in str(client.cookies) or client.cookies.get("session")
    assert client.get("/api/v1/wallets/me").status_code == 401
    assert client.get("/administration").status_code == 403
