"""replay tally on findings

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-25 15:00:00
"""
from alembic import op
import sqlalchemy as sa

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('friction_points', sa.Column('replay', sa.String(length=20), nullable=True))


def downgrade() -> None:
    op.drop_column('friction_points', 'replay')
