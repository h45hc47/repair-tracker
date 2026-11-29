"""Универсальный CRUD-роутер для простых справочников и вложенных разделов (HTMX, правка в строке).

Модуль описывает только модель и поля. Модели с is_active архивируются, остальные удаляются.
Хук prepare(request, s, data, item) правит разобранные данные перед сохранением (подстановки из
каталога, проверки связей); item=None при создании. ValueError показывается как ошибка формы.
parent="order_id": раздел вложен в родителя (prefix содержит {order_id:int}) и показывает
только его записи; страница раздела отдаётся фрагментом, который подгружается в карточку.
"""
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, time
from html import escape

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.money import parse_money
from app.core.templating import templates

Options = Callable[[AsyncSession, Request], Awaitable[list[tuple[int, str, bool]]]]  # (id, подпись, активен)
Prepare = Callable[[Request, AsyncSession, dict, object | None], Awaitable[None]]

MAX_MONEY = 10**13  # копейки; больше SQLite-INTEGER не нужен и ломает запись
MAX_INT = 10**6


@dataclass(frozen=True)
class Field:
    name: str
    label: str
    kind: str = "text"  # "text" | "money" | "int" | "date" | "time" | "select" | "choice" | "computed"
    required: bool = True
    options: Options | None = None  # для kind="select"
    choices: tuple[str, ...] = ()  # для kind="choice": допустимые значения
    min_value: int = 1  # для kind="int"
    initial: str = ""  # значение поля в форме добавления
    placeholder: str | None = None  # подсказка вместо названия поля
    display: str | None = None  # для select: показывать в таблице этот атрибут записи
    value: Callable[[object], int] | None = None  # для kind="computed": сумма в копейках, только показ


def make_crud_router(*, prefix: str, title: str, model, fields: list[Field], order_by: list,
                     parent: str | None = None, prepare: Prepare | None = None,
                     trigger: str | None = None):
    router = APIRouter(prefix=prefix, tags=[title])
    archivable = hasattr(model, "is_active")
    key = re.sub(r"\W+", "-", prefix).strip("-")  # уникальный суффикс для id элементов
    page_template = "crud/embedded.html" if parent else "crud/page.html"

    async def ctx(request: Request, s: AsyncSession, **extra):
        opts = {f.name: await f.options(s, request) for f in fields if f.kind == "select"}
        labels = {name: {v: label for v, label, _ in o} for name, o in opts.items()}
        real_prefix = re.sub(r"\{(\w+)(:\w+)?\}", lambda m: str(request.path_params[m[1]]), prefix)
        return {"request": request, "title": title, "fields": fields, "key": key,
                "embedded": parent is not None, "readonly": getattr(request.state, "readonly", False),
                "prefix": real_prefix, "archivable": archivable, "opts": opts,
                "labels": labels, **extra}

    async def row(request: Request, s: AsyncSession, item, template: str = "crud/row.html"):
        return templates.TemplateResponse(request, template, await ctx(request, s, item=item))

    def fire(response: Response) -> Response:
        """Сообщает странице, что данные раздела изменились (например, пересчитать итоги)."""
        if trigger:
            response.headers["HX-Trigger"] = trigger
        return response

    def error(message: str):
        # htmx подменяет цель ответа: сообщение попадает в блок ошибок раздела, а не в таблицу
        return Response(escape(message), media_type="text/html",
                        headers={"HX-Retarget": f"#error-{key}", "HX-Reswap": "innerHTML"})

    def parse(form) -> dict:
        data = {}
        for f in fields:
            if f.kind == "computed":
                continue
            raw = (form.get(f.name) or "").strip()
            if not raw:
                if f.required:
                    raise ValueError(f"Заполните поле «{f.label}»")
                data[f.name] = None
                continue
            try:
                if f.kind == "money":
                    data[f.name] = parse_money(raw)
                    if data[f.name] > MAX_MONEY:
                        raise ValueError(raw)
                elif f.kind == "int":
                    data[f.name] = int(raw)
                    if not f.min_value <= data[f.name] <= MAX_INT:
                        raise ValueError(raw)
                elif f.kind == "date":
                    data[f.name] = date.fromisoformat(raw)
                elif f.kind == "time":
                    data[f.name] = time.fromisoformat(raw)
                elif f.kind == "select":
                    data[f.name] = int(raw)
                elif f.kind == "choice":
                    if raw not in f.choices:
                        raise ValueError(raw)
                    data[f.name] = raw
                else:
                    data[f.name] = raw
            except ValueError:
                hint = {"money": " например 1500 или 1500,50",
                        "int": f" нужно целое число от {f.min_value}",
                        "choice": " выберите значение из списка"}.get(f.kind, "")
                raise ValueError(f"Поле «{f.label}»: неверное значение{hint}") from None
        return data

    def scope(request: Request) -> list:
        return [getattr(model, parent) == request.path_params[parent]] if parent else []

    async def get_or_404(request: Request, s: AsyncSession, item_id: int):
        item = await s.get(model, item_id)
        if item is None or (parent and getattr(item, parent) != request.path_params[parent]):
            raise HTTPException(404)
        return item

    async def save(s: AsyncSession) -> str | None:
        try:
            await s.commit()
        except IntegrityError:
            await s.rollback()
            return "Не удалось сохранить: такая запись уже есть или связанные данные неверны"

    @router.get("", response_class=HTMLResponse)
    async def page(request: Request, s: AsyncSession = Depends(get_session)):
        items = (await s.scalars(select(model).where(*scope(request)).order_by(*order_by))).all()
        return templates.TemplateResponse(request, page_template, await ctx(request, s, items=items))

    @router.post("")
    async def create(request: Request, s: AsyncSession = Depends(get_session)):
        try:
            data = parse(await request.form())
            if prepare:
                await prepare(request, s, data, None)
        except ValueError as e:
            return error(str(e))
        if parent:
            data[parent] = request.path_params[parent]
        item = model(**data)
        s.add(item)
        if msg := await save(s):
            return error(msg)
        return fire(await row(request, s, item))

    @router.get("/{item_id:int}")
    async def show(item_id: int, request: Request, s: AsyncSession = Depends(get_session)):
        return await row(request, s, await get_or_404(request, s, item_id))

    @router.get("/{item_id:int}/edit")
    async def edit(item_id: int, request: Request, s: AsyncSession = Depends(get_session)):
        item = await get_or_404(request, s, item_id)
        return await row(request, s, item, "crud/edit_row.html")

    @router.post("/{item_id:int}")
    async def update(item_id: int, request: Request, s: AsyncSession = Depends(get_session)):
        item = await get_or_404(request, s, item_id)
        try:
            data = parse(await request.form())
            if prepare:
                await prepare(request, s, data, item)
        except ValueError as e:
            return error(str(e))
        for name, value in data.items():
            setattr(item, name, value)
        if msg := await save(s):
            return error(msg)
        return fire(await row(request, s, item))

    if archivable:

        @router.post("/{item_id:int}/toggle")
        async def toggle(item_id: int, request: Request, s: AsyncSession = Depends(get_session)):
            item = await get_or_404(request, s, item_id)
            item.is_active = not item.is_active
            await s.commit()
            return fire(await row(request, s, item))

    else:

        @router.delete("/{item_id:int}")
        async def delete(item_id: int, request: Request, s: AsyncSession = Depends(get_session)):
            await s.delete(await get_or_404(request, s, item_id))
            await s.commit()
            return fire(Response(""))

    return router
