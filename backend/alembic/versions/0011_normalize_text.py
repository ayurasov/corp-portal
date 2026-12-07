"""0011 нормализация текста: NFC без комбинируемых знаков

Revision ID: b1d7f4c9e2a6
Revises: e73c15d8a441
Create Date: 2026-12-08 00:00:00.000000

Старый портал (SharePoint 2007) отдаёт имена с комбинируемым знаком
ударения (U+030C): «Борисов» приходит как «Борисов̆». Такое
написание не находится поиском — пользователь набирает обычное
«Борисов», а в базе лежит другое начертание.

Миграция приводит текстовые поля к каноническому виду: NFC, без
комбинирующих диакритик, «ё» → «е», схлопнутые пробелы.
"""

import unicodedata
import re

from alembic import op
import sqlalchemy as sa

revision = 'b1d7f4c9e2a6'
down_revision = 'e73c15d8a441'
branch_labels = None
depends_on = None

_COMBINING = re.compile(r"[\u0300-\u036f\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20f0\ufe20-\ufe2f]")
_WHITESPACE = re.compile(r"\s+")

# таблица → текстовые колонки
TARGETS = {
    'employees': ('full_name', 'email', 'phone', 'phone_ext', 'telegram',
                  'work_mode', 'location'),
    'positions': ('name',),
    'departments': ('name', 'description'),
    'duties': ('title', 'department_name', 'responsible_position', 'status',
               'version', 'description'),
    'policy_documents': ('number', 'doc_type', 'section', 'title', 'description',
                         'action_status', 'approval_status', 'focus_groups',
                         'responsible', 'version'),
    'correspondence_records': ('reg_number', 'correspondent', 'counterparty_person',
                                'subject', 'doc_number', 'delivery_method',
                                'responsible', 'executor', 'phone', 'created_by'),
    'announcements': ('title', 'body', 'author_name'),
    'document_files': ('title', 'file_name', 'category'),
    'calendar_events': ('title', 'description', 'kind', 'created_by'),
    'product_links': ('name', 'url', 'description', 'icon'),
    'users': ('login', 'email', 'display_name'),
}


def _normalize(value):
    if value is None:
        return None
    text = unicodedata.normalize('NFC', str(value))
    text = _COMBINING.sub('', text)
    text = text.replace('ё', 'е').replace('Ё', 'Е')
    return _WHITESPACE.sub(' ', text).strip()


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    for table, columns in TARGETS.items():
        if table not in tables:
            continue
        existing = {col['name'] for col in inspector.get_columns(table)}
        columns = [col for col in columns if col in existing]
        if not columns:
            continue
        rows = bind.execute(sa.text(
            f"SELECT id, {', '.join(columns)} FROM {table}")).fetchall()
        for row in rows:
            mapping = row._mapping
            updates = {}
            for column in columns:
                new_value = _normalize(mapping[column])
                if new_value != mapping[column]:
                    updates[column] = new_value
            if updates:
                assignments = ', '.join(f"{col} = :{col}" for col in updates)
                params = dict(updates)
                params['pk'] = mapping['id']
                bind.execute(sa.text(
                    f"UPDATE {table} SET {assignments} WHERE id = :pk"), params)


def downgrade() -> None:
    """Откат нормализации невозможен: исходные начертания не сохраняются."""
    pass
