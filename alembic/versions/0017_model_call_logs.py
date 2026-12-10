"""model_call_logs：全量大模型接口调用日志表（起止时间、日期、项目ID、受控摘要）。"""
from alembic import op
import sqlalchemy as sa

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table("model_call_logs"):
        op.create_table(
            "model_call_logs",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("project_id", sa.Integer(), nullable=True),
            sa.Column("episode_id", sa.Integer(), nullable=True),
            sa.Column("shot_id", sa.Integer(), nullable=True),
            sa.Column("call_date", sa.String(10), nullable=False),
            sa.Column("started_at", sa.DateTime(), nullable=False),
            sa.Column("ended_at", sa.DateTime(), nullable=False),
            sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("kind", sa.String(24), nullable=False),
            sa.Column("operation", sa.String(24), nullable=False, server_default="submit"),
            sa.Column("action", sa.String(64), nullable=True),
            sa.Column("vendor", sa.String(48), nullable=True),
            sa.Column("model", sa.String(128), nullable=True),
            sa.Column("endpoint", sa.String(256), nullable=True),
            sa.Column("status", sa.String(24), nullable=False, server_default="success"),
            sa.Column("http_status", sa.Integer(), nullable=True),
            sa.Column("provider_task_id", sa.String(128), nullable=True),
            sa.Column("prompt_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("completion_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("cached_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("total_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("image_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("video_seconds", sa.Float(), nullable=False, server_default="0"),
            sa.Column("audio_chars", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("error_code", sa.String(64), nullable=True),
            sa.Column("error_message", sa.String(512), nullable=True),
            sa.Column("request_summary", sa.JSON(), nullable=True),
            sa.Column("result_summary", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )
    existing_idx = {idx["name"] for idx in insp.get_indexes("model_call_logs")}
    for idx_name, cols in (
        ("ix_model_call_logs_project_date", ["project_id", "call_date"]),
        ("ix_model_call_logs_date_kind", ["call_date", "kind"]),
        ("ix_model_call_logs_model_status", ["model", "status"]),
        ("ix_model_call_logs_started_at", ["started_at"]),
        ("ix_model_call_logs_task_id", ["provider_task_id"]),
    ):
        if idx_name not in existing_idx:
            op.create_index(idx_name, "model_call_logs", cols)


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table("model_call_logs"):
        return
    existing_idx = {idx["name"] for idx in insp.get_indexes("model_call_logs")}
    for idx_name in (
        "ix_model_call_logs_task_id",
        "ix_model_call_logs_started_at",
        "ix_model_call_logs_model_status",
        "ix_model_call_logs_date_kind",
        "ix_model_call_logs_project_date",
    ):
        if idx_name in existing_idx:
            op.drop_index(idx_name, table_name="model_call_logs")
    op.drop_table("model_call_logs")
