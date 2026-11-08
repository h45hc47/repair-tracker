from app.core.crud import Field, make_crud_router
from app.modules.clients.models import Client

router = make_crud_router(
    prefix="/clients", title="Клиенты", model=Client, order_by=[Client.name],
    fields=[Field("name", "Название"), Field("phone", "Телефон", required=False),
            Field("address", "Адрес", required=False)],
)
