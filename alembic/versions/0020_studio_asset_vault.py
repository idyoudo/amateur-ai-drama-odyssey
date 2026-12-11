"""studio_assets：工作室级双层跨项目资产母库表（O7 / M15-T02）。"""
from alembic import op
import sqlalchemy as sa

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table("studio_assets"):
        op.create_table(
            "studio_assets",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("asset_key", sa.String(128), nullable=False),
            sa.Column("asset_type", sa.String(24), nullable=False),
            sa.Column("name", sa.String(128), nullable=False),
            sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("style_key", sa.String(64), nullable=False, server_default=""),
            sa.Column("aesthetic_preset", sa.String(64), nullable=False, server_default=""),
            sa.Column("is_lead_character", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("qc_passed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("content_sha256", sa.String(64), nullable=False, server_default=""),
            sa.Column("verified_hash", sa.String(64), nullable=False, server_default=""),
            sa.Column("media_url", sa.Text(), nullable=True),
            sa.Column("payload", sa.JSON(), nullable=True),
            sa.Column("used_project_ids", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint("asset_key", "version", name="uq_studio_asset_key_ver"),
        )
        op.create_index("ix_studio_assets_type_style", "studio_assets", ["asset_type", "style_key"])


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if insp.has_table("studio_assets"):
        op.drop_table("studio_assets")
