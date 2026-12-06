"""0010 department parent: иерархия подразделений для дерева структуры

Revision ID: e73c15d8a441
Revises: d40ab1c6f219
Create Date: 2026-12-07 00:25:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = 'e73c15d8a441'
down_revision = 'd40ab1c6f219'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('departments', schema=None) as batch_op:
        batch_op.add_column(sa.Column('parent_id', sa.Integer(),
                                      sa.ForeignKey('departments.id'), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('departments', schema=None) as batch_op:
        batch_op.drop_column('parent_id')
