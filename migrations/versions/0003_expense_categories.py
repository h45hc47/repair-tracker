"""fixed list of expense categories

Revision ID: 0003
Revises: 0002

Известные названия (без учёта регистра и пробелов) приводятся к канонической форме. Остальные
становятся «Прочее», а прежний текст категории сохраняется в заметке расхода.
"""
import sqlalchemy as sa
from alembic import op

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None

CATEGORIES = ("Транспорт", "Парковка", "Инструмент", "Прочее")  # копия списка на момент миграции


def upgrade() -> None:
    bind = op.get_bind()
    canon = {c.casefold(): c for c in CATEGORIES}
    for (value,) in bind.execute(sa.text("SELECT DISTINCT category FROM expenses")).fetchall():
        target = canon.get(value.strip().casefold())
        if target == value:
            continue
        if target:
            bind.execute(sa.text("UPDATE expenses SET category = :t WHERE category = :v"),
                         {"t": target, "v": value})
        else:
            bind.execute(sa.text(
                "UPDATE expenses SET category = 'Прочее', "
                "note = CASE WHEN note IS NULL OR note = '' THEN :o ELSE :o || ' — ' || note END "
                "WHERE category = :v"), {"o": value.strip(), "v": value})


def downgrade() -> None:
    pass  # исходный текст категорий не восстановить; список остаётся допустимым
