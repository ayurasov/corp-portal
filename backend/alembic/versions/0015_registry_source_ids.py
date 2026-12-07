"""0015 source_id для обязанностей, извещений и продуктов

Revision ID: b7e2c4a90d13
Revises: 9d3b7e05c1f2
Create Date: 2026-12-08 04:00:00.000000

Ключ идемпотентности импорта со старого портала — идентификатор элемента
SharePoint. Без него повторный импорт создаёт дубли: названия должностей
и обязанностей на источнике обрезаны, а номера документов повторяются.
"""

from alembic import op
import sqlalchemy as sa

revision = 'b7e2c4a90d13'
down_revision = '9d3b7e05c1f2'
branch_labels = None
depends_on = None

_TABLES = ('duties', 'announcements', 'product_links')


def upgrade() -> None:
    for table in _TABLES:
        with op.batch_alter_table(table, schema=None) as batch_op:
            batch_op.add_column(sa.Column('source_id', sa.String(length=32), nullable=True))
        op.create_index(f'ix_{table}_source_id', table, ['source_id'], unique=False)


def downgrade() -> None:
    for table in reversed(_TABLES):
        op.drop_index(f'ix_{table}_source_id', table_name=table)
        with op.batch_alter_table(table, schema=None) as batch_op:
            batch_op.drop_column('source_id')
