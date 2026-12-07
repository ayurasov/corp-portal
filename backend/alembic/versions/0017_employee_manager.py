"""0017 непосредственный руководитель сотрудника

Revision ID: d4a71c0e58b2
Revises: c8f3a6b21d47
Create Date: 2026-12-08 09:00:00.000000

На старом портале в карточке сотрудника (DocLib3) есть поле «Руководитель» —
ссылка на другого сотрудника. Оно заполнено у 115 из 116 карточек и по нему
восстанавливается настоящая иерархия: «Аппарат президента → Аппарат ГД → ИД →
службы → Техническая служба → Проектный и продуктовый офис».

Без этой связи справочник отделов оставался плоским списком из 17 позиций.
"""

from alembic import op
import sqlalchemy as sa

revision = 'd4a71c0e58b2'
down_revision = 'c8f3a6b21d47'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('employees', schema=None) as batch_op:
        batch_op.add_column(sa.Column('manager_id', sa.Integer(), nullable=True))
        batch_op.create_foreign_key('fk_employees_manager_id', 'employees',
                                    ['manager_id'], ['id'])
    op.create_index('ix_employees_manager_id', 'employees', ['manager_id'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_employees_manager_id', table_name='employees')
    with op.batch_alter_table('employees', schema=None) as batch_op:
        batch_op.drop_constraint('fk_employees_manager_id', type_='foreignkey')
        batch_op.drop_column('manager_id')
