"""Управление пользователями из командной строки.

  python -m app.modules.auth.cli create-user --email you@example.com --name "Имя" --role admin
  python -m app.modules.auth.cli set-password --email you@example.com
  python -m app.modules.auth.cli bootstrap     # создаёт админа из ADMIN_EMAIL/ADMIN_PASSWORD, если пользователей нет

Пароль спрашивается без отображения; для скриптов его можно передать первой строкой stdin (--password-stdin).
"""
import argparse
import asyncio
import getpass
import os
import sys
from collections.abc import Mapping

from fastapi_users import exceptions
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import SessionFactory
from app.modules.auth.db import SQLAlchemyUserDb
from app.modules.auth.manager import UserCreate, UserManager
from app.modules.auth.models import AccessToken, Role, User


async def create_user(s: AsyncSession, email: str, name: str, role: Role, password: str) -> User:
    manager = UserManager(SQLAlchemyUserDb(s))
    return await manager.create(UserCreate(
        email=email, password=password, name=name, role=role,
        is_superuser=role is Role.ADMIN, is_verified=True))


async def set_password(s: AsyncSession, email: str, password: str) -> None:
    manager = UserManager(SQLAlchemyUserDb(s))
    user = await manager.get_by_email(email)  # UserNotExists, если такого нет
    await manager.validate_password(password, user)
    await manager.user_db.update(user, {"hashed_password": manager.password_helper.hash(password)})
    await s.execute(delete(AccessToken).where(AccessToken.user_id == user.id))  # все сессии пользователя закрываются
    await s.commit()


async def bootstrap(s: AsyncSession, env: Mapping[str, str]) -> str:
    """Создаёт первого администратора из переменных окружения; безопасно вызывать при каждом старте."""
    email, password = env.get("ADMIN_EMAIL", "").strip(), env.get("ADMIN_PASSWORD", "")
    if not email or not password:
        return "ADMIN_EMAIL и ADMIN_PASSWORD не заданы, пропускаю"
    if await s.scalar(select(func.count(User.id))):
        return "пользователи уже есть, пропускаю"
    await create_user(s, email, env.get("ADMIN_NAME", "Администратор"), Role.ADMIN, password)
    return f"создан администратор {email}"


def read_password(args) -> str:
    if args.password_stdin:
        return sys.stdin.readline().rstrip("\n")
    first, second = getpass.getpass("Пароль: "), getpass.getpass("Повторите пароль: ")
    if first != second:
        raise SystemExit("Пароли не совпадают")
    return first


async def run(args) -> str:
    async with SessionFactory() as s:
        if args.command == "bootstrap":
            return await bootstrap(s, os.environ)
        if args.command == "create-user":
            user = await create_user(s, args.email, args.name, Role(args.role), read_password(args))
            return f"создан пользователь {user.email} ({user.role})"
        await set_password(s, args.email, read_password(args))
        return f"пароль для {args.email} изменён, сессии закрыты"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.modules.auth.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create-user")
    create.add_argument("--email", required=True)
    create.add_argument("--name", required=True)
    create.add_argument("--role", choices=[r.value for r in Role], default=Role.ENGINEER.value)
    reset = sub.add_parser("set-password")
    reset.add_argument("--email", required=True)
    for p in (create, reset):
        p.add_argument("--password-stdin", action="store_true")
    sub.add_parser("bootstrap")
    args = parser.parse_args(argv)
    try:
        print(asyncio.run(run(args)))
    except exceptions.UserAlreadyExists:
        print("Пользователь с таким логином уже есть", file=sys.stderr)
        return 1
    except exceptions.UserNotExists:
        print("Такого пользователя нет", file=sys.stderr)
        return 1
    except exceptions.InvalidPasswordException as e:
        print(e.reason, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
