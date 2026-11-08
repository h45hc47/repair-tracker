from datetime import date, datetime
from zoneinfo import ZoneInfo

from app.core.config import get_settings


def now() -> datetime:
    return datetime.now(ZoneInfo(get_settings().tz))


def today() -> date:
    """Сегодняшняя дата в часовом поясе приложения, а не процесса или контейнера."""
    return now().date()
