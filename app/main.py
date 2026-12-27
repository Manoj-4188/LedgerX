import json
import logging
import time
from pathlib import Path
from uuid import uuid4
from fastapi import FastAPI, Request, HTTPException, Depends
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from .config import settings
from .database import get_db
from .api import router
from .web import router as web_router
from .limiter import RateLimiter

app = FastAPI(
    title="LedgerX",
    version="1.0.0",
    description="Simulated INR only. Amounts are decimal strings. Supply Idempotency-Key for financial operations.",
)
app.include_router(router)
app.include_router(web_router)
app.mount("/static", StaticFiles(directory=Path(__file__).with_name("static")), name="static")
limiter = RateLimiter()
logger = logging.getLogger("ledgerx")
logging.basicConfig(level=logging.INFO, format="%(message)s")


@app.middleware("http")
async def observe(request: Request, call_next):
    request_id, start = str(uuid4()), time.monotonic()
    auth_path = request.url.path in ("/login", "/register", "/api/v1/auth/login", "/api/v1/auth/register")
    if request.method != "GET" or request.url.path.startswith("/api/"):
        limit = settings().auth_rate_limit if auth_path else settings().rate_limit
        allowed = limiter.allow(
            (request.client.host if request.client else "unknown") + (":auth" if auth_path else ":api"), limit
        )
        if allowed is not True:
            return JSONResponse(
                {
                    "error": {
                        "message": "Rate limit exceeded" if allowed is False else "Rate limiter unavailable"
                    }
                },
                status_code=429 if allowed is False else 503,
                headers={"Retry-After": "60"},
            )
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Cache-Control"] = "no-store"
    if not request.url.path.startswith(("/docs", "/redoc")):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self'; frame-ancestors 'none'; form-action 'self'"
        )
    route = request.scope.get("route")
    logger.info(
        json.dumps(
            {
                "event": "request",
                "request_id": request_id,
                "route": getattr(route, "path", "unmatched"),
                "method": request.method,
                "status": response.status_code,
                "duration_ms": round((time.monotonic() - start) * 1000, 2),
            }
        )
    )
    return response


@app.exception_handler(HTTPException)
async def http_error(request, exc):
    if exc.status_code == 401 and not request.url.path.startswith("/api/"):
        return RedirectResponse("/login", 303)
    return JSONResponse({"error": {"message": exc.detail}}, status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    return JSONResponse(
        {
            "error": {
                "message": "Invalid request",
                "fields": [{"location": list(e["loc"]), "message": e["msg"]} for e in exc.errors()],
            }
        },
        status_code=422,
    )


@app.exception_handler(SQLAlchemyError)
async def database_error(request, exc):
    logger.error(json.dumps({"event": "database_failure", "type": type(exc).__name__}))
    return JSONResponse(
        {"error": {"message": "Database operation failed. Retry using the same idempotency key."}},
        status_code=503,
    )


@app.exception_handler(Exception)
async def unexpected_error(request, exc):
    logger.error(json.dumps({"event": "unexpected_failure", "type": type(exc).__name__}))
    return JSONResponse(
        {"error": {"message": "Unexpected error. Retry using the same idempotency key."}}, status_code=500
    )


@app.get("/health", tags=["System"])
def health():
    return {"status": "ok", "service": "LedgerX"}


@app.get("/ready", tags=["System"])
def ready(db=Depends(get_db)):
    db.execute(text("SELECT 1 FROM alembic_version"))
    return {"status": "ready"}
