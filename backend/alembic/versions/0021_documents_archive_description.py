"""0021 архив и описание документов

Revision ID: b7d2c91f4a56
Revises: e51d9b7c4a82
Create Date: 2026-12-08 20:05:00.000000

Библиотека документов растёт, а удалять файлы ради порядка нельзя: на них
ссылаются положения и записи корреспонденции. Поэтому появляется архив —
документ остаётся в базе, но уходит из основного списка. Заодно у файла
появляется краткое описание: по нему документ проще найти в списке.
"""

from alembic import op
import sqlalchemy as sa

revision = 'b7d2c91f4a56'
down_revision = 'e51d9b7c4a82'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('document_files', schema=None) as batch_op:
        batch_op.add_column(sa.Column('description', sa.Text(), nullable=True))
        batch_op.add_column(sa.Column('archived_at', sa.DateTime(), nullable=True))
        batch_op.create_index('ix_document_files_archived_at',
                              ['archived_at'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('document_files', schema=None) as batch_op:
        batch_op.drop_index('ix_document_files_archived_at')
        batch_op.drop_column('archived_at')
        batch_op.drop_column('description')
