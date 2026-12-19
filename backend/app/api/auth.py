import base64
import hashlib
import hmac
import logging
import secrets
import time
import uuid
from threading import Lock

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..config import Settings
from ..errors import AppError
from ..models import AuthSession, User
from .deps import get_db

router = APIRouter(prefix="/auth")
log = logging.getLogger(__name__)
COOKIE_NAME = "video_sub_session"
SESSION_SECONDS = 7 * 24 * 60 * 60
HASH_ITERATIONS = 600_000
LOGIN_WINDOW_SECONDS = 60
MAX_LOGIN_FAILURES = 5
_DUMMY_PASSWORD_HASH = (
    f"pbkdf2_sha256${HASH_ITERATIONS}$AAAAAAAAAAAAAAAAAAAAAA$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
)
_login_failures: dict[str, list[float]] = {}
_login_lock = Lock()


class LoginInput(BaseModel):
    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=1024)


def _password_hash(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, HASH_ITERATIONS)
    salt_text = base64.urlsafe_b64encode(salt).decode("ascii").rstrip("=")
    digest_text = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    return f"pbkdf2_sha256${HASH_ITERATIONS}${salt_text}${digest_text}"


def _verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iterations, salt_text, digest_text = stored.split("$", 3)
        if algorithm != "pbkdf2_sha256" or int(iterations) != HASH_ITERATIONS:
            return False
        salt = base64.urlsafe_b64decode(salt_text + "=" * (-len(salt_text) % 4))
        expected = base64.urlsafe_b64decode(digest_text + "=" * (-len(digest_text) % 4))
    except (ValueError, TypeError):
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, HASH_ITERATIONS)
    return hmac.compare_digest(actual, expected)


def initialize_default_account(db, settings: Settings) -> None:
    with db.session() as session:
        if session.scalar(select(User.id).limit(1)) is not None:
            return
        username = settings.admin.strip().casefold()
        password = settings.password.get_secret_value() if settings.password else ""
        if not username or len(username) > 120 or len(password) < 8:
            raise RuntimeError("Set ADMIN and PASSWORD (at least 8 characters) in backend/.env before first run.")
        if len(password) < 12:
            log.warning("The ADMIN password is shorter than 12 characters; use a stronger PASSWORD before LAN access.")
        session.add(User(id=uuid.uuid4().hex, username=username, password_hash=_password_hash(password)))


def _client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _rate_limited(key: str) -> bool:
    now = time.monotonic()
    with _login_lock:
        for address, timestamps in list(_login_failures.items()):
            recent = [t for t in timestamps if now - t < LOGIN_WINDOW_SECONDS]
            if recent:
                _login_failures[address] = recent
            else:
                _login_failures.pop(address, None)
        return len(_login_failures.get(key, [])) >= MAX_LOGIN_FAILURES


def _record_failure(key: str) -> None:
    with _login_lock:
        _login_failures.setdefault(key, []).append(time.monotonic())


def _clear_failures(key: str) -> None:
    with _login_lock:
        _login_failures.pop(key, None)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise AppError("UNAUTHENTICATED", "Vui lòng đăng nhập để tiếp tục.", 401)
    auth_session = db.get(AuthSession, _token_hash(token))
    if not auth_session or auth_session.expires_at <= int(time.time()):
        raise AppError("UNAUTHENTICATED", "Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.", 401)
    user = db.get(User, auth_session.user_id)
    if not user:
        raise AppError("UNAUTHENTICATED", "Phiên đăng nhập không hợp lệ. Vui lòng đăng nhập lại.", 401)
    return user


@router.post("/login")
def login(body: LoginInput, request: Request, response: Response, db: Session = Depends(get_db)):
    key = _client_key(request)
    if _rate_limited(key):
        raise AppError("LOGIN_RATE_LIMIT", "Đăng nhập sai quá nhiều lần. Hãy thử lại sau một phút.", 429)

    username = body.username.strip().casefold()
    user = db.scalar(select(User).where(User.username == username))
    stored_hash = user.password_hash if user else _DUMMY_PASSWORD_HASH
    if not _verify_password(body.password, stored_hash) or not user:
        _record_failure(key)
        raise AppError("INVALID_CREDENTIALS", "Tên đăng nhập hoặc mật khẩu không đúng.", 401)

    _clear_failures(key)
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    db.execute(delete(AuthSession).where(AuthSession.expires_at <= now))
    db.add(AuthSession(token_hash=_token_hash(token), user_id=user.id, expires_at=now + SESSION_SECONDS))
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=SESSION_SECONDS,
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="strict",
        path="/",
    )
    response.headers["Cache-Control"] = "no-store"
    return {"username": user.username}


@router.get("/me")
def current_user(user: User = Depends(get_current_user)):
    return {"username": user.username}


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    token = request.cookies.get(COOKIE_NAME)
    if token:
        db.execute(delete(AuthSession).where(AuthSession.token_hash == _token_hash(token)))
    response.delete_cookie(
        COOKIE_NAME,
        path="/",
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="strict",
    )
