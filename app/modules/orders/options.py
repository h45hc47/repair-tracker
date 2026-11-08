from fastapi import Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.catalog.models import EquipmentModel
from app.modules.orders.models import OrderEquipment


async def order_equipment_options(s: AsyncSession, request: Request) -> list[tuple[int, str, bool]]:
    """Единицы оборудования только текущего заказа (order_id берётся из адреса)."""
    q = (select(OrderEquipment, EquipmentModel)
         .join(EquipmentModel, OrderEquipment.equipment_model_id == EquipmentModel.id)
         .where(OrderEquipment.order_id == request.path_params["order_id"])
         .order_by(OrderEquipment.id))
    return [(e.id, f"{m.manufacturer} {m.model}" + (f" · {e.serial_number}" if e.serial_number else ""), True)
            for e, m in (await s.execute(q)).all()]
