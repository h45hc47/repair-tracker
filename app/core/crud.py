"""Универсальный CRUD-роутер для простых справочников (HTMX-таблица с правкой в строке).

Модуль описывает только модель и список полей; страницы, формы и маршруты общие.
Модели с флагом is_active архивируются, остальные удаляются.
"""
from dataclasses import dataclass
from html import escape

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.money import parse_money
from app.core.templating import templates


@dataclass(frozen=True)
class Field:
    name: str
    label: str
    kind: str = "text"  # "text" | "money"
    required: bool = True


def make_crud_router(*, prefix: str, title: str, model, fields: list[Field], order_by: list):
    router = APIRouter(prefix=prefix, tags=[title])
    archivable = hasattr(model, "is_active")

    def ctx(request: Request, **extra):
        return {"request": request, "title": title, "fields": fields, "prefix": prefix,
                "archivable": archivable, **extra}

    def row(request: Request, item, template: str = "crud/row.html"):
        return templates.TemplateResponse(request, template, ctx(request, item=item))

    def error(message: str):
        # htmx подменяет цель ответа: сообщение попадает в #error, а не в таблицу
        return Response(f"{escape(message)}", media_type="text/html",
                        headers={"HX-Retarget": "#error", "HX-Reswap": "innerHTML"})

    def parse(form) -> dict:
        data = {}
        for f in fields:
            raw = (form.get(f.name) or "").strip()
            if not raw:
                if f.required:
                    raise ValueError(f"Заполните поле «{f.label}»")
                data[f.name] = None
            elif f.kind == "money":
                try:
                    data[f.name] = parse_money(raw)
                except ValueError:
                    raise ValueError(f"«{f.label}»: введите сумму, например 1500 или 1500,50") from None
            else:
                data[f.name] = raw
        return data

    async def get_or_404(s: AsyncSession, item_id: int):
        item = await s.get(model, item_id)
        if item is None:
            raise HTTPException(404)
        return item

    async def save(s: AsyncSession):
        try:
            await s.commit()
        except IntegrityError:
            await s.rollback()
            return "Такая запись уже есть"

    @router.get("", response_class=HTMLResponse)
    async def page(request: Request, s: AsyncSession = Depends(get_session)):
        items = (await s.scalars(select(model).order_by(*order_by))).all()
        return templates.TemplateResponse(request, "crud/page.html", ctx(request, items=items))

    @router.post("")
    async def create(request: Request, s: AsyncSession = Depends(get_session)):
        try:
            item = model(**parse(await request.form()))
        except ValueError as e:
            return error(str(e))
        s.add(item)
        if msg := await save(s):
            return error(msg)
        return row(request, item)

    @router.get("/{item_id}")
    async def show(item_id: int, request: Request, s: AsyncSession = Depends(get_session)):
        return row(request, await get_or_404(s, item_id))

    @router.get("/{item_id}/edit")
    async def edit(item_id: int, request: Request, s: AsyncSession = Depends(get_session)):
        return row(request, await get_or_404(s, item_id), "crud/edit_row.html")

    @router.post("/{item_id}")
    async def update(item_id: int, request: Request, s: AsyncSession = Depends(get_session)):
        item = await get_or_404(s, item_id)
        try:
            for key, value in parse(await request.form()).items():
                setattr(item, key, value)
        except ValueError as e:
            return error(str(e))
        if msg := await save(s):
            return error(msg)
        return row(request, item)

    if archivable:

        @router.post("/{item_id}/toggle")
        async def toggle(item_id: int, request: Request, s: AsyncSession = Depends(get_session)):
            item = await get_or_404(s, item_id)
            item.is_active = not item.is_active
            await s.commit()
            return row(request, item)

    else:

        @router.delete("/{item_id}")
        async def delete(item_id: int, s: AsyncSession = Depends(get_session)):
            await s.delete(await get_or_404(s, item_id))
            await s.commit()
            return Response("")

    return router
