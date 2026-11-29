import sqlite3
from datetime import datetime

import pytest
from sqlalchemy import func, select

from app.core import clock
from app.core.backup import db_path, make_backup
from app.core.seed import seed
from app.modules.orders import repository as repo
from app.modules.orders.models import Order, OrderStatus
from app.modules.reports.service import build_report


def test_backup_is_consistent_and_rotated(tmp_path):
    src = tmp_path / "app.db"
    with sqlite3.connect(src) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("CREATE TABLE t (x INTEGER)")
        conn.execute("INSERT INTO t VALUES (42)")
    dest = tmp_path / "backups"
    for minute in range(3):
        make_backup(src, dest, keep=2, now=datetime(2026, 11, 8, 10, minute))
    files = sorted(p.name for p in dest.iterdir())
    assert files == ["app-20261108-100100.db", "app-20261108-100200.db"]  # старая удалена, .part нет
    with sqlite3.connect(dest / files[-1]) as copy:
        assert copy.execute("SELECT x FROM t").fetchone() == (42,)


def test_db_path():
    assert str(db_path("sqlite+aiosqlite:////data/app.db")) == "/data/app.db"
    assert str(db_path("sqlite+aiosqlite:///./data/app.db")) == "data/app.db"
    with pytest.raises(ValueError):
        db_path("postgresql://x/y")


async def test_seed_builds_reportable_data(session):
    assert await seed(session) == 28
    orders = list((await session.scalars(select(Order))).all())
    assert {o.status for o in orders} == set(OrderStatus)  # есть и в работе, и ждут оплаты, и оплачены
    assert all(o.paid_at <= clock.today() for o in orders if o.paid_at)

    report = await build_report(session, clock.today(), 14)
    assert report["paid_count"] > 10 and report["profit_paid"] > 0
    assert report["models"] and report["income"] and report["costs"] and report["clients"]
    totals = await repo.orders_totals(session, orders)
    assert all(t.customer_total > 0 for t in totals.values())

    with pytest.raises(RuntimeError):  # во второй раз в непустую БД не пишет
        await seed(session)
    assert await session.scalar(select(func.count(Order.id))) == 28


def test_order_models_work_when_imported_alone():
    """Скрипты (seed, миграции) импортируют только часть моделей: связи не должны зависеть от импорта остальных."""
    import subprocess
    import sys

    code = "import app.modules.orders.models, sqlalchemy.orm as o; o.configure_mappers()"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-500:]
