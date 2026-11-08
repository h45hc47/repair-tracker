from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.catalog.models import EquipmentModel


async def equipment_options(s: AsyncSession) -> list[tuple[int, str, bool]]:
    rows = await s.scalars(
        select(EquipmentModel).order_by(EquipmentModel.manufacturer, EquipmentModel.model)
    )
    return [(m.id, f"{m.manufacturer} {m.model}", m.is_active) for m in rows]
