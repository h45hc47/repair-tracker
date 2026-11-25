import hashlib
from datetime import datetime
from types import SimpleNamespace
from typing import Any

from fastapi import Depends
from fastapi_users.db import BaseUserDatabase
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.modules.auth.models import AccessToken, User


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class SQLAlchemyUserDb(BaseUserDatabase[User, int]):
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get(self, id: int) -> User | None:
        return await self.session.get(User, id)

    async def get_by_email(self, email: str) -> User | None:
        query = select(User).where(func.lower(User.email) == email.lower())
        return (await self.session.scalars(query)).first()

    async def create(self, create_dict: dict[str, Any]) -> User:
        user = User(**{**create_dict, "email": create_dict["email"].lower()})
        self.session.add(user)
        await self.session.commit()
        return user

    async def update(self, user: User, update_dict: dict[str, Any]) -> User:
        for key, value in update_dict.items():
            setattr(user, key, value)
        self.session.add(user)
        await self.session.commit()
        return user

    async def delete(self, user: User) -> None:
        await self.session.delete(user)
        await self.session.commit()


class HashedAccessTokenDb:
    """Хранилище сессий для DatabaseStrategy: наружу отдаёт сам токен, в БД кладёт только его хеш."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_by_token(self, token: str, max_age: datetime | None = None) -> AccessToken | None:
        query = select(AccessToken).where(AccessToken.token_hash == hash_token(token))
        if max_age is not None:
            query = query.where(AccessToken.created_at >= max_age.replace(tzinfo=None))
        return (await self.session.scalars(query)).first()

    async def create(self, create_dict: dict[str, Any]) -> Any:
        row = AccessToken(token_hash=hash_token(create_dict["token"]), user_id=create_dict["user_id"])
        self.session.add(row)
        await self.session.commit()
        return SimpleNamespace(token=create_dict["token"], user_id=row.user_id)

    async def update(self, access_token: AccessToken, update_dict: dict[str, Any]) -> AccessToken:
        for key, value in update_dict.items():
            setattr(access_token, key, value)
        self.session.add(access_token)
        await self.session.commit()
        return access_token

    async def delete(self, access_token: AccessToken) -> None:
        await self.session.delete(access_token)
        await self.session.commit()


async def get_user_db(session: AsyncSession = Depends(get_session)):
    yield SQLAlchemyUserDb(session)


async def get_token_db(session: AsyncSession = Depends(get_session)):
    yield HashedAccessTokenDb(session)
