from contextlib import asynccontextmanager
from urllib.parse import quote

from fastapi import Depends, FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import get_settings
from app.core.db import engine
from app.core.templating import APP_DIR
from app.modules.auth.router import router as auth_router
from app.modules.auth.security import check_origin, require_user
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


debug = get_settings().debug
app = FastAPI(
    title="Repair Tracker", lifespan=lifespan,
    dependencies=[Depends(check_origin)],  # защита от CSRF для всех запросов, меняющих данные
    docs_url="/docs" if debug else None, redoc_url=None, openapi_url="/openapi.json" if debug else None,
)
app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")  # только стили и скрипты

# Открытые маршруты: вход, выход, проверка работоспособности. Всё остальное подключается с require_user.
app.include_router(auth_router)
CLOSED = [Depends(require_user)]
for router in (catalog_router, clients_router, orders_router, order_sections_router, reports_router,
               settings_router):
    app.include_router(router, dependencies=CLOSED)


@app.get("/", include_in_schema=False, dependencies=CLOSED)
async def index():
    return RedirectResponse("/orders")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.exception_handler(StarletteHTTPException)
async def on_http_error(request: Request, exc: StarletteHTTPException):
    if exc.status_code == 401:  # нет входа или сессия закончилась
        if request.headers.get("hx-request"):  # HTMX-запрос из открытой страницы: уводим всю страницу на вход
            return Response(status_code=401, headers={"HX-Redirect": "/login"})
        target = "/login"
        if request.method == "GET" and request.url.path != "/":
            query = f"?{request.url.query}" if request.url.query else ""
            target += f"?next={quote(request.url.path + query, safe='')}"
        return RedirectResponse(target, status_code=303)
    return await http_exception_handler(request, exc)
