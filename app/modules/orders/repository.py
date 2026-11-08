from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.modules.clients.models import Client
from app.modules.orders.models import Order
from app.modules.settings.service import get_app_settings

STATUS_FILTERS = {
    "in_progress": (Order.completed_at.is_(None), Order.paid_at.is_(None)),
    "awaiting_payment": (Order.completed_at.is_not(None), Order.paid_at.is_(None)),
    "paid": (Order.paid_at.is_not(None),),
}


async def list_orders(s: AsyncSession, status: str | None = None) -> list[Order]:
    q = select(Order).options(joinedload(Order.client))
    q = q.order_by(Order.started_at.desc(), Order.id.desc())
    if status in STATUS_FILTERS:
        q = q.where(*STATUS_FILTERS[status])
    return list((await s.scalars(q)).all())


async def get_order(s: AsyncSession, order_id: int) -> Order | None:
    q = select(Order).where(Order.id == order_id).options(joinedload(Order.client))
    return (await s.scalars(q)).first()


async def list_clients(s: AsyncSession) -> list[Client]:
    return list((await s.scalars(select(Client).order_by(Client.name))).all())


async def create_order(s: AsyncSession, **data) -> Order:
    share = (await get_app_settings(s)).default_share_percent
    order = Order(my_share_percent=share, **data)
    s.add(order)
    await s.commit()
    return order
