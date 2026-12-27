# LedgerX

Financial transaction simulation built in Python. No real money or banking connections.

The foundation contains an HTTP API and automated health tests. Financial features have not been implemented in this learning project.

Run these commands in PowerShell from this folder.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000/docs for interactive API documentation. GET /health returns HTTP 200 with status and service fields. This checks that the application can respond, without claiming database readiness.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

## Files and concepts

- `app/__init__.py` marks the application directory as a Python package.
- `app/main.py` creates FastAPI and registers the health route. The decorator connects a GET request to a Python function. Pydantic defines the response fields.
- `tests/test_health.py` sends requests through the application and checks the response and missing-route behavior.
- `requirements.txt` pins the direct dependencies. FastAPI handles routing and validation, Uvicorn serves HTTP, HTTPX supports the test client, and Pytest runs assertions.
- `.gitignore` excludes local dependencies, secrets, and generated files from version control.
- `requirements-lock.txt` records every installed dependency version for reproducible setup. Two tests pass in the isolated environment. Starlette emits a dependency deprecation warning with this AnyIO version, which does not fail these checks.

## Roadmap

Foundation is the current phase. Next comes the accounting model and ER diagram, PostgreSQL connections and Alembic migrations, followed by authentication, wallets, ledger posting, transfers, concurrency and idempotency, administration, infrastructure, broader testing, and a frontend.

All balances will remain authoritative in PostgreSQL. No financial feature or performance claim should be placed on a resume until implemented and verified.
