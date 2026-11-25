import secrets
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite+aiosqlite:///./data/app.db"
    debug: bool = False
    tz: str = "Europe/Moscow"  # календарные дни приложения: просрочка, отчёты, имена бэкапов
    # Секрет для токенов FastAPI Users (сброс пароля, подтверждение почты): эти маршруты не подключены,
    # поэтому достаточно случайного значения на каждый запуск.
    secret_key: str = Field(default_factory=lambda: secrets.token_urlsafe(32))
    cookie_secure: bool = False  # поставьте true, когда приложение открывается по HTTPS
    session_days: int = 14  # сколько дней живёт сессия без повторного входа


@lru_cache
def get_settings() -> Settings:
    return Settings()
