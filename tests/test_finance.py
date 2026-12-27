from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4, UUID
import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from app.database import Session
from app.models import Wallet, Transaction, Journal, Entry
from app import services


def pay(client, account, kind="deposit", amount="1000.00", key=None, **extra):
    return client.post(
        "/api/v1/transactions/" + kind,
        headers={**account["headers"], "Idempotency-Key": key or str(uuid4())},
        json={"amount": amount, **extra},
    )


def balance(client, account):
    return client.get("/api/v1/wallets/me", headers=account["headers"]).json()["balance"]


def test_deposit_transfer_withdraw(client, account):
    a, b = account(), account()
    assert pay(client, a).status_code == 201
    assert pay(client, a, "transfer", "500.00", recipient_wallet_id=b["wallet_id"]).status_code == 201
    assert pay(client, b, "withdraw", "100.00").status_code == 201
    assert balance(client, a) == "500.00"
    assert balance(client, b) == "400.00"
    with Session() as db:
        assert services.reconcile(db)["balanced"]
        assert services.trial_balance(db)["balanced"]


def test_duplicate_and_conflict(client, account):
    a = account()
    key = str(uuid4())
    first = pay(client, a, key=key)
    assert first.status_code == 201
    assert pay(client, a, key=key).json() == first.json()
    assert pay(client, a, amount="1.00", key=key).status_code == 409
    assert balance(client, a) == "1000.00"


def test_failed_response_is_stable(client, account):
    a = account()
    key = str(uuid4())
    first = pay(client, a, "withdraw", "10.00", key)
    assert first.status_code == 409 and first.json()["status"] == "failed"
    pay(client, a)
    assert pay(client, a, "withdraw", "10.00", key).json() == first.json()
    assert balance(client, a) == "1000.00"


def test_concurrent_overspend(client, account):
    a, b, c = account(), account(), account()
    pay(client, a)
    barrier = Barrier(2)

    def run(dest):
        barrier.wait()
        return pay(client, a, "transfer", "800.00", recipient_wallet_id=dest["wallet_id"]).status_code

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(run, [b, c]))
    assert sorted(results) == [201, 409]
    assert balance(client, a) == "200.00"
    assert sorted([balance(client, b), balance(client, c)]) == ["0.00", "800.00"]


def test_concurrent_duplicates(client, account):
    a = account()
    key = str(uuid4())
    barrier = Barrier(8)

    def run(_):
        barrier.wait()
        return pay(client, a, key=key)

    with ThreadPoolExecutor(8) as pool:
        responses = list(pool.map(run, range(8)))
    assert all(r.status_code == 201 for r in responses)
    assert len({r.json()["id"] for r in responses}) == 1
    assert balance(client, a) == "1000.00"


def test_opposite_transfers(client, account):
    a, b = account(), account()
    pay(client, a)
    pay(client, b)
    barrier = Barrier(2)

    def run(pair):
        source, dest = pair
        barrier.wait()
        return pay(client, source, "transfer", "200.00", recipient_wallet_id=dest["wallet_id"]).status_code

    with ThreadPoolExecutor(2) as pool:
        assert list(pool.map(run, [(a, b), (b, a)])) == [201, 201]
    assert balance(client, a) == balance(client, b) == "1000.00"


def test_concurrent_deposit_withdraw(client, account):
    a = account()
    pay(client, a)
    barrier = Barrier(2)

    def run(kind):
        barrier.wait()
        return pay(client, a, kind, "100.00").status_code

    with ThreadPoolExecutor(2) as pool:
        assert list(pool.map(run, ["deposit", "withdraw"])) == [201, 201]
    assert balance(client, a) == "1000.00"


def test_injected_failure_rolls_back(client, account, monkeypatch):
    a, b = account(), account()
    pay(client, a)

    def fail():
        raise RuntimeError("simulated crash")

    key = str(uuid4())
    with monkeypatch.context() as m:
        m.setattr(services, "_inject_failure", fail)
        assert (
            pay(client, a, "transfer", "300.00", key, recipient_wallet_id=b["wallet_id"]).status_code == 500
        )
    assert balance(client, a) == "1000.00"
    assert balance(client, b) == "0.00"
    assert pay(client, a, "transfer", "300.00", key, recipient_wallet_id=b["wallet_id"]).status_code == 201


def test_freeze_and_reversal(client, account):
    a, b, admin = account(), account(), account(True)
    pay(client, a)
    tx = pay(client, a, "transfer", "250.00", recipient_wallet_id=b["wallet_id"]).json()
    path = "/api/v1/admin/wallets/" + b["wallet_id"]
    assert client.patch(path + "/freeze", headers=admin["headers"]).status_code == 200
    assert pay(client, b, "withdraw", "1.00").status_code == 409
    assert pay(client, a, "transfer", "1.00", recipient_wallet_id=b["wallet_id"]).status_code == 409
    assert client.patch(path + "/unfreeze", headers=admin["headers"]).status_code == 200
    url = "/api/v1/admin/transactions/" + tx["id"] + "/reverse"
    headers = {**admin["headers"], "Idempotency-Key": str(uuid4())}
    result = client.post(url, headers=headers, json={"reference": "Correct test transfer"})
    assert result.status_code == 201, result.text
    assert (
        client.post(url, headers=headers, json={"reference": "Correct test transfer"}).json() == result.json()
    )
    assert balance(client, a) == "1000.00" and balance(client, b) == "0.00"
    assert client.get("/api/v1/transactions/" + tx["id"], headers=a["headers"]).json()["status"] == "reversed"


def test_statement_csv_history(client, account):
    a = account()
    pay(client, a, amount="50.00", reference="=SUM(A1)")
    pay(client, a, "withdraw", "10.00")
    rows = client.get("/api/v1/ledger/statement", headers=a["headers"]).json()["items"]
    assert [r["balance_paise"] for r in rows] == [4000, 5000]
    csv = client.get("/api/v1/ledger/statement/export", headers=a["headers"])
    assert csv.status_code == 200 and "'=SUM(A1)" in csv.text
    history = client.get("/api/v1/transactions?kind=deposit&limit=1", headers=a["headers"]).json()
    assert len(history) == 1 and history[0]["type"] == "deposit"


def test_database_rejects_tampering(client, account):
    a = account()
    tx = pay(client, a).json()
    with Session() as db:
        journal = db.scalar(select(Journal).where(Journal.transaction_id == UUID(tx["id"])))
        journal_id = journal.id
    with pytest.raises(DBAPIError), Session.begin() as db:
        db.execute(text("UPDATE entries SET amount=1 WHERE journal_id=:id"), {"id": journal_id})
    with pytest.raises(DBAPIError), Session.begin() as db:
        db.execute(text("DELETE FROM journals WHERE id=:id"), {"id": journal_id})
    with pytest.raises(DBAPIError), Session.begin() as db:
        db.execute(text("UPDATE transactions SET amount=1 WHERE id=:id"), {"id": tx["id"]})
    with pytest.raises(DBAPIError), Session.begin() as db:
        wallet = db.get(Wallet, UUID(a["wallet_id"]))
        wallet.balance = -1


def test_database_rejects_unbalanced_journal(client, account):
    a = account()
    with pytest.raises(DBAPIError), Session.begin() as db:
        wallet = db.get(Wallet, UUID(a["wallet_id"]))
        tx = Transaction(
            id=uuid4(),
            actor_id=UUID(a["id"]),
            kind="deposit",
            amount=100,
            receiver_id=wallet.id,
            status="completed",
        )
        db.add(tx)
        db.flush()
        j = Journal(id=uuid4(), transaction_id=tx.id)
        db.add(j)
        db.flush()
        db.add(Entry(journal_id=j.id, account_id=wallet.account_id, side="credit", amount=100))


def test_reconciliation_detects_projection_drift(client, account):
    a = account()
    with Session.begin() as db:
        db.get(Wallet, UUID(a["wallet_id"])).balance = 1
    with Session() as db:
        assert not services.reconcile(db)["balanced"]
    with Session.begin() as db:
        db.get(Wallet, UUID(a["wallet_id"])).balance = 0


def test_retryable_deadlock(monkeypatch):
    from sqlalchemy.exc import OperationalError

    class Deadlock(Exception):
        pgcode = "40P01"

    calls = []

    def attempt(*args):
        calls.append(1)
        if len(calls) < 3:
            raise OperationalError("test", {}, Deadlock())
        return {"ok": True}, 201

    monkeypatch.setattr(services, "_post", attempt)
    assert services.post(uuid4(), "key", "deposit", 100) == ({"ok": True}, 201)
    assert len(calls) == 3
