from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from markupsafe import Markup, escape
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.db import get_session
from app.core.templating import templates
from app.modules.auth.models import User
from app.modules.auth.permissions import Permission, can
from app.modules.auth.security import require_permission
from app.modules.finance.calc import overdue_days
from app.modules.orders import repository as repo
from app.modules.orders.access import can_edit_order, require_order_access, require_order_writable
from app.modules.orders.forms import order_values, parse_engineer_form, parse_order_form
from app.modules.orders.models import STATUS_LABELS, Order, OrderStatus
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


async def check_assignee(s: AsyncSession, engineer_id: int | None) -> None:
    if engineer_id is None:
        return
    user = await s.get(User, engineer_id)
    if user is None or not user.is_active:
        raise ValueError("Выберите ответственного из списка")


async def _list_page(request, s, *, status=None, q="", page=1, values=None, error=None, code=200):
    user = request.state.user
    sees_all = can(user, Permission.ORDERS_VIEW_ALL)
    due = (await get_app_settings(s)).payment_due_days
    today = clock.today()
    everything = await repo.list_orders(s, engineer_id=None if sees_all else user.id)  # инженер: только свои
    totals = await repo.orders_totals(s, everything)
    overdue = {o.id: overdue_days(o.completed_at, o.paid_at, due, today) for o in everything}
    shown = [o for o in everything if matches(o, status, overdue[o.id], q)]
    pages = max(1, -(-len(shown) // PER_PAGE))
    page = min(max(page, 1), pages)
    ctx = {"title": "Заказы" if sees_all else "Мои заказы", "orders": shown[(page - 1) * PER_PAGE:page * PER_PAGE],
           "total": len(shown), "overdue": overdue, "totals": totals,
           "stats": portfolio_stats(everything, totals, overdue), "tabs": TABS, "current": status, "q": q,
           "clients": await repo.list_clients(s) if can(user, Permission.ORDERS_MANAGE) else [],
           "assignees": await repo.list_assignees(s) if can(user, Permission.ORDERS_MANAGE) else [],
           "page": page, "pages": pages, "per_page": PER_PAGE, "values": values or {}, "error": error}
    return templates.TemplateResponse(request, "orders/list.html", ctx, status_code=code)


async def _detail_page(request, s, order, *, values=None, error=None, code=200):
    manage = can(request.state.user, Permission.ORDERS_MANAGE)
    due = (await get_app_settings(s)).payment_due_days
    late = overdue_days(order.completed_at, order.paid_at, due, clock.today())
    ctx = {"title": order.title, "order": order, "overdue": late,
           "totals": (await repo.orders_totals(s, [order]))[order.id],
           "clients": await repo.list_clients(s) if manage else [],
           "assignees": await repo.list_assignees(s) if manage else [],
           "locked": not can_edit_order(request.state.user, order),  # оплаченный заказ инженеру только для чтения
           "values": values or order_values(order), "error": error}
    return templates.TemplateResponse(request, "orders/detail.html", ctx, status_code=code)


@router.get("", response_class=HTMLResponse)
async def list_orders(request: Request, status: str | None = None, q: str = "", page: int = 1,
                      s: AsyncSession = Depends(get_session)):
    return await _list_page(request, s, status=status, q=q, page=page)


@router.post("", dependencies=[Depends(require_permission(Permission.ORDERS_MANAGE))])
async def create(request: Request, s: AsyncSession = Depends(get_session)):
    form = await request.form()
    try:
        data = parse_order_form(form, full=False)
        await check_assignee(s, data["engineer_id"])
        order = await repo.create_order(s, **data, created_by_id=request.state.user.id)
    except ValueError as e:
        return await _list_page(request, s, values=dict(form), error=str(e), code=422)
    return RedirectResponse(f"/orders/{order.id}", status_code=303)


@router.get("/{order_id}", response_class=HTMLResponse)
async def detail(request: Request, order: Order = Depends(require_order_access),
                 s: AsyncSession = Depends(get_session)):
    return await _detail_page(request, s, order)


@router.get("/{order_id}/totals", response_class=HTMLResponse)
async def totals(request: Request, order: Order = Depends(require_order_access),
                 s: AsyncSession = Depends(get_session)):
    ctx = {"order": order, "totals": (await repo.orders_totals(s, [order]))[order.id]}
    return templates.TemplateResponse(request, "orders/totals.html", ctx)


@router.post("/{order_id}")
async def update(request: Request, order: Order = Depends(require_order_writable),
                 s: AsyncSession = Depends(get_session)):
    form = await request.form()
    try:
        if can(request.state.user, Permission.ORDERS_MANAGE):
            data = parse_order_form(form, full=True)
            await check_assignee(s, data["engineer_id"])
        else:  # инженер: только то, что ему разрешено в своём заказе
            data = parse_engineer_form(form, order)
    except ValueError as e:
        return await _detail_page(request, s, order, values=dict(form), error=str(e), code=422)
    for key, value in data.items():
        setattr(order, key, value)
    await s.commit()
    return RedirectResponse(f"/orders/{order.id}", status_code=303)


@router.post("/{order_id}/delete", dependencies=[Depends(require_permission(Permission.ORDERS_DELETE))])
async def delete(order: Order = Depends(require_order_access), s: AsyncSession = Depends(get_session)):
    await s.delete(order)
    await s.commit()
    return RedirectResponse("/orders", status_code=303)
