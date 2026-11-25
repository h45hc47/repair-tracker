"""Импорт всех моделей в одном месте: нужен Alembic, чтобы видеть полную схему."""
from app.modules.auth import models as _auth  # noqa: F401
from app.modules.catalog import models as _catalog  # noqa: F401
from app.modules.clients import models as _clients  # noqa: F401
from app.modules.orders import models as _orders  # noqa: F401
from app.modules.settings import models as _settings  # noqa: F401
