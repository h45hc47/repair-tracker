from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.db import get_session
from app.core.templating import templates
from app.modules.finance.calc import overdue_days
from app.modules.orders import repository as repo
from app.modules.orders.forms import order_values, parse_order_form
from app.modules.orders.models import STATUS_LABELS
from app.modules.settings.service import get_app_settings

router = APIRouter(prefix="/orders", tags=["Заказы"])
templates.env.filters["status_label"] = lambda status: STATUS_LABELS[status]

TABS = [(None, "Все"), ("in_progress", "В работе"), ("awaiting_payment", "Ждут оплаты"),
        ("overdue", "Просрочены"), ("paid", "Оплачены")]


async def _list_page(request, s, *, status=None, values=None, error=None, code=200):
    due = (await get_app_settings(s)).payment_due_days
    today = clock.today()
    orders = await repo.list_orders(s, status, overdue_before=today - timedelta(days=due))
    overdue = {o.id: overdue_days(o.completed_at, o.paid_at, due, today) for o in orders}
    ctx = {"title": "Заказы", "orders": orders, "overdue": overdue, "totals": await repo.orders_totals(s, orders),
           "clients": await repo.list_clients(s), "tabs": TABS, "current": status,
           "values": values or {}, "error": error}
    return templates.TemplateResponse(request, "orders/list.html", ctx, status_code=code)


async def _detail_page(request, s, order, *, values=None, error=None, code=200):
    due = (await get_app_settings(s)).payment_due_days
    late = overdue_days(order.completed_at, order.paid_at, due, clock.today())
    ctx = {"title": order.title, "order": order, "overdue": late, "totals": (await repo.orders_totals(s, [order]))[order.id],
           "clients": await repo.list_clients(s),
           "values": values or order_values(order), "error": error}
    return templates.TemplateResponse(request, "orders/detail.html", ctx, status_code=code)


@router.get("", response_class=HTMLResponse)
async def list_orders(request: Request, status: str | None = None,
                      s: AsyncSession = Depends(get_session)):
    return await _list_page(request, s, status=status)


@router.post("")
async def create(request: Request, s: AsyncSession = Depends(get_session)):
    form = await request.form()
    try:
        order = await repo.create_order(s, **parse_order_form(form, full=False))
    except ValueError as e:
        return await _list_page(request, s, values=dict(form), error=str(e), code=422)
    return RedirectResponse(f"/orders/{order.id}", status_code=303)


async def _get_or_404(s: AsyncSession, order_id: int):
    order = await repo.get_order(s, order_id)
    if order is None:
        raise HTTPException(404)
    return order


@router.get("/{order_id}", response_class=HTMLResponse)
async def detail(order_id: int, request: Request, s: AsyncSession = Depends(get_session)):
    return await _detail_page(request, s, await _get_or_404(s, order_id))


@router.get("/{order_id}/totals", response_class=HTMLResponse)
async def totals(order_id: int, request: Request, s: AsyncSession = Depends(get_session)):
    order = await _get_or_404(s, order_id)
    ctx = {"order": order, "totals": (await repo.orders_totals(s, [order]))[order.id]}
    return templates.TemplateResponse(request, "orders/totals.html", ctx)


@router.post("/{order_id}")
async def update(order_id: int, request: Request, s: AsyncSession = Depends(get_session)):
    order = await _get_or_404(s, order_id)
    form = await request.form()
    try:
        data = parse_order_form(form, full=True)
    except ValueError as e:
        return await _detail_page(request, s, order, values=dict(form), error=str(e), code=422)
    for key, value in data.items():
        setattr(order, key, value)
    await s.commit()
    return RedirectResponse(f"/orders/{order_id}", status_code=303)


@router.post("/{order_id}/delete")
async def delete(order_id: int, s: AsyncSession = Depends(get_session)):
    await s.delete(await _get_or_404(s, order_id))
    await s.commit()
    return RedirectResponse("/orders", status_code=303)
