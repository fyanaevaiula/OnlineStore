"""add reviews table and rating field

Revision ID: abc123456789
Revises: 640809207752
Create Date: 2026-11-22

"""

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision = "abc123456789"
down_revision = "5e6273feaafa"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add rating field to products table
    op.add_column(
        "products", sa.Column("rating", sa.Float(), nullable=True, server_default="0")
    )

    # Create reviews table
    op.create_table(
        "reviews",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("comment", sa.String(), nullable=True),
        sa.Column("comment_date", sa.DateTime(), nullable=True),
        sa.Column("grade", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), default=True, nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("reviews")
    op.drop_column("products", "rating")
