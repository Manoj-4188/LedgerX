import re
from uuid import uuid4
from tests.test_finance import pay, balance
from app.database import Session
from app import services
from app.cli import main as cli_main


def csrf(response):
    return re.search(r'name="csrf" value="([^"]+)"', response.text).group(1)


def sign_in(client, account):
    page = client.get("/login")
    return client.post(
        "/login", data={"csrf": csrf(page), "email": account["email"], "password": account["password"]}
    )


def test_admin_endpoints(client, account):
    a = account(True)
    pay(client, a)
    for route in [
        "users",
        "wallets",
        "transactions",
        "audit-logs",
        "reconciliation",
        "trial-balance",
        "overview",
    ]:
        r = client.get("/api/v1/admin/" + route, headers=a["headers"])
        assert r.status_code == 200, r.text
    assert client.get("/api/v1/auth/me", headers=a["headers"]).json()["role"] == "admin"
    assert client.get("/ready").status_code == 200
    assert sign_in(client, a).status_code == 200
    page = client.get("/administration")
    assert page.status_code == 200 and "All wallet balances match" in page.text
    r = client.post(
        "/administration/freeze", data={"csrf": csrf(page), "wallet_id": a["wallet_id"], "frozen": "true"}
    )
    assert r.status_code == 200 and "frozen" in r.text


def test_browser_registration_payment_statement(client):
    page = client.get("/register")
    email = str(uuid4()) + "@browser.example"
    password = "browser-test-password"
    r = client.post(
        "/register",
        data={"csrf": csrf(page), "email": email, "password": password, "full_name": "Browser User"},
    )
    assert r.status_code == 200 and "Sign in" in r.text
    page = sign_in(client, {"email": email, "password": password})
    key = re.search(r'name="key" value="([^"]+)"', page.text).group(1)
    r = client.post(
        "/payment",
        data={
            "csrf": csrf(page),
            "key": key,
            "kind": "deposit",
            "amount": "123.45",
            "reference": "browser test",
            "recipient_wallet_id": "",
        },
    )
    assert r.status_code == 200 and "₹123.45" in r.text
    page = client.get("/statement")
    assert page.status_code == 200 and "12345" in page.text
    tx = re.search(r'href="/transaction/([^"]+)"', page.text).group(1)
    assert "browser test" in client.get("/transaction/" + tx).text
    assert client.get("/statement/export").status_code == 200
    page = client.get("/dashboard")
    assert "Sign in" in client.post("/logout", data={"csrf": csrf(page)}).text


def test_reversal_failure_and_terminal_state(client, account):
    a, b, admin = account(), account(), account(True)
    pay(client, a)
    tx = pay(client, a, "transfer", "1000.00", recipient_wallet_id=b["wallet_id"]).json()
    pay(client, b, "withdraw", "1000.00")
    path = "/api/v1/admin/transactions/" + tx["id"] + "/reverse"
    r = client.post(
        path, headers={**admin["headers"], "Idempotency-Key": str(uuid4())}, json={"reference": "Correction"}
    )
    assert r.status_code == 409 and r.json()["status"] == "failed"
    pay(client, b)
    r = client.post(
        path, headers={**admin["headers"], "Idempotency-Key": str(uuid4())}, json={"reference": "Correction"}
    )
    assert r.status_code == 201
    assert (
        client.post(
            path, headers={**admin["headers"], "Idempotency-Key": str(uuid4())}, json={"reference": "Again"}
        ).status_code
        == 409
    )
    assert balance(client, a) == "1000.00"


def test_cli_management(client, account, monkeypatch):
    a = account()
    for action in ["promote", "deactivate", "activate"]:
        monkeypatch.setattr("sys.argv", ["ledgerx", action, a["email"]])
        cli_main()
    assert client.get("/api/v1/auth/me", headers=a["headers"]).json()["role"] == "admin"


def test_failed_db_and_cache_fallback(client, monkeypatch):
    from sqlalchemy.exc import OperationalError
    from app.database import get_db
    from app.main import app

    class BrokenDB:
        def execute(self, *args):
            raise OperationalError("test", {}, Exception("private connection details"))

    app.dependency_overrides[get_db] = lambda: BrokenDB()
    try:
        r = client.get("/ready")
        assert r.status_code == 503
        assert "private connection" not in r.text
    finally:
        app.dependency_overrides.clear()
    from app.cache import overview_cached

    assert overview_cached(lambda: {"count": 1}) == {"count": 1}


def test_global_reconciliation():
    with Session() as db:
        assert services.reconcile(db)["balanced"]
        assert services.trial_balance(db)["balanced"]
