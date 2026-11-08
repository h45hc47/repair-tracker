from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.core.db import engine
from app.core.templating import APP_DIR
from app.modules.catalog.router import router as catalog_router
from app.modules.clients.router import router as clients_router
from app.modules.orders.router import router as orders_router
from app.modules.orders.sections import router as order_sections_router
from app.modules.reports.router import router as reports_router
from app.modules.settings.router import router as settings_router


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield
    await engine.dispose()


app = FastAPI(title="Repair Tracker", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")
app.include_router(catalog_router)
app.include_router(clients_router)
app.include_router(orders_router)
app.include_router(order_sections_router)
app.include_router(reports_router)
app.include_router(settings_router)


@app.get("/", include_in_schema=False)
async def index():
    return RedirectResponse("/orders")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
