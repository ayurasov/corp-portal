"""0022 закрепление и прочтение извещений, ссылка в уведомлении

Revision ID: d4a83f6b2c71
Revises: b7d2c91f4a56
Create Date: 2026-12-08 20:10:00.000000

Извещение — общий объект: «важное» отмечает автор, но не видно, кто уже
прочитал. Появляются два состояния: закрепление (извещение висит сверху
независимо от даты) и per-user отметка прочтения. Уведомление получает ссылку,
чтобы по клику можно было перейти к источнику, а не только отметить прочтение.
"""

from alembic import op
import sqlalchemy as sa

revision = 'd4a83f6b2c71'
down_revision = 'b7d2c91f4a56'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('announcements', schema=None) as batch_op:
        # server_default нужен только на время добавления NOT NULL-колонки:
        # существующие извещения получают «не закреплено», дальше значение
        # выставляет приложение.
        batch_op.add_column(sa.Column('is_pinned', sa.Boolean(),
                                      nullable=False, server_default=sa.text('false')))
        batch_op.create_index('ix_announcements_is_pinned',
                              ['is_pinned'], unique=False)
        batch_op.alter_column('is_pinned', server_default=None)

    op.create_table(
        'announcement_reads',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('announcement_id', sa.Integer(), nullable=False),
        sa.Column('read_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['announcement_id'], ['announcements.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'announcement_id',
                            name='uq_announcement_read_user'),
    )
    op.create_index('ix_announcement_reads_user_id',
                    'announcement_reads', ['user_id'], unique=False)
    op.create_index('ix_announcement_reads_announcement_id',
                    'announcement_reads', ['announcement_id'], unique=False)

    with op.batch_alter_table('notifications', schema=None) as batch_op:
        batch_op.add_column(sa.Column('link', sa.String(length=255), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('notifications', schema=None) as batch_op:
        batch_op.drop_column('link')

    op.drop_index('ix_announcement_reads_announcement_id',
                  table_name='announcement_reads')
    op.drop_index('ix_announcement_reads_user_id',
                  table_name='announcement_reads')
    op.drop_table('announcement_reads')

    with op.batch_alter_table('announcements', schema=None) as batch_op:
        batch_op.drop_index('ix_announcements_is_pinned')
        batch_op.drop_column('is_pinned')
