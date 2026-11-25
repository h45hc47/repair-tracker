"""Единственное место, где настраивается FastAPI Users. При переходе на другой инструмент меняется он,
manager.py и db.py; остальное приложение использует только require_user, User и Role."""
from fastapi import Depends
from fastapi_users import FastAPIUsers
from fastapi_users.authentication import AuthenticationBackend, CookieTransport
from fastapi_users.authentication.strategy.db import DatabaseStrategy

from app.core.config import get_settings
from app.modules.auth.db import HashedAccessTokenDb, get_token_db
from app.modules.auth.manager import get_user_manager
from app.modules.auth.models import User

settings = get_settings()
COOKIE_NAME = "rt_session"
LIFETIME_SECONDS = settings.session_days * 86400

transport = CookieTransport(
    cookie_name=COOKIE_NAME, cookie_max_age=LIFETIME_SECONDS, cookie_secure=settings.cookie_secure,
    cookie_httponly=True, cookie_samesite="lax",
)


def get_session_strategy(token_db: HashedAccessTokenDb = Depends(get_token_db)) -> DatabaseStrategy:
    return DatabaseStrategy(token_db, lifetime_seconds=LIFETIME_SECONDS)  # type: ignore[arg-type]


auth_backend = AuthenticationBackend(name="session", transport=transport, get_strategy=get_session_strategy)
fastapi_users = FastAPIUsers[User, int](get_user_manager, [auth_backend])
current_active_user = fastapi_users.current_user(active=True)
optional_active_user = fastapi_users.current_user(active=True, optional=True)
