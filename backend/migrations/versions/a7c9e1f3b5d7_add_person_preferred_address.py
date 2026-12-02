"""P-10: persons.preferred_address

助手对这个人的称呼（"老妈"），与 kin_term（用户怎么说）分开。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "a7c9e1f3b5d7"
down_revision: str | None = "e2f3a4b5c6d7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("persons", sa.Column("preferred_address", sa.String(length=40), nullable=True))


def downgrade() -> None:
    op.drop_column("persons", "preferred_address")
