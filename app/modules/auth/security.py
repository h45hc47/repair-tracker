import time
from collections.abc import Callable
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request

from app.modules.auth.backend import current_active_user
from app.modules.auth.models import User
from app.modules.auth.permissions import Permission, can

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


async def require_user(request: Request, user: User = Depends(current_active_user)) -> User:
    """Зависимость всех закрытых маршрутов: без входа даёт 401 (его превращает во вход обработчик в main)."""
    request.state.user = user
    return user


def require_permission(permission: Permission):
    """Зависимость маршрута: пускает только роли с этим правом (иначе 403)."""

    async def dependency(user: User = Depends(require_user)) -> User:
        if not can(user, permission):
            raise HTTPException(403, "У вашей роли нет доступа к этому разделу")
        return user

    return dependency


async def check_origin(request: Request) -> None:
    """Защита от CSRF поверх SameSite=Lax: запрос, меняющий данные, должен прийти с нашего же сайта."""
    if request.method in SAFE_METHODS:
        return
    origin = request.headers.get("origin")
    if origin is not None:
        if urlsplit(origin).netloc != request.headers.get("host"):
            raise HTTPException(403, "Запрос с другого сайта отклонён")
    elif request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(403, "Запрос с другого сайта отклонён")


class LoginLimiter:
    """Ограничение неудачных входов: по логину и по адресу. Хранится в памяти, у нас один процесс."""

    LIMITS = {"user": 5, "ip": 30}

    def __init__(self, window: int = 900, clock: Callable[[], float] = time.monotonic):
        self.window, self.clock = window, clock
        self.failures: dict[str, list[float]] = {}

    def _recent(self, key: str) -> list[float]:
        cutoff = self.clock() - self.window
        self.failures[key] = recent = [t for t in self.failures.get(key, []) if t > cutoff]
        return recent

    def wait_seconds(self, keys: list[str]) -> int:
        """Сколько секунд ждать до следующей попытки (0, если можно пробовать)."""
        waits = []
        for key in keys:
            recent = self._recent(key)
            if len(recent) >= self.LIMITS[key.split(":", 1)[0]]:
                waits.append(int(recent[0] + self.window - self.clock()) + 1)
        return max(waits, default=0)

    def record_failure(self, keys: list[str]) -> None:
        for key in keys:
            self._recent(key).append(self.clock())

    def reset(self, key: str) -> None:
        self.failures.pop(key, None)


login_limiter = LoginLimiter()
