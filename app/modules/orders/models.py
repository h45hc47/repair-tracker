from datetime import date, datetime, time
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    Time,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.modules.auth.models import User
from app.modules.clients.models import Client

# Деньги хранятся целыми числами в копейках.
# lazy="raise": связи нужно грузить явно (selectinload), иначе async падает неожиданно.


# Фиксированный список категорий расходов; чтобы добавить новую, достаточно дописать её сюда.
EXPENSE_CATEGORIES = ("Транспорт", "Парковка", "Инструмент", "Прочее")


class OrderStatus(StrEnum):
    IN_PROGRESS = "in_progress"
    AWAITING_PAYMENT = "awaiting_payment"
    PAID = "paid"


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (CheckConstraint("my_share_percent BETWEEN 0 AND 100", name="share_range"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int | None] = mapped_column(
        ForeignKey("clients.id", ondelete="SET NULL"), index=True
    )
    title: Mapped[str] = mapped_column(String(200))
    note: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[date] = mapped_column(Date, index=True)
    completed_at: Mapped[date | None] = mapped_column(Date)
    paid_at: Mapped[date | None] = mapped_column(Date, index=True)
    # Процент, который достаётся мне (услуги и маржа материалов). Копия из AppSettings при создании.
    my_share_percent: Mapped[int] = mapped_column(Integer, default=50)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    client = relationship(Client, lazy="raise")
    # Ответственный (инженер видит только свои заказы) и кто создал; при удалении пользователя остаются пустыми
    engineer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    engineer = relationship(User, foreign_keys=[engineer_id], lazy="raise")
    visits: Mapped[list["Visit"]] = relationship(
        back_populates="order", cascade="all, delete-orphan", passive_deletes=True, lazy="raise",
        order_by="Visit.visited_at",
    )
    equipment: Mapped[list["OrderEquipment"]] = relationship(
        back_populates="order", cascade="all, delete-orphan", passive_deletes=True, lazy="raise"
    )
    services: Mapped[list["ServiceItem"]] = relationship(
        back_populates="order", cascade="all, delete-orphan", passive_deletes=True, lazy="raise"
    )
    materials: Mapped[list["MaterialItem"]] = relationship(
        back_populates="order", cascade="all, delete-orphan", passive_deletes=True, lazy="raise"
    )
    expenses: Mapped[list["Expense"]] = relationship(
        back_populates="order", cascade="all, delete-orphan", passive_deletes=True, lazy="raise"
    )

    @property
    def status(self) -> OrderStatus:
        """Статус не хранится, а выводится из дат."""
        if self.paid_at:
            return OrderStatus.PAID
        if self.completed_at:
            return OrderStatus.AWAITING_PAYMENT
        return OrderStatus.IN_PROGRESS


class Visit(Base):
    __tablename__ = "visits"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    visited_at: Mapped[date] = mapped_column(Date)
    arrived_at: Mapped[time | None] = mapped_column(Time)
    left_at: Mapped[time | None] = mapped_column(Time)
    note: Mapped[str | None] = mapped_column(Text)

    order: Mapped[Order] = relationship(back_populates="visits", lazy="raise")


class OrderEquipment(Base):
    """Единица оборудования в заказе (в заказе их может быть несколько)."""

    __tablename__ = "order_equipment"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    equipment_model_id: Mapped[int] = mapped_column(
        ForeignKey("equipment_models.id", ondelete="RESTRICT"), index=True
    )
    serial_number: Mapped[str | None] = mapped_column(String(100))
    fault_description: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)

    order: Mapped[Order] = relationship(back_populates="equipment", lazy="raise")


class ServiceItem(Base):
    """Услуга в заказе. Название и цена копируются из каталога и правятся под заказ."""

    __tablename__ = "service_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    service_id: Mapped[int] = mapped_column(
        ForeignKey("services.id", ondelete="RESTRICT"), index=True
    )
    order_equipment_id: Mapped[int | None] = mapped_column(
        ForeignKey("order_equipment.id", ondelete="SET NULL")
    )
    name: Mapped[str] = mapped_column(String(200))
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    customer_price: Mapped[int] = mapped_column(Integer)  # за единицу

    order: Mapped[Order] = relationship(back_populates="services", lazy="raise")


class MaterialItem(Base):
    __tablename__ = "material_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    customer_price: Mapped[int] = mapped_column(Integer)  # за единицу
    purchase_price: Mapped[int] = mapped_column(Integer)  # моя закупка, за единицу

    order: Mapped[Order] = relationship(back_populates="materials", lazy="raise")


class Expense(Base):
    __tablename__ = "expenses"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(String(50))
    amount: Mapped[int] = mapped_column(Integer)
    spent_at: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(Text)

    order: Mapped[Order] = relationship(back_populates="expenses", lazy="raise")


STATUS_LABELS = {
    OrderStatus.IN_PROGRESS: "В работе",
    OrderStatus.AWAITING_PAYMENT: "Ждёт оплаты",
    OrderStatus.PAID: "Оплачен",
}
