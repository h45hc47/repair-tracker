from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.core.db import engine
from app.core.templating import APP_DIR
from app.modules.catalog.router import router as catalog_router
from app.modules.clients.router import router as clients_router


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield
    await engine.dispose()


app = FastAPI(title="Repair Tracker", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")
app.include_router(catalog_router)
app.include_router(clients_router)


@app.get("/", include_in_schema=False)
async def index():
    return RedirectResponse("/catalog/services")  # временно, пока нет страницы заказов


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
