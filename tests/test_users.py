import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.main import app
from app.modules.auth.models import AccessToken, Role, User
from app.modules.auth.permissions import ROLE_PERMISSIONS, Permission
from tests.conftest import TEAM_PASSWORD

NEW_PASSWORD = "another good passphrase"


async def user_row(db, email) -> User:
    async with db() as s:
        return (await s.scalars(select(User).where(User.email == email))).one()


async def login_as(email, password=TEAM_PASSWORD) -> tuple[AsyncClient, int]:
    c = AsyncClient(transport=ASGITransport(app=app), base_url="http://t")
    r = await c.post("/login", data={"email": email, "password": password})
    return c, r.status_code


def new_user(**over):
    return {"name": "Пётр Сидоров", "email": "petr@example.com", "role": "engineer", "password": "generated pass 123"} | over


def test_only_admin_has_users_permission():
    assert Permission.USERS in ROLE_PERMISSIONS[Role.ADMIN]
    assert Permission.USERS not in ROLE_PERMISSIONS[Role.MANAGER]
    assert Permission.USERS not in ROLE_PERMISSIONS[Role.ENGINEER]


async def test_menu_item_only_for_admin(team):
    assert 'href="/users"' in (await team["admin"].get("/orders")).text
    for who in ("manager", "engineer"):
        assert 'href="/users"' not in (await team[who].get("/orders")).text, who


async def test_non_admins_are_locked_out_of_users_section(team):
    for who in ("manager", "engineer"):
        c = team[who]
        for path in ("/users", "/users/new", "/users/1"):
            r = await c.get(path)
            assert r.status_code == 403 and "Нет доступа" in r.text, (who, path)
        assert (await c.post("/users", data=new_user())).status_code == 403
        assert (await c.post("/users/3", data={"name": "X", "email": "x@example.com", "role": "admin"})).status_code == 403
        assert (await c.post("/users/1/block")).status_code == 403
        assert (await c.post("/users/1/password", data={"password": NEW_PASSWORD})).status_code == 403


async def test_list_shows_everyone_and_marks_current_admin(team):
    page = (await team["admin"].get("/users")).text
    for email in ("admin@example.com", "manager@example.com", "engineer@example.com", "engineer2@example.com"):
        assert email in page
    assert "(вы)" in page and "Администратор" in page and "не входил" not in page  # все четверо входили


async def test_admin_creates_user_who_can_log_in(team, db):
    r = await team["admin"].post("/users", data=new_user())
    assert r.status_code == 303 and r.headers["location"] == "/users?done=created"
    created = await user_row(db, "petr@example.com")
    assert created.role == "engineer" and not created.is_superuser and created.is_active
    assert created.hashed_password.startswith("$argon2id$") and "generated pass" not in created.hashed_password
    c, code = await login_as("petr@example.com", "generated pass 123")
    assert code == 303 and (await c.get("/orders")).status_code == 200
    assert (await c.get("/users")).status_code == 403  # новый инженер не получает админских прав
    await c.aclose()
    assert "Пользователь создан" in (await team["admin"].get("/users?done=created")).text


async def test_new_admin_is_superuser(team, db):
    await team["admin"].post("/users", data=new_user(role="admin", email="boss2@example.com"))
    assert (await user_row(db, "boss2@example.com")).is_superuser


@pytest.mark.parametrize("over, text", [
    ({"password": "short"}, "слишком короткий"),
    ({"email": "not-an-email"}, "адресом почты"),
    ({"email": "ENGINEER@example.com"}, "уже есть"),  # без учёта регистра
    ({"role": "owner"}, "Выберите роль"),
    ({"name": "   "}, "Укажите имя"),
])
async def test_create_rejects_bad_input_and_keeps_the_form(team, db, over, text):
    r = await team["admin"].post("/users", data=new_user(**over))
    assert r.status_code == 422 and text in r.text
    if "name" not in over:
        assert 'value="Пётр Сидоров"' in r.text  # введённое не теряется
    async with db() as s:
        assert len((await s.scalars(select(User))).all()) == 4  # никого не добавилось


async def test_admin_edits_user_and_role_applies_immediately(team, db):
    eng = team["engineer"]
    assert (await eng.get("/reports")).status_code == 403
    r = await team["admin"].post("/users/3", data={"name": "Новое Имя", "email": "New.Mail@Example.com", "role": "manager"})
    assert r.status_code == 303 and r.headers["location"] == "/users/3?done=updated"
    row = await user_row(db, "new.mail@example.com")  # логин в нижнем регистре
    assert row.name == "Новое Имя" and row.role == "manager" and not row.is_superuser
    assert (await eng.get("/reports")).status_code == 200  # сессия та же, права уже новые
    await team["admin"].post("/users/3", data={"name": "Новое Имя", "email": "new.mail@example.com", "role": "admin"})
    assert (await user_row(db, "new.mail@example.com")).is_superuser
    assert (await eng.get("/users")).status_code == 200
    await team["admin"].post("/users/3", data={"name": "Новое Имя", "email": "new.mail@example.com", "role": "engineer"})
    assert not (await user_row(db, "new.mail@example.com")).is_superuser
    assert (await eng.get("/users")).status_code == 403  # права вернулись


async def test_edit_cannot_take_an_existing_login_and_unknown_user_is_404(team):
    r = await team["admin"].post("/users/3", data={"name": "Х", "email": "manager@example.com", "role": "engineer"})
    assert r.status_code == 422 and "уже есть" in r.text
    ok = await team["admin"].post("/users/3", data={"name": "Х", "email": "engineer@example.com", "role": "engineer"})
    assert ok.status_code == 303  # свой же логин занятым не считается
    for path in ("/users/999",):
        assert (await team["admin"].get(path)).status_code == 404
    assert (await team["admin"].post("/users/999/block")).status_code == 404


async def test_admin_cannot_lock_himself_out(team, db):
    a = team["admin"]
    blocked = await a.post("/users/1/block")
    assert blocked.status_code == 422 and "Себя заблокировать нельзя" in blocked.text
    forged = await a.post("/users/1", data={"name": "Админ", "email": "admin@example.com", "role": "engineer"})
    assert forged.status_code == 422 and "роль менять нельзя" in forged.text
    reset = await a.post("/users/1/password", data={"password": NEW_PASSWORD})
    assert reset.status_code == 422 and "«Настройках»" in reset.text
    row = await user_row(db, "admin@example.com")
    assert row.is_active and row.role == "admin"
    assert (await a.get("/users")).status_code == 200
    page = (await a.get("/users/1")).text
    assert "/users/1/block" not in page and "/users/1/password" not in page  # кнопок для себя нет
    assert (await a.post("/users/1", data={"name": "Новое имя", "email": "admin@example.com", "role": "admin"})).status_code == 303


async def test_block_logs_out_immediately_and_unblock_restores_login(team, db):
    eng = team["engineer"]
    assert (await eng.get("/orders")).status_code == 200
    r = await team["admin"].post("/users/3/block")
    assert r.status_code == 303 and r.headers["location"] == "/users/3?done=blocked"
    assert (await eng.get("/orders")).status_code == 303  # сессия не работает
    async with db() as s:
        assert not (await s.scalars(select(AccessToken).where(AccessToken.user_id == 3))).all()  # сессии удалены
    c, code = await login_as("engineer@example.com")
    assert code == 401  # и войти нельзя
    await c.aclose()
    assert "Заблокирован" in (await team["admin"].get("/users")).text
    await team["admin"].post("/users/3/unblock")
    c, code = await login_as("engineer@example.com")
    assert code == 303 and (await c.get("/orders")).status_code == 200
    await c.aclose()


async def test_blocked_user_is_not_offered_as_assignee(team):
    await team["admin"].post("/users/3/block")
    page = (await team["manager"].get("/orders")).text
    assert "Engineer</option>" not in page and "Engineer2</option>" in page


async def test_admin_resets_password_and_old_sessions_die(team):
    eng = team["engineer"]
    assert (await eng.get("/orders")).status_code == 200
    weak = await team["admin"].post("/users/3/password", data={"password": "short"})
    assert weak.status_code == 422 and "слишком короткий" in weak.text
    assert (await eng.get("/orders")).status_code == 200  # неудачный сброс ничего не закрыл
    r = await team["admin"].post("/users/3/password", data={"password": NEW_PASSWORD})
    assert r.status_code == 303 and r.headers["location"] == "/users/3?done=password"
    assert (await eng.get("/orders")).status_code == 303
    _, old = await login_as("engineer@example.com")
    c, new = await login_as("engineer@example.com", NEW_PASSWORD)
    assert (old, new) == (401, 303)
    await c.aclose()


async def test_users_section_rejects_cross_site_posts(team, db):
    r = await team["admin"].post("/users", data=new_user(), headers={"origin": "http://evil.example"})
    assert r.status_code == 403
    r = await team["admin"].post("/users/3/block", headers={"sec-fetch-site": "cross-site"})
    assert r.status_code == 403
    assert (await user_row(db, "engineer@example.com")).is_active


# --- смена своего пароля ---

async def test_settings_links_to_password_page_for_everyone(team):
    for who in team:
        page = (await team[who].get("/settings")).text
        assert 'href="/account/password"' in page, who
        assert (await team[who].get("/account/password")).status_code == 200, who


async def test_change_own_password_keeps_this_session_and_closes_others(team):
    eng = team["engineer"]
    other, code = await login_as("engineer@example.com")  # второе устройство
    assert code == 303 and (await other.get("/orders")).status_code == 200
    r = await eng.post("/account/password", data={
        "current_password": TEAM_PASSWORD, "new_password": NEW_PASSWORD, "repeat_password": NEW_PASSWORD})
    assert r.status_code == 303 and r.headers["location"] == "/account/password?done=true"
    assert (await eng.get("/orders")).status_code == 200  # эта сессия живёт
    assert (await other.get("/orders")).status_code == 303  # остальные закрыты
    assert "Пароль изменён" in (await eng.get("/account/password?done=true")).text
    await other.aclose()
    _, old = await login_as("engineer@example.com")
    c, new = await login_as("engineer@example.com", NEW_PASSWORD)
    assert (old, new) == (401, 303)
    await c.aclose()


@pytest.mark.parametrize("data, text", [
    ({"current_password": "wrong password", "new_password": NEW_PASSWORD, "repeat_password": NEW_PASSWORD}, "Текущий пароль указан неверно"),
    ({"current_password": TEAM_PASSWORD, "new_password": NEW_PASSWORD, "repeat_password": NEW_PASSWORD + "x"}, "не совпадают"),
    ({"current_password": TEAM_PASSWORD, "new_password": "short", "repeat_password": "short"}, "слишком короткий"),
    ({"current_password": TEAM_PASSWORD, "new_password": TEAM_PASSWORD, "repeat_password": TEAM_PASSWORD}, "совпадает с текущим"),
    ({"current_password": TEAM_PASSWORD, "new_password": "engineer@example.com", "repeat_password": "engineer@example.com"}, "не должен совпадать с логином"),
])
async def test_change_own_password_rejects_bad_input(team, data, text):
    r = await team["engineer"].post("/account/password", data=data)
    assert r.status_code == 422 and text in r.text
    c, code = await login_as("engineer@example.com")  # пароль не изменился
    assert code == 303
    await c.aclose()


async def test_current_password_check_is_rate_limited(team):
    eng = team["engineer"]
    bad = {"current_password": "wrong password", "new_password": NEW_PASSWORD, "repeat_password": NEW_PASSWORD}
    for _ in range(5):
        assert (await eng.post("/account/password", data=bad)).status_code == 422
    r = await eng.post("/account/password", data=bad | {"current_password": TEAM_PASSWORD})  # даже верный не принимается
    assert r.status_code == 429 and "Подождите" in r.text
