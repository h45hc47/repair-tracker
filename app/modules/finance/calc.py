"""Чистые расчёты без БД и веб-слоя. Суммы в копейках, процент целый (0-100)."""
from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class ServiceLine:
    customer_price: int
    quantity: int = 1


@dataclass(frozen=True)
class MaterialLine:
    customer_price: int
    purchase_price: int
    quantity: int = 1


@dataclass(frozen=True)
class Totals:
    customer_total: int  # сколько платит заказчик
    my_services: int  # моя доля с услуг
    my_materials: int  # моя доля маржи с материалов
    expenses: int
    net_profit: int


def _share(amount: int, percent: int) -> int:
    return (amount * percent + 50) // 100  # округление half-up


def calc_order(
    services: Iterable[ServiceLine],
    materials: Iterable[MaterialLine],
    expenses: Iterable[int],
    share_percent: int,
) -> Totals:
    services_total = sum(s.customer_price * s.quantity for s in services)
    materials = list(materials)
    materials_total = sum(m.customer_price * m.quantity for m in materials)
    margin = sum((m.customer_price - m.purchase_price) * m.quantity for m in materials)
    expenses_total = sum(expenses)

    my_services = _share(services_total, share_percent)
    my_materials = _share(margin, share_percent)
    return Totals(
        customer_total=services_total + materials_total,
        my_services=my_services,
        my_materials=my_materials,
        expenses=expenses_total,
        net_profit=my_services + my_materials - expenses_total,
    )
