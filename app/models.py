from uuid import uuid4
from sqlalchemy import (
    Column,
    String,
    Boolean,
    BigInteger,
    DateTime,
    ForeignKey,
    UUID,
    CheckConstraint,
    UniqueConstraint,
    JSON,
    func,
)
from .database import Base


def uid():
    return Column(UUID, primary_key=True, default=uuid4)


def timestamp():
    return Column(DateTime(timezone=True), nullable=False, server_default=func.clock_timestamp())


class User(Base):
    __tablename__ = "users"
    id = uid()
    full_name = Column(String(100), nullable=False)
    email = Column(String(254), nullable=False, unique=True)
    password_hash = Column(String, nullable=False)
    role = Column(String, nullable=False, default="user")
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = timestamp()
    __table_args__ = (CheckConstraint("role IN ('user','admin')"),)


class Account(Base):
    __tablename__ = "accounts"
    id = uid()
    code = Column(String, nullable=False, unique=True)
    name = Column(String, nullable=False)
    type = Column(String, nullable=False)
    currency = Column(String, nullable=False, default="INR")
    __table_args__ = (CheckConstraint("type IN ('asset','liability')"), CheckConstraint("currency='INR'"))


class Wallet(Base):
    __tablename__ = "wallets"
    id = uid()
    user_id = Column(ForeignKey("users.id"), nullable=False, unique=True)
    account_id = Column(ForeignKey("accounts.id"), nullable=False, unique=True)
    status = Column(String, nullable=False, default="active")
    balance = Column(BigInteger, nullable=False, default=0)
    created_at = timestamp()
    __table_args__ = (CheckConstraint("balance>=0"), CheckConstraint("status IN ('active','frozen')"))


class Transaction(Base):
    __tablename__ = "transactions"
    id = uid()
    actor_id = Column(ForeignKey("users.id"), nullable=False)
    sender_id = Column(ForeignKey("wallets.id"), index=True)
    receiver_id = Column(ForeignKey("wallets.id"), index=True)
    kind = Column(String, nullable=False)
    amount = Column(BigInteger, nullable=False)
    currency = Column(String, nullable=False, default="INR")
    status = Column(String, nullable=False, default="pending")
    reference = Column(String(200), nullable=False, default="")
    failure_reason = Column(String)
    reversal_of = Column(ForeignKey("transactions.id"), unique=True)
    created_at = timestamp()
    completed_at = Column(DateTime(timezone=True))
    __table_args__ = (
        CheckConstraint("amount>0"),
        CheckConstraint("currency='INR'"),
        CheckConstraint("kind IN ('deposit','withdraw','transfer','reversal')"),
        CheckConstraint("status IN ('pending','completed','failed','reversed')"),
        CheckConstraint("sender_id IS NULL OR receiver_id IS NULL OR sender_id<>receiver_id"),
    )


class Journal(Base):
    __tablename__ = "journals"
    id = uid()
    transaction_id = Column(ForeignKey("transactions.id"), nullable=False, unique=True)
    created_at = timestamp()


class Entry(Base):
    __tablename__ = "entries"
    id = Column(BigInteger, primary_key=True)
    journal_id = Column(ForeignKey("journals.id"), nullable=False, index=True)
    account_id = Column(ForeignKey("accounts.id"), nullable=False, index=True)
    side = Column(String, nullable=False)
    amount = Column(BigInteger, nullable=False)
    __table_args__ = (CheckConstraint("side IN ('debit','credit')"), CheckConstraint("amount>0"))


class Idempotency(Base):
    __tablename__ = "idempotency"
    id = uid()
    actor_id = Column(ForeignKey("users.id"), nullable=False)
    key = Column(String(100), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    transaction_id = Column(ForeignKey("transactions.id"), nullable=False)
    status_code = Column(BigInteger, nullable=False)
    response = Column(JSON, nullable=False)
    __table_args__ = (UniqueConstraint("actor_id", "key"),)


class Audit(Base):
    __tablename__ = "audit"
    id = Column(BigInteger, primary_key=True)
    actor_id = Column(ForeignKey("users.id"), nullable=False)
    action = Column(String, nullable=False)
    entity_id = Column(UUID)
    details = Column(JSON, nullable=False, default=dict)
    created_at = timestamp()
