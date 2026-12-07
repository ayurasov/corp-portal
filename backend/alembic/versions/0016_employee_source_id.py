"""0016 source_id для сотрудников: идентификатор карточки на старом портале

Revision ID: c8f3a6b21d47
Revises: b7e2c4a90d13
Create Date: 2026-12-08 06:00:00.000000

Справочник сотрудников на старом портале — библиотека DocLib3 (карточка
сотрудника = фотография с полями). Ключ импорта — идентификатор элемента
SharePoint: ФИО может быть указано по-разному («Оглы», с буквой «ё» или
с пробелом в конце), и по названию такие записи не сопоставить однозначно.
"""

from alembic import op
import sqlalchemy as sa

revision = 'c8f3a6b21d47'
down_revision = 'b7e2c4a90d13'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('employees', schema=None) as batch_op:
        batch_op.add_column(sa.Column('source_id', sa.String(length=32), nullable=True))
    op.create_index('ix_employees_source_id', 'employees', ['source_id'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_employees_source_id', table_name='employees')
    with op.batch_alter_table('employees', schema=None) as batch_op:
        batch_op.drop_column('source_id')
