# LedgerX — Transaction Processing and Double-Entry Financial Ledger System

LedgerX is a local financial simulation built with Python, FastAPI, PostgreSQL, SQLAlchemy, Alembic, Redis and Jinja2. It never connects to banks or processes real payments.

The application supports registration with automatic wallet creation, Argon2 password hashing, expiring JWTs, account status and roles, deposits, withdrawals, transfers, row locks, idempotency, balanced ledger entries, reversals, failed transaction records, wallet freezing, history filters, statements and CSV export. Administration exposes users, wallets, transaction monitoring, audit logs, reconciliation and trial balance.

Open http://127.0.0.1:8017 for the local dashboard and http://127.0.0.1:8017/docs for Swagger. The dashboard includes login, registration, wallet operations, recent history, transaction details, statements and administration. Advanced filters, audit pagination and reversal operations are available in Swagger.

## Run locally on Windows

Execute commands in the directory containing this README. PostgreSQL must already be running with separate application and test databases.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
Copy-Item .env.example .env
```

Set DATABASE_URL to your PostgreSQL connection. Generate a JWT secret with the following command, then put its output in .env. Do not commit .env.

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
.\scripts\start.ps1
```

The startup script applies Alembic migrations and runs Uvicorn on port 8017. Existing local setup already has an ignored .env and uses the isolated PostgreSQL cluster under the workspace work directory on port 55439. That cluster is separate from the Windows PostgreSQL service. Start that cluster again after a machine restart before using the startup script.

Register through the dashboard. Each account starts with a zero balance. Make a simulated deposit to explore the system. To grant a locally registered account administrator access, run the trusted CLI.

```powershell
.\.venv\Scripts\python.exe -m app.cli promote YOUR_REGISTERED_EMAIL
```

The CLI also supports activate and deactivate. Administrator access permits freezing, reporting and compensating reversals, with no endpoint for rewriting posted entries.

## Docker

Set POSTGRES_PASSWORD to a random URL-safe password and JWT_SECRET in .env, then run from this folder.

```powershell
docker compose up --build -d
```

The dashboard is available at http://127.0.0.1:8000. PostgreSQL and Redis remain on the Compose network. A one-time migration service must succeed before the API starts. Redis supplies rate limiting and a ten-second cache for administrative counts. Every financial balance comes from PostgreSQL.

Docker Compose configuration was validated locally. The Docker engine denied access, so container startup and image build have not been verified here. GitHub Actions is configured to build the image and run PostgreSQL and Redis tests, but has not been run remotely.

## Verification

Use a dedicated PostgreSQL database whose name contains test. Tests append synthetic accounts and transactions, preserving immutable history. They do not erase an existing database.

```powershell
.\scripts\test.ps1 -TestDatabaseUrl 'postgresql+psycopg2://USER:PASSWORD@localhost:5432/ledgerx_test'
.\.venv\Scripts\python.exe -m ruff check .
```

Set REDIS_TEST_URL to a dedicated Redis database to enable its live integration test. The remaining tests use a local limiter or an injected Redis failure.

See docs/test-results.txt for measured test coverage and results, and docs/performance.json for the local 50-request, four-worker transfer workload. This small Windows loopback benchmark measures one development run. It is not a production capacity estimate. Run scripts/load_test.py to repeat it against a simulation instance.

API and HTML form flows are tested automatically. Browser screenshot inspection timed out and remains unverified. The known Starlette/AnyIO deprecation warning is filtered in Pytest configuration.

## Important engineering decisions

Amounts arrive as strings such as "500.00". Decimal validates them and integer paise is stored in BIGINT. Non-positive amounts, excess precision and values over INR 1,000,000 are rejected.

A wallet is a liability account. Deposits debit simulation cash and credit the wallet. Transfers debit the sender and credit the recipient. Every posting has exactly two entries, and a PostgreSQL deferred trigger verifies balance and account mapping at commit. The stored wallet balance is updated atomically with ledger entries and independently checked by reconciliation.

Successful and failed business results are persisted with an actor-scoped idempotency key and request fingerprint. Matching retries return the original result. Changed payloads return 409. Infrastructure failures roll back and return a retryable error.

Transactions move from pending to completed or failed. Pending is an internal state that cannot commit. A successful compensating transaction moves its original from completed to reversed. Failed and reversed transactions are terminal. Financial journal rows and audit records reject updates, deletes and truncation.

Wallets lock in UUID order. Same-key requests serialize using PostgreSQL advisory locks. Deadlock and serialization exceptions retry the whole transaction up to three times. Lock timeouts return 503.

The local in-process rate limiter supports one worker. Configure Redis for shared limits. A configured Redis outage rejects limited requests with 503. Administrative cache failure falls back to PostgreSQL.

The HTML interface uses Jinja2, HttpOnly cookies and signed CSRF form tokens. API authentication requires an explicit bearer token. Tokens last 30 minutes. Logout clears the browser cookie, but a copied token remains valid until expiration or account deactivation.

## File guide

- app/main.py assembles routes, static assets, rate limiting, request logging and safe error handling.
- app/config.py reads validated environment configuration.
- app/database.py owns the SQLAlchemy engine and session factory.
- app/models.py defines entity mappings, keys, indexes and checks.
- app/schemas.py validates request bodies and monetary precision.
- app/security.py implements password hashing, tokens and role checks.
- app/services.py contains financial operations, transaction boundaries, reversals and reconciliation.
- app/api.py maps versioned REST endpoints to services and database reads.
- app/web.py renders HTML and validates form submissions.
- app/cache.py caches only administration counts.
- app/limiter.py implements Redis and local request limits.
- app/cli.py provides trusted local role and account-status management.
- app/templates and app/static hold the dashboard markup and stylesheet.
- migrations contains a frozen SQL baseline and database integrity triggers, applied by Alembic.
- tests verifies financial, security, concurrency, database and UI behavior.
- scripts contains startup, test and measured-load commands.
- docs/design.md contains the ER diagram and accounting model.
- docs/interview-guide.md explains the code and gives learning exercises.
- docs/api-examples.http contains sample requests usable as a Postman reference.
- requirements.txt lists direct dependencies and requirements-lock.txt pins the full verified environment.
- Dockerfile, docker-compose.yml and .github/workflows/ci.yml define packaging and automated verification.
- pyproject.toml configures tests and linting. Ignore files exclude secrets and generated files.

## Remaining deployment work

This is a functional local simulation. Public deployment, TLS configuration, restricted database runtime roles, backup/restore drills, migration rollout procedures, alerting and independent security review are not completed. The database owner can override integrity triggers, so production privileges must be separated. Database schema changes require new Alembic revisions rather than editing revision 001.

Statement CSV exports are limited to 10,000 rows per request. The API supports offsets for further batches. Administration HTML shows the latest 100 wallets and transactions, with full pagination exposed through the API.

GitHub publication and cloud deployment require a destination and credentials. No repository or service has been published externally. No real payment service is integrated.

Sources informing the implementation include [PostgreSQL row locking](https://www.postgresql.org/docs/18/explicit-locking.html) and [FastAPI JWT authentication](https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/).
