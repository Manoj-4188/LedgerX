# Engineering walkthrough

Start with app/schemas.py. Money accepts decimal strings, validates precision, then converts rupees to paise. Exercise yourself by explaining why converting the string "0.10" directly to Decimal avoids a floating-point intermediate.

Read app/api.py next. GET retrieves information. POST creates operations. PATCH changes a wallet's freeze state. Pydantic rejects malformed requests with 422. Authentication failures use 401, role failures 403, missing resources 404, business conflicts 409, and infrastructure failures 503.

Follow a deposit into app/services.py. Session.begin establishes the commit boundary. The service acquires the idempotency lock, checks an existing fingerprint, locks the wallet, validates funds and freeze state, changes the balance, posts the journal and entries, saves the response, and commits. An exception unwinds this context and rolls everything back.

The idempotency key answers whether a request is a retry. The fingerprint answers whether the retry means the same operation. Matching retries return the stored status and response, including a previously failed business outcome. A retry after a lost success response does not move money twice.

A wallet lock makes a concurrent operation wait. Under READ COMMITTED, the waiting operation then reads the committed balance. SQLAlchemy's populate_existing refreshes an object that the session might already have loaded. Locking wallets in sorted UUID order reduces deadlock risk. PostgreSQL deadlocks and serialization failures cause a bounded retry of the entire operation.

The schema uses one journal and exactly two entries per posted transaction. This is a deliberate scope choice for simple wallet movements. Multi-leg fee or tax allocation would require expanding the two-entry constraint while retaining the balanced-total invariant.

A reversal is a new transaction with opposite debit and credit directions. The original record retains its financial fields and changes status to reversed. A unique reversal link prevents multiple successful reversals. A failed reversal does not consume this link.

Reconciliation checks stored wallet balances against posted entries. Trial balance sums debits and credits across all accounts. A balanced trial balance alone does not prove that funds went to the correct account, which is why account-mapping constraints and authorization tests also matter.

Tests use real PostgreSQL. Review tests/test_finance.py for a barrier that starts simultaneous requests, and for the injected crash that tests rollback. The deadlock retry test injects PostgreSQL's deadlock error classification. It does not claim to have reproduced an actual database deadlock.

Resume wording supported by this implementation can describe atomic simulated INR transfers, double-entry posting, row locking, idempotency, compensating reversals, PostgreSQL integration tests, and a server-rendered dashboard. Keep the test report alongside any metrics. Avoid claims of production banking readiness, real payment processing, independently audited security, or public deployment.

Suggested practice tasks are to trace one transfer through every table, calculate the entries for a withdrawal by hand, explain a failed duplicate request, and add a test for an invalid reference length.
