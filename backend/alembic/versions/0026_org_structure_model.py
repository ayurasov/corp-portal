"""0026 модель структуры компании

Revision ID: b7e41c9a5d30
Revises: c81f4a70e2b3
Create Date: 2026-12-08 04:10:00.000000

Релиз 1.8.0 («Структура компании: сложность и удобство»). В базе
появляется явная модель структуры:

* `departments.kind` — тип отдела (свободная строка, словарь типов будет
  в v1.9.0); `departments.sort_order` — порядок отделов внутри родителя;
  `departments.reports_to_none` — отдел, чей руководитель не подчиняется
  выше (первое лицо компании);
* `department_leads` — назначения руководителей отделов; основной
  руководитель отдела помечен `is_primary`;
* `org_structure_state` — версия структуры (одна строка): по ней снимок
  структуры понимает, что его пора пересобрать.

Руководители отделов, которые до этого определялись эвристикой по
карточкам сотрудников, переносятся в новую таблицу: прежняя эвристика
воспроизводится здесь на данных базы, чтобы переход не оставил отделы
без руководителя.
"""

import datetime as dt

from alembic import op
import sqlalchemy as sa

revision = 'b7e41c9a5d30'
down_revision = 'c81f4a70e2b3'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('departments', schema=None) as batch_op:
        batch_op.add_column(sa.Column('kind', sa.String(32), nullable=False,
                                      server_default='department'))
        batch_op.add_column(sa.Column('sort_order', sa.Integer(), nullable=False,
                                      server_default='100'))
        batch_op.add_column(sa.Column('reports_to_none', sa.Boolean(), nullable=False,
                                      server_default=sa.false()))

    op.create_table(
        'department_leads',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('department_id', sa.Integer(), nullable=False),
        sa.Column('employee_id', sa.Integer(), nullable=False),
        sa.Column('is_primary', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('created_by', sa.String(80), nullable=True),
        sa.ForeignKeyConstraint(['department_id'], ['departments.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['employee_id'], ['employees.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('department_id', 'employee_id', name='uq_department_lead'),
    )
    op.create_index('ix_department_leads_department_id', 'department_leads',
                    ['department_id'], unique=False)
    op.create_index('ix_department_leads_employee_id', 'department_leads',
                    ['employee_id'], unique=False)

    op.create_table(
        'org_structure_state',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('fingerprint', sa.String(64), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )

    _fill_leads()

    bind = op.get_bind()
    bind.execute(
        sa.text("INSERT INTO org_structure_state (id, version, updated_at) "
                "VALUES (1, 1, :now)"),
        {"now": dt.datetime.utcnow()})


def downgrade() -> None:
    op.drop_table('org_structure_state')
    op.drop_index('ix_department_leads_employee_id', table_name='department_leads')
    op.drop_index('ix_department_leads_department_id', table_name='department_leads')
    op.drop_table('department_leads')
    with op.batch_alter_table('departments', schema=None) as batch_op:
        batch_op.drop_column('reports_to_none')
        batch_op.drop_column('sort_order')
        batch_op.drop_column('kind')


def _fill_leads() -> None:
    """Назначить руководителей отделов по прежней эвристике.

    Прежняя эвристика (функция ``_lead_rank`` маршрута структуры):
    кандидаты — активные сотрудники отдела, у которых нет руководителя
    внутри своего отдела; лучший из них выбирается по порядку
    ``(-подчинённых внутри отдела, -всего подчинённых, ФИО)``.
    """
    bind = op.get_bind()
    employees = bind.execute(sa.text(
        "SELECT id, full_name, department_id, manager_id, is_active "
        "FROM employees")).fetchall()
    if not employees:
        return

    by_id = {row[0]: row for row in employees}
    active = [row for row in employees if row[4]]

    # сколько подчинённых у каждого сотрудника (все подчинённые, как прежде)
    total_subs: dict[int, int] = {}
    for row in employees:
        if row[3] is not None:
            total_subs[row[3]] = total_subs.get(row[3], 0) + 1

    # сколько подчинённых внутри своего отдела (среди активных)
    subs_in_dept: dict[int, int] = {}
    for row in active:
        manager_id = row[3]
        if manager_id is None:
            continue
        manager = by_id.get(manager_id)
        if manager is not None and manager[2] == row[2]:
            subs_in_dept[manager_id] = subs_in_dept.get(manager_id, 0) + 1

    def rank(row) -> tuple:
        return (-subs_in_dept.get(row[0], 0), -total_subs.get(row[0], 0), row[1] or "")

    best: dict[int, tuple] = {}
    for row in active:
        department_id = row[2]
        if not department_id:
            continue
        manager_id = row[3]
        manager = by_id.get(manager_id) if manager_id is not None else None
        if manager is not None and manager[2] == department_id:
            # руководитель есть внутри отдела — сотрудник не кандидат
            continue
        current = best.get(department_id)
        if current is None or rank(row) < rank(current):
            best[department_id] = row

    now = dt.datetime.utcnow()
    for department_id, row in sorted(best.items()):
        bind.execute(
            sa.text("INSERT INTO department_leads "
                    "(department_id, employee_id, is_primary, created_at, created_by) "
                    "VALUES (:department_id, :employee_id, :is_primary, :created_at, :created_by)"),
            {"department_id": department_id, "employee_id": row[0], "is_primary": True,
             "created_at": now, "created_by": "migration"})
