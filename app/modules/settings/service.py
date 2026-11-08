from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.settings.models import AppSettings


async def get_app_settings(s: AsyncSession) -> AppSettings:
    """Единственная запись настроек; создаётся со значениями по умолчанию при первом обращении."""
    row = await s.get(AppSettings, 1)
    if row is None:
        row = AppSettings(id=1)
        s.add(row)
        await s.flush()
    return row
