import re
from datetime import timedelta

import pytest
from fastapi.routing import APIRoute
from fastapi_users import exceptions
from sqlalchemy import select, update

from app.main import app
from app.modules.auth import cli
from app.modules.auth.backend import COOKIE_NAME, LIFETIME_SECONDS
from app.modules.auth.db import hash_token
from app.modules.auth.manager import UserManager
from app.modules.auth.models import AccessToken, Role, User, utcnow
from app.modules.auth.security import LoginLimiter

SAME_SITE = {"origin": "http://t"}  # браузер шлёт Origin на каждый POST; в тестах подставляем сами
PASSWORD = "correct horse battery"


async def make_user(db, email="ivan@example.com", password=PASSWORD, role=Role.ENGINEER, active=True):
    async with db() as s:
        user = await cli.create_user(s, email, "Иван Петров", role, password)
        if not active:
            await UserManager(cli.SQLAlchemyUserDb(s)).user_db.update(user, {"is_active": False})
        return user


async def login(c, email="ivan@example.com", password=PASSWORD, next_url="/orders"):
    return await c.post("/login", data={"email": email, "password": password, "next": next_url}, headers=SAME_SITE)


def all_api_routes(routes, prefix=""):
    """Все маршруты приложения, включая вложенные роутеры (в новых FastAPI они обёрнуты в _IncludedRouter)."""
    for route in routes:
        if isinstance(route, APIRoute):
            yield prefix + route.path, route.methods
        elif hasattr(route, "original_router"):
            yield from all_api_routes(route.original_router.routes, prefix + route.include_context.prefix)


async def test_every_route_is_closed_by_default(anon_client):
    public = {("/login", "GET"), ("/login", "POST"), ("/logout", "POST"), ("/health", "GET")}
    checked = 0
    for path, methods in all_api_routes(app.routes):
        for method in methods - {"HEAD", "OPTIONS"}:
            if (path, method) in public:
                continue
            r = await anon_client.request(method, re.sub(r"\{[^}]+\}", "1", path))
            assert r.status_code in (303, 401), (method, path, r.status_code)
            assert r.status_code == 401 or r.headers["location"].startswith("/login"), (method, path)
            checked += 1
    assert checked > 30  # обход действительно прошёл по всем маршрутам приложения
    assert (await anon_client.get("/health")).status_code == 200
    assert (await anon_client.get("/static/app.css")).status_code == 200  # только оформление, данных нет
    assert (await anon_client.get("/docs")).status_code == 404  # описание API отключено вне режима отладки
    assert (await anon_client.get("/openapi.json")).status_code == 404


async def test_redirect_to_login_keeps_target_and_htmx_gets_header(anon_client):
    r = await anon_client.get("/orders?status=paid")
    assert r.status_code == 303 and r.headers["location"] == "/login?next=%2Forders%3Fstatus%3Dpaid"
    r = await anon_client.get("/orders/1/visits", headers={"HX-Request": "true"})
    assert r.status_code == 401 and r.headers["HX-Redirect"] == "/login"


async def test_login_logout_flow(anon_client, db):
    await make_user(db)
    page = (await anon_client.get("/login")).text
    assert "Пользователей ещё нет" not in page and 'name="password"' in page

    r = await login(anon_client)
    assert r.status_code == 303 and r.headers["location"] == "/orders"
    assert COOKIE_NAME in anon_client.cookies
    cookie = r.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie

    home = await anon_client.get("/orders")
    assert home.status_code == 200 and "Иван Петров" in home.text and "Инженер" in home.text
    assert (await anon_client.get("/login")).status_code == 303  # уже вошёл

    out = await anon_client.post("/logout", headers=SAME_SITE)
    assert out.status_code == 303 and out.headers["location"] == "/login"
    assert (await anon_client.get("/orders")).status_code == 303  # сессия закрыта и на сервере
    async with db() as s:
        assert (await s.scalars(select(AccessToken))).first() is None


async def test_login_page_hints_when_no_users(anon_client):
    assert "Пользователей ещё нет" in (await anon_client.get("/login")).text


async def test_wrong_credentials_give_the_same_answer(anon_client, db):
    await make_user(db)
    wrong = await login(anon_client, password="not the password")
    unknown = await login(anon_client, email="nobody@example.com")
    assert wrong.status_code == unknown.status_code == 401
    assert "Неверный логин или пароль" in wrong.text and "Неверный логин или пароль" in unknown.text
    assert COOKIE_NAME not in anon_client.cookies


async def test_login_is_case_insensitive_for_email(anon_client, db):
    await make_user(db, email="Ivan@Example.com")
    assert (await login(anon_client, email="IVAN@example.COM")).status_code == 303


async def test_brute_force_is_limited_even_for_the_right_password(anon_client, db):
    await make_user(db)
    for _ in range(5):
        assert (await login(anon_client, password="wrong password!")).status_code == 401
    blocked = await login(anon_client)
    assert blocked.status_code == 429 and "Слишком много попыток" in blocked.text
    assert COOKIE_NAME not in anon_client.cookies


def test_limiter_window_expires():
    now = [0.0]
    limiter = LoginLimiter(window=100, clock=lambda: now[0])
    for _ in range(5):
        limiter.record_failure(["user:a"])
    assert limiter.wait_seconds(["user:a"]) > 0
    now[0] = 101
    assert limiter.wait_seconds(["user:a"]) == 0


async def test_inactive_user_cannot_login_and_loses_existing_session(anon_client, db):
    await make_user(db, email="off@example.com", active=False)
    assert (await login(anon_client, email="off@example.com")).status_code == 401

    await make_user(db)
    await login(anon_client)
    assert (await anon_client.get("/orders")).status_code == 200
    async with db() as s:
        await s.execute(update(User).where(User.email == "ivan@example.com").values(is_active=False))
        await s.commit()
    assert (await anon_client.get("/orders")).status_code == 303  # блокировка действует сразу


async def test_session_token_is_stored_only_as_hash(anon_client, db):
    await make_user(db)
    await login(anon_client)
    raw = anon_client.cookies[COOKIE_NAME]
    async with db() as s:
        row = (await s.scalars(select(AccessToken))).one()
    assert row.token_hash == hash_token(raw) and raw not in row.token_hash


async def test_expired_session_is_rejected(anon_client, db):
    await make_user(db)
    await login(anon_client)
    async with db() as s:
        await s.execute(update(AccessToken).values(created_at=utcnow() - timedelta(seconds=LIFETIME_SECONDS + 60)))
        await s.commit()
    assert (await anon_client.get("/orders")).status_code == 303


async def test_cross_site_requests_are_blocked(anon_client, db):
    await make_user(db)
    evil = await anon_client.post("/login", data={"email": "ivan@example.com", "password": PASSWORD},
                                  headers={"origin": "http://evil.example"})
    assert evil.status_code == 403 and COOKIE_NAME not in anon_client.cookies
    fetch = await anon_client.post("/logout", headers={"sec-fetch-site": "cross-site"})
    assert fetch.status_code == 403
    assert (await anon_client.post("/logout", headers={"origin": "null"})).status_code == 403
    assert (await anon_client.post("/logout", headers=SAME_SITE)).status_code == 303


async def test_logout_does_not_allow_cross_site_even_when_logged_in(anon_client, db):
    await make_user(db)
    await login(anon_client)
    assert (await anon_client.post("/logout", headers={"origin": "http://evil.example"})).status_code == 403
    assert (await anon_client.get("/orders")).status_code == 200  # сессия цела


@pytest.mark.parametrize("target", ["//evil.example/x", "https://evil.example", "/\\evil.example", "evil"])
async def test_next_cannot_redirect_to_another_site(anon_client, db, target):
    await make_user(db)
    r = await login(anon_client, next_url=target)
    assert r.status_code == 303 and r.headers["location"] == "/"


async def test_password_policy_and_duplicates(db):
    async with db() as s:
        with pytest.raises(exceptions.InvalidPasswordException):
            await cli.create_user(s, "a@example.com", "А", Role.MANAGER, "short")
        with pytest.raises(exceptions.InvalidPasswordException):
            await cli.create_user(s, "long.address@example.com", "А", Role.MANAGER, "long.address@example.com")
        await cli.create_user(s, "a@example.com", "А", Role.MANAGER, PASSWORD)
        with pytest.raises(exceptions.UserAlreadyExists):
            await cli.create_user(s, "A@example.com", "Б", Role.MANAGER, PASSWORD)


async def test_set_password_closes_sessions(anon_client, db):
    await make_user(db)
    await login(anon_client)
    async with db() as s:
        await cli.set_password(s, "ivan@example.com", "a brand new password")
    assert (await anon_client.get("/orders")).status_code == 303
    anon_client.cookies.clear()
    assert (await login(anon_client)).status_code == 401  # старый пароль не работает
    assert (await login(anon_client, password="a brand new password")).status_code == 303


async def test_bootstrap_creates_admin_once(db):
    async with db() as s:
        assert "не заданы" in await cli.bootstrap(s, {})
        env = {"ADMIN_EMAIL": "boss@example.com", "ADMIN_PASSWORD": PASSWORD, "ADMIN_NAME": "Босс"}
        assert "создан администратор" in await cli.bootstrap(s, env)
        assert "уже есть" in await cli.bootstrap(s, env)
        admin = (await s.scalars(select(User))).one()
        assert admin.role == "admin" and admin.is_superuser and admin.hashed_password != PASSWORD
        assert admin.hashed_password.startswith("$argon2id$")  # Argon2id, а не открытый пароль
