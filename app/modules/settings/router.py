from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.templating import templates
from app.modules.auth.permissions import Permission
from app.modules.auth.security import require_permission
from app.modules.settings.service import get_app_settings

router = APIRouter(prefix="/settings", tags=["Настройки"])

LIMITS = {"default_share_percent": ("Моя доля по умолчанию", 0, 100),
          "payment_due_days": ("Срок оплаты", 0, 3650)}


def parse_settings(form) -> dict[str, int]:
    data = {}
    for name, (label, low, high) in LIMITS.items():
        try:
            data[name] = int(form.get(name) or "")
            if not low <= data[name] <= high:
                raise ValueError
        except ValueError:
            raise ValueError(f"«{label}»: целое число от {low} до {high}") from None
    return data


async def _page(request, s, *, values=None, error=None, saved=False, code=200):
    row = await get_app_settings(s)
    values = values or {name: str(getattr(row, name)) for name in LIMITS}
    ctx = {"title": "Настройки", "values": values, "error": error, "saved": saved}
    return templates.TemplateResponse(request, "settings.html", ctx, status_code=code)


@router.get("", response_class=HTMLResponse)
async def page(request: Request, saved: bool = False, s: AsyncSession = Depends(get_session)):
    return await _page(request, s, saved=saved)


@router.post("", dependencies=[Depends(require_permission(Permission.SETTINGS))])
async def save(request: Request, s: AsyncSession = Depends(get_session)):
    form = await request.form()
    try:
        data = parse_settings(form)
    except ValueError as e:
        return await _page(request, s, values=dict(form), error=str(e), code=422)
    row = await get_app_settings(s)
    for name, value in data.items():
        setattr(row, name, value)
    await s.commit()
    return RedirectResponse("/settings?saved=true", status_code=303)
