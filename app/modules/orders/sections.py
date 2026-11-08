"""Вложенные разделы карточки заказа (подгружаются в неё через HTMX)."""
from fastapi import APIRouter

from app.core.crud import Field, make_crud_router
from app.modules.catalog.options import equipment_options
from app.modules.orders.models import OrderEquipment, Visit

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

router = APIRouter()
router.include_router(visits)
router.include_router(equipment)
