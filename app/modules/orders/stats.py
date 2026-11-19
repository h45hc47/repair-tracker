"""Показатели списка заказов и фильтрация: чистые функции над уже загруженными заказами."""
from app.modules.orders.models import OrderStatus

STATUS_KEYS = {"in_progress": OrderStatus.IN_PROGRESS, "awaiting_payment": OrderStatus.AWAITING_PAYMENT,
               "paid": OrderStatus.PAID}


def portfolio_stats(orders, totals, late: dict[int, int]) -> dict:
    """Показатели над таблицей и счётчики вкладок. late: id заказа -> дней просрочки."""
    paid = [o for o in orders if o.paid_at]
    awaiting = [o for o in orders if o.completed_at and not o.paid_at]
    days = [(o.paid_at - o.completed_at).days for o in paid if o.completed_at]
    return {
        "profit_paid": sum(totals[o.id].net_profit for o in paid),
        "awaiting_total": sum(totals[o.id].customer_total for o in awaiting),
        "awaiting_count": len(awaiting),
        "avg_pay_days": round(sum(days) / len(days), 1) if days else None,
        "counts": {
            "all": len(orders),
            "in_progress": sum(1 for o in orders if o.status == OrderStatus.IN_PROGRESS),
            "awaiting_payment": len(awaiting),
            "overdue": sum(1 for o in awaiting if late[o.id]),
            "paid": len(paid),
        },
    }


def matches(order, status: str | None, overdue: int, query: str) -> bool:
    if status == "overdue" and not overdue:
        return False
    if status in STATUS_KEYS and order.status != STATUS_KEYS[status]:
        return False
    needle = query.strip().casefold()  # поиск без учёта регистра, в т.ч. для кириллицы
    return not needle or needle in order.title.casefold() or (
        order.client is not None and needle in order.client.name.casefold())
