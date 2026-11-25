import asyncio
from collections.abc import AsyncIterator
from typing import Any

from fastapi import Depends
from fastapi_users import BaseUserManager, IntegerIDMixin, exceptions, schemas

from app.core.config import get_settings
from app.modules.auth.db import SQLAlchemyUserDb, get_user_db
from app.modules.auth.models import Role, User

MIN_PASSWORD_LENGTH = 10


class UserCreate(schemas.BaseUserCreate):
    name: str
    role: Role = Role.ENGINEER


class UserManager(IntegerIDMixin, BaseUserManager[User, int]):
    reset_password_token_secret = get_settings().secret_key
    verification_token_secret = get_settings().secret_key

    async def validate_password(self, password: str, user: Any) -> None:
        if len(password) < MIN_PASSWORD_LENGTH:
            raise exceptions.InvalidPasswordException(
                f"Пароль слишком короткий: нужно не меньше {MIN_PASSWORD_LENGTH} символов")
        if password.casefold() == user.email.casefold():
            raise exceptions.InvalidPasswordException("Пароль не должен совпадать с логином")

    async def authenticate(self, credentials: Any) -> User | None:
        """Как в базовом классе, но хеширование (Argon2 грузит процессор) идёт не в потоке событий."""
        try:
            user = await self.get_by_email(credentials.username)
        except exceptions.UserNotExists:
            await asyncio.to_thread(self.password_helper.hash, credentials.password)  # выравниваем время ответа
            return None
        verified, new_hash = await asyncio.to_thread(
            self.password_helper.verify_and_update, credentials.password, user.hashed_password)
        if not verified:
            return None
        if new_hash is not None:
            await self.user_db.update(user, {"hashed_password": new_hash})
        return user


async def get_user_manager(user_db: SQLAlchemyUserDb = Depends(get_user_db)) -> AsyncIterator[UserManager]:
    yield UserManager(user_db)
