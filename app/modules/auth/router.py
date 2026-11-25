"""Открытые маршруты: страница входа, вход и выход."""
import math
from datetime import timedelta
from types import SimpleNamespace

from fastapi import APIRouter, Depends, Form, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.templating import templates
from app.modules.auth.backend import (
    COOKIE_NAME,
    LIFETIME_SECONDS,
    auth_backend,
    optional_active_user,
    transport,
)
from app.modules.auth.manager import UserManager, get_user_manager
from app.modules.auth.models import AccessToken, User, utcnow
from app.modules.auth.security import login_limiter

router = APIRouter(tags=["Вход"])
BAD_LOGIN = "Неверный логин или пароль"


def safe_next(value: str) -> str:
    """Возвращает адрес внутри сайта; всё остальное (чужие сайты, //host) заменяется на корень."""
    if value.startswith("/") and not value.startswith("//") and "\\" not in value:
        return value
    return "/"


def carry_cookies(source: Response, target: Response) -> Response:
    for key, value in source.raw_headers:
        if key == b"set-cookie":
            target.headers.append("set-cookie", value.decode("latin-1"))
    return target


async def login_page(request: Request, s: AsyncSession, *, next_url: str, error: str | None = None,
                     email: str = "", code: int = 200):
    no_users = (await s.scalar(select(func.count(User.id)))) == 0
    ctx = {"title": "Вход", "next": next_url, "error": error, "email": email, "no_users": no_users}
    return templates.TemplateResponse(request, "auth/login.html", ctx, status_code=code)


@router.get("/login", response_class=HTMLResponse)
async def show_login(request: Request, next: str = "/", user: User | None = Depends(optional_active_user),
                     s: AsyncSession = Depends(get_session)):
    if user is not None:
        return RedirectResponse(safe_next(next), status_code=303)
    return await login_page(request, s, next_url=safe_next(next))


@router.post("/login")
async def do_login(request: Request, email: str = Form(...), password: str = Form(...), next: str = Form("/"),
                   manager: UserManager = Depends(get_user_manager), s: AsyncSession = Depends(get_session),
                   strategy=Depends(auth_backend.get_strategy)):
    keys = [f"user:{email.strip().casefold()}", f"ip:{request.client.host if request.client else '-'}"]
    if wait := login_limiter.wait_seconds(keys):
        message = f"Слишком много попыток входа. Подождите {math.ceil(wait / 60)} мин."
        return await login_page(request, s, next_url=safe_next(next), error=message, email=email, code=429)

    user = await manager.authenticate(SimpleNamespace(username=email.strip(), password=password))
    if user is None or not user.is_active:
        login_limiter.record_failure(keys)
        return await login_page(request, s, next_url=safe_next(next), error=BAD_LOGIN, email=email, code=401)

    login_limiter.reset(keys[0])
    user.last_login_at = utcnow()
    await s.execute(delete(AccessToken).where(  # заодно чистим просроченные сессии
        AccessToken.created_at < utcnow() - timedelta(seconds=LIFETIME_SECONDS)))
    await s.commit()
    login_response = await auth_backend.login(strategy, user)
    return carry_cookies(login_response, RedirectResponse(safe_next(next), status_code=303))


@router.post("/logout")
async def do_logout(request: Request, strategy=Depends(auth_backend.get_strategy)):
    token = request.cookies.get(COOKIE_NAME)
    out = await auth_backend.logout(strategy, None, token) if token else await transport.get_logout_response()
    return carry_cookies(out, RedirectResponse("/login", status_code=303))
