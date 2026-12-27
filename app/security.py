from datetime import datetime, timedelta, timezone
from uuid import UUID
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPBearer
from .config import settings
from .database import get_db
from .models import User

hasher = PasswordHasher()
dummy_hash = hasher.hash("dummy-password-for-timing")
bearer = HTTPBearer(auto_error=False)


def verify_password(encoded, password):
    try:
        return hasher.verify(encoded, password)
    except (VerificationError, InvalidHashError):
        return False


def token(user_id, minutes=30):
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": str(user_id),
            "iat": now,
            "exp": now + timedelta(minutes=minutes),
            "iss": "ledgerx",
            "aud": "ledgerx-api",
        },
        settings().jwt_secret,
        algorithm="HS256",
    )


def decode(value):
    try:
        data = jwt.decode(
            value,
            settings().jwt_secret,
            algorithms=["HS256"],
            issuer="ledgerx",
            audience="ledgerx-api",
            options={"require": ["sub", "exp", "iat"]},
        )
        return UUID(data["sub"])
    except (jwt.InvalidTokenError, ValueError, TypeError):
        raise HTTPException(401, "Invalid or expired authentication")


def current(request: Request, credentials=Depends(bearer), db=Depends(get_db)):
    # Cookies are accepted only by the server-rendered UI, never the REST API.
    value = credentials.credentials if credentials else None
    if not value and not request.url.path.startswith("/api/"):
        value = request.cookies.get("session")
    if not value:
        raise HTTPException(401, "Authentication required")
    user = db.get(User, decode(value))
    if not user or not user.is_active:
        raise HTTPException(401, "Account unavailable")
    return user


def admin(user=Depends(current)):
    if user.role != "admin":
        raise HTTPException(403, "Administrator required")
    return user
