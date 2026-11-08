from datetime import date


def _date(form, name: str, label: str, required: bool = False) -> date | None:
    raw = (form.get(name) or "").strip()
    if not raw:
        if required:
            raise ValueError(f"Укажите «{label}»")
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise ValueError(f"«{label}»: неверная дата") from None


def parse_order_form(form, *, full: bool) -> dict:
    """full=False: форма создания; full=True: полная карточка (даты, доля, заметка)."""
    title = (form.get("title") or "").strip()
    if not title:
        raise ValueError("Укажите название заказа")
    client_id = form.get("client_id") or ""
    data = {
        "title": title,
        "client_id": int(client_id) if client_id else None,
        "started_at": _date(form, "started_at", "Дата начала", required=True),
    }
    if not full:
        return data

    completed = _date(form, "completed_at", "Дата завершения")
    paid = _date(form, "paid_at", "Дата оплаты")
    try:
        share = int(form.get("my_share_percent") or "")
        if not 0 <= share <= 100:
            raise ValueError
    except ValueError:
        raise ValueError("«Моя доля»: целое число от 0 до 100") from None
    if completed and completed < data["started_at"]:
        raise ValueError("Дата завершения раньше даты начала")
    return data | {
        "completed_at": completed,
        "paid_at": paid,
        "my_share_percent": share,
        "note": (form.get("note") or "").strip() or None,
    }


def order_values(order) -> dict[str, str]:
    """Значения полей формы из заказа (все строками)."""
    iso = lambda d: d.isoformat() if d else ""  # noqa: E731
    return {
        "title": order.title,
        "client_id": str(order.client_id or ""),
        "started_at": iso(order.started_at),
        "completed_at": iso(order.completed_at),
        "paid_at": iso(order.paid_at),
        "my_share_percent": str(order.my_share_percent),
        "note": order.note or "",
    }
