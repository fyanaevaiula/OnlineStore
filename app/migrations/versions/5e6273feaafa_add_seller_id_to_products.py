"""add_seller_id_to_products

Revision ID: 5e6273feaafa
Revises: 640809207752
Create Date: 2026-11-22 20:36:11.495150

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "5e6273feaafa"
down_revision: str | Sequence[str] | None = "640809207752"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "products",
        sa.Column("seller_id", sa.Integer(), nullable=False, server_default="1"),
    )
    op.create_foreign_key(
        "fk_products_seller_id", "products", "users", ["seller_id"], ["id"]
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint("fk_products_seller_id", "products", type_="foreignkey")
    op.drop_column("products", "seller_id")
