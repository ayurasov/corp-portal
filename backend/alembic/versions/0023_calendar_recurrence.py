"""0023 повторяемость событий календаря

Revision ID: f1c60a94e3d2
Revises: d4a83f6b2c71
Create Date: 2026-12-08 20:15:00.000000

События календаря — только даты, без времени суток, поэтому повторяемость
хранится как правило: «каждый день / каждую неделю / каждый месяц» и дата,
до которой повтор действует. Сами повторы не материализуются в базе — они
разворачиваются при выдаче месяца, иначе одна правка правила требовала бы
переписывать сотни записей.
"""

from alembic import op
import sqlalchemy as sa

revision = 'f1c60a94e3d2'
down_revision = 'd4a83f6b2c71'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('calendar_events', schema=None) as batch_op:
        batch_op.add_column(sa.Column('recurrence', sa.String(length=16),
                                      nullable=False, server_default='none'))
        batch_op.add_column(sa.Column('recurrence_until', sa.Date(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('calendar_events', schema=None) as batch_op:
        batch_op.drop_column('recurrence_until')
        batch_op.drop_column('recurrence')
