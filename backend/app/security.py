import base64
import hashlib
import hmac
import json
import secrets
import time

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import User

COOKIE = "hub_session"
TTL = 60 * 60 * 12


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    _, salt, digest = stored.split("$")
    check = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
    return hmac.compare_digest(check.hex(), digest)


def _sign(body: str) -> str:
    return hmac.new(get_settings().signing_key.encode(), body.encode(), hashlib.sha256).hexdigest()


def create_token(user: User) -> str:
    body = base64.urlsafe_b64encode(json.dumps({"sub": user.id, "exp": int(time.time()) + TTL}).encode()).decode()
    return f"{body}.{_sign(body)}"


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(COOKIE, "")
    body, _, signature = token.partition(".")
    if not body or not hmac.compare_digest(signature, _sign(body)):
        raise HTTPException(401, "Sign in required")
    payload = json.loads(base64.urlsafe_b64decode(body))
    user = db.get(User, payload["sub"]) if payload["exp"] > time.time() else None
    if not user:
        raise HTTPException(401, "Session expired")
    return user


def require_admin(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(403, "Administrator access required")
    return user


def access(request: Request, user: User = Depends(current_user)) -> User:
    """Signed-in users may read; only administrators may change anything."""
    if request.method not in ("GET", "HEAD") and user.role != "admin":
        raise HTTPException(403, "Administrator access required")
    return user
