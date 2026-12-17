"""Track the text associated with retained voice and translations after edits.

Revision ID: c8f6e2a413bd
Revises: d23c6a87be94
"""
from alembic import op
import sqlalchemy as sa

revision = 'c8f6e2a413bd'
down_revision = 'd23c6a87be94'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('script_contents', sa.Column('review_sources', sa.JSON(none_as_null=True), nullable=True))


def downgrade():
    # 只移除校对标志，保留原文、译文和配音文件。
    op.drop_column('script_contents', 'review_sources')
