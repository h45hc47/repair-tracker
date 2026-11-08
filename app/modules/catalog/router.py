from fastapi import APIRouter

from app.core.crud import Field, make_crud_router
from app.modules.catalog.models import EquipmentModel, Service

services = make_crud_router(
    prefix="/catalog/services", title="Услуги", model=Service, order_by=[Service.name],
    fields=[Field("name", "Название"), Field("base_price", "Базовая цена", "money"),
            Field("category", "Категория", required=False)],
)
equipment = make_crud_router(
    prefix="/catalog/equipment", title="Оборудование", model=EquipmentModel,
    order_by=[EquipmentModel.manufacturer, EquipmentModel.model],
    fields=[Field("manufacturer", "Производитель"), Field("model", "Модель"),
            Field("category", "Категория", required=False)],
)

router = APIRouter()
router.include_router(services)
router.include_router(equipment)
