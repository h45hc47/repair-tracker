import sqlite3

from alembic import command
from alembic.config import Config

from app.core.config import get_settings
from app.modules.orders.models import EXPENSE_CATEGORIES


async def test_expense_category_is_fixed_list(client):
    await client.post("/orders", data={"title": "Заказ", "started_at": "2026-11-01"})
    page = (await client.get("/orders/1/expenses")).text
    assert '<select name="category"' in page
    assert all(f'<option value="{c}">' in page for c in EXPENSE_CATEGORIES)

    wrong_case = await client.post("/orders/1/expenses", data={"category": "транспорт", "amount": "10"})
    assert wrong_case.headers["HX-Retarget"].startswith("#error-")  # только значения из списка
    ok = await client.post("/orders/1/expenses", data={"category": "Транспорт", "amount": "10"})
    assert "<td>Транспорт</td>" in ok.text

    assert '<option value="Транспорт" selected>' in (await client.get("/orders/1/expenses/1/edit")).text
    bad = await client.post("/orders/1/expenses/1", data={"category": "Выдумка", "amount": "10"})
    assert bad.headers["HX-Retarget"].startswith("#error-")


def test_migration_normalizes_existing_categories(tmp_path, monkeypatch):
    db = tmp_path / "m.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{db}")
    get_settings.cache_clear()
    try:
        cfg = Config("alembic.ini")
        command.upgrade(cfg, "0002")
        with sqlite3.connect(db) as c:
            c.execute("INSERT INTO orders (title, started_at, my_share_percent) VALUES ('t', '2026-11-01', 50)")
            c.executemany("INSERT INTO expenses (order_id, category, amount, note) VALUES (1, ?, 100, ?)",
                          [("транспорт", None), (" ПАРКОВКА ", "заметка"), ("Бензин", None),
                           ("Бензин", "после ремонта"), ("Инструмент", None)])
        command.upgrade(cfg, "head")
        with sqlite3.connect(db) as c:
            rows = c.execute("SELECT category, note FROM expenses ORDER BY id").fetchall()
        assert rows == [("Транспорт", None), ("Парковка", "заметка"), ("Прочее", "Бензин"),
                        ("Прочее", "Бензин — после ремонта"), ("Инструмент", None)]
    finally:
        get_settings.cache_clear()
