"""0012 correspondence source_id: идентификатор записи на старом портале

Revision ID: c4e8a1f70b93
Revises: b1d7f4c9e2a6
Create Date: 2026-12-08 01:00:00.000000

Рег. номер письма на старом портале не уникален: под одним номером
зарегистрированы разные письма (например, два запроса КТП от одного
контрагента). Импорт по ключу (направление, рег. номер) схлопывал
письма и терял часть журнала.

Добавляем source_id — идентификатор элемента SharePoint (уникален) —
и делаем его ключом идемпотентности импорта.
"""

from alembic import op
import sqlalchemy as sa

revision = 'c4e8a1f70b93'
down_revision = 'b1d7f4c9e2a6'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('correspondence_records', schema=None) as batch_op:
        batch_op.add_column(sa.Column('source_id', sa.String(length=32), nullable=True))
    op.create_index('uq_correspondence_direction_source', 'correspondence_records',
                    ['direction', 'source_id'], unique=True)


def downgrade() -> None:
    op.drop_index('uq_correspondence_source_id', table_name='correspondence_records')
    with op.batch_alter_table('correspondence_records', schema=None) as batch_op:
        batch_op.drop_column('source_id')
