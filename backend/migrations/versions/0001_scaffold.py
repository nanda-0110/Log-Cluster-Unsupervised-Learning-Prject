"""Establish the initial migration baseline without application tables."""

from collections.abc import Sequence

revision: str = "0001_scaffold"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the Alembic version table; application tables come in later phases."""


def downgrade() -> None:
    """Revert the no-op baseline; Alembic removes its version row."""
