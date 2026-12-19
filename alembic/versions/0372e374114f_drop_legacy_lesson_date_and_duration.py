"""drop legacy lesson date and duration

Revision ID: 0372e374114f
Revises: 5adf1fc672e3
Create Date: 2026-11-25 13:59:36.968941

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0372e374114f"
down_revision: str | Sequence[str] | None = "5adf1fc672e3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_column("lesson", "date")
    op.drop_column("lesson", "duration_minutes")


def downgrade() -> None:
    op.add_column(
        "lesson", sa.Column("date", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("lesson", sa.Column("duration_minutes", sa.Integer(), nullable=True))
