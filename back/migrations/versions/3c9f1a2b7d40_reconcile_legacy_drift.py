"""reconcile legacy drift

Revision ID: 3c9f1a2b7d40
Revises: 2d986cd7e690
Create Date: 2026-11-22 17:40:00.000000

历史遗留差异归位：早期用 create_all 建表只补缺失表、从不变更已有表结构，
导致以下几处模型定义与线上库不一致。这里一次性对齐：

- project_variables.character_id -> characters.character_id 外键
- script_contents.avatar_id      -> character_avatars.avatar_id 外键
- 删除 script_contents.staging  —— 已废弃列，前后端代码零引用且历史数据全为 NULL

注意：project_versions.snapshot 的 LONGTEXT 与模型 Text(length=4294967295)
在 MySQL 下语义等价，属于 Alembic 比对噪声，不在此处理。
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '3c9f1a2b7d40'
down_revision = '2d986cd7e690'
branch_labels = None
depends_on = None


def upgrade():
    op.create_foreign_key(
        'fk_project_variables_character_id',
        'project_variables', 'characters',
        ['character_id'], ['character_id'],
    )
    op.create_foreign_key(
        'fk_script_contents_avatar_id',
        'script_contents', 'character_avatars',
        ['avatar_id'], ['avatar_id'],
    )
    op.drop_column('script_contents', 'staging')


def downgrade():
    op.add_column('script_contents', sa.Column('staging', sa.JSON(), nullable=True))
    op.drop_constraint('fk_script_contents_avatar_id', 'script_contents', type_='foreignkey')
    op.drop_constraint('fk_project_variables_character_id', 'project_variables', type_='foreignkey')
