import hashlib
import json
import time
from datetime import datetime, timezone
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, OperationalError
from .database import Session
from .models import User, Wallet, Account, Transaction, Journal, Entry, Idempotency, Audit
from .schemas import rupees
from .security import hasher, verify_password, dummy_hash, token

CASH_CODE = "SIMULATION_CASH"


def record(db, actor, action, entity=None, details=None):
    db.add(Audit(actor_id=actor, action=action, entity_id=entity, details=details or {}))


def register(body):
    with Session.begin() as db:
        user = User(
            id=uuid4(), email=body.email, full_name=body.full_name, password_hash=hasher.hash(body.password)
        )
        account = Account(
            id=uuid4(), code="WALLET_" + str(user.id), name="Wallet liability", type="liability"
        )
        wallet = Wallet(id=uuid4(), user_id=user.id, account_id=account.id)
        try:
            db.add(user)
            db.add(account)
            db.flush()
            db.add(wallet)
            record(db, user.id, "user.registered", user.id)
            db.flush()
        except IntegrityError:
            raise HTTPException(409, "Email already registered")
        return {"id": str(user.id), "email": user.email, "wallet_id": str(wallet.id)}


def login(body):
    with Session.begin() as db:
        user = db.scalar(select(User).where(User.email == body.email))
        valid = verify_password(user.password_hash if user else dummy_hash, body.password)
        if not valid or not user or not user.is_active:
            raise HTTPException(401, "Invalid credentials")
        record(db, user.id, "user.login", user.id)
        return {"access_token": token(user.id), "token_type": "bearer", "expires_in": 1800}


def my_wallet(db, actor):
    wallet = db.scalar(select(Wallet).where(Wallet.user_id == actor))
    if not wallet:
        raise HTTPException(404, "Wallet not found")
    return wallet


def wallet_json(wallet):
    return {
        "id": str(wallet.id),
        "user_id": str(wallet.user_id),
        "currency": "INR",
        "status": wallet.status,
        "balance": rupees(wallet.balance),
    }


def transaction_json(tx):
    return {
        "id": str(tx.id),
        "sender_wallet_id": str(tx.sender_id) if tx.sender_id else None,
        "receiver_wallet_id": str(tx.receiver_id) if tx.receiver_id else None,
        "type": tx.kind,
        "amount": rupees(tx.amount),
        "currency": tx.currency,
        "status": tx.status,
        "reference": tx.reference,
        "failure_reason": tx.failure_reason,
        "created_at": tx.created_at.isoformat(),
        "completed_at": tx.completed_at.isoformat() if tx.completed_at else None,
        "reversal_of": str(tx.reversal_of) if tx.reversal_of else None,
    }


def fingerprint(payload):
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _inject_failure():
    """Test seam for a crash between balance mutation and journal posting."""


def post(actor, key, kind, amount=None, recipient=None, reference="", reversal_of=None):
    payload = dict(
        kind=kind, amount=amount, recipient=str(recipient), reference=reference, reversal_of=str(reversal_of)
    )
    # Retry the whole transaction only for retryable PostgreSQL concurrency errors.
    for attempt in range(3):
        try:
            return _post(actor, key, payload)
        except OperationalError as exc:
            if getattr(exc.orig, "pgcode", None) not in ("40P01", "40001") or attempt == 2:
                raise
            time.sleep(0.02 * (attempt + 1))


def _post(actor, key, payload):
    with Session.begin() as db:
        db.execute(text("SET LOCAL lock_timeout='5s'"))
        db.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:scope,0))"),
            {"scope": str(actor) + ":" + key},
        )
        digest = fingerprint(payload)
        existing = db.scalar(select(Idempotency).where(Idempotency.actor_id == actor, Idempotency.key == key))
        if existing:
            if existing.fingerprint != digest:
                raise HTTPException(409, "Idempotency key reused with different payload")
            return existing.response, existing.status_code
        own = my_wallet(db, actor)
        kind, amount, reference = payload["kind"], payload["amount"], payload["reference"]
        sender = None if kind == "deposit" else own.id
        receiver = own.id if kind == "deposit" else None
        original = None
        if kind == "transfer":
            from uuid import UUID

            receiver = UUID(payload["recipient"])
            if sender == receiver:
                raise HTTPException(422, "Cannot transfer to the same wallet")
        if kind == "reversal":
            from uuid import UUID

            original = db.scalar(
                select(Transaction).where(Transaction.id == UUID(payload["reversal_of"])).with_for_update()
            )
            if not original:
                raise HTTPException(404, "Transaction not found")
            if original.status != "completed" or original.kind == "reversal":
                raise HTTPException(409, "Only completed original transactions can be reversed")
            sender, receiver, amount = original.receiver_id, original.sender_id, original.amount
        ids = [i for i in (sender, receiver) if i]
        wallets = {
            w.id: w
            for w in db.scalars(
                select(Wallet)
                .where(Wallet.id.in_(ids))
                .order_by(Wallet.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        }
        if len(wallets) != len(set(ids)):
            raise HTTPException(404, "Recipient wallet not found")
        tx = Transaction(
            id=uuid4(),
            actor_id=actor,
            sender_id=sender,
            receiver_id=receiver,
            kind=kind,
            amount=amount,
            reference=reference,
            reversal_of=original.id if original else None,
        )
        db.add(tx)
        db.flush()
        reason = None
        if any(w.status == "frozen" for w in wallets.values()):
            reason = "Wallet is frozen"
        elif sender and wallets[sender].balance < amount:
            reason = "Insufficient funds"
        if reason:
            tx.status, tx.failure_reason = "failed", reason
            # A failed reversal must not consume the unique successful reversal link.
            tx.reversal_of = None
        else:
            if sender:
                wallets[sender].balance -= amount
            if receiver:
                wallets[receiver].balance += amount
            _inject_failure()
            cash = db.scalar(select(Account).where(Account.code == CASH_CODE))
            journal = Journal(id=uuid4(), transaction_id=tx.id)
            db.add(journal)
            db.flush()
            db.add_all(
                [
                    Entry(
                        journal_id=journal.id,
                        account_id=wallets[sender].account_id if sender else cash.id,
                        side="debit",
                        amount=amount,
                    ),
                    Entry(
                        journal_id=journal.id,
                        account_id=wallets[receiver].account_id if receiver else cash.id,
                        side="credit",
                        amount=amount,
                    ),
                ]
            )
            tx.status = "completed"
            tx.completed_at = datetime.now(timezone.utc)
            if original:
                original.status = "reversed"
        db.flush()
        response = transaction_json(tx)
        code = 409 if reason else 201
        db.add(
            Idempotency(
                actor_id=actor,
                key=key,
                fingerprint=digest,
                transaction_id=tx.id,
                response=response,
                status_code=code,
            )
        )
        record(db, actor, "transaction." + tx.status, tx.id)
        return response, code


def freeze(actor, wallet_id, frozen):
    with Session.begin() as db:
        wallet = db.scalar(select(Wallet).where(Wallet.id == wallet_id).with_for_update())
        if not wallet:
            raise HTTPException(404, "Wallet not found")
        wallet.status = "frozen" if frozen else "active"
        record(db, actor, "wallet." + wallet.status, wallet.id)
        return wallet_json(wallet)


def reconcile(db):
    rows = (
        db.execute(
            text("""
        SELECT w.id, w.balance AS stored_paise,
        coalesce(sum(CASE WHEN e.side='credit' THEN e.amount ELSE -e.amount END),0)::bigint AS ledger_paise
        FROM wallets w LEFT JOIN entries e ON e.account_id=w.account_id
        GROUP BY w.id HAVING w.balance<>coalesce(sum(CASE WHEN e.side='credit' THEN e.amount ELSE -e.amount END),0)
    """)
        )
        .mappings()
        .all()
    )
    return {"balanced": not rows, "mismatches": [dict(r) for r in rows]}


def trial_balance(db):
    rows = (
        db.execute(
            text("""
        SELECT a.code,a.type,coalesce(sum(e.amount) FILTER (WHERE e.side='debit'),0)::bigint AS debits,
        coalesce(sum(e.amount) FILTER (WHERE e.side='credit'),0)::bigint AS credits
        FROM accounts a LEFT JOIN entries e ON e.account_id=a.id GROUP BY a.id ORDER BY a.code
    """)
        )
        .mappings()
        .all()
    )
    return {
        "accounts": [dict(r) for r in rows],
        "total_debits_paise": sum(r.debits for r in rows),
        "total_credits_paise": sum(r.credits for r in rows),
        "balanced": sum(r.debits - r.credits for r in rows) == 0,
    }
