"""0013 correspondence source_id: составной уникальный индекс

Revision ID: f5a2d9c41e78
Revises: c4e8a1f70b93
Create Date: 2026-12-08 01:30:00.000000

Идентификаторы элементов уникальны внутри списка, но входящая и исходящая
корреспонденция — два разных списка SharePoint, и их идентификаторы
пересекаются. Уникальность должна быть на паре (направление, source_id).
"""

from alembic import op

revision = 'f5a2d9c41e78'
down_revision = 'c4e8a1f70b93'
branch_labels = None
depends_on = None


def _has_index(bind, name: str) -> bool:
    from sqlalchemy import inspect
    for index in inspect(bind).get_indexes('correspondence_records'):
        if index.get('name') == name:
            return True
    return False


def upgrade() -> None:
    bind = op.get_bind()
    if _has_index(bind, 'uq_correspondence_source_id'):
        op.drop_index('uq_correspondence_source_id', table_name='correspondence_records')
    if not _has_index(bind, 'uq_correspondence_direction_source'):
        op.create_index('uq_correspondence_direction_source', 'correspondence_records',
                        ['direction', 'source_id'], unique=True)


def downgrade() -> None:
    bind = op.get_bind()
    if _has_index(bind, 'uq_correspondence_direction_source'):
        op.drop_index('uq_correspondence_direction_source', table_name='correspondence_records')
    op.create_index('uq_correspondence_source_id', 'correspondence_records',
                    ['source_id'], unique=True)
