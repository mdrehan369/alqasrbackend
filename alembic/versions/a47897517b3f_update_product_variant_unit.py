"""update_product_variant_unit

Revision ID: a47897517b3f
Revises: 12cb023134ff
Create Date: 2026-12-03 13:36:28.543977

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a47897517b3f"
down_revision: str | Sequence[str] | None = "12cb023134ff"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("ALTER TYPE sizeunit ADD VALUE IF NOT EXISTS 'ML'")


def downgrade() -> None:
    """Downgrade schema."""
