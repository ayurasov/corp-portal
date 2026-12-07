"""0019 корпоративные реестры компании (контрагенты, ПО, инфраструктура, СМИ, стенды)

Revision ID: c3f18a47d2b6
Revises: a1c7f2b90e35
Create Date: 2026-12-08 18:40:00.000000

Реестры существовали на старом портале (bps-dc, списки List12, List2, List42,
List7, List67), но в портал не переносились. Ключ идемпотентности у всех таблиц
один — source_id (идентификатор элемента SharePoint).
"""

from alembic import op
import sqlalchemy as sa

revision = 'c3f18a47d2b6'
down_revision = 'a1c7f2b90e35'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'counterparties',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('source_id', sa.String(length=32), nullable=True),
        sa.Column('name', sa.String(length=500), nullable=False),
        sa.Column('contact_person', sa.String(length=250), nullable=True),
        sa.Column('phone', sa.String(length=64), nullable=True),
        sa.Column('email', sa.String(length=160), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_counterparties_source_id', 'counterparties', ['source_id'], unique=True)
    op.create_index('ix_counterparties_name', 'counterparties', ['name'], unique=False)

    op.create_table(
        'software_items',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('source_id', sa.String(length=32), nullable=True),
        sa.Column('name', sa.String(length=250), nullable=False),
        sa.Column('category', sa.String(length=160), nullable=True),
        sa.Column('status', sa.String(length=80), nullable=True),
        sa.Column('technology', sa.String(length=250), nullable=True),
        sa.Column('links', sa.Text(), nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('variant', sa.String(length=250), nullable=True),
        sa.Column('version', sa.String(length=64), nullable=True),
        sa.Column('title', sa.String(length=250), nullable=True),
        sa.Column('source_created_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_software_items_source_id', 'software_items', ['source_id'], unique=True)
    op.create_index('ix_software_items_name', 'software_items', ['name'], unique=False)
    op.create_index('ix_software_items_category', 'software_items', ['category'], unique=False)
    op.create_index('ix_software_items_status', 'software_items', ['status'], unique=False)

    op.create_table(
        'server_nodes',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('source_id', sa.String(length=32), nullable=True),
        sa.Column('internal_ip', sa.String(length=64), nullable=True),
        sa.Column('external_ip', sa.String(length=64), nullable=True),
        sa.Column('platform', sa.String(length=160), nullable=True),
        sa.Column('config', sa.Text(), nullable=True),
        sa.Column('cpu', sa.Float(), nullable=True),
        sa.Column('ram', sa.Float(), nullable=True),
        sa.Column('ssd', sa.Float(), nullable=True),
        sa.Column('hdd', sa.Float(), nullable=True),
        sa.Column('raid_config', sa.String(length=160), nullable=True),
        sa.Column('purpose', sa.String(length=250), nullable=True),
        sa.Column('vms', sa.Text(), nullable=True),
        sa.Column('project', sa.String(length=250), nullable=True),
        sa.Column('comment', sa.Text(), nullable=True),
        sa.Column('check_note', sa.String(length=250), nullable=True),
        sa.Column('source_created_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_server_nodes_source_id', 'server_nodes', ['source_id'], unique=True)
    op.create_index('ix_server_nodes_internal_ip', 'server_nodes', ['internal_ip'], unique=False)
    op.create_index('ix_server_nodes_platform', 'server_nodes', ['platform'], unique=False)
    op.create_index('ix_server_nodes_purpose', 'server_nodes', ['purpose'], unique=False)

    op.create_table(
        'media_mentions',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('source_id', sa.String(length=32), nullable=True),
        sa.Column('url', sa.String(length=500), nullable=False),
        sa.Column('title', sa.String(length=500), nullable=True),
        sa.Column('source', sa.String(length=250), nullable=True),
        sa.Column('published_at', sa.Date(), nullable=True),
        sa.Column('comment', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_media_mentions_source_id', 'media_mentions', ['source_id'], unique=True)
    op.create_index('ix_media_mentions_published_at', 'media_mentions', ['published_at'], unique=False)

    op.create_table(
        'demo_stands',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('source_id', sa.String(length=32), nullable=True),
        sa.Column('product', sa.String(length=250), nullable=False),
        sa.Column('url', sa.String(length=500), nullable=True),
        sa.Column('status', sa.String(length=80), nullable=True),
        sa.Column('contact', sa.String(length=250), nullable=True),
        sa.Column('reserved_until', sa.Date(), nullable=True),
        sa.Column('source_created_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_demo_stands_source_id', 'demo_stands', ['source_id'], unique=True)
    op.create_index('ix_demo_stands_product', 'demo_stands', ['product'], unique=False)
    op.create_index('ix_demo_stands_status', 'demo_stands', ['status'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_demo_stands_status', table_name='demo_stands')
    op.drop_index('ix_demo_stands_product', table_name='demo_stands')
    op.drop_index('ix_demo_stands_source_id', table_name='demo_stands')
    op.drop_table('demo_stands')

    op.drop_index('ix_media_mentions_published_at', table_name='media_mentions')
    op.drop_index('ix_media_mentions_source_id', table_name='media_mentions')
    op.drop_table('media_mentions')

    op.drop_index('ix_server_nodes_purpose', table_name='server_nodes')
    op.drop_index('ix_server_nodes_platform', table_name='server_nodes')
    op.drop_index('ix_server_nodes_internal_ip', table_name='server_nodes')
    op.drop_index('ix_server_nodes_source_id', table_name='server_nodes')
    op.drop_table('server_nodes')

    op.drop_index('ix_software_items_status', table_name='software_items')
    op.drop_index('ix_software_items_category', table_name='software_items')
    op.drop_index('ix_software_items_name', table_name='software_items')
    op.drop_index('ix_software_items_source_id', table_name='software_items')
    op.drop_table('software_items')

    op.drop_index('ix_counterparties_name', table_name='counterparties')
    op.drop_index('ix_counterparties_source_id', table_name='counterparties')
    op.drop_table('counterparties')
