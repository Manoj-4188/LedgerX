"""Initial accounting schema and database invariants."""

from pathlib import Path
from alembic import op
from sqlalchemy import text

revision = "001"
down_revision = None


def upgrade():
    connection = op.get_bind()
    connection.execute(text(Path(__file__).with_name("001_schema.sql").read_text()))
    connection.execute(text(Path(__file__).with_name("001_invariants.sql").read_text()))
    connection.execute(
        text("""
        INSERT INTO accounts(id,code,name,type,currency)
        VALUES ('00000000-0000-0000-0000-000000000001','SIMULATION_CASH','Simulated cash','asset','INR')
    """)
    )


def downgrade():
    raise RuntimeError("Destructive ledger downgrade disabled. Restore a verified backup instead.")
