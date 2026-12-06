"""0009 correspondence attachments: файлы-сканы у записей журнала

Revision ID: d40ab1c6f219
Revises: c91f02aa7e10
Create Date: 2026-12-06 23:55:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = 'd40ab1c6f219'
down_revision = 'c91f02aa7e10'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('document_files', schema=None) as batch_op:
        batch_op.add_column(sa.Column('correspondence_id', sa.Integer(),
                                      sa.ForeignKey('correspondence_records.id'),
                                      nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('document_files', schema=None) as batch_op:
        batch_op.drop_column('correspondence_id')
