"""0027 функциональные линии подчинения и замещения

Revision ID: e6b4c90a1d73
Revises: b7e41c9a5d30
Create Date: 2026-12-08 05:10:00.000000

Релиз 1.8.0, порция 2б («кто замещает»). В базу добавляются две таблицы:

* `reporting_lines` — функциональное (матричное) подчинение: сотрудник
  функционально подчиняется руководителю в конкретный период. Пара
  «сотрудник — руководитель» уникальна;
* `acting_assignments` — замещение на время отпуска: кто замещает кого и
  в каком периоде. Ограничения уникальности нет — одна и та же пара может
  замещать друг друга в разные периоды.

Данные не переносятся: линии заводятся вручную после обновления.
"""

from alembic import op
import sqlalchemy as sa

revision = 'e6b4c90a1d73'
down_revision = 'b7e41c9a5d30'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'reporting_lines',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('employee_id', sa.Integer(), nullable=False),
        sa.Column('manager_id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(16), nullable=False, server_default='functional'),
        sa.Column('starts_at', sa.DateTime(), nullable=True),
        sa.Column('ends_at', sa.DateTime(), nullable=True),
        sa.Column('comment', sa.Text(), nullable=False, server_default=''),
        sa.Column('created_by', sa.String(80), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['employee_id'], ['employees.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['manager_id'], ['employees.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('employee_id', 'manager_id', name='uq_reporting_line'),
    )
    op.create_index('ix_reporting_lines_employee_id', 'reporting_lines',
                    ['employee_id'], unique=False)
    op.create_index('ix_reporting_lines_manager_id', 'reporting_lines',
                    ['manager_id'], unique=False)

    op.create_table(
        'acting_assignments',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('acting_employee_id', sa.Integer(), nullable=False),
        sa.Column('for_employee_id', sa.Integer(), nullable=False),
        sa.Column('starts_at', sa.DateTime(), nullable=False),
        sa.Column('ends_at', sa.DateTime(), nullable=True),
        sa.Column('comment', sa.Text(), nullable=False, server_default=''),
        sa.Column('created_by', sa.String(80), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['acting_employee_id'], ['employees.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['for_employee_id'], ['employees.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_acting_assignments_acting_employee_id', 'acting_assignments',
                    ['acting_employee_id'], unique=False)
    op.create_index('ix_acting_assignments_for_employee_id', 'acting_assignments',
                    ['for_employee_id'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_acting_assignments_for_employee_id', table_name='acting_assignments')
    op.drop_index('ix_acting_assignments_acting_employee_id', table_name='acting_assignments')
    op.drop_table('acting_assignments')
    op.drop_index('ix_reporting_lines_manager_id', table_name='reporting_lines')
    op.drop_index('ix_reporting_lines_employee_id', table_name='reporting_lines')
    op.drop_table('reporting_lines')
