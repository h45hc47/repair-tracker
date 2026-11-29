from fastapi import Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.modules.auth.models import User
from app.modules.auth.permissions import Permission, can
from app.modules.auth.security import require_user
from app.modules.orders import repository as repo
from app.modules.orders.models import Order


def can_access_order(user: User, order: Order) -> bool:
    return can(user, Permission.ORDERS_VIEW_ALL) or order.engineer_id == user.id


async def require_order_access(order_id: int, user: User = Depends(require_user),
                               s: AsyncSession = Depends(get_session)) -> Order:
    """Загружает заказ из адреса и пускает к нему только тех, кто вправе его видеть.
    Чужой заказ отвечает так же, как несуществующий (404), чтобы не раскрывать его наличие."""
    order = await repo.get_order(s, order_id)
    if order is None or not can_access_order(user, order):
        raise HTTPException(404)
    return order


SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
LOCKED_MESSAGE = "Заказ оплачен, правки закрыты. Если нужно что-то исправить, обратитесь к менеджеру."


def can_edit_order(user: User, order: Order) -> bool:
    """Менеджер и администратор правят любой заказ; инженер только неоплаченный (оплаченный ему только для чтения)."""
    return can(user, Permission.ORDERS_MANAGE) or order.paid_at is None


async def require_order_writable(request: Request, order: Order = Depends(require_order_access),
                                 user: User = Depends(require_user)) -> Order:
    """Как require_order_access, но запросы, меняющие данные, в оплаченном заказе инженеру закрыты (403).
    Флаг request.state.readonly читают шаблоны разделов, чтобы убрать кнопки правки."""
    request.state.readonly = not can_edit_order(user, order)
    if request.state.readonly and request.method not in SAFE_METHODS:
        raise HTTPException(403, LOCKED_MESSAGE)
    return order
