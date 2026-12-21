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


LINKS = (
    ('project_variables', 'character_id', 'characters'),
    ('script_contents', 'avatar_id', 'character_avatars'),
)


def _has_staging(inspector):
    return any(c['name'] == 'staging' for c in inspector.get_columns('script_contents'))


def upgrade():
    # 基线已经带外键且没有 staging。旧库和 MySQL DDL 中途失败的库可能只满足其中一部分。
    inspector = sa.inspect(op.get_bind())
    for table, column, parent in LINKS:
        name = f'fk_{table}_{column}'
        matches = [fk for fk in inspector.get_foreign_keys(table)
                   if fk['constrained_columns'] == [column] and fk['referred_table'] == parent
                   and fk['referred_columns'] == [column]]
        if not matches:
            op.create_foreign_key(name, table, parent, [column], [column])
        elif (len(matches) > 1 and any(fk['name'] == name for fk in matches)
              and all(not fk.get('options') for fk in matches)):
            # 旧迁移在 DROP staging 报错前可能已重复添加命名外键，保留原约束。
            op.drop_constraint(name, table, type_='foreignkey')
    if _has_staging(inspector):
        op.drop_column('script_contents', 'staging')


def downgrade():
    inspector = sa.inspect(op.get_bind())
    legacy = False
    for table, column, _ in LINKS:
        name = f'fk_{table}_{column}'
        if any(fk['name'] == name for fk in inspector.get_foreign_keys(table)):
            op.drop_constraint(name, table, type_='foreignkey')
            legacy = True
    if legacy and not _has_staging(inspector):
        op.add_column('script_contents', sa.Column('staging', sa.JSON(), nullable=True))
