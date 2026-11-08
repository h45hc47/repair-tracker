from datetime import date

from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

import app.core.registry  # noqa: F401
from app.main import app
from app.modules.catalog.models import Service
from app.modules.orders.models import Order, OrderStatus, ServiceItem


async def test_health():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        assert (await c.get("/health")).json() == {"status": "ok"}


async def test_order_status_and_cascade(session: AsyncSession):
    svc = Service(name="Диагностика", base_price=150_000)
    order = Order(title="Не греет", started_at=date(2026, 11, 1))
    session.add_all([svc, order])
    await session.flush()
    session.add(
        ServiceItem(order_id=order.id, service_id=svc.id, name=svc.name, customer_price=150_000)
    )
    await session.commit()

    assert order.status == OrderStatus.IN_PROGRESS
    order.completed_at = date(2026, 11, 3)
    assert order.status == OrderStatus.AWAITING_PAYMENT
    order.paid_at = date(2026, 11, 10)
    assert order.status == OrderStatus.PAID

    loaded = (
        await session.execute(
            select(Order).where(Order.id == order.id).options(selectinload(Order.services))
        )
    ).scalar_one()
    assert len(loaded.services) == 1

    await session.delete(loaded)
    await session.commit()
    assert (await session.execute(select(ServiceItem))).first() is None  # каскад + FK работают
