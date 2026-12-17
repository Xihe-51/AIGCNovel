"""Retain achievement definitions referenced by releases and player unlocks.

Revision ID: 4f2dac9be731
Revises: 7b5c1d9e4a20
"""
from alembic import op
import sqlalchemy as sa


revision = '4f2dac9be731'
down_revision = '7b5c1d9e4a20'
branch_labels = None
depends_on = None


def upgrade():
    # 已有定义继续显示，保留 achievement_unlocks 的外键及所有原始 ID。
    op.add_column('achievements', sa.Column('deleted_at', sa.DateTime(), nullable=True))


def downgrade():
    # 旧版没有软删除语义。保留定义及玩家进度，已归档成就将重新出现在草稿中。
    op.drop_column('achievements', 'deleted_at')
