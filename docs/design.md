# LedgerX architecture and database design

The application is a modular monolith. HTTP routes validate requests, services own business decisions, and SQLAlchemy manages PostgreSQL transactions. INR is the only currency.

Money enters the API as a decimal string with up to two decimal places. Python Decimal validates it and converts it to integer paise. BIGINT stores amounts without rounding. Requests greater than INR 1,000,000 are rejected.

Wallets represent liabilities owed to users. A deposit debits the simulation cash asset and credits a wallet liability. A withdrawal reverses those directions. A transfer debits the sender liability and credits the receiver liability. Assets increase on debit, liabilities increase on credit.

```mermaid
erDiagram
    USERS ||--|| WALLETS : owns
    WALLETS ||--|| ACCOUNTS : maps_to
    USERS ||--o{ TRANSACTIONS : initiates
    TRANSACTIONS ||--o| JOURNALS : posts
    JOURNALS ||--|{ ENTRIES : contains
    ACCOUNTS ||--o{ ENTRIES : receives
    USERS ||--o{ IDEMPOTENCY : scopes
    IDEMPOTENCY ||--|| TRANSACTIONS : records
    USERS ||--o{ AUDIT : acts
```

UUID primary keys identify entities. Foreign keys prevent orphan records. Unique email, wallet owner, account code, journal transaction, and actor/idempotency key constraints express cardinality. History indexes cover sender, receiver, creation time and account entries.

The wallet balance is a transactional projection. A posting updates the balance, journal, two entries, transaction status, idempotent response, and audit event in one commit. Reconciliation independently sums entries and compares this projection. Redis never holds authoritative balances.

READ COMMITTED with SELECT FOR UPDATE serializes wallet operations. Both wallets lock in UUID order. A transaction-level advisory lock serializes identical actor/key requests before checking persisted responses. Fingerprints cover operation, amount, destination and reference. Failed business decisions are persisted with the original response. Infrastructure failures roll back everything and may be retried with the same key.

Transactions begin pending and move to completed or failed. Completed transactions can become reversed only when a separate compensating transaction posts successfully. Failed and reversed states are terminal. Pending records are never intentionally committed. Reversals require sufficient funds and unfrozen affected wallets.

PostgreSQL deferred constraint triggers check balanced journals and completed transaction structure at commit. Triggers reject edits or deletion of journal entries, ledger entries and audit events. Database owners can disable triggers, so operational database access still requires trusted administration.

Tokens expire after 30 minutes. Argon2 hashes passwords. Roles and active status are read from the database for every authenticated request. Redis provides shared rate limiting in Docker. Local development has a bounded in-process limiter, unsuitable for multiple workers.

The dashboard uses server-rendered Jinja2 with normal HTML forms. An HttpOnly session cookie stores the JWT. Signed CSRF tokens protect form submissions. Production deployments must enable secure cookies and terminate HTTPS.

Useful references include [PostgreSQL locking](https://www.postgresql.org/docs/18/explicit-locking.html) and [FastAPI authentication](https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/).
