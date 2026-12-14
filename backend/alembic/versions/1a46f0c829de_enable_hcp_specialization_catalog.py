"""Enable optional legacy specialties and seed the HCP catalog."""

import sqlalchemy as sa
from alembic import op

revision = "1a46f0c829de"
down_revision = "4d710b1cb68f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("hcps", "specialty", existing_type=sa.String(150), nullable=True)
    op.create_index(
        "uq_specializations_name_lower",
        "specializations",
        [sa.text("lower(name)")],
        unique=True,
    )
    op.execute("""
        INSERT INTO specializations (name)
        VALUES ('Cardiology'), ('Neurology'), ('Dermatology')
        ON CONFLICT DO NOTHING
    """)


def downgrade() -> None:
    # Restoring NOT NULL fails safely if any HCP now has an unknown legacy specialty.
    op.alter_column("hcps", "specialty", existing_type=sa.String(150), nullable=False)
    op.drop_index("uq_specializations_name_lower", table_name="specializations")
