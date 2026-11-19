
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from markupsafe import Markup, escape
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.db import get_session
from app.core.templating import templates
from app.modules.finance.calc import overdue_days
from app.modules.orders import repository as repo
from app.modules.orders.forms import order_values, parse_order_form
from app.modules.orders.models import STATUS_LABELS, OrderStatus
from app.modules.orders.stats import matches, portfolio_stats
from app.modules.settings.service import get_app_settings

router = APIRouter(prefix="/orders", tags=["Заказы"])
templates.env.filters["status_label"] = lambda status: STATUS_LABELS[status]

BADGES = {OrderStatus.IN_PROGRESS: "blue", OrderStatus.AWAITING_PAYMENT: "orange", OrderStatus.PAID: "green"}
TABS = [(None, "Все", "all"), ("in_progress", "В работе", "in_progress"),
        ("awaiting_payment", "Ждут оплаты", "awaiting_payment"), ("overdue", "Просрочены", "overdue"),
        ("paid", "Оплачены", "paid")]
PER_PAGE = 25


def status_badge(order, late: int = 0) -> Markup:
    label, color = (f"Просрочен на {late} дн.", "red") if late else (STATUS_LABELS[order.status], BADGES[order.status])
    return Markup(f'<span class="badge {color}">{escape(label)}</span>')


templates.env.globals["status_badge"] = status_badge


async def _list_page(request, s, *, status=None, q="", page=1, values=None, error=None, code=200):
    due = (await get_app_settings(s)).payment_due_days
    today = clock.today()
    everything = await repo.list_orders(s)
    totals = await repo.orders_totals(s, everything)
    overdue = {o.id: overdue_days(o.completed_at, o.paid_at, due, today) for o in everything}
    shown = [o for o in everything if matches(o, status, overdue[o.id], q)]
    pages = max(1, -(-len(shown) // PER_PAGE))
    page = min(max(page, 1), pages)
    ctx = {"title": "Заказы", "orders": shown[(page - 1) * PER_PAGE:page * PER_PAGE], "total": len(shown),
           "overdue": overdue, "totals": totals, "stats": portfolio_stats(everything, totals, overdue),
           "clients": await repo.list_clients(s), "tabs": TABS, "current": status, "q": q,
           "page": page, "pages": pages, "per_page": PER_PAGE, "values": values or {}, "error": error}
    return templates.TemplateResponse(request, "orders/list.html", ctx, status_code=code)


async def _detail_page(request, s, order, *, values=None, error=None, code=200):
    due = (await get_app_settings(s)).payment_due_days
    late = overdue_days(order.completed_at, order.paid_at, due, clock.today())
    ctx = {"title": order.title, "order": order, "overdue": late, "totals": (await repo.orders_totals(s, [order]))[order.id],
           "clients": await repo.list_clients(s),
           "values": values or order_values(order), "error": error}
    return templates.TemplateResponse(request, "orders/detail.html", ctx, status_code=code)


@router.get("", response_class=HTMLResponse)
async def list_orders(request: Request, status: str | None = None, q: str = "", page: int = 1,
                      s: AsyncSession = Depends(get_session)):
    return await _list_page(request, s, status=status, q=q, page=page)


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
