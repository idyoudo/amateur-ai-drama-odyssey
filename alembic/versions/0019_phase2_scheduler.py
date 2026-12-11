"""provider_quotas：跨任务共享供应商限流与冷却状态表（M13 Phase 2）。"""
from alembic import op
import sqlalchemy as sa

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table("provider_quotas"):
        op.create_table(
            "provider_quotas",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("vendor", sa.String(48), nullable=False),
            sa.Column("kind", sa.String(24), nullable=False),
            sa.Column("max_concurrency", sa.Integer(), nullable=False, server_default="3"),
            sa.Column("cooldown_until", sa.Float(), nullable=False, server_default="0"),
            sa.Column("consecutive_429", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("last_error", sa.String(256), nullable=False, server_default=""),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint("vendor", "kind", name="uq_provider_quota_vendor_kind"),
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if insp.has_table("provider_quotas"):
        op.drop_table("provider_quotas")
