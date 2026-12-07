"""0018 настройки пользователя, область видимости руководителя, история изменений

Revision ID: a1c7f2b90e35
Revises: d4a71c0e58b2
Create Date: 2026-12-08 12:00:00.000000

Настройки вида (тема, плотность, размер страницы, колонки) хранились только в
localStorage и не переносились между устройствами. Роль «Руководитель» не могла
ограничить видимость своих подчинённых. Журнал аудита фиксировал факт действия,
но не показывал, что именно изменилось в записи.
"""

from alembic import op
import sqlalchemy as sa

revision = 'a1c7f2b90e35'
down_revision = 'd4a71c0e58b2'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(sa.Column('preferences', sa.JSON(), nullable=False,
                                      server_default='{}'))
        batch_op.add_column(sa.Column('visibility_scope', sa.String(length=16),
                                      nullable=False, server_default='direct'))

    op.create_table(
        'entity_history_entries',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('entity_type', sa.String(length=48), nullable=False),
        sa.Column('entity_id', sa.String(length=48), nullable=False),
        sa.Column('action', sa.String(length=64), nullable=False),
        sa.Column('actor_id', sa.Integer(), nullable=True),
        sa.Column('actor_login', sa.String(length=80), nullable=True),
        sa.Column('changes', sa.JSON(), nullable=False, server_default='{}'),
        sa.Column('at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['actor_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_entity_history_entries_entity_type',
                    'entity_history_entries', ['entity_type'], unique=False)
    op.create_index('ix_entity_history_entries_entity_id',
                    'entity_history_entries', ['entity_id'], unique=False)
    op.create_index('ix_entity_history_entries_at',
                    'entity_history_entries', ['at'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_entity_history_entries_at', table_name='entity_history_entries')
    op.drop_index('ix_entity_history_entries_entity_id', table_name='entity_history_entries')
    op.drop_index('ix_entity_history_entries_entity_type', table_name='entity_history_entries')
    op.drop_table('entity_history_entries')
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('visibility_scope')
        batch_op.drop_column('preferences')
