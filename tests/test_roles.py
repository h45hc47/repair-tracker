import pytest
from sqlalchemy import select

from app.modules.auth.models import Role, User
from app.modules.auth.permissions import ROLE_PERMISSIONS, Permission, can
from app.modules.orders.models import Order


def form(**over):
    base = {"title": "Заказ A", "started_at": "2026-11-01", "my_share_percent": "50", "completed_at": "",
            "paid_at": "", "note": "", "client_id": "", "engineer_id": ""}
    return base | over


async def order_row(db, order_id=1) -> Order:
    async with db() as s:
        return (await s.scalars(select(Order).where(Order.id == order_id))).one()


def test_permission_table():
    assert ROLE_PERMISSIONS[Role.ADMIN] == frozenset(Permission)
    assert not ROLE_PERMISSIONS[Role.ENGINEER]
    assert Permission.ORDERS_DELETE not in ROLE_PERMISSIONS[Role.MANAGER]
    assert Permission.SETTINGS not in ROLE_PERMISSIONS[Role.MANAGER]
    assert not can(User(role="stranger"), Permission.REPORTS)  # неизвестная роль не получает ничего


@pytest.mark.parametrize("who, hrefs, hidden", [
    ("admin", ["/orders", "/reports", "/clients", "/catalog/services", "/catalog/equipment", "/settings"], []),
    ("manager", ["/orders", "/reports", "/clients", "/catalog/services", "/catalog/equipment", "/settings"], []),
    ("engineer", ["/orders", "/settings"], ["/reports", "/clients", "/catalog/services", "/catalog/equipment"]),
])
async def test_menu_depends_on_role(team, who, hrefs, hidden):
    page = (await team[who].get("/orders")).text
    for href in hrefs:
        assert f'href="{href}"' in page, (who, href)
    for href in hidden:
        assert f'href="{href}"' not in page, (who, href)


async def test_engineer_is_locked_out_of_management_sections(team):
    e, m, a = team["engineer"], team["manager"], team["admin"]
    for path in ("/clients", "/catalog/services", "/catalog/equipment", "/reports"):
        r = await e.get(path)
        assert r.status_code == 403 and "Нет доступа" in r.text, path
        assert (await m.get(path)).status_code == 200 and (await a.get(path)).status_code == 200
    assert (await e.post("/clients", data={"name": "Тайный клиент"})).status_code == 403
    assert (await e.post("/catalog/services", data={"name": "Х", "base_price": "1"})).status_code == 403
    assert (await e.post("/settings", data={"default_share_percent": "10", "payment_due_days": "1"})).status_code == 403
    assert (await e.post("/orders", data={"title": "Х", "started_at": "2026-11-01"})).status_code == 403


async def test_settings_page_theme_for_all_business_part_for_admin_only(team):
    for who in ("manager", "engineer"):
        page = (await team[who].get("/settings")).text
        assert 'name="theme"' in page and "Срок оплаты, дней" not in page
        assert (await team[who].post("/settings", data={"default_share_percent": "10", "payment_due_days": "3"})
                ).status_code == 403
    assert "Срок оплаты, дней" in (await team["admin"].get("/settings")).text
    ok = await team["admin"].post("/settings", data={"default_share_percent": "40", "payment_due_days": "3"})
    assert ok.status_code == 303


async def test_engineer_sees_only_assigned_orders(team, db):
    m, e1, e2, a = team["manager"], team["engineer"], team["engineer2"], team["admin"]
    await m.post("/orders", data={"title": "Заказ A", "started_at": "2026-11-01", "engineer_id": "3"})
    await m.post("/orders", data={"title": "Заказ B", "started_at": "2026-11-02", "engineer_id": "4"})
    await m.post("/orders", data={"title": "Заказ C", "started_at": "2026-11-03"})  # никому не назначен

    mine = (await e1.get("/orders")).text
    assert "Заказ A" in mine and "Заказ B" not in mine and "Заказ C" not in mine
    assert "Мои заказы" in mine and 'Все <span class="count">1</span>' in mine  # счётчики и показатели только по своим
    assert "Новый заказ" not in mine and "Ответственный" not in mine
    assert "Заказ B" in (await e2.get("/orders")).text and "Заказ A" not in (await e2.get("/orders")).text
    everything = (await m.get("/orders")).text
    assert all(t in everything for t in ("Заказ A", "Заказ B", "Заказ C")) and "Ответственный" in everything
    admin_page = (await a.get("/orders")).text
    assert all(t in admin_page for t in ("Заказ A", "Заказ B", "Заказ C"))
    assert (await order_row(db, 1)).created_by_id == 2  # создал менеджер

    # чужой, неназначенный и несуществующий заказ неотличимы: везде 404
    for path in ("/orders/2", "/orders/3", "/orders/99", "/orders/2/totals", "/orders/2/visits",
                 "/orders/2/services", "/orders/2/materials", "/orders/2/expenses", "/orders/2/equipment"):
        assert (await e1.get(path)).status_code == 404, path
    assert (await e1.post("/orders/2/visits", data={"visited_at": "2026-11-02"})).status_code == 404
    assert (await e1.post("/orders/2", data={"note": "x"})).status_code == 404
    assert (await e1.get("/orders/1")).status_code == 200 and (await e2.get("/orders/1")).status_code == 404


async def test_engineer_works_inside_own_order(team):
    m, e = team["manager"], team["engineer"]
    await m.post("/catalog/services", data={"name": "Диагностика", "base_price": "1500"})
    await m.post("/orders", data={"title": "Заказ A", "started_at": "2026-11-01", "engineer_id": "3"})
    assert (await e.post("/orders/1/visits", data={"visited_at": "2026-11-02"})).status_code == 200
    assert (await e.post("/orders/1/services", data={"service_id": "1"})).status_code == 200
    assert (await e.post("/orders/1/expenses", data={"category": "Транспорт", "amount": "100"})).status_code == 200
    detail = (await e.get("/orders/1")).text
    assert "Чистая прибыль" in detail  # деньги по своему заказу инженер видит
    assert "1" in (await e.get("/orders/1/totals")).text


async def test_engineer_can_change_only_completion_and_note(team, db):
    m, e = team["manager"], team["engineer"]
    await m.post("/orders", data={"title": "Заказ A", "started_at": "2026-11-01", "engineer_id": "3"})
    tamper = {"title": "Взлом", "started_at": "2020-01-01", "my_share_percent": "99", "paid_at": "2026-11-05",
              "engineer_id": "4", "client_id": "", "completed_at": "2026-11-03", "note": "Сделано"}
    assert (await e.post("/orders/1", data=tamper)).status_code == 303
    row = await order_row(db)
    assert (row.title, str(row.started_at), row.my_share_percent, row.paid_at, row.engineer_id) == (
        "Заказ A", "2026-11-01", 50, None, 3)
    assert (str(row.completed_at), row.note) == ("2026-11-03", "Сделано")
    bad = await e.post("/orders/1", data={"completed_at": "2026-10-01"})
    assert bad.status_code == 422 and "раньше даты начала" in bad.text

    await m.post("/orders/1", data=form(engineer_id="3", completed_at="2026-11-03", paid_at="2026-11-10"))
    locked = await e.post("/orders/1", data={"completed_at": "", "note": "после оплаты"})  # оплаченный заказ закрыт
    assert locked.status_code == 403 and "Заказ оплачен" in locked.text
    row = await order_row(db)
    assert str(row.completed_at) == "2026-11-03" and row.note != "после оплаты"  # запрос инженера ничего не изменил
    page = (await e.get("/orders/1")).text
    assert "Оплачен сегодня" not in page and "Удалить" not in page and 'name="my_share_percent"' not in page


async def test_manager_assigns_and_validates_engineer(team, db):
    m = team["manager"]
    await m.post("/orders", data={"title": "Заказ A", "started_at": "2026-11-01"})
    assert (await m.post("/orders/1", data=form(engineer_id="3"))).status_code == 303
    assert (await order_row(db)).engineer_id == 3
    assert "Заказ A" in (await team["engineer"].get("/orders")).text
    for wrong in ("999", "abc"):
        r = await m.post("/orders/1", data=form(engineer_id=wrong))
        assert r.status_code == 422 and "Выберите ответственного" in r.text, wrong
    assert (await m.post("/orders", data={"title": "Б", "started_at": "2026-11-01", "engineer_id": "999"})
            ).status_code == 422
    async with db() as s:  # заблокированного пользователя назначить нельзя
        (await s.scalars(select(User).where(User.id == 4))).one().is_active = False
        await s.commit()
    assert (await m.post("/orders/1", data=form(engineer_id="4"))).status_code == 422


async def test_only_admin_deletes_orders(team):
    m, a, e = team["manager"], team["admin"], team["engineer"]
    await m.post("/orders", data={"title": "Заказ A", "started_at": "2026-11-01", "engineer_id": "3"})
    assert (await e.post("/orders/1/delete")).status_code == 403
    assert (await m.post("/orders/1/delete")).status_code == 403
    assert "Удалить" not in (await m.get("/orders/1")).text
    assert (await a.post("/orders/1/delete")).status_code == 303
    assert (await a.get("/orders/1")).status_code == 404


async def test_error_pages_are_html(team):
    forbidden = await team["engineer"].get("/reports")
    assert forbidden.status_code == 403 and "<html" in forbidden.text and "Нет доступа" in forbidden.text
    missing = await team["manager"].get("/no-such-page")
    assert missing.status_code == 404 and "Страница не найдена" in missing.text


async def paid_order_with_items(team):
    """Заказ 1 инженера (id 3): визит, материал и расход созданы им же, потом менеджер отмечает оплату."""
    m, e = team["manager"], team["engineer"]
    await m.post("/orders", data={"title": "Заказ A", "started_at": "2026-11-01", "engineer_id": "3"})
    assert (await e.post("/orders/1/visits", data={"visited_at": "2026-11-02"})).status_code == 200
    assert (await e.post("/orders/1/materials", data={
        "name": "Фильтр", "quantity": "1", "customer_price": "500", "purchase_price": "300"})).status_code == 200
    assert (await e.post("/orders/1/expenses", data={"category": "Транспорт", "amount": "100"})).status_code == 200
    pay = await m.post("/orders/1", data=form(engineer_id="3", completed_at="2026-11-03", paid_at="2026-11-10"))
    assert pay.status_code == 303


async def test_engineer_cannot_change_paid_order_sections(team):
    e = team["engineer"]
    await paid_order_with_items(team)
    for part in ("visits", "equipment", "services", "materials", "expenses"):
        assert (await e.post(f"/orders/1/{part}", data={"visited_at": "2026-11-05"})).status_code == 403, part
    assert (await e.post("/orders/1/visits/1", data={"visited_at": "2026-11-09"})).status_code == 403
    assert (await e.post("/orders/1/materials/1", data={
        "name": "Дороже", "quantity": "1", "customer_price": "1", "purchase_price": "1"})).status_code == 403
    assert (await e.delete("/orders/1/expenses/1")).status_code == 403
    assert (await e.delete("/orders/1/visits/1")).status_code == 403
    # данные целы, читать можно
    assert "Фильтр" in (await e.get("/orders/1/materials")).text
    assert "02.11.2026" in (await e.get("/orders/1/visits")).text
    assert "100" in (await e.get("/orders/1/expenses")).text
    assert (await e.get("/orders/1/totals")).status_code == 200


async def test_paid_order_page_is_read_only_for_engineer(team):
    e = team["engineer"]
    await paid_order_with_items(team)
    page = (await e.get("/orders/1")).text
    assert "Заказ оплачен, правки закрыты" in page and 'form="order-form"' not in page  # нет кнопки «Сохранить»
    assert page.count("disabled") >= 2  # дата завершения и заметка недоступны
    for part in ("visits", "materials", "expenses", "equipment", "services"):
        frag = (await e.get(f"/orders/1/{part}")).text
        assert "+ Добавить" not in frag and "hx-post" not in frag and "hx-delete" not in frag, part
        assert 'class="add-form"' not in frag and 'class="actions"' not in frag, part
    assert "Фильтр" in (await e.get("/orders/1/materials")).text  # а сами данные видны


async def test_unpaid_order_sections_stay_editable_for_engineer(team):
    e = team["engineer"]
    await team["manager"].post("/orders", data={"title": "Заказ A", "started_at": "2026-11-01", "engineer_id": "3"})
    frag = (await e.get("/orders/1/visits")).text
    assert "+ Добавить" in frag and 'class="add-form"' in frag
    assert "Заказ оплачен" not in (await e.get("/orders/1")).text


async def test_manager_and_admin_still_edit_paid_orders(team, db):
    await paid_order_with_items(team)
    for who in ("manager", "admin"):
        c = team[who]
        assert (await c.post("/orders/1/visits", data={"visited_at": "2026-11-12"})).status_code == 200, who
        assert (await c.post("/orders/1/materials/1", data={
            "name": "Фильтр", "quantity": "2", "customer_price": "500", "purchase_price": "300"})).status_code == 200, who
        assert "+ Добавить" in (await c.get("/orders/1/visits")).text, who
        assert "Заказ оплачен, правки закрыты" not in (await c.get("/orders/1")).text, who
    assert (await team["manager"].post("/orders/1", data=form(engineer_id="3", note="менеджер правит"))
            ).status_code == 303


async def test_unpaying_reopens_order_for_engineer(team, db):
    e, m = team["engineer"], team["manager"]
    await paid_order_with_items(team)
    assert (await e.post("/orders/1/visits", data={"visited_at": "2026-11-05"})).status_code == 403
    await m.post("/orders/1", data=form(engineer_id="3", completed_at="2026-11-03", paid_at=""))
    assert (await e.post("/orders/1/visits", data={"visited_at": "2026-11-05"})).status_code == 200
    assert (await e.post("/orders/1", data={"note": "снова можно"})).status_code == 303
    assert (await order_row(db)).note == "снова можно"


async def test_stale_page_gets_refreshed_when_order_was_paid_meanwhile(team):
    """Инженер держит страницу открытой, заказ оплатили: кнопка не должна молчать, страница обновляется."""
    await paid_order_with_items(team)
    r = await team["engineer"].post("/orders/1/visits", data={"visited_at": "2026-11-05"}, headers={"hx-request": "true"})
    assert r.status_code == 403 and r.headers["HX-Refresh"] == "true"


async def test_other_engineer_still_gets_404_on_paid_order(team):
    await paid_order_with_items(team)
    e2 = team["engineer2"]
    assert (await e2.get("/orders/1")).status_code == 404  # 404, а не 403: чужой заказ не раскрывается
    assert (await e2.post("/orders/1/visits", data={"visited_at": "2026-11-05"})).status_code == 404
