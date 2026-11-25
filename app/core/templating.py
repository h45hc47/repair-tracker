from pathlib import Path

from fastapi.templating import Jinja2Templates
from markupsafe import Markup

from app.core.money import format_money, money_input
from app.modules.auth.models import ROLE_LABELS

APP_DIR = Path(__file__).resolve().parent.parent

templates = Jinja2Templates(directory=APP_DIR / "templates")
templates.env.filters["money"] = format_money
templates.env.filters["money_input"] = money_input
templates.env.filters["date_ru"] = lambda d: d.strftime("%d.%m.%Y") if d else ""

# Меню: группы пунктов (адрес, название, иконка). Новый модуль добавляет сюда строку.
NAV = [
    ("Работа", [("/orders", "Заказы", "orders"), ("/reports", "Отчёты", "chart")]),
    ("Справочники", [("/clients", "Клиенты", "user"), ("/catalog/services", "Услуги", "tag"),
                     ("/catalog/equipment", "Оборудование", "box")]),
    ("Система", [("/settings", "Настройки", "gear")]),
]
ICONS = {  # контурные иконки 16×16 (содержимое svg)
    "orders": '<rect x="2.5" y="2.5" width="11" height="11" rx="1.5"/><path d="M5 6h6M5 8.5h6M5 11h3.5"/>',
    "chart": '<path d="M3 13V9M7 13V3M11 13V6M14 13"/>',
    "user": '<circle cx="8" cy="5.5" r="2.5"/><path d="M3 13.5c.5-2.5 2.5-3.5 5-3.5s4.5 1 5 3.5"/>',
    "tag": '<path d="M2.5 8.5V3h5.5l5.5 5.5-5.5 5.5z"/><circle cx="5.5" cy="5.5" r=".8"/>',
    "box": '<rect x="2.5" y="3.5" width="11" height="9" rx="1.5"/><circle cx="8" cy="8" r="2"/>',
    "gear": '<circle cx="8" cy="8" r="2"/><path d="M8 2v2m0 8v2M2 8h2m8 0h2M4 4l1.4 1.4m5.2 5.2L12 12M12 4l-1.4 1.4M5.4 10.6L4 12"/>',
    "chevron": '<path d="M10 4L6 8l4 4"/>',
    "menu": '<path d="M2.5 4h11M2.5 8h11M2.5 12h11"/>',
    "logout": '<path d="M6 3H3.5v10H6M10 5l3 3-3 3M13 8H6.5"/>',
}


def icon(name: str) -> Markup:
    return Markup(f'<svg class="i" viewBox="0 0 16 16" aria-hidden="true">{ICONS[name]}</svg>')


def nav_group(path: str) -> str:
    return next((g for g, items in NAV for href, _, _ in items if path.startswith(href)), "")


templates.env.filters["role_label"] = lambda role: ROLE_LABELS.get(role, role)
templates.env.filters["ru_num"] = lambda v: str(v).replace(".", ",")
templates.env.globals.update(nav=NAV, icon=icon, nav_group=nav_group)
