import re


async def test_layout_has_sidebar_nav_and_theme_bootstrap(client):
    page = (await client.get("/orders")).text
    assert 'class="sidebar"' in page and "data-nav-collapse" in page and "data-nav-open" in page
    for label in ("Заказы", "Отчёты", "Клиенты", "Услуги", "Оборудование", "Настройки"):
        assert f'<span class="nav-label">{label}</span>' in page
    assert page.count('aria-current="page"') == 1  # подсвечен только текущий раздел
    assert "localStorage.getItem('theme')" in page  # тема применяется до отрисовки
    assert "pico" not in page


async def test_settings_has_theme_switch(client):
    page = (await client.get("/settings")).text
    assert page.count('name="theme"') == 3
    for value in ("auto", "light", "dark"):
        assert f'name="theme" value="{value}"' in page


async def test_orders_list_search_counts_and_paging(client):
    await client.post("/clients", data={"name": "Кафе «Север»"})
    for i in range(26):
        await client.post("/orders", data={"title": f"Заказ {i}", "started_at": "2026-11-01"})
    await client.post("/orders", data={"title": "Особый случай", "started_at": "2026-11-01", "client_id": "1"})

    first = (await client.get("/orders")).text
    assert "1–25 из 27" in first and "Вперёд" in first
    assert 'Все <span class="count">27</span>' in first and 'В работе <span class="count">27</span>' in first
    second = (await client.get("/orders?page=2")).text
    assert "26–27 из 27" in second and "Назад" in second

    found = (await client.get("/orders", params={"q": "ОСОБ"})).text  # регистр не важен, в т.ч. кириллица
    assert "Особый случай" in found and "Заказ 5" not in found
    by_client = (await client.get("/orders", params={"q": "север"})).text
    assert "Особый случай" in by_client and "Заказ 5" not in by_client
    assert "По этому фильтру заказов нет" in (await client.get("/orders?status=paid")).text
    assert (await client.get("/orders?page=999")).status_code == 200  # лишняя страница не падает


async def test_add_form_is_open_only_for_empty_sections(client):
    await client.post("/orders", data={"title": "Заказ", "started_at": "2026-11-01"})
    tag = lambda html: re.search(r'<form id="add-[^"]*visits" class="add-form"( hidden)?', html)  # noqa: E731
    assert tag((await client.get("/orders/1/visits")).text).group(1) is None  # пусто: форма открыта
    await client.post("/orders/1/visits", data={"visited_at": "2026-11-02"})
    assert tag((await client.get("/orders/1/visits")).text).group(1) == " hidden"  # есть строки: за кнопкой
    page = (await client.get("/catalog/services")).text  # справочники: форма всегда открыта
    assert re.search(r'<form id="add-[^"]*" class="add-form" hx-post', page)
