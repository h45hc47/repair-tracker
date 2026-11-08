from sqlalchemy import CheckConstraint, Integer
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class AppSettings(Base):
    """Единственная запись (id=1) с общими параметрами."""

    __tablename__ = "app_settings"
    __table_args__ = (CheckConstraint("id = 1", name="single_row"),)

    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    default_share_percent: Mapped[int] = mapped_column(Integer, default=50)
    payment_due_days: Mapped[int] = mapped_column(Integer, default=14)
