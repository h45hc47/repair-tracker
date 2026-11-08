from fastapi import Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.catalog.models import EquipmentModel, Service


async def equipment_options(s: AsyncSession, request: Request) -> list[tuple[int, str, bool]]:
    rows = await s.scalars(
        select(EquipmentModel).order_by(EquipmentModel.manufacturer, EquipmentModel.model)
    )
    return [(m.id, f"{m.manufacturer} {m.model}", m.is_active) for m in rows]


async def service_options(s: AsyncSession, request: Request) -> list[tuple[int, str, bool]]:
    rows = await s.scalars(select(Service).order_by(Service.name))
    return [(m.id, m.name, m.is_active) for m in rows]
