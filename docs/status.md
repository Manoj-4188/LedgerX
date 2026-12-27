# Verification and remaining work

Implemented and locally verified are the FastAPI application, PostgreSQL schema, Alembic migration, authentication, automatic wallets, simulated deposits and withdrawals, atomic transfers, double-entry posting, concurrent request handling, idempotency, rollback, compensating reversals, administrative roles, wallet freezing, financial reporting, CSV export, structured request logging and server-rendered form workflows.

The test report contains 36 passing tests and one skipped live Redis integration test, with 95% application statement coverage. PostgreSQL 18.6 and Python 3.13.9 were used on Windows. Coverage measures exercised lines, not proof of correctness.

The concurrency suite checks simultaneous overspending, identical requests, opposite-direction transfers and deposits with withdrawals. A bounded deadlock retry is tested by injecting PostgreSQL's retryable error classification. The suite does not claim a reproduced live deadlock.

The local HTTP benchmark sent 50 transfers from four worker threads to one Uvicorn process and a local PostgreSQL instance. It measured approximately 20.51 requests per second, 129.59 ms median, 424.24 ms P95 and zero errors. It excludes account setup and initial deposits. Results are environment-specific and too small to establish production capacity.

Compose configuration passes validation. Docker engine access is denied, so a container build and container runtime remain unverified. The GitHub workflow defines PostgreSQL, Redis, lint, tests, coverage and image build, but no remote workflow has run.

Redis code provides shared rate limiting and administrative count caching. Redis outage behavior is tested through an injected failure. Live Redis behavior remains unverified locally and is covered by the optional integration test in CI.

The UI's HTTP and form flows are tested. Screenshot-based visual verification could not finish because the browser tool timed out. No public deployment, hosted repository, demonstration video, backup restoration drill or independent security review has been completed.

See README.md for setup and limitations. The current workspace can be restarted with scripts/start-workspace.ps1. Future work can build on this completed local simulation without treating unverified deployment steps as finished.
