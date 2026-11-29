"""Раздел «Пользователи» (только администратор): создание, роль, блокировка, сброс пароля.

Защита от потери доступа: свою учётную запись администратор не блокирует, роль себе не меняет и пароль
здесь себе не сбрасывает (свой пароль меняется в «Настройках»). Поэтому активный администратор остаётся всегда.
"""
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi_users import exceptions
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.templating import templates
from app.modules.auth import service
from app.modules.auth.manager import UserCreate, UserManager, get_user_manager
from app.modules.auth.models import ROLE_LABELS, Role, User
from app.modules.auth.security import require_user

router = APIRouter(prefix="/users", tags=["Пользователи"])

DONE = {  # что показывать после действия (в адресе только ключ, не текст)
    "created": "Пользователь создан",
    "updated": "Изменения сохранены",
    "blocked": "Пользователь заблокирован, его сессии закрыты",
    "unblocked": "Пользователь разблокирован",
    "password": "Пароль изменён, сессии пользователя закрыты",
}
ROLES = [(r.value, ROLE_LABELS[r]) for r in Role]


def parse_role(value: str) -> Role:
    try:
        return Role(value)
    except ValueError:
        raise ValueError("Выберите роль из списка") from None


async def get_target(s: AsyncSession, user_id: int) -> User:
    target = await s.get(User, user_id)
    if target is None:
        raise HTTPException(404)
    return target


async def form_page(request: Request, s: AsyncSession, *, target: User | None, values: dict,
                    error: str | None = None, done: str | None = None, code: int = 200):
    me = request.state.user
    ctx = {"title": target.name if target else "Новый пользователь", "target": target, "values": values,
           "error": error, "done": DONE.get(done or ""), "roles": ROLES,
           "is_self": target is not None and target.id == me.id}
    return templates.TemplateResponse(request, "users/form.html", ctx, status_code=code)


def target_values(target: User) -> dict:
    return {"name": target.name, "email": target.email, "role": target.role}


@router.get("", response_class=HTMLResponse)
async def list_users(request: Request, done: str | None = None, s: AsyncSession = Depends(get_session)):
    users = (await s.scalars(select(User).order_by(User.is_active.desc(), User.name))).all()
    ctx = {"title": "Пользователи", "users": users, "done": DONE.get(done or ""), "me": request.state.user}
    return templates.TemplateResponse(request, "users/list.html", ctx)


@router.get("/new", response_class=HTMLResponse)
async def new_form(request: Request, s: AsyncSession = Depends(get_session)):
    return await form_page(request, s, target=None, values={"name": "", "email": "", "role": Role.ENGINEER.value})


@router.post("")
async def create(request: Request, name: str = Form(""), email: str = Form(""), role: str = Form(""),
                 password: str = Form(""), manager: UserManager = Depends(get_user_manager),
                 s: AsyncSession = Depends(get_session)):
    values = {"name": name, "email": email, "role": role}
    try:
        parsed_role = parse_role(role)
        await manager.create(UserCreate(
            email=service.parse_email(email), password=password, name=service.parse_name(name), role=parsed_role,
            is_superuser=parsed_role is Role.ADMIN, is_verified=True))
    except ValueError as e:
        return await form_page(request, s, target=None, values=values, error=str(e), code=422)
    except exceptions.UserAlreadyExists:
        return await form_page(request, s, target=None, values=values, code=422,
                               error="Пользователь с таким логином уже есть")
    except exceptions.InvalidPasswordException as e:
        return await form_page(request, s, target=None, values=values, error=str(e.reason), code=422)
    return RedirectResponse("/users?done=created", status_code=303)


@router.get("/{user_id}", response_class=HTMLResponse)
async def edit_form(request: Request, user_id: int, done: str | None = None, s: AsyncSession = Depends(get_session)):
    target = await get_target(s, user_id)
    return await form_page(request, s, target=target, values=target_values(target), done=done)


@router.post("/{user_id}")
async def update(request: Request, user_id: int, name: str = Form(""), email: str = Form(""), role: str = Form(""),
                 manager: UserManager = Depends(get_user_manager), s: AsyncSession = Depends(get_session)):
    target = await get_target(s, user_id)
    values = {"name": name, "email": email, "role": role}

    async def fail(message: str):
        return await form_page(request, s, target=target, values=values, error=message, code=422)

    try:
        new_name, new_email, new_role = service.parse_name(name), service.parse_email(email), parse_role(role)
    except ValueError as e:
        return await fail(str(e))
    if target.id == request.state.user.id and new_role.value != target.role:
        return await fail("Свою роль менять нельзя: так вы не потеряете доступ к разделу")
    if new_email != target.email:
        try:
            await manager.get_by_email(new_email)
            return await fail("Пользователь с таким логином уже есть")
        except exceptions.UserNotExists:
            pass
    await manager.user_db.update(target, {"name": new_name, "email": new_email, "role": new_role.value,
                                          "is_superuser": new_role is Role.ADMIN})
    return RedirectResponse(f"/users/{user_id}?done=updated", status_code=303)


async def set_active(request: Request, user_id: int, active: bool, s: AsyncSession):
    target = await get_target(s, user_id)
    if not active and target.id == request.state.user.id:
        return await form_page(request, s, target=target, values=target_values(target), code=422,
                               error="Себя заблокировать нельзя")
    target.is_active = active
    if not active:
        await service.close_sessions(s, target.id)  # блокировка действует сразу
    await s.commit()
    return RedirectResponse(f"/users/{user_id}?done={'unblocked' if active else 'blocked'}", status_code=303)


@router.post("/{user_id}/block")
async def block(request: Request, user_id: int, s: AsyncSession = Depends(get_session)):
    return await set_active(request, user_id, False, s)


@router.post("/{user_id}/unblock")
async def unblock(request: Request, user_id: int, s: AsyncSession = Depends(get_session)):
    return await set_active(request, user_id, True, s)


@router.post("/{user_id}/password")
async def reset_password(request: Request, user_id: int, password: str = Form(""),
                         manager: UserManager = Depends(get_user_manager), s: AsyncSession = Depends(get_session),
                         me: User = Depends(require_user)):
    target = await get_target(s, user_id)

    async def fail(message: str):
        return await form_page(request, s, target=target, values=target_values(target), error=message, code=422)

    if target.id == me.id:
        return await fail("Свой пароль меняйте в «Настройках»: там нужен текущий пароль")
    try:
        await service.set_user_password(manager, target, password)
    except exceptions.InvalidPasswordException as e:
        return await fail(str(e.reason))
    await service.close_sessions(s, target.id)  # старые сессии больше не действуют
    await s.commit()
    return RedirectResponse(f"/users/{user_id}?done=password", status_code=303)
