"""Вложенные разделы карточки заказа (подгружаются в неё через HTMX)."""
from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crud import Field, make_crud_router
from app.modules.catalog.models import Service
from app.modules.catalog.options import equipment_options, service_options
from app.modules.orders.access import require_order_writable
from app.modules.orders.models import (
    EXPENSE_CATEGORIES,
    Expense,
    MaterialItem,
    OrderEquipment,
    ServiceItem,
    Visit,
)
from app.modules.orders.options import order_equipment_options

ORDER_GUARD = [Depends(require_order_writable)]  # инженер работает только в своих неоплаченных заказах
TOTALS = "totals-changed"  # событие HTMX: панель итогов в карточке заказа перечитывается


async def prepare_visit(request: Request, s: AsyncSession, data: dict, item: Visit | None) -> None:
    if data["arrived_at"] and data["left_at"] and data["left_at"] <= data["arrived_at"]:
        raise ValueError("Время ухода должно быть позже времени прихода")


visits = make_crud_router(
    prefix="/orders/{order_id:int}/visits", title="Визиты", model=Visit, parent="order_id",
    order_by=[Visit.visited_at, Visit.arrived_at, Visit.id], prepare=prepare_visit,
    fields=[Field("visited_at", "Дата визита", "date"),
            Field("arrived_at", "Пришёл", "time", required=False),
            Field("left_at", "Ушёл", "time", required=False),
            Field("note", "Заметка", required=False)],
)
equipment = make_crud_router(
    prefix="/orders/{order_id:int}/equipment", title="Оборудование", model=OrderEquipment,
    parent="order_id", order_by=[OrderEquipment.id], trigger="equipment-changed",
    fields=[Field("equipment_model_id", "Модель", "select", options=equipment_options),
            Field("serial_number", "Серийный номер", required=False),
            Field("fault_description", "Неисправность", required=False)],
)


async def prepare_service_item(request: Request, s: AsyncSession, data: dict,
                               item: ServiceItem | None) -> None:
    """Название и цена копируются из каталога; цену под заказ можно менять.

    Пустая цена означает «взять базовую из каталога». Название всегда следует за выбранной
    услугой и после этого не зависит от каталога: переименование в каталоге старые заказы не трогает.
    """
    service = await s.get(Service, data["service_id"])
    if service is None:
        raise ValueError("Услуга не найдена в каталоге")
    changed = item is None or item.service_id != service.id
    if changed and not service.is_active:
        raise ValueError("Услуга в архиве, выберите другую")
    data["name"] = service.name if changed else item.name
    if data["customer_price"] is None:
        data["customer_price"] = service.base_price
    if data["quantity"] is None:
        data["quantity"] = 1
    if (eq_id := data["order_equipment_id"]) is not None:
        eq = await s.get(OrderEquipment, eq_id)
        if eq is None or eq.order_id != request.path_params["order_id"]:
            raise ValueError("Выберите оборудование из этого заказа")


services = make_crud_router(
    prefix="/orders/{order_id:int}/services", title="Услуги", model=ServiceItem, parent="order_id",
    order_by=[ServiceItem.id], prepare=prepare_service_item, trigger=TOTALS,
    fields=[Field("service_id", "Услуга", "select", options=service_options, display="name"),
            Field("quantity", "Кол-во", "int", required=False, initial="1"),
            Field("customer_price", "Цена за ед.", "money", required=False,
                  placeholder="Цена (пусто: из каталога)"),
            Field("total", "Сумма", "computed", value=lambda i: i.quantity * i.customer_price),
            Field("order_equipment_id", "Оборудование", "select", required=False,
                  options=order_equipment_options)],
)
materials = make_crud_router(
    prefix="/orders/{order_id:int}/materials", title="Материалы", model=MaterialItem,
    parent="order_id", order_by=[MaterialItem.id], trigger=TOTALS,
    fields=[Field("name", "Материал"),
            Field("quantity", "Кол-во", "int", initial="1"),
            Field("customer_price", "Для заказчика", "money", placeholder="Цена для заказчика, за ед."),
            Field("purchase_price", "Закупка", "money", placeholder="Моя закупка, за ед."),
            Field("total", "Сумма", "computed", value=lambda i: i.quantity * i.customer_price),
            Field("margin", "Маржа", "computed",
                  value=lambda i: i.quantity * (i.customer_price - i.purchase_price))],
)
expenses = make_crud_router(
    prefix="/orders/{order_id:int}/expenses", title="Расходы", model=Expense, parent="order_id",
    order_by=[Expense.spent_at, Expense.id], trigger=TOTALS,
    fields=[Field("category", "Категория", "choice", choices=EXPENSE_CATEGORIES),
            Field("amount", "Сумма", "money"),
            Field("spent_at", "Дата", "date", required=False),
            Field("note", "Заметка", required=False)],
)

router = APIRouter()
router.include_router(visits, dependencies=ORDER_GUARD)
router.include_router(equipment, dependencies=ORDER_GUARD)
router.include_router(services, dependencies=ORDER_GUARD)
router.include_router(materials, dependencies=ORDER_GUARD)
router.include_router(expenses, dependencies=ORDER_GUARD)
