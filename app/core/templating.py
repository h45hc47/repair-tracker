from pathlib import Path

from fastapi.templating import Jinja2Templates

from app.core.money import format_money, money_input

APP_DIR = Path(__file__).resolve().parent.parent

templates = Jinja2Templates(directory=APP_DIR / "templates")
templates.env.filters["money"] = format_money
templates.env.filters["money_input"] = money_input
templates.env.filters["date_ru"] = lambda d: d.strftime("%d.%m.%Y") if d else ""
# Пункты меню; новые модули добавляют сюда свою строку
templates.env.globals["nav"] = [
    ("/orders", "Заказы"),
    ("/catalog/services", "Услуги"),
    ("/catalog/equipment", "Оборудование"),
    ("/clients", "Клиенты"),
    ("/reports", "Отчёты"),
    ("/settings", "Настройки"),
]
