"""0024 индекс текста документов

Revision ID: a4c7e21b9d05
Revises: f1c60a94e3d2
Create Date: 2026-12-07 20:40:00.000000

Поиск по содержимому вложений (релиз 1.6.1). Текст файла извлекается один раз
при загрузке (или скриптом дозаполнения) и хранится отдельной таблицей: в
списке документов он не нужен, а при поиске по названию не приходится читать
мегабайты текста.

Текст лежит уже нормализованным и в нижнем регистре: `lower()` в SQLite не
приводит кириллицу, поэтому регистр приводится на стороне Python, а запрос
ищется обычным LIKE — одинаково в SQLite и Postgres.
"""

from alembic import op
import sqlalchemy as sa

revision = 'a4c7e21b9d05'
down_revision = 'f1c60a94e3d2'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'document_texts',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('file_id', sa.Integer(), nullable=False),
        sa.Column('text_norm', sa.Text(), nullable=False, server_default=''),
        sa.Column('char_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('extractor', sa.String(length=40), nullable=False, server_default=''),
        sa.Column('status', sa.String(length=20), nullable=False, server_default='ok'),
        sa.Column('error', sa.String(length=255), nullable=True),
        sa.Column('indexed_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['file_id'], ['document_files.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('document_texts', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_document_texts_file_id'),
                              ['file_id'], unique=True)
        batch_op.create_index(batch_op.f('ix_document_texts_status'),
                              ['status'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('document_texts', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_document_texts_status'))
        batch_op.drop_index(batch_op.f('ix_document_texts_file_id'))
    op.drop_table('document_texts')
