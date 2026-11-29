"""Общие операции над пользователями и сессиями для консоли, раздела «Пользователи» и смены своего пароля."""
import asyncio

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.auth.manager import UserManager
from app.modules.auth.models import AccessToken, User

_email = TypeAdapter(EmailStr)
NAME_MAX = 100


async def close_sessions(s: AsyncSession, user_id: int, *, keep: str | None = None) -> None:
    """Закрывает сессии пользователя. keep: хеш токена, который оставить (текущая сессия при смене своего пароля).
    Коммит делает вызывающий."""
    query = delete(AccessToken).where(AccessToken.user_id == user_id)
    if keep is not None:
        query = query.where(AccessToken.token_hash != keep)
    await s.execute(query)


def parse_email(value: str) -> str:
    """Логин в нижнем регистре; ValueError с текстом для человека, если это не почта."""
    try:
        return _email.validate_python(value.strip()).lower()
    except ValidationError:
        raise ValueError("Логин должен быть адресом почты, например ivan@example.com") from None


def parse_name(value: str) -> str:
    name = value.strip()
    if not name:
        raise ValueError("Укажите имя")
    if len(name) > NAME_MAX:
        raise ValueError(f"Имя длиннее {NAME_MAX} символов")
    return name


async def set_user_password(manager: UserManager, user: User, password: str) -> None:
    """Проверяет пароль по правилам и сохраняет хеш (Argon2 считается вне потока событий).
    InvalidPasswordException, если пароль не подходит. Сессии не трогает."""
    await manager.validate_password(password, user)
    hashed = await asyncio.to_thread(manager.password_helper.hash, password)
    await manager.user_db.update(user, {"hashed_password": hashed})
