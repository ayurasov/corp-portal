"""0020 привязка записей корреспонденции к справочнику контрагентов

Revision ID: e51d9b7c4a82
Revises: c3f18a47d2b6
Create Date: 2026-12-08 19:10:00.000000

Корреспондент письма долгое время был свободным текстом: в журнале встречаются
и «ООО"Алми-Партнер"», и «АЛМИ Партнер», и просто адреса. Справочник контрагентов
(v1.5.0) позволяет выбирать корреспондента из списка, поэтому запись журнала
получает необязательную ссылку на контрагента. Текстовое поле корреспондента
остаётся — ссылка нужна для переходов в справочник и аналитики.
"""

from alembic import op
import sqlalchemy as sa

revision = 'e51d9b7c4a82'
down_revision = 'c3f18a47d2b6'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('correspondence_records', schema=None) as batch_op:
        batch_op.add_column(sa.Column('counterparty_id', sa.Integer(), nullable=True))
        batch_op.create_index('ix_correspondence_records_counterparty_id',
                              ['counterparty_id'], unique=False)
        batch_op.create_foreign_key('fk_correspondence_counterparty',
                                    'counterparties', ['counterparty_id'], ['id'])


def downgrade() -> None:
    with op.batch_alter_table('correspondence_records', schema=None) as batch_op:
        batch_op.drop_constraint('fk_correspondence_counterparty', type_='foreignkey')
        batch_op.drop_index('ix_correspondence_records_counterparty_id')
        batch_op.drop_column('counterparty_id')
