"""Separate draft playtests from reader saves and unlocks.

Revision ID: 42d395eac6bf
Revises: c8f6e2a413bd
"""
from alembic import op
import sqlalchemy as sa

revision = '42d395eac6bf'
down_revision = 'c8f6e2a413bd'
branch_labels = None
depends_on = None


TABLES = (
    ('save_slots', 'uq_save_slot', ['user_id', 'project_id', 'slot']),
    ('read_records', 'uq_read_record', ['user_id', 'project_id', 'content_id']),
    ('project_meta', 'uq_project_meta', ['user_id', 'project_id']),
    ('ending_unlocks', 'uq_ending_unlock', ['user_id', 'ending_id']),
    ('achievement_unlocks', 'uq_achievement_unlock', ['user_id', 'achievement_id']),
    ('music_unlocks', 'uq_music_unlock', ['user_id', 'project_id', 'music_url']),
)


def _change(table, name, keys, adding):
    # MySQL 的 DDL 可部分提交。先建新索引承接外键，再移除旧索引，重试时只做未完成的步骤。
    inspector = sa.inspect(op.get_bind())
    present = any(c['name'] == 'play_mode' for c in inspector.get_columns(table))
    unique = {c['name'] for c in inspector.get_unique_constraints(table)}
    old, new = name, name + '_mode'
    if adding:
        keys = [*keys, 'play_mode']
    else:
        old, new = new, old
    with op.batch_alter_table(table) as batch:
        if adding and not present:
            batch.add_column(sa.Column('play_mode', sa.String(8), nullable=False, server_default='reader'))
        if new not in unique:
            batch.create_unique_constraint(new, keys)
        if old in unique:
            batch.drop_constraint(old, type_='unique')
        if not adding and present:
            batch.drop_column('play_mode')


def upgrade():
    for table, name, keys in TABLES:
        _change(table, name, keys, True)


def downgrade():
    # 先检查所有表，避免回退一半才发现两个同名槽位无法合并。
    bind = op.get_bind()
    for table, _, _ in TABLES:
        if any(c['name'] == 'play_mode' for c in sa.inspect(bind).get_columns(table)):
            if bind.execute(sa.text(f"SELECT 1 FROM {table} WHERE play_mode <> 'reader' LIMIT 1")).first():
                raise RuntimeError('存在草稿试玩记录，无法无损降级。请先备份并处理试玩进度。')
    for table, name, keys in reversed(TABLES):
        _change(table, name, keys, False)
