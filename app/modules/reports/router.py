from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.db import get_session
from app.core.templating import templates
from app.modules.reports.service import build_report
from app.modules.settings.service import get_app_settings

router = APIRouter(prefix="/reports", tags=["Отчёты"])


@router.get("", response_class=HTMLResponse)
async def dashboard(request: Request, s: AsyncSession = Depends(get_session)):
    due = (await get_app_settings(s)).payment_due_days
    ctx = {"title": "Отчёты", "r": await build_report(s, clock.today(), due)}
    return templates.TemplateResponse(request, "reports/index.html", ctx)
