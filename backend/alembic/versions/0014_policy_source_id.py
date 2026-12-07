"""0014 policy source_id: идентификатор записи на старом портале

Revision ID: 9d3b7e05c1f2
Revises: f5a2d9c41e78
Create Date: 2026-12-08 02:00:00.000000

Реестр внутренней политики на старом портале — список List17 («Свод
положений внутренней политики»). Ключ импорта — идентификатор элемента
SharePoint: номера документов повторяются, а названия приходят
обрезанными. Поле нужно и для привязки вложений (манифест обхода
WebDAV указывает itemId элемента).
"""

from alembic import op
import sqlalchemy as sa

revision = '9d3b7e05c1f2'
down_revision = 'f5a2d9c41e78'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('policy_documents', schema=None) as batch_op:
        batch_op.add_column(sa.Column('source_id', sa.String(length=32), nullable=True))
    op.create_index('ix_policy_documents_source_id', 'policy_documents',
                    ['source_id'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_policy_documents_source_id', table_name='policy_documents')
    with op.batch_alter_table('policy_documents', schema=None) as batch_op:
        batch_op.drop_column('source_id')
