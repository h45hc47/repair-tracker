import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker
from starlette.requests import Request

import app.core.registry  # noqa: F401
from app.core.db import Base, get_session, make_engine
from app.main import app
from app.modules.auth import cli
from app.modules.auth.models import Role, User
from app.modules.auth.security import login_limiter, require_user


@pytest.fixture(autouse=True)
def _fresh_limiter():
    login_limiter.failures.clear()


@pytest.fixture
async def db(tmp_path):
    """Фабрика сессий над временной БД; get_session приложения подменяется на неё."""
    engine = make_engine(f"sqlite+aiosqlite:///{tmp_path}/t.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def override():
        async with factory() as s:
            yield s

    app.dependency_overrides[get_session] = override
    yield factory
    app.dependency_overrides.clear()
    await engine.dispose()


@pytest.fixture
async def anon_client(db):
    """Клиент без входа: для проверки самой авторизации."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        yield c


@pytest.fixture
async def client(db):
    """Клиент, уже вошедший как администратор: для проверки остальных страниц."""
    admin = User(id=1, email="admin@test.dev", hashed_password="x", is_active=True, is_superuser=True,
                 is_verified=True, name="Тест Админ", role="admin")

    async with db() as s:  # настоящая строка нужна: на неё ссылаются created_by_id и внешние ключи
        s.add(admin)
        await s.commit()

    async def fake_user(request: Request):
        request.state.user = admin
        return admin

    app.dependency_overrides[require_user] = fake_user
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        yield c


@pytest.fixture
async def session(db):
    async with db() as s:
        yield s


TEAM_PASSWORD = "correct horse battery"


@pytest.fixture
async def team(db):
    """Вошедшие пользователи всех ролей, у каждого свой клиент со своим cookie.
    id по порядку: admin=1, manager=2, engineer=3, engineer2=4."""
    roles = {"admin": Role.ADMIN, "manager": Role.MANAGER, "engineer": Role.ENGINEER, "engineer2": Role.ENGINEER}
    async with db() as s:
        for name, role in roles.items():
            await cli.create_user(s, f"{name}@example.com", name.title(), role, TEAM_PASSWORD)
    clients = {}
    for name in roles:
        c = AsyncClient(transport=ASGITransport(app=app), base_url="http://t")
        r = await c.post("/login", data={"email": f"{name}@example.com", "password": TEAM_PASSWORD})
        assert r.status_code == 303, name
        clients[name] = c
    yield clients
    for c in clients.values():
        await c.aclose()
