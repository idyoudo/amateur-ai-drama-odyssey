"""workflow_runs / workflow_stages / workflow_items / workflow_events + model_call_logs 运行上下文关联。"""
from alembic import op
import sqlalchemy as sa

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if not insp.has_table("workflow_runs"):
        op.create_table(
            "workflow_runs",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("job_id", sa.Integer(), nullable=True),
            sa.Column("project_id", sa.Integer(), nullable=False),
            sa.Column("episode_id", sa.Integer(), nullable=True),
            sa.Column("batch_id", sa.Integer(), nullable=True),
            sa.Column("run_kind", sa.String(32), nullable=False, server_default="episode_produce"),
            sa.Column("quality_tier", sa.String(32), nullable=False, server_default="commercial_hybrid"),
            sa.Column("status", sa.String(32), nullable=False, server_default="queued"),
            sa.Column("policy_snapshot", sa.JSON(), nullable=True),
            sa.Column("progress_pct", sa.Float(), nullable=False, server_default="0"),
            sa.Column("eta_sec", sa.Integer(), nullable=True),
            sa.Column("estimated_cny", sa.Float(), nullable=False, server_default="0"),
            sa.Column("actual_cny", sa.Float(), nullable=False, server_default="0"),
            sa.Column("active_summary", sa.JSON(), nullable=True),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.Column("started_at", sa.DateTime(), nullable=True),
            sa.Column("ended_at", sa.DateTime(), nullable=True),
            sa.Column("last_progress_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
        )
    run_idx = {idx["name"] for idx in insp.get_indexes("workflow_runs")}
    for idx_name, cols in (
        ("ix_workflow_runs_proj_ep", ["project_id", "episode_id", "id"]),
        ("ix_workflow_runs_job", ["job_id"]),
        ("ix_workflow_runs_status", ["status"]),
    ):
        if idx_name not in run_idx:
            op.create_index(idx_name, "workflow_runs", cols)

    if not insp.has_table("workflow_stages"):
        op.create_table(
            "workflow_stages",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("run_id", sa.Integer(), nullable=False),
            sa.Column("stage_key", sa.String(32), nullable=False),
            sa.Column("label", sa.String(64), nullable=False),
            sa.Column("order_no", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("depends_on", sa.JSON(), nullable=True),
            sa.Column("status", sa.String(24), nullable=False, server_default="pending"),
            sa.Column("weight", sa.Float(), nullable=False, server_default="0"),
            sa.Column("total_items", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("done_items", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("skipped_items", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("failed_items", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("cost_cny", sa.Float(), nullable=False, server_default="0"),
            sa.Column("eta_sec", sa.Integer(), nullable=True),
            sa.Column("detail", sa.String(256), nullable=False, server_default=""),
            sa.Column("meta", sa.JSON(), nullable=True),
            sa.Column("started_at", sa.DateTime(), nullable=True),
            sa.Column("ended_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint("run_id", "stage_key", name="uq_workflow_stage_run_key"),
        )
    st_idx = {idx["name"] for idx in insp.get_indexes("workflow_stages")}
    if "ix_workflow_stages_run_order" not in st_idx:
        op.create_index("ix_workflow_stages_run_order", "workflow_stages", ["run_id", "order_no"])

    if not insp.has_table("workflow_items"):
        op.create_table(
            "workflow_items",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("run_id", sa.Integer(), nullable=False),
            sa.Column("stage_id", sa.Integer(), nullable=True),
            sa.Column("stage_key", sa.String(32), nullable=False),
            sa.Column("item_key", sa.String(96), nullable=False),
            sa.Column("item_type", sa.String(32), nullable=False, server_default="generic"),
            sa.Column("label", sa.String(128), nullable=False, server_default=""),
            sa.Column("status", sa.String(24), nullable=False, server_default="pending"),
            sa.Column("idempotency_key", sa.String(256), nullable=True),
            sa.Column("input_fingerprint", sa.String(128), nullable=True),
            sa.Column("attempt", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("attempt_limit", sa.Integer(), nullable=False, server_default="2"),
            sa.Column("provider_task_id", sa.String(128), nullable=True),
            sa.Column("active_model", sa.String(128), nullable=True),
            sa.Column("call_started_at", sa.DateTime(), nullable=True),
            sa.Column("artifact_url", sa.Text(), nullable=True),
            sa.Column("error_class", sa.String(32), nullable=True),
            sa.Column("error_message", sa.String(512), nullable=True),
            sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("cost_cny", sa.Float(), nullable=False, server_default="0"),
            sa.Column("meta", sa.JSON(), nullable=True),
            sa.Column("started_at", sa.DateTime(), nullable=True),
            sa.Column("ended_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint("run_id", "stage_key", "item_key", name="uq_workflow_item_run_stage_key"),
        )
    it_idx = {idx["name"] for idx in insp.get_indexes("workflow_items")}
    if "ix_workflow_items_run_stage_status" not in it_idx:
        op.create_index("ix_workflow_items_run_stage_status", "workflow_items", ["run_id", "stage_key", "status"])

    if not insp.has_table("workflow_events"):
        op.create_table(
            "workflow_events",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("run_id", sa.Integer(), nullable=False),
            sa.Column("stage_key", sa.String(32), nullable=True),
            sa.Column("item_id", sa.Integer(), nullable=True),
            sa.Column("event_type", sa.String(48), nullable=False),
            sa.Column("severity", sa.String(16), nullable=False, server_default="info"),
            sa.Column("message", sa.String(512), nullable=False, server_default=""),
            sa.Column("meta", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )
    ev_idx = {idx["name"] for idx in insp.get_indexes("workflow_events")}
    if "ix_workflow_events_run_id" not in ev_idx:
        op.create_index("ix_workflow_events_run_id", "workflow_events", ["run_id", "id"])

    if insp.has_table("model_call_logs"):
        mcols = {c["name"] for c in insp.get_columns("model_call_logs")}
        if "run_id" not in mcols:
            op.add_column("model_call_logs", sa.Column("run_id", sa.Integer(), nullable=True))
        if "stage_key" not in mcols:
            op.add_column("model_call_logs", sa.Column("stage_key", sa.String(32), nullable=True))
        if "item_id" not in mcols:
            op.add_column("model_call_logs", sa.Column("item_id", sa.Integer(), nullable=True))
        midx = {idx["name"] for idx in insp.get_indexes("model_call_logs")}
        if "ix_model_call_logs_run_stage" not in midx:
            op.create_index("ix_model_call_logs_run_stage", "model_call_logs", ["run_id", "stage_key"])


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if insp.has_table("model_call_logs"):
        midx = {idx["name"] for idx in insp.get_indexes("model_call_logs")}
        if "ix_model_call_logs_run_stage" in midx:
            op.drop_index("ix_model_call_logs_run_stage", table_name="model_call_logs")
        mcols = {c["name"] for c in insp.get_columns("model_call_logs")}
        for col in ("item_id", "stage_key", "run_id"):
            if col in mcols:
                op.drop_column("model_call_logs", col)
    for tbl in ("workflow_events", "workflow_items", "workflow_stages", "workflow_runs"):
        if insp.has_table(tbl):
            op.drop_table(tbl)
