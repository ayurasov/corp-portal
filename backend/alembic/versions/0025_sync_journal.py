"""0025 журнал живой синхронизации

Revision ID: c81f4a70e2b3
Revises: a4c7e21b9d05
Create Date: 2026-12-07 22:10:00.000000

Живая синхронизация со старым порталом (релиз 1.7.0). Источник читается
только на чтение, поэтому в портале нужен собственный журнал:

* `sync_runs` — запуски (очередь ручных заданий, выполнение, счётчики);
* `sync_changes` — что именно изменилось; конфликт тоже запись, чтобы его
  можно было разрешить позже, не запрашивая источник снова.

У синхронизируемых записей появляются `source_synced_at` (когда пришли из
источника) и `updated_at` (когда правили в портале): по разнице видно, что
запись правил человек, и перезаписывать её нельзя. У положений `updated_at`
уже есть, поэтому им добавляется только `source_synced_at`.
"""

from alembic import op
import sqlalchemy as sa

revision = 'c81f4a70e2b3'
down_revision = 'a4c7e21b9d05'
branch_labels = None
depends_on = None

# Таблицы записей, которые синхронизируются, и их новые колонки.
SYNC_TABLES = (
    'correspondence_records',
    'employees',
    'announcements',
    'duties',
)
TABLES_WITH_SOURCE_ONLY = ('policy_documents',)


def upgrade() -> None:
    for table in SYNC_TABLES:
        with op.batch_alter_table(table, schema=None) as batch_op:
            batch_op.add_column(sa.Column('source_synced_at', sa.DateTime(), nullable=True))
            batch_op.add_column(sa.Column('updated_at', sa.DateTime(), nullable=True))
    for table in TABLES_WITH_SOURCE_ONLY:
        with op.batch_alter_table(table, schema=None) as batch_op:
            batch_op.add_column(sa.Column('source_synced_at', sa.DateTime(), nullable=True))

    op.create_table(
        'sync_runs',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('source', sa.String(length=64), nullable=False),
        sa.Column('trigger', sa.String(length=16), nullable=False, server_default='schedule'),
        sa.Column('status', sa.String(length=16), nullable=False, server_default='queued'),
        sa.Column('requested_by', sa.String(length=160), nullable=True),
        sa.Column('started_at', sa.DateTime(), nullable=True),
        sa.Column('finished_at', sa.DateTime(), nullable=True),
        sa.Column('fetched', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('created', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('updated', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('unchanged', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('conflicts', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('errors', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('message', sa.Text(), nullable=True),
        sa.Column('details', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('sync_runs', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_sync_runs_source'), ['source'], unique=False)
        batch_op.create_index(batch_op.f('ix_sync_runs_status'), ['status'], unique=False)

    op.create_table(
        'sync_changes',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('run_id', sa.Integer(), nullable=False),
        sa.Column('source', sa.String(length=64), nullable=False),
        sa.Column('source_id', sa.String(length=64), nullable=True),
        sa.Column('entity', sa.String(length=32), nullable=False),
        sa.Column('entity_id', sa.Integer(), nullable=True),
        sa.Column('action', sa.String(length=16), nullable=False),
        sa.Column('summary', sa.String(length=255), nullable=True),
        sa.Column('fields', sa.JSON(), nullable=True),
        sa.Column('resolution', sa.String(length=16), nullable=True),
        sa.Column('resolved_by', sa.String(length=160), nullable=True),
        sa.Column('resolved_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['run_id'], ['sync_runs.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('sync_changes', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_sync_changes_run_id'), ['run_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_sync_changes_source'), ['source'], unique=False)
        batch_op.create_index(batch_op.f('ix_sync_changes_source_id'), ['source_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_sync_changes_entity_id'), ['entity_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_sync_changes_action'), ['action'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('sync_changes', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_sync_changes_action'))
        batch_op.drop_index(batch_op.f('ix_sync_changes_entity_id'))
        batch_op.drop_index(batch_op.f('ix_sync_changes_source_id'))
        batch_op.drop_index(batch_op.f('ix_sync_changes_source'))
        batch_op.drop_index(batch_op.f('ix_sync_changes_run_id'))
    op.drop_table('sync_changes')

    with op.batch_alter_table('sync_runs', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_sync_runs_status'))
        batch_op.drop_index(batch_op.f('ix_sync_runs_source'))
    op.drop_table('sync_runs')

    for table in TABLES_WITH_SOURCE_ONLY:
        with op.batch_alter_table(table, schema=None) as batch_op:
            batch_op.drop_column('source_synced_at')
    for table in SYNC_TABLES:
        with op.batch_alter_table(table, schema=None) as batch_op:
            batch_op.drop_column('updated_at')
            batch_op.drop_column('source_synced_at')
