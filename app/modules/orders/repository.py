from datetime import date

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.modules.auth.models import User
from app.modules.clients.models import Client
from app.modules.finance.calc import MaterialLine, ServiceLine, Totals, calc_order
from app.modules.orders.models import Expense, MaterialItem, Order, ServiceItem
from app.modules.settings.service import get_app_settings

STATUS_FILTERS = {
    "in_progress": (Order.completed_at.is_(None), Order.paid_at.is_(None)),
    "awaiting_payment": (Order.completed_at.is_not(None), Order.paid_at.is_(None)),
    "paid": (Order.paid_at.is_not(None),),
}


async def list_orders(s: AsyncSession, status: str | None = None, *, overdue_before: date | None = None,
                      engineer_id: int | None = None) -> list[Order]:
    q = select(Order).options(joinedload(Order.client), joinedload(Order.engineer))
    if engineer_id is not None:  # только заказы этого ответственного
        q = q.where(Order.engineer_id == engineer_id)
    q = q.order_by(Order.started_at.desc(), Order.id.desc())
    if status == "overdue" and overdue_before:  # завершён раньше этой даты и не оплачен
        q = q.where(*STATUS_FILTERS["awaiting_payment"], Order.completed_at < overdue_before)
    elif status in STATUS_FILTERS:
        q = q.where(*STATUS_FILTERS[status])
    return list((await s.scalars(q)).all())


async def get_order(s: AsyncSession, order_id: int) -> Order | None:
    q = select(Order).where(Order.id == order_id).options(joinedload(Order.client), joinedload(Order.engineer))
    return (await s.scalars(q)).first()


async def list_assignees(s: AsyncSession) -> list[User]:
    """Кого можно назначить ответственным: любой активный пользователь (администратор тоже может чинить)."""
    return list((await s.scalars(select(User).where(User.is_active.is_(True)).order_by(User.name))).all())


async def list_clients(s: AsyncSession) -> list[Client]:
    return list((await s.scalars(select(Client).order_by(Client.name))).all())


async def create_order(s: AsyncSession, **data) -> Order:
    share = (await get_app_settings(s)).default_share_percent
    order = Order(my_share_percent=share, **data)
    s.add(order)
    await s.commit()
    return order


async def orders_totals(s: AsyncSession, orders: list[Order]) -> dict[int, Totals]:
    """Итоги по заказам: суммы считает БД (по одному запросу на таблицу), формулы лежат в finance."""
    ids = [o.id for o in orders]

    async def grouped(*columns, model) -> dict[int, tuple]:
        q = select(model.order_id, *columns).where(model.order_id.in_(ids)).group_by(model.order_id)
        return {oid: tuple(v or 0 for v in values) for oid, *values in (await s.execute(q)).all()}

    services = await grouped(func.sum(ServiceItem.customer_price * ServiceItem.quantity),
                             model=ServiceItem)
    materials = await grouped(func.sum(MaterialItem.customer_price * MaterialItem.quantity),
                              func.sum(MaterialItem.purchase_price * MaterialItem.quantity),
                              model=MaterialItem)
    expenses = await grouped(func.sum(Expense.amount), model=Expense)
    return {
        o.id: calc_order(
            [ServiceLine(*services.get(o.id, (0,)))],
            [MaterialLine(*materials.get(o.id, (0, 0)))],
            [*expenses.get(o.id, (0,))],
            o.my_share_percent,
        )
        for o in orders
    }
