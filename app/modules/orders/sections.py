"""Вложенные разделы карточки заказа (подгружаются в неё через HTMX)."""
from fastapi import APIRouter, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crud import Field, make_crud_router
from app.modules.catalog.models import Service
from app.modules.catalog.options import equipment_options, service_options
from app.modules.orders.models import OrderEquipment, ServiceItem, Visit
from app.modules.orders.options import order_equipment_options

visits = make_crud_router(
    prefix="/orders/{order_id:int}/visits", title="Визиты", model=Visit, parent="order_id",
    order_by=[Visit.visited_at, Visit.id],
    fields=[Field("visited_at", "Дата визита", "date"), Field("note", "Заметка", required=False)],
)
equipment = make_crud_router(
    prefix="/orders/{order_id:int}/equipment", title="Оборудование", model=OrderEquipment,
    parent="order_id", order_by=[OrderEquipment.id],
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
    order_by=[ServiceItem.id], prepare=prepare_service_item,
    fields=[Field("service_id", "Услуга", "select", options=service_options, display="name"),
            Field("quantity", "Кол-во", "int", required=False, initial="1"),
            Field("customer_price", "Цена за ед.", "money", required=False,
                  placeholder="Цена (пусто: из каталога)"),
            Field("order_equipment_id", "Оборудование", "select", required=False,
                  options=order_equipment_options)],
)

router = APIRouter()
router.include_router(visits)
router.include_router(equipment)
router.include_router(services)
