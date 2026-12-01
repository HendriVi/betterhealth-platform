"""Research run patient isolation, including SQLite batch migration support."""

import sqlalchemy as sa
from alembic import op

revision = "ae82089d9e05"
down_revision = "e75c1959152f"
branch_labels = None
depends_on = None


def upgrade():
    # The first local SQLite attempt added the column/index before ALTER FK failed.
    inspector = sa.inspect(op.get_bind())
    has_column = "patient_id" in {c["name"] for c in inspector.get_columns("research_runs")}
    has_index = "ix_research_runs_patient_id" in {
        c["name"] for c in inspector.get_indexes("research_runs")
    }
    with op.batch_alter_table("research_runs") as batch:
        if not has_column:
            batch.add_column(sa.Column("patient_id", sa.Uuid(), nullable=True))
        if not has_index:
            batch.create_index("ix_research_runs_patient_id", ["patient_id"], unique=False)
        batch.create_foreign_key("fk_research_runs_patient_id", "patients", ["patient_id"], ["id"])


def downgrade():
    with op.batch_alter_table("research_runs") as batch:
        batch.drop_constraint("fk_research_runs_patient_id", type_="foreignkey")
        batch.drop_index("ix_research_runs_patient_id")
        batch.drop_column("patient_id")
