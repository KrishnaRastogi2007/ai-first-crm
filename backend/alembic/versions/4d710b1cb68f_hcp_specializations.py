"""Add empty tables for the HCP specialization catalog and links."""

import sqlalchemy as sa
from alembic import op

revision = "4d710b1cb68f"
down_revision = "f8613eab740a"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "specializations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(150), nullable=False, unique=True),
    )
    op.create_table(
        "hcp_specializations",
        sa.Column(
            "hcp_id",
            sa.Integer(),
            sa.ForeignKey("hcps.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "specialization_id",
            sa.Integer(),
            sa.ForeignKey("specializations.id"),
            primary_key=True,
        ),
    )
    op.create_index(
        "ix_hcp_specializations_specialization_id",
        "hcp_specializations",
        ["specialization_id"],
    )



def downgrade() -> None:
    op.drop_table("hcp_specializations")
    op.drop_table("specializations")
