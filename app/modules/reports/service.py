"""Данные для дашборда. Читает заказы и считает через finance; ничего не пишет."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.money import format_money
from app.modules.catalog.models import EquipmentModel
from app.modules.finance.calc import overdue_days
from app.modules.orders import repository as repo
from app.modules.orders.models import Expense, MaterialItem, OrderEquipment, ServiceItem

MONTHS = ["Янв", "Фев", "Мар", "Апр", "Май", "Июн", "Июл", "Авг", "Сен", "Окт", "Ноя", "Дек"]
MONTHS_SHOWN = 12


@dataclass(frozen=True)
class Bar:
    label: str
    text: str
    pct: int  # длина полоски, 0..100
    negative: bool = False
    value: int = 0  # исходное значение (копейки) для графиков


def bars(items: list[tuple[str, int, str]]) -> list[Bar]:
    """items: (подпись, значение, текст). Длина полоски пропорциональна модулю значения."""
    top = max((abs(v) for _, v, _ in items), default=0) or 1
    return [Bar(label, text, max(1, round(abs(v) * 100 / top)) if v else 0, v < 0, v)
            for label, v, text in items]


def payload(rows: list[Bar]) -> dict:
    """Данные одного графика для Chart.js (значения в рублях, подписи уже отформатированы)."""
    return {"labels": [b.label for b in rows], "values": [b.value / 100 for b in rows],
            "texts": [b.text for b in rows]}


def last_months(today: date, count: int = MONTHS_SHOWN) -> list[tuple[int, int]]:
    index = today.year * 12 + today.month - 1
    return [divmod(i, 12) for i in range(index - count + 1, index + 1)]  # (год, месяц-1)


async def build_report(s: AsyncSession, today: date, due_days: int) -> dict:
    orders = await repo.list_orders(s)
    totals = await repo.orders_totals(s, orders)
    paid = [o for o in orders if o.paid_at]
    awaiting = [o for o in orders if o.completed_at and not o.paid_at]
    late = [(o, overdue_days(o.completed_at, o.paid_at, due_days, today)) for o in awaiting]
    late = sorted(((o, n) for o, n in late if n), key=lambda x: -x[1])

    by_month: dict[tuple[int, int], int] = defaultdict(int)
    by_client: dict[str, int] = defaultdict(int)
    for o in paid:
        profit = totals[o.id].net_profit
        by_month[(o.paid_at.year, o.paid_at.month - 1)] += profit
        by_client[o.client.name if o.client else "Без клиента"] += profit
    income = [(f"{MONTHS[m]} {y}", by_month[(y, m)], format_money(by_month[(y, m)]))
              for y, m in last_months(today)]
    clients = sorted(by_client.items(), key=lambda x: -x[1])[:5]

    purchase = await s.scalar(select(func.sum(MaterialItem.purchase_price * MaterialItem.quantity)))
    categories = (await s.execute(
        select(Expense.category, func.sum(Expense.amount)).group_by(Expense.category)
        .order_by(desc(func.sum(Expense.amount))))).all()
    costs = [("Закупка материалов", purchase or 0)] + [(c, v) for c, v in categories]
    costs = [(label, v, format_money(v)) for label, v in costs if v]

    units = (await s.execute(
        select(EquipmentModel.id, EquipmentModel.manufacturer, EquipmentModel.model,
               func.count(func.distinct(OrderEquipment.order_id)), func.count(OrderEquipment.id))
        .join(EquipmentModel, OrderEquipment.equipment_model_id == EquipmentModel.id)
        .group_by(EquipmentModel.id))).all()
    # выручка модели: услуги, привязанные к единицам этой модели (материалы к оборудованию не привязаны)
    service_sum = ServiceItem.customer_price * ServiceItem.quantity
    revenue = dict((await s.execute(
        select(OrderEquipment.equipment_model_id, func.sum(service_sum))
        .join(OrderEquipment, ServiceItem.order_equipment_id == OrderEquipment.id)
        .group_by(OrderEquipment.equipment_model_id))).all())
    unlinked = await s.scalar(
        select(func.sum(service_sum)).where(ServiceItem.order_equipment_id.is_(None)))
    model_rows = sorted(((f"{m} {mod}", revenue.get(mid, 0), n, u) for mid, m, mod, n, u in units),
                        key=lambda r: (-r[1], -r[3]))[:8]

    pay_days = [(o.paid_at - o.completed_at).days for o in paid if o.completed_at]
    report = {
        "profit_paid": sum(totals[o.id].net_profit for o in paid),
        "paid_count": len(paid),
        "awaiting_total": sum(totals[o.id].customer_total for o in awaiting),
        "awaiting_count": len(awaiting),
        "avg_pay_days": round(sum(pay_days) / len(pay_days), 1) if pay_days else None,
        "max_pay_days": max(pay_days) if pay_days else None,
        "income": bars(income),
        "costs": bars(costs),
        "clients": bars([(name, v, format_money(v)) for name, v in clients]),
        "models": bars([(label, rev, f"{format_money(rev)} · {n} зак., {u} ед.")
                        for label, rev, n, u in model_rows]),
        "unlinked_services": unlinked or 0,
        "overdue": [{"order": o, "days": n, "customer_total": totals[o.id].customer_total,
                     "client": o.client.name if o.client else ""} for o, n in late],
    }
    report["charts"] = {k: payload(report[k]) for k in ("income", "costs", "clients", "models")}
    return report
