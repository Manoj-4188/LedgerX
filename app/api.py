import csv
import io
from datetime import datetime
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import JSONResponse, Response
from sqlalchemy import select, or_, text
from .database import get_db
from .models import User, Wallet, Transaction, Audit
from .security import current, admin
from .schemas import Register, Login, Money, Transfer, Reversal
from . import services

router = APIRouter(prefix="/api/v1")


def user_json(user):
    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "role": user.role,
        "is_active": user.is_active,
        "created_at": user.created_at,
    }


@router.post("/auth/register", status_code=201, tags=["Authentication"])
def register(body: Register):
    return services.register(body)


@router.post("/auth/login", tags=["Authentication"])
def login(body: Login):
    return services.login(body)


@router.get("/auth/me", tags=["Authentication"])
def me(user=Depends(current)):
    return user_json(user)


@router.get("/wallets/me", tags=["Wallets"])
@router.get("/wallets/me/balance", tags=["Wallets"])
def wallet(user=Depends(current), db=Depends(get_db)):
    return services.wallet_json(services.my_wallet(db, user.id))


def key(value: str = Header(alias="Idempotency-Key", pattern=r"^[A-Za-z0-9._:-]{1,100}$")):
    return value


def payment(user, token, kind, body, recipient=None):
    result, status = services.post(user.id, token, kind, body.paise, recipient, body.reference)
    return JSONResponse(result, status_code=status)


@router.post("/transactions/deposit", tags=["Transactions"], status_code=201)
def deposit(body: Money, user=Depends(current), token=Depends(key)):
    return payment(user, token, "deposit", body)


@router.post("/transactions/withdraw", tags=["Transactions"], status_code=201)
def withdraw(body: Money, user=Depends(current), token=Depends(key)):
    return payment(user, token, "withdraw", body)


@router.post("/transactions/transfer", tags=["Transactions"], status_code=201)
def transfer(body: Transfer, user=Depends(current), token=Depends(key)):
    return payment(user, token, "transfer", body, body.recipient_wallet_id)


@router.post("/admin/transactions/{transaction_id}/reverse", tags=["Administration"], status_code=201)
def reverse(transaction_id: UUID, body: Reversal, user=Depends(admin), token=Depends(key)):
    result, status = services.post(
        user.id, token, "reversal", reference=body.reference, reversal_of=transaction_id
    )
    return JSONResponse(result, status_code=status)


def history_query(
    user, db, kind=None, status=None, start=None, end=None, search=None, offset=0, limit=50, all_users=False
):
    query = select(Transaction)
    if not all_users:
        own = services.my_wallet(db, user.id)
        query = query.where(or_(Transaction.sender_id == own.id, Transaction.receiver_id == own.id))
    if kind:
        query = query.where(Transaction.kind == kind)
    if status:
        query = query.where(Transaction.status == status)
    if start:
        query = query.where(Transaction.created_at >= start)
    if end:
        query = query.where(Transaction.created_at <= end)
    if search:
        query = query.where(Transaction.reference.contains(search, autoescape=True))
    return [
        services.transaction_json(t)
        for t in db.scalars(
            query.order_by(Transaction.created_at.desc(), Transaction.id.desc()).offset(offset).limit(limit)
        )
    ]


@router.get("/transactions", tags=["Transactions"])
def history(
    kind: Literal["deposit", "withdraw", "transfer", "reversal"] | None = None,
    status: Literal["completed", "failed", "reversed"] | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    search: str | None = Query(None, max_length=200),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    user=Depends(current),
    db=Depends(get_db),
):
    return history_query(user, db, kind, status, start, end, search, offset, limit)


@router.get("/transactions/{transaction_id}", tags=["Transactions"])
def detail(transaction_id: UUID, user=Depends(current), db=Depends(get_db)):
    own = services.my_wallet(db, user.id)
    tx = db.get(Transaction, transaction_id)
    if not tx or own.id not in (tx.sender_id, tx.receiver_id):
        raise HTTPException(404, "Transaction not found")
    return services.transaction_json(tx)


def statement_rows(db, actor, offset, limit):
    own = services.my_wallet(db, actor)
    return [
        dict(r)
        for r in db.execute(
            text("""
        WITH statement AS (
          SELECT e.id,t.id AS transaction_id,t.created_at,t.kind,t.reference,e.side,
          CASE WHEN e.side='credit' THEN e.amount ELSE -e.amount END AS change_paise,
          sum(CASE WHEN e.side='credit' THEN e.amount ELSE -e.amount END)
            OVER (ORDER BY e.id)::bigint AS balance_paise
          FROM entries e JOIN journals j ON j.id=e.journal_id
          JOIN transactions t ON t.id=j.transaction_id WHERE e.account_id=:account
        ) SELECT * FROM statement ORDER BY id DESC LIMIT :limit OFFSET :offset
    """),
            {"account": own.account_id, "limit": limit, "offset": offset},
        ).mappings()
    ]


@router.get("/ledger/entries", tags=["Ledger"])
@router.get("/ledger/statement", tags=["Ledger"])
def statement(
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    user=Depends(current),
    db=Depends(get_db),
):
    return {"currency": "INR", "items": statement_rows(db, user.id, offset, limit)}


@router.get("/ledger/statement/export", tags=["Ledger"])
def export(
    offset: int = Query(0, ge=0),
    limit: int = Query(1000, ge=1, le=10000),
    user=Depends(current),
    db=Depends(get_db),
):
    rows = statement_rows(db, user.id, offset, limit)
    fields = [
        "id",
        "transaction_id",
        "created_at",
        "kind",
        "reference",
        "side",
        "change_paise",
        "balance_paise",
    ]
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=fields)
    writer.writeheader()
    for row in rows:
        # Prevent spreadsheet formula execution in user-controlled references.
        if row["reference"].startswith(("=", "+", "-", "@", "\t", "\r", "\n")):
            row["reference"] = "'" + row["reference"]
        writer.writerow(row)
    return Response(
        stream.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="ledgerx-statement.csv"'},
    )


@router.get("/admin/users", tags=["Administration"])
def users(
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    user=Depends(admin),
    db=Depends(get_db),
):
    return [
        user_json(u)
        for u in db.scalars(select(User).order_by(User.created_at, User.id).offset(offset).limit(limit))
    ]


@router.get("/admin/wallets", tags=["Administration"])
def wallets(
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    user=Depends(admin),
    db=Depends(get_db),
):
    return [
        services.wallet_json(w)
        for w in db.scalars(select(Wallet).order_by(Wallet.id).offset(offset).limit(limit))
    ]


@router.patch("/admin/wallets/{wallet_id}/freeze", tags=["Administration"])
def freeze(wallet_id: UUID, user=Depends(admin)):
    return services.freeze(user.id, wallet_id, True)


@router.patch("/admin/wallets/{wallet_id}/unfreeze", tags=["Administration"])
def unfreeze(wallet_id: UUID, user=Depends(admin)):
    return services.freeze(user.id, wallet_id, False)


@router.get("/admin/transactions", tags=["Administration"])
def transactions(
    status: Literal["completed", "failed", "reversed"] | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    user=Depends(admin),
    db=Depends(get_db),
):
    return history_query(user, db, status=status, offset=offset, limit=limit, all_users=True)


@router.get("/admin/audit-logs", tags=["Administration"])
def audit(
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    user=Depends(admin),
    db=Depends(get_db),
):
    rows = db.scalars(select(Audit).order_by(Audit.id.desc()).offset(offset).limit(limit))
    return [
        {
            "id": a.id,
            "actor_id": a.actor_id,
            "action": a.action,
            "entity_id": a.entity_id,
            "details": a.details,
            "created_at": a.created_at,
        }
        for a in rows
    ]


@router.get("/admin/reconciliation", tags=["Administration"])
def reconciliation(user=Depends(admin), db=Depends(get_db)):
    return services.reconcile(db)


@router.get("/admin/trial-balance", tags=["Administration"])
def trial(user=Depends(admin), db=Depends(get_db)):
    return services.trial_balance(db)


@router.get("/admin/overview", tags=["Administration"])
def overview(user=Depends(admin), db=Depends(get_db)):
    from .cache import overview_cached

    return overview_cached(lambda: overview_database(db))


def overview_database(db):
    return dict(
        db.execute(
            text("""
        SELECT (SELECT count(*) FROM users) AS users,
        (SELECT count(*) FROM wallets) AS wallets,
        count(*) AS transactions,
        count(*) FILTER (WHERE status='failed') AS failed,
        coalesce(sum(amount) FILTER (WHERE status IN ('completed','reversed')),0)::bigint AS volume_paise
        FROM transactions
    """)
        )
        .mappings()
        .one()
    )
