import hashlib
import hmac
import secrets
from pathlib import Path
from uuid import UUID
from fastapi import APIRouter, Depends, Request, HTTPException, Query
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from sqlalchemy import select
from .config import settings
from .database import get_db
from .models import Wallet
from .schemas import Register, Login, Money, Transfer
from .security import current
from . import services
from .api import history_query, overview
from .api import statement_rows, export, detail

router = APIRouter()
templates = Jinja2Templates(directory=str(Path(__file__).with_name("templates")))


def sign(value):
    return hmac.new(settings().jwt_secret.encode(), value.encode(), hashlib.sha256).hexdigest()


def csrf():
    value = secrets.token_urlsafe(24)
    return value + "." + sign(value)


async def form(request):
    data = dict(await request.form())
    value = str(data.pop("csrf", ""))
    cookie = request.cookies.get("csrf", "")
    if "." not in value or not hmac.compare_digest(value, cookie):
        raise HTTPException(403, "Invalid form token")
    raw, signature = value.rsplit(".", 1)
    if not hmac.compare_digest(signature, sign(raw)):
        raise HTTPException(403, "Invalid form token")
    return data


def render(request, template, context=None, status=200):
    nonce = csrf()
    response = templates.TemplateResponse(
        request=request, name=template, context={"csrf": nonce, **(context or {})}, status_code=status
    )
    response.set_cookie("csrf", nonce, httponly=True, samesite="strict", secure=settings().secure_cookies)
    return response


@router.get("/")
def index(request: Request):
    return RedirectResponse("/dashboard" if request.cookies.get("session") else "/login", 303)


@router.get("/login")
def login_page(request: Request):
    return render(request, "login.html")


@router.post("/login")
async def login(request: Request):
    values = await form(request)
    try:
        result = services.login(Login(**values))
    except (HTTPException, ValidationError):
        return render(request, "login.html", {"error": "Check your email and password."}, 400)
    response = RedirectResponse("/dashboard", 303)
    response.set_cookie(
        "session",
        result["access_token"],
        max_age=1800,
        httponly=True,
        samesite="strict",
        secure=settings().secure_cookies,
    )
    return response


@router.get("/register")
def register_page(request: Request):
    return render(request, "register.html")


@router.post("/register")
async def register(request: Request):
    values = await form(request)
    try:
        services.register(Register(**values))
    except (HTTPException, ValidationError):
        return render(
            request,
            "register.html",
            {
                "error": "Registration failed. Use a valid email and a password of 12–128 characters. The email may already be registered."
            },
            400,
        )
    return RedirectResponse("/login", 303)


@router.post("/logout")
async def logout(request: Request):
    await form(request)
    response = RedirectResponse("/login", 303)
    response.delete_cookie("session")
    return response


@router.get("/dashboard")
def dashboard(request: Request, user=Depends(current), db=Depends(get_db)):
    own = services.my_wallet(db, user.id)
    return render(
        request,
        "dashboard.html",
        {
            "user": user,
            "wallet": services.wallet_json(own),
            "transactions": history_query(user, db, limit=20),
            "key": secrets.token_urlsafe(24),
            "message": request.query_params.get("message", ""),
        },
    )


@router.post("/payment")
async def payment(request: Request, user=Depends(current)):
    values = await form(request)
    key = str(values.pop("key", ""))
    if not key or len(key) > 100:
        raise HTTPException(422, "Invalid request key")
    kind = values.pop("kind", "")
    try:
        if kind == "transfer":
            body = Transfer(**values)
            recipient = body.recipient_wallet_id
        elif kind in ("deposit", "withdraw"):
            values.pop("recipient_wallet_id", None)
            body, recipient = Money(**values), None
        else:
            raise HTTPException(422, "Invalid operation")
        result, status = services.post(user.id, key, kind, body.paise, recipient, body.reference)
        message = "Transaction completed." if status == 201 else result["failure_reason"]
    except (HTTPException, ValidationError):
        message = "Request rejected. Check the amount, recipient and request details."
    from urllib.parse import urlencode

    return RedirectResponse("/dashboard?" + urlencode({"message": message}), 303)


@router.get("/administration")
def administration(request: Request, user=Depends(current), db=Depends(get_db)):
    if user.role != "admin":
        raise HTTPException(403, "Administrator required")
    return render(
        request,
        "admin.html",
        {
            "user": user,
            "overview": overview(user, db),
            "reconciliation": services.reconcile(db),
            "trial": services.trial_balance(db),
            "wallets": [
                services.wallet_json(w) for w in db.scalars(select(Wallet).order_by(Wallet.id).limit(100))
            ],
            "transactions": history_query(user, db, limit=100, all_users=True),
        },
    )


@router.post("/administration/freeze")
async def freeze(request: Request, user=Depends(current)):
    if user.role != "admin":
        raise HTTPException(403, "Administrator required")
    values = await form(request)
    try:
        wallet_id = UUID(values["wallet_id"])
    except (ValueError, KeyError):
        raise HTTPException(422, "Invalid wallet")
    services.freeze(user.id, wallet_id, values.get("frozen") == "true")
    return RedirectResponse("/administration", 303)


@router.get("/statement")
def statement_page(request: Request, offset: int = Query(0, ge=0), user=Depends(current), db=Depends(get_db)):
    return render(
        request, "statement.html", {"rows": statement_rows(db, user.id, offset, 50), "offset": offset}
    )


@router.get("/statement/export")
def statement_export(user=Depends(current), db=Depends(get_db)):
    return export(0, 10000, user, db)


@router.get("/transaction/{transaction_id}")
def transaction_page(transaction_id: UUID, request: Request, user=Depends(current), db=Depends(get_db)):
    return render(request, "detail.html", {"transaction": detail(transaction_id, user, db)})
