"""Add review metadata columns.

Revision ID: 00df0f53f6c7
Revises: 960ba098f79d
Create Date: 2026-12-18 15:19:06.853046

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "00df0f53f6c7"
down_revision: str | Sequence[str] | None = "960ba098f79d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "review",
        sa.Column("is_replay", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column("review", sa.Column("hours_played", sa.Integer(), nullable=True))
    op.add_column("review", sa.Column("completion_status", sa.String(), nullable=True))
    op.add_column("review", sa.Column("platform_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_review_platform_id",
        "review",
        "platform",
        ["platform_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_check_constraint(
        "check_hours_played",
        "review",
        "hours_played >= 0 AND hours_played <= 100000",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint("check_hours_played", "review", type_="check")
    op.drop_constraint("fk_review_platform_id", "review", type_="foreignkey")
    op.drop_column("review", "platform_id")
    op.drop_column("review", "completion_status")
    op.drop_column("review", "hours_played")
    op.drop_column("review", "is_replay")
