"""0008 product kind: продукт линейки или репозиторий/сервис

Revision ID: c91f02aa7e10
Revises: b3049ddb4dd0
Create Date: 2026-12-06 23:05:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = 'c91f02aa7e10'
down_revision = 'b3049ddb4dd0'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('product_links', schema=None) as batch_op:
        batch_op.add_column(sa.Column('kind', sa.String(16), nullable=False,
                                      server_default='product'))


def downgrade() -> None:
    with op.batch_alter_table('product_links', schema=None) as batch_op:
        batch_op.drop_column('kind')
