import asyncio

from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine

import app.core.registry  # noqa: F401  (регистрирует все модели)
from app.core.config import get_settings
from app.core.db import Base

target_metadata = Base.metadata
url = get_settings().database_url
opts = {"target_metadata": target_metadata, "render_as_batch": True, "compare_type": True}


def _run(connection):
    context.configure(connection=connection, **opts)
    with context.begin_transaction():
        context.run_migrations()


async def run_online():
    engine = create_async_engine(url)
    async with engine.connect() as conn:
        await conn.run_sync(_run)
    await engine.dispose()


if context.is_offline_mode():
    context.configure(url=url, literal_binds=True, **opts)
    with context.begin_transaction():
        context.run_migrations()
else:
    asyncio.run(run_online())
