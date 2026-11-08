"""Демо-данные для разработки отчётов: python -m app.core.seed (только в пустой БД)."""
import asyncio
import random
from datetime import time, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.db import SessionFactory
from app.modules.catalog.models import EquipmentModel, Service
from app.modules.clients.models import Client
from app.modules.orders.models import (
    Expense,
    MaterialItem,
    Order,
    OrderEquipment,
    ServiceItem,
    Visit,
)

CLIENTS = ["Кафе «Север»", "Ресторан «Причал»", "Пекарня «Хлебный дом»", "Столовая №4", "Бар «Лофт»"]
EQUIPMENT = [("Unox", "XEVC-0511", "Пароконвектомат"), ("Rational", "SCC 61", "Пароконвектомат"),
             ("Electrolux", "NHT-12", "Посудомойка"), ("Polair", "CM107-S", "Холодильное"),
             ("Abat", "ЭПК-48", "Плита")]
SERVICES = [("Диагностика", 150000), ("Замена тэна", 400000), ("Замена платы управления", 650000),
            ("Чистка и обслуживание", 250000), ("Замена термостата", 300000),
            ("Выезд в выходной", 200000)]
MATERIALS = [("Тэн 3 кВт", 90000, 60000), ("Термостат", 70000, 45000),
             ("Уплотнитель двери", 50000, 30000), ("Плата управления", 400000, 310000)]
CATEGORIES = ["транспорт", "парковка", "инструмент", "прочее"]


async def seed(s: AsyncSession, count: int = 28, rng_seed: int = 42) -> int:
    if await s.scalar(select(func.count(Order.id))):
        raise RuntimeError("БД не пуста: демо-данные добавляются только в пустую базу")
    rng = random.Random(rng_seed)
    today = clock.today()

    clients = [Client(name=n) for n in CLIENTS]
    models = [EquipmentModel(manufacturer=m, model=mod, category=c) for m, mod, c in EQUIPMENT]
    services = [Service(name=n, base_price=p) for n, p in SERVICES]
    s.add_all([*clients, *models, *services])
    await s.flush()

    for i in range(count):
        started = today - timedelta(days=int(300 - i * (295 / count)))
        completed = min(started + timedelta(days=rng.randint(1, 6)), today)
        age = (today - completed).days
        paid = None
        if i >= count - 2:  # самые свежие ещё в работе
            completed = None
        elif age > 45 and rng.random() < 0.9:  # старые в основном оплачены
            paid = min(completed + timedelta(days=rng.randint(2, 28)), today)
        elif age > 7 and rng.random() < 0.7:  # остальные: оплачены, а часть ждёт (и просрочена)
            paid = min(completed + timedelta(days=rng.randint(2, 20)), today)

        order = Order(title=f"Ремонт {rng.choice(EQUIPMENT)[2].lower()}",
                      client_id=rng.choice(clients).id, started_at=started,
                      completed_at=completed, paid_at=paid,
                      my_share_percent=rng.choice([50, 50, 50, 60]))
        s.add(order)
        await s.flush()

        units = [OrderEquipment(order_id=order.id, equipment_model_id=rng.choice(models).id,
                                serial_number=f"SN{rng.randint(1000, 9999)}")
                 for _ in range(rng.choice([1, 1, 2]))]
        s.add_all(units)
        await s.flush()
        for service in rng.sample(services, rng.randint(1, 3)):
            s.add(ServiceItem(order_id=order.id, service_id=service.id, name=service.name,
                              quantity=1, customer_price=service.base_price,
                              order_equipment_id=rng.choice(units).id if rng.random() < 0.85 else None))
        for name, customer, purchase in rng.sample(MATERIALS, rng.randint(0, 2)):
            s.add(MaterialItem(order_id=order.id, name=name, quantity=rng.randint(1, 2),
                               customer_price=customer, purchase_price=purchase))
        for _ in range(rng.randint(0, 2)):
            s.add(Expense(order_id=order.id, category=rng.choice(CATEGORIES),
                          amount=rng.randint(10, 80) * 1000, spent_at=started))
        for day in range(rng.randint(1, 2)):
            arrive = rng.randint(8, 14)
            s.add(Visit(order_id=order.id, visited_at=started + timedelta(days=day),
                        arrived_at=None if rng.random() < 0.1 else time(arrive, 0),
                        left_at=time(arrive + rng.randint(1, 4), 30)))
    await s.commit()
    return count


async def main() -> None:
    async with SessionFactory() as s:
        print(f"Добавлено заказов: {await seed(s)}")


if __name__ == "__main__":
    asyncio.run(main())
