"""Seed additional options in the HCP specialization catalog."""

from alembic import op

revision = "51f3573d489b"
down_revision = "1a46f0c829de"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        INSERT INTO specializations (name)
        VALUES
            ('Endocrinology'), ('Family Medicine'), ('Gastroenterology'),
            ('General Surgery'), ('Hematology'), ('Infectious Disease'),
            ('Internal Medicine'), ('Nephrology'), ('Obstetrics and Gynecology'),
            ('Oncology'), ('Ophthalmology'), ('Orthopedics'),
            ('Otolaryngology'), ('Pediatrics'), ('Psychiatry'),
            ('Pulmonology'), ('Rheumatology'), ('Urology')
        ON CONFLICT DO NOTHING
    """)


def downgrade() -> None:
    # Catalog rows can already be assigned to HCPs, so retain them on downgrade.
    pass
