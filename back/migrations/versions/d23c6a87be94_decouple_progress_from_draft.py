"""Preserve reads and ending unlocks when a published node leaves the draft.

Revision ID: d23c6a87be94
Revises: 4f2dac9be731
"""
from alembic import op
import sqlalchemy as sa


revision = 'd23c6a87be94'
down_revision = '4f2dac9be731'
branch_labels = None
depends_on = None


# 只解除指向可编辑草稿的约束。用户、项目外键与进度唯一索引保持不变。
LINKS = (
    ('read_records', 'content_id', 'script_contents'),
    ('ending_unlocks', 'ending_id', 'endings'),
)
NAMING = {'fk': 'fk_%(table_name)s_%(column_0_name)s'}


def upgrade():
    inspector = sa.inspect(op.get_bind())
    for table, column, parent in LINKS:
        # 旧库的 MySQL 外键名由数据库生成，SQLite 的匿名外键由 batch 命名。
        for fk in inspector.get_foreign_keys(table):
            if fk['constrained_columns'] == [column] and fk['referred_table'] == parent:
                with op.batch_alter_table(table, naming_convention=NAMING) as batch:
                    batch.drop_constraint(fk['name'] or f'fk_{table}_{column}', type_='foreignkey')


def downgrade():
    # 旧结构无法表示草稿已删除、发布版仍在用的进度。先检查全部表，避免丢数据。
    bind = op.get_bind()
    for table, column, parent in LINKS:
        missing = bind.execute(sa.text(
            f'SELECT 1 FROM {table} AS progress LEFT JOIN {parent} AS draft '
            f'ON progress.{column} = draft.{column} WHERE draft.{column} IS NULL LIMIT 1'
        )).first()
        if missing:
            raise RuntimeError(f'{table} 有仅存在于发布版本的玩家进度，需先恢复对应草稿才能降级')
    for table, column, parent in LINKS:
        with op.batch_alter_table(table) as batch:
            batch.create_foreign_key(f'fk_{table}_{column}', parent, [column], [column])
