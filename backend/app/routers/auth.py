import hmac
import time
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..models import User
from ..schemas import Credentials
from ..security import COOKIE, TTL, create_token, current_user, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])
_failures: dict[str, list[float]] = defaultdict(list)


def _client(request: Request) -> str:
    return request.client.host if request.client else ""


def _is_local(request: Request) -> bool:
    return _client(request) in ("127.0.0.1", "::1", "testclient") and "x-forwarded-for" not in request.headers


def _sign_in(response: Response, user: User):
    response.set_cookie(COOKIE, create_token(user), max_age=TTL, httponly=True, samesite="strict",
                        secure=get_settings().cookie_secure)
    return {"username": user.username, "role": user.role}


@router.get("/status")
def status(request: Request, db: Session = Depends(get_db)):
    needs_setup = not db.scalar(select(func.count(User.id)))
    return {"needs_setup": needs_setup, "needs_setup_token": needs_setup and not _is_local(request)}


@router.post("/setup")
def setup(body: Credentials, request: Request, response: Response, db: Session = Depends(get_db)):
    """Creates the first administrator. Closed once any account exists."""
    if db.scalar(select(func.count(User.id))):
        raise HTTPException(409, "Setup is already complete")
    token = get_settings().setup_token
    if not _is_local(request) and not (token and hmac.compare_digest(body.setup_token or "", token)):
        raise HTTPException(403, "Remote setup needs the SETUP_TOKEN configured on the server")
    user = User(username=body.username, password_hash=hash_password(body.password))
    db.add(user)
    db.commit()
    return _sign_in(response, user)


@router.post("/login")
def login(body: Credentials, request: Request, response: Response, db: Session = Depends(get_db)):
    key = f"{_client(request)}:{body.username}"
    _failures[key] = [t for t in _failures[key] if t > time.time() - 300]
    if len(_failures[key]) >= 8:
        raise HTTPException(429, "Too many failed attempts; wait five minutes")
    user = db.scalar(select(User).where(User.username == body.username))
    if not user or not verify_password(body.password, user.password_hash):
        _failures[key].append(time.time())
        raise HTTPException(401, "Wrong username or password")
    return _sign_in(response, user)


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE)
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(current_user)):
    return {"username": user.username, "role": user.role}
