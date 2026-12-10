"""add lesson tutor starts index

Revision ID: 3f79ade10333
Revises: ce310adcd116
Create Date: 2026-12-03 18:38:45.868531

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '3f79ade10333'
down_revision: Union[str, Sequence[str], None] = 'ce310adcd116'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        "ix_lesson_tutor_starts_at",
        "lesson",
        ["tutor_id", "starts_at"],
        unique=False,
    )

def downgrade() -> None:
    op.drop_index(
        "ix_lesson_tutor_starts_at",
        table_name="lesson",
    )