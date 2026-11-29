"""Смена своего пароля (для любой роли)."""
import math
from types import SimpleNamespace

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi_users import exceptions
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.templating import templates
from app.modules.auth import service
from app.modules.auth.backend import COOKIE_NAME
from app.modules.auth.db import hash_token
from app.modules.auth.manager import UserManager, get_user_manager
from app.modules.auth.models import User
from app.modules.auth.security import login_limiter, require_user

router = APIRouter(prefix="/account", tags=["Учётная запись"])


def page(request: Request, *, error: str | None = None, done: bool = False, code: int = 200):
    ctx = {"title": "Смена пароля", "error": error, "done": done}
    return templates.TemplateResponse(request, "account/password.html", ctx, status_code=code)


@router.get("/password", response_class=HTMLResponse)
async def show_form(request: Request, done: bool = False):
    return page(request, done=done)


@router.post("/password")
async def change_password(request: Request, current_password: str = Form(""), new_password: str = Form(""),
                          repeat_password: str = Form(""), user: User = Depends(require_user),
                          manager: UserManager = Depends(get_user_manager), s: AsyncSession = Depends(get_session)):
    # Текущий пароль проверяется с тем же ограничением попыток, что и вход: с украденной сессией его не подобрать.
    keys = [f"user:{user.email.casefold()}"]
    if wait := login_limiter.wait_seconds(keys):
        return page(request, error=f"Слишком много неверных попыток. Подождите {math.ceil(wait / 60)} мин.", code=429)
    if await manager.authenticate(SimpleNamespace(username=user.email, password=current_password)) is None:
        login_limiter.record_failure(keys)
        return page(request, error="Текущий пароль указан неверно", code=422)
    login_limiter.reset(keys[0])
    if new_password != repeat_password:
        return page(request, error="Новый пароль и повтор не совпадают", code=422)
    if new_password == current_password:
        return page(request, error="Новый пароль совпадает с текущим", code=422)
    try:
        await service.set_user_password(manager, user, new_password)
    except exceptions.InvalidPasswordException as e:
        return page(request, error=str(e.reason), code=422)
    token = request.cookies.get(COOKIE_NAME)
    await service.close_sessions(s, user.id, keep=hash_token(token) if token else None)  # остальные устройства выходят
    await s.commit()
    return RedirectResponse("/account/password?done=true", status_code=303)
