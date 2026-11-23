"""add projects.deleted_at for recycle bin

Revision ID: 7b5c1d9e4a20
Revises: 3c9f1a2b7d40
Create Date: 2026-11-23 10:00:00.000000

项目删除改为软删除：``projects.deleted_at`` 为空表示正常项目，非空表示已移入回收站。
彻底删除仍然物理移除整行，因此该列只影响列表与权限查询。
"""
from alembic import op
import sqlalchemy as sa


revision = '7b5c1d9e4a20'
down_revision = '3c9f1a2b7d40'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('projects', sa.Column('deleted_at', sa.DateTime(), nullable=True))
    op.create_index('ix_projects_deleted_at', 'projects', ['deleted_at'])


def downgrade():
    op.drop_index('ix_projects_deleted_at', table_name='projects')
    op.drop_column('projects', 'deleted_at')
