"""SQLAlchemy 数据模型 + 队列持久化（slice 3）。

对齐 docs/designs/数据模型.md 二、任务与可靠性表。JSON 用 SQLAlchemy JSON 类型
（PG 落 JSONB，SQLite 落 TEXT）。SKIP LOCKED 并发 SQL 见 film/jobs/sql.py。
"""
import datetime as _dt

from sqlalchemy import Boolean, DateTime, Float, Index, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from . import state_machine


class Base(DeclarativeBase):
    pass


def _now():
    return _dt.datetime.utcnow()


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        UniqueConstraint("project_id", "idempotency_key", name="uq_jobs_idem"),
        Index("ix_jobs_status_available", "status", "available_at"),
        Index("ix_jobs_project", "project_id"),
        Index("ix_jobs_project_status_type", "project_id", "status", "type"),
        Index("ix_jobs_batch", "batch_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[str] = mapped_column(String(64), nullable=False)
    episode_id: Mapped[int] = mapped_column(Integer, nullable=True)
    shot_id: Mapped[int] = mapped_column(Integer, nullable=True)
    batch_id: Mapped[int] = mapped_column(Integer, nullable=True)
    type: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    progress: Mapped[int] = mapped_column(Integer, default=0)
    error_code: Mapped[str] = mapped_column(String(64), nullable=True)
    error_class: Mapped[str] = mapped_column(String(32), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    attempt_limit: Mapped[int] = mapped_column(Integer, default=2)
    available_at: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[int] = mapped_column(Integer, nullable=True)
    lease_epoch: Mapped[int] = mapped_column(Integer, default=0)
    priority: Mapped[int] = mapped_column(Integer, default=0)
    idempotency_key: Mapped[str] = mapped_column(String(512), nullable=False)
    provider_task_id: Mapped[str] = mapped_column(String(128), nullable=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    checkpoint: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class Project(Base):
    """立项（M1）。"""
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(128), nullable=False)
    logline: Mapped[str] = mapped_column(String(512), nullable=False)
    platform: Mapped[str] = mapped_column(String(64), nullable=True)
    rating: Mapped[str] = mapped_column(String(16), nullable=True)
    genre: Mapped[str] = mapped_column(String(64), nullable=True)
    style: Mapped[str] = mapped_column(String(32), nullable=True)
    episodes: Mapped[int] = mapped_column(Integer, nullable=True)
    minutes: Mapped[int] = mapped_column(Integer, nullable=True)
    episode_seconds: Mapped[int] = mapped_column(Integer, nullable=True)
    source_meta: Mapped[dict] = mapped_column(JSON, default=dict)
    delivery_spec: Mapped[dict] = mapped_column(JSON, default=dict)
    pilot_mode: Mapped[bool] = mapped_column(default=False)
    status: Mapped[str] = mapped_column(String(32), default="draft")
    created_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class Shot(Base):
    """镜头（M4 分镜表 + M5 契约字段）。"""
    __tablename__ = "shots"
    __table_args__ = (
        Index("ix_shots_project_episode", "project_id", "episode_id", "shot_no"),
        Index("ix_shots_project_status", "project_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(Integer, nullable=False)
    episode_id: Mapped[int] = mapped_column(Integer, nullable=True)
    shot_no: Mapped[int] = mapped_column(Integer, nullable=False)
    scene_no: Mapped[int] = mapped_column(Integer, nullable=True)
    size: Mapped[str] = mapped_column(String(8), nullable=True)
    angle: Mapped[str] = mapped_column(String(16), nullable=True)
    move: Mapped[str] = mapped_column(String(8), nullable=True)
    duration: Mapped[int] = mapped_column(Integer, nullable=True)
    characters: Mapped[dict] = mapped_column(JSON, default=list)
    dialogue: Mapped[str] = mapped_column(Text, nullable=True)
    prompt: Mapped[str] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="待生成")
    image_key: Mapped[str] = mapped_column(Text, nullable=True)
    continuity: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now)


class Candidate(Base):
    """镜头生成候选（抽卡，M5.1/F02 多候选 + 选择位）。"""
    __tablename__ = "candidates"
    __table_args__ = (Index("ix_candidates_shot", "shot_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    shot_id: Mapped[int] = mapped_column(Integer, nullable=False)
    idx: Mapped[int] = mapped_column(Integer, nullable=False)
    image_key: Mapped[str] = mapped_column(Text, nullable=True)
    score: Mapped[int] = mapped_column(Integer, nullable=True)
    selected: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now)


class Script(Base):
    """剧本（M2）：Step Outline 场次 + 结构校验状态。"""
    __tablename__ = "scripts"
    __table_args__ = (
        Index("ix_scripts_project_ep", "project_id", "episode_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(Integer, nullable=False)
    episode_id: Mapped[int] = mapped_column(Integer, nullable=True)
    form: Mapped[str] = mapped_column(String(16), nullable=True)
    scenes: Mapped[dict] = mapped_column(JSON, default=list)
    structure: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class PlaygroundTask(Base):
    """Playground 独立生成任务（图像/视频/音频，无需项目上下文）。"""
    __tablename__ = "playground_tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    model: Mapped[str] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="已完成")
    result_key: Mapped[str] = mapped_column(Text, nullable=True)
    created_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now)


class Character(Base):
    """角色（M3 选角：锚点图集 + 音色绑定 + 定妆门禁）。"""
    __tablename__ = "characters"
    __table_args__ = (Index("ix_characters_project", "project_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    voice_key: Mapped[str] = mapped_column(String(64), nullable=True)
    anchors: Mapped[dict] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(16), default="待定妆")
    source_meta: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now)


class ProviderCall(Base):
    """供应商调用记录（M17.5-F02：提交/查询/下载三段式）。"""
    __tablename__ = "provider_calls"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    stage: Mapped[str] = mapped_column(String(16), nullable=False)  # 提交/查询/下载
    status: Mapped[str] = mapped_column(String(16), default="成功")
    created_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now)


class UsageLog(Base):
    """真实模型调用与 Token/媒体用量台账（直接采集自百炼等供应商响应 usage 字段）。"""
    __tablename__ = "usage_logs"
    __table_args__ = (
        Index("ix_usage_logs_project", "project_id"),
        Index("ix_usage_logs_kind", "kind"),
        Index("ix_usage_logs_project_kind_status", "project_id", "kind", "status"),
        Index("ix_usage_logs_project_ep", "project_id", "episode_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(Integer, nullable=True)
    episode_id: Mapped[int] = mapped_column(Integer, nullable=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)       # text/image/video/tts
    action: Mapped[str] = mapped_column(String(32), nullable=False)     # script/portrait/shot_keyframe/shot_video/shot_voice/playground
    model: Mapped[str] = mapped_column(String(128), nullable=True)
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cached_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0)
    image_count: Mapped[int] = mapped_column(Integer, default=0)
    video_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    audio_chars: Mapped[int] = mapped_column(Integer, default=0)
    elapsed_ms: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(16), default="成功")
    created_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now)


class ModelCallLog(Base):
    """全量大模型接口调用日志表（M14/M17：起止时间、日期、耗时、项目ID、受控关键结果摘要）。"""
    __tablename__ = "model_call_logs"
    __table_args__ = (
        Index("ix_model_call_logs_project_date", "project_id", "call_date"),
        Index("ix_model_call_logs_date_kind", "call_date", "kind"),
        Index("ix_model_call_logs_model_status", "model", "status"),
        Index("ix_model_call_logs_started_at", "started_at"),
        Index("ix_model_call_logs_task_id", "provider_task_id"),
        Index("ix_model_call_logs_run_stage", "run_id", "stage_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(Integer, nullable=True)
    episode_id: Mapped[int] = mapped_column(Integer, nullable=True)
    shot_id: Mapped[int] = mapped_column(Integer, nullable=True)
    run_id: Mapped[int] = mapped_column(Integer, nullable=True)
    stage_key: Mapped[str] = mapped_column(String(32), nullable=True)
    item_id: Mapped[int] = mapped_column(Integer, nullable=True)
    call_date: Mapped[str] = mapped_column(String(10), nullable=False)
    started_at: Mapped[_dt.datetime] = mapped_column(DateTime, nullable=False, default=_now)
    ended_at: Mapped[_dt.datetime] = mapped_column(DateTime, nullable=False, default=_now)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    operation: Mapped[str] = mapped_column(String(24), nullable=False, default="submit")
    action: Mapped[str] = mapped_column(String(64), nullable=True)
    vendor: Mapped[str] = mapped_column(String(48), nullable=True)
    model: Mapped[str] = mapped_column(String(128), nullable=True)
    endpoint: Mapped[str] = mapped_column(String(256), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="success")
    http_status: Mapped[int] = mapped_column(Integer, nullable=True)
    provider_task_id: Mapped[str] = mapped_column(String(128), nullable=True)
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cached_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0)
    image_count: Mapped[int] = mapped_column(Integer, default=0)
    video_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    audio_chars: Mapped[int] = mapped_column(Integer, default=0)
    error_code: Mapped[str] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str] = mapped_column(String(512), nullable=True)
    request_summary: Mapped[dict] = mapped_column(JSON, default=dict)
    result_summary: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now)


class ModuleParams(Base):
    """项目级模块参数（每个模块的关键输入，未填用推荐默认值）。"""
    __tablename__ = "module_params"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(Integer, nullable=False, unique=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class ProjectModelRoute(Base):
    """项目级模型路由：覆盖全局供应商的 model/api_url（Key 仍取全局配置）。"""
    __tablename__ = "project_model_routes"
    __table_args__ = (UniqueConstraint("project_id", "kind", name="uq_project_model_kind"),
                      Index("ix_project_model_project", "project_id"))

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=True)
    api_url: Mapped[str] = mapped_column(String(256), nullable=True)
    enabled: Mapped[bool] = mapped_column(default=True)
    updated_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class SubtitleTrack(Base):
    """字幕轨：项目/分集/语言 + 状态 + 时间轴文本（SRT 可导入导出）。"""
    __tablename__ = "subtitle_tracks"
    __table_args__ = (UniqueConstraint("project_id", "episode_id", "language",
                                       name="uq_subtitle_track"),
                      Index("ix_subtitles_project", "project_id"))

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(Integer, nullable=False)
    episode_id: Mapped[int] = mapped_column(Integer, nullable=False)
    language: Mapped[str] = mapped_column(String(16), nullable=False)
    source_language: Mapped[str] = mapped_column(String(16), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="待翻译")
    cues: Mapped[dict] = mapped_column(JSON, default=list)
    created_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class Distribution(Base):
    """分发记录：项目 → 渠道，排期/发布状态与运营数据（未接平台 API 时为 Mock）。"""
    __tablename__ = "distributions"
    __table_args__ = (Index("ix_distributions_project", "project_id"),
                      Index("ix_distributions_channel", "channel_key"))

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(Integer, nullable=False)
    channel_key: Mapped[str] = mapped_column(String(32), nullable=False)
    channel_name: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="待排期")
    scheduled_at: Mapped[_dt.datetime] = mapped_column(DateTime, nullable=True)
    published_at: Mapped[_dt.datetime] = mapped_column(DateTime, nullable=True)
    external_url: Mapped[str] = mapped_column(String(512), nullable=True)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    note: Mapped[str] = mapped_column(String(512), nullable=True)
    created_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class HitCase(Base):
    """爆款案例库：题材、配方、钩子/断章结构、热度备注与来源说明。"""
    __tablename__ = "hit_cases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(128), nullable=False)
    platform: Mapped[str] = mapped_column(String(64), default="红果漫剧")
    genre: Mapped[str] = mapped_column(String(64), nullable=True)
    heat_note: Mapped[str] = mapped_column(String(512), nullable=True)
    play_count: Mapped[int] = mapped_column(Integer, nullable=True)
    verified: Mapped[bool] = mapped_column(default=False)
    formula: Mapped[str] = mapped_column(String(32), nullable=True)
    hook_type: Mapped[str] = mapped_column(String(32), nullable=True)
    cliffhanger_type: Mapped[str] = mapped_column(String(32), nullable=True)
    structure: Mapped[dict] = mapped_column(JSON, default=dict)
    visual: Mapped[str] = mapped_column(String(512), nullable=True)
    why_text: Mapped[str] = mapped_column(String(1024), nullable=True)
    source_note: Mapped[str] = mapped_column(String(512), nullable=True)
    summary: Mapped[str] = mapped_column(String(4000), nullable=True)
    score: Mapped[int] = mapped_column(Integer, nullable=True)
    grade: Mapped[str] = mapped_column(String(4), nullable=True)
    analysis_meta: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class Settlement(Base):
    """商业化结算台账：IAP/IAA/订阅/分成（本地登记，未接平台财务 API）。"""
    __tablename__ = "settlements"
    __table_args__ = (Index("ix_settlements_project", "project_id"),
                      Index("ix_settlements_channel", "channel_key"))

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(Integer, nullable=False)
    channel_key: Mapped[str] = mapped_column(String(32), nullable=False)
    channel_name: Mapped[str] = mapped_column(String(64), nullable=False)
    revenue_type: Mapped[str] = mapped_column(String(16), default="IAP")
    amount: Mapped[float] = mapped_column(Float, default=0)
    currency: Mapped[str] = mapped_column(String(8), default="CNY")
    period: Mapped[str] = mapped_column(String(7), nullable=True)
    note: Mapped[str] = mapped_column(String(512), nullable=True)
    created_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class User(Base):
    """平台用户与角色（多用户登录、权限控制）。"""
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    role: Mapped[str] = mapped_column(String(16), default="writer")
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class Template(Base):
    """模板/提示词库：分镜、运镜、风格、对白等可复用模板。"""
    __tablename__ = "templates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    category: Mapped[str] = mapped_column(String(32), default="分镜")
    content: Mapped[str] = mapped_column(String(4000), nullable=False)
    tags: Mapped[dict] = mapped_column(JSON, default=list)
    created_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class Review(Base):
    """审核记录：项目/剧集/镜头/交付的提交、通过、驳回与意见。"""
    __tablename__ = "reviews"
    __table_args__ = (Index("ix_reviews_project", "project_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(Integer, nullable=False)
    target_type: Mapped[str] = mapped_column(String(16), default="project")
    target_ref: Mapped[str] = mapped_column(String(64), nullable=True)
    title: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="待审")
    reviewer: Mapped[str] = mapped_column(String(64), nullable=True)
    comment: Mapped[str] = mapped_column(String(1024), nullable=True)
    created_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class Novel(Base):
    """导入的小说原文（TXT）：用于小说改编立项与后续拆章。"""
    __tablename__ = "novels"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    filename: Mapped[str] = mapped_column(String(256), nullable=True)
    title: Mapped[str] = mapped_column(String(128), nullable=True)
    author: Mapped[str] = mapped_column(String(128), nullable=True)
    chapters: Mapped[int] = mapped_column(Integer, default=0)
    char_count: Mapped[int] = mapped_column(Integer, default=0)
    encoding: Mapped[str] = mapped_column(String(32), nullable=True)
    text: Mapped[str] = mapped_column(Text, nullable=True)
    created_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now)


class ModelConfig(Base):
    """模型供应商配置（G2）：明文存库；API 永不回传明文（见 /api/models/config）。

    兼容旧版单配置表；新逻辑读取 ModelProvider 的生效项。
    """
    __tablename__ = "model_configs"

    kind: Mapped[str] = mapped_column(String(32), primary_key=True)
    model: Mapped[str] = mapped_column(String(128), nullable=True)
    api_url: Mapped[str] = mapped_column(String(256), nullable=True)
    api_key: Mapped[str] = mapped_column(String(512), nullable=True)
    updated_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class ModelProvider(Base):
    """同一模型类型下的多个提供商；每个 kind 仅一个 active。"""
    __tablename__ = "model_providers"
    __table_args__ = (UniqueConstraint("kind", "name", name="uq_model_provider_name"),
                      Index("ix_model_provider_kind", "kind"))

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=True)
    api_url: Mapped[str] = mapped_column(String(256), nullable=True)
    api_key: Mapped[str] = mapped_column(String(512), nullable=True)
    active: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class ModelProfile(Base):
    """统一模型配置方案：1 条记录管 1 套 Key + Base URL + 配套模型；全局同时仅 1 套 active。"""
    __tablename__ = "model_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    billing_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="payg")
    vendor: Mapped[str] = mapped_column(String(64), nullable=False, default="dashscope")
    base_url: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    api_key: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    models: Mapped[dict] = mapped_column(JSON, default=dict)
    url_overrides: Mapped[dict] = mapped_column(JSON, default=dict)
    note: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    active: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class RoutingBudgetPolicy(Base):
    """按镜头混合编队路由与预算护栏策略（scope = 'global' 或 'project:{id}'）。"""
    __tablename__ = "routing_budget_policies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    scope: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, default="global")
    enabled: Mapped[bool] = mapped_column(default=False)
    tier_profiles: Mapped[dict] = mapped_column(JSON, default=dict)
    tier_takes: Mapped[dict] = mapped_column(JSON, default=dict)
    budget_cap_cny: Mapped[float] = mapped_column(Float, default=5000.0)
    warn_pct: Mapped[int] = mapped_column(Integer, default=80)
    hard_stop: Mapped[bool] = mapped_column(default=True)
    custom_unit_prices: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class Run(Base):
    """流水线运行记录（每次 run_pipeline 落一行，供工作台回看）。"""
    __tablename__ = "runs"
    __table_args__ = (Index("ix_runs_project", "project_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(Integer, nullable=False)
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now)


class Intent(Base):
    __tablename__ = "intents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(Integer, nullable=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    client_op_id: Mapped[str] = mapped_column(String(128), nullable=True)
    request_id: Mapped[str] = mapped_column(String(128), nullable=False)
    payload_frozen: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="intended")
    created_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class Outbox(Base):
    __tablename__ = "outbox"
    __table_args__ = (UniqueConstraint("idempotency_key", name="uq_outbox_idem"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(Integer, nullable=True)
    topic: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    idempotency_key: Mapped[str] = mapped_column(String(512), nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[_dt.datetime] = mapped_column(DateTime, nullable=True)
    claimed_at: Mapped[_dt.datetime] = mapped_column(DateTime, nullable=True)
    sent_at: Mapped[_dt.datetime] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now)


class EpisodePlan(Base):
    """500 集长篇工业化分季规划（每集精确字节区间 + 10 集 Arc 映射 + 留存/QC/成片状态）。"""
    __tablename__ = "episode_plans"
    __table_args__ = (
        UniqueConstraint("project_id", "episode_no", name="uq_episode_plan_proj_ep"),
        Index("ix_episode_plans_proj_arc", "project_id", "arc_no", "episode_no"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(Integer, nullable=False)
    episode_no: Mapped[int] = mapped_column(Integer, nullable=False)
    arc_no: Mapped[int] = mapped_column(Integer, default=1)
    beat_role: Mapped[str] = mapped_column(String(32), default="escalate")
    title: Mapped[str] = mapped_column(String(160), default="")
    chapter_range: Mapped[str] = mapped_column(String(128), default="")
    char_start: Mapped[int] = mapped_column(Integer, default=0)
    char_end: Mapped[int] = mapped_column(Integer, default=0)
    char_count: Mapped[int] = mapped_column(Integer, default=0)
    target_seconds: Mapped[int] = mapped_column(Integer, default=180)
    status: Mapped[str] = mapped_column(String(24), default="planned")  # planned/scripted/storyboarded/composed/failed
    retention_score: Mapped[float] = mapped_column(Float, nullable=True)
    qc_ok: Mapped[bool] = mapped_column(nullable=True)
    composed_url: Mapped[str] = mapped_column(Text, nullable=True)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class BatchRun(Base):
    """500 集长篇可恢复批次生产台账（支持断点续跑、预算熔断、暂停/取消）。"""
    __tablename__ = "batch_runs"
    __table_args__ = (Index("ix_batch_runs_project", "project_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(Integer, nullable=False)
    ep_start: Mapped[int] = mapped_column(Integer, default=1)
    ep_end: Mapped[int] = mapped_column(Integer, default=10)
    stages: Mapped[dict] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(24), default="running")  # running/paused/budget_paused/completed/cancelled/failed
    budget_cap_cny: Mapped[float] = mapped_column(Float, default=0.0)
    spent_cny: Mapped[float] = mapped_column(Float, default=0.0)
    completed_eps: Mapped[int] = mapped_column(Integer, default=0)
    failed_eps: Mapped[int] = mapped_column(Integer, default=0)
    skipped_eps: Mapped[int] = mapped_column(Integer, default=0)
    current_ep: Mapped[int] = mapped_column(Integer, default=0)
    cursor_state: Mapped[dict] = mapped_column(JSON, default=dict)
    error_summary: Mapped[str] = mapped_column(Text, nullable=True)
    created_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class WorkflowRun(Base):
    """四层工作流控制面 L1：一次制片运行实例（单集/门禁/批量统一生命周期）。"""
    __tablename__ = "workflow_runs"
    __table_args__ = (
        Index("ix_workflow_runs_proj_ep", "project_id", "episode_id", "id"),
        Index("ix_workflow_runs_job", "job_id"),
        Index("ix_workflow_runs_status", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(Integer, nullable=True)
    project_id: Mapped[int] = mapped_column(Integer, nullable=False)
    episode_id: Mapped[int] = mapped_column(Integer, nullable=True)
    batch_id: Mapped[int] = mapped_column(Integer, nullable=True)
    run_kind: Mapped[str] = mapped_column(String(32), default="episode_produce")
    quality_tier: Mapped[str] = mapped_column(String(32), default="commercial_hybrid")
    status: Mapped[str] = mapped_column(String(32), default="queued")
    policy_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    progress_pct: Mapped[float] = mapped_column(Float, default=0.0)
    eta_sec: Mapped[int] = mapped_column(Integer, nullable=True)
    estimated_cny: Mapped[float] = mapped_column(Float, default=0.0)
    actual_cny: Mapped[float] = mapped_column(Float, default=0.0)
    active_summary: Mapped[dict] = mapped_column(JSON, default=dict)
    error_message: Mapped[str] = mapped_column(Text, nullable=True)
    started_at: Mapped[_dt.datetime] = mapped_column(DateTime, nullable=True)
    ended_at: Mapped[_dt.datetime] = mapped_column(DateTime, nullable=True)
    last_progress_at: Mapped[_dt.datetime] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class WorkflowStage(Base):
    """四层工作流控制面 L2：显式 DAG 阶段节点（与 UI 进度卡片 1:1 绑定）。"""
    __tablename__ = "workflow_stages"
    __table_args__ = (
        UniqueConstraint("run_id", "stage_key", name="uq_workflow_stage_run_key"),
        Index("ix_workflow_stages_run_order", "run_id", "order_no"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(Integer, nullable=False)
    stage_key: Mapped[str] = mapped_column(String(32), nullable=False)
    label: Mapped[str] = mapped_column(String(64), nullable=False)
    order_no: Mapped[int] = mapped_column(Integer, default=0)
    depends_on: Mapped[dict] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(24), default="pending")
    weight: Mapped[float] = mapped_column(Float, default=0.0)
    total_items: Mapped[int] = mapped_column(Integer, default=0)
    done_items: Mapped[int] = mapped_column(Integer, default=0)
    skipped_items: Mapped[int] = mapped_column(Integer, default=0)
    failed_items: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    cost_cny: Mapped[float] = mapped_column(Float, default=0.0)
    eta_sec: Mapped[int] = mapped_column(Integer, nullable=True)
    detail: Mapped[str] = mapped_column(String(256), default="")
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    started_at: Mapped[_dt.datetime] = mapped_column(DateTime, nullable=True)
    ended_at: Mapped[_dt.datetime] = mapped_column(DateTime, nullable=True)
    updated_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class WorkflowItem(Base):
    """四层工作流控制面 L3：原子工作单元（单角色/单场景/单道具/单镜/单句配音/单视频）。"""
    __tablename__ = "workflow_items"
    __table_args__ = (
        UniqueConstraint("run_id", "stage_key", "item_key", name="uq_workflow_item_run_stage_key"),
        Index("ix_workflow_items_run_stage_status", "run_id", "stage_key", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(Integer, nullable=False)
    stage_id: Mapped[int] = mapped_column(Integer, nullable=True)
    stage_key: Mapped[str] = mapped_column(String(32), nullable=False)
    item_key: Mapped[str] = mapped_column(String(96), nullable=False)
    item_type: Mapped[str] = mapped_column(String(32), default="generic")
    label: Mapped[str] = mapped_column(String(128), default="")
    status: Mapped[str] = mapped_column(String(24), default="pending")
    idempotency_key: Mapped[str] = mapped_column(String(256), nullable=True)
    input_fingerprint: Mapped[str] = mapped_column(String(128), nullable=True)
    attempt: Mapped[int] = mapped_column(Integer, default=0)
    attempt_limit: Mapped[int] = mapped_column(Integer, default=2)
    provider_task_id: Mapped[str] = mapped_column(String(128), nullable=True)
    active_model: Mapped[str] = mapped_column(String(128), nullable=True)
    call_started_at: Mapped[_dt.datetime] = mapped_column(DateTime, nullable=True)
    artifact_url: Mapped[str] = mapped_column(Text, nullable=True)
    error_class: Mapped[str] = mapped_column(String(32), nullable=True)
    error_message: Mapped[str] = mapped_column(String(512), nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    cost_cny: Mapped[float] = mapped_column(Float, default=0.0)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    started_at: Mapped[_dt.datetime] = mapped_column(DateTime, nullable=True)
    ended_at: Mapped[_dt.datetime] = mapped_column(DateTime, nullable=True)
    updated_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class WorkflowEvent(Base):
    """四层工作流控制面 L4：追加型执行轨迹事件流（支撑实时活动流与游标增量拉取）。"""
    __tablename__ = "workflow_events"
    __table_args__ = (
        Index("ix_workflow_events_run_id", "run_id", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(Integer, nullable=False)
    stage_key: Mapped[str] = mapped_column(String(32), nullable=True)
    item_id: Mapped[int] = mapped_column(Integer, nullable=True)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), default="info")
    message: Mapped[str] = mapped_column(String(512), default="")
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now)


class ProviderQuota(Base):
    """跨任务共享供应商限流与冷却状态表（Phase 2：按 vendor+kind 全局平滑退避，杜绝多任务雪崩 429）。"""
    __tablename__ = "provider_quotas"
    __table_args__ = (
        UniqueConstraint("vendor", "kind", name="uq_provider_quota_vendor_kind"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vendor: Mapped[str] = mapped_column(String(48), nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    max_concurrency: Mapped[int] = mapped_column(Integer, default=3)
    cooldown_until: Mapped[float] = mapped_column(Float, default=0.0)
    consecutive_429: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str] = mapped_column(String(256), default="")
    updated_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class StudioAsset(Base):
    """工作室级双层跨项目资产母库（O7 / M15-T02）：不可变版本快照，Copy-on-Import 零跨项目外键耦合。"""
    __tablename__ = "studio_assets"
    __table_args__ = (
        UniqueConstraint("asset_key", "version", name="uq_studio_asset_key_ver"),
        Index("ix_studio_assets_type_style", "asset_type", "style_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    asset_key: Mapped[str] = mapped_column(String(128), nullable=False)
    asset_type: Mapped[str] = mapped_column(String(24), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1)
    style_key: Mapped[str] = mapped_column(String(64), default="")
    aesthetic_preset: Mapped[str] = mapped_column(String(64), default="")
    is_lead_character: Mapped[bool] = mapped_column(Boolean, default=False)
    qc_passed: Mapped[bool] = mapped_column(Boolean, default=False)
    content_sha256: Mapped[str] = mapped_column(String(64), default="")
    verified_hash: Mapped[str] = mapped_column(String(64), default="")
    media_url: Mapped[str] = mapped_column(Text, nullable=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    used_project_ids: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[_dt.datetime] = mapped_column(DateTime, default=_now)


def configure_sqlite_pragmas(engine):
    """为 SQLite 启用 WAL 模式与高并发 PRAGMA，避免 500 集批量写入锁库。"""
    if engine.dialect.name != "sqlite":
        return
    from sqlalchemy import event

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_conn, _conn_record):
        cur = dbapi_conn.cursor()
        try:
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.execute("PRAGMA busy_timeout=15000")
            cur.execute("PRAGMA cache_size=-64000")
            cur.execute("PRAGMA temp_store=MEMORY")
        finally:
            cur.close()


def ensure_schema_upgrades(engine):
    """幂等在线补齐新增列与复合索引（兼容既有 PG/SQLite 数据库，零数据丢失）。"""
    from sqlalchemy import inspect as _sa_inspect, text as _sa_text

    Base.metadata.create_all(engine)
    insp = _sa_inspect(engine)
    dialect = engine.dialect.name
    json_sql = "JSONB" if dialect == "postgresql" else "TEXT"

    with engine.begin() as conn:
        if insp.has_table("jobs"):
            cols = {c["name"] for c in insp.get_columns("jobs")}
            if "batch_id" not in cols:
                conn.execute(_sa_text("ALTER TABLE jobs ADD COLUMN batch_id INTEGER"))
            if "payload" not in cols:
                conn.execute(_sa_text("ALTER TABLE jobs ADD COLUMN payload %s" % json_sql))

        if insp.has_table("model_call_logs"):
            mcols = {c["name"] for c in insp.get_columns("model_call_logs")}
            if "run_id" not in mcols:
                conn.execute(_sa_text("ALTER TABLE model_call_logs ADD COLUMN run_id INTEGER"))
            if "stage_key" not in mcols:
                conn.execute(_sa_text("ALTER TABLE model_call_logs ADD COLUMN stage_key VARCHAR(32)"))
            if "item_id" not in mcols:
                conn.execute(_sa_text("ALTER TABLE model_call_logs ADD COLUMN item_id INTEGER"))

        ddl_indexes = [
            "CREATE INDEX IF NOT EXISTS ix_jobs_project_status_type ON jobs (project_id, status, type)",
            "CREATE INDEX IF NOT EXISTS ix_jobs_batch ON jobs (batch_id)",
            "CREATE INDEX IF NOT EXISTS ix_shots_project_status ON shots (project_id, status)",
            "CREATE INDEX IF NOT EXISTS ix_scripts_project_ep ON scripts (project_id, episode_id)",
            "CREATE INDEX IF NOT EXISTS ix_usage_logs_project_kind_status ON usage_logs (project_id, kind, status)",
            "CREATE INDEX IF NOT EXISTS ix_usage_logs_project_ep ON usage_logs (project_id, episode_id)",
            "CREATE INDEX IF NOT EXISTS ix_episode_plans_proj_arc ON episode_plans (project_id, arc_no, episode_no)",
            "CREATE INDEX IF NOT EXISTS ix_batch_runs_project ON batch_runs (project_id)",
            "CREATE INDEX IF NOT EXISTS ix_model_call_logs_project_date ON model_call_logs (project_id, call_date)",
            "CREATE INDEX IF NOT EXISTS ix_model_call_logs_date_kind ON model_call_logs (call_date, kind)",
            "CREATE INDEX IF NOT EXISTS ix_model_call_logs_model_status ON model_call_logs (model, status)",
            "CREATE INDEX IF NOT EXISTS ix_model_call_logs_started_at ON model_call_logs (started_at)",
            "CREATE INDEX IF NOT EXISTS ix_model_call_logs_task_id ON model_call_logs (provider_task_id)",
            "CREATE INDEX IF NOT EXISTS ix_model_call_logs_run_stage ON model_call_logs (run_id, stage_key)",
            "CREATE INDEX IF NOT EXISTS ix_workflow_runs_proj_ep ON workflow_runs (project_id, episode_id, id)",
            "CREATE INDEX IF NOT EXISTS ix_workflow_runs_job ON workflow_runs (job_id)",
            "CREATE INDEX IF NOT EXISTS ix_workflow_runs_status ON workflow_runs (status)",
            "CREATE INDEX IF NOT EXISTS ix_workflow_stages_run_order ON workflow_stages (run_id, order_no)",
            "CREATE INDEX IF NOT EXISTS ix_workflow_items_run_stage_status ON workflow_items (run_id, stage_key, status)",
            "CREATE INDEX IF NOT EXISTS ix_workflow_events_run_id ON workflow_events (run_id, id)",
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_provider_quota_vendor_kind ON provider_quotas (vendor, kind)",
        ]
        for stmt in ddl_indexes:
            try:
                conn.execute(_sa_text(stmt))
            except Exception:  # noqa: BLE001
                pass


class QueueError(Exception):
    """队列持久化操作非法。"""


class SqlQueue:
    """SQLAlchemy 持久化队列（portable 语义；SKIP LOCKED 并发 SQL 见 sql.py）。"""

    def __init__(self, session_factory, lease_sec=90 * 60):
        self.session_factory = session_factory
        self.lease_sec = lease_sec

    def enqueue(self, **job):
        """幂等入队：同 (project_id, idempotency_key) 已存在则返回既有（不复活）。"""
        from sqlalchemy import select
        with self.session_factory() as s:
            existing = s.scalars(select(Job).where(
                Job.project_id == job["project_id"],
                Job.idempotency_key == job["idempotency_key"])).first()
            if existing:
                return existing
            row = Job(**job)
            s.add(row)
            s.commit()
            return row

    def claim(self, now=0):
        from sqlalchemy import select
        with self.session_factory() as s:
            q = (select(Job).where(Job.status == "queued", Job.available_at <= now)
                 .order_by(Job.priority.desc(), Job.id.asc()).limit(1))
            if s.bind is not None and s.bind.dialect.name == "postgresql":
                q = q.with_for_update(skip_locked=True)
            row = s.scalars(q).first()
            if row is None:
                return None
            row.status = "running"
            row.attempts += 1
            row.lease_epoch += 1
            row.locked_until = now + self.lease_sec
            s.commit()
            return row

    def retry(self, job_id, epoch, delay_sec=0, now=0, error_class=None, error_code=None):
        """将瞬态失败任务放回队列或耗尽终态（fail-closed fencing）。"""
        with self.session_factory() as s:
            row = self._fenced(s, job_id, epoch)
            if error_class:
                row.error_class = error_class
            if error_code:
                row.error_code = error_code
            if row.attempts < row.attempt_limit + 1:
                row.status = "queued"
                row.available_at = int(now) + max(0, int(delay_sec))
                row.locked_until = None
                row.lease_epoch += 1
            else:
                row.status = "retry_exhausted"
                row.locked_until = None
            s.commit()
            return row

    def _fenced(self, s, job_id, epoch):
        row = s.get(Job, job_id)
        if row is None:
            raise QueueError("任务不存在：%s" % (job_id,))
        if epoch != row.lease_epoch:
            raise QueueError("fencing 拒绝：epoch=%s 当前=%s" % (epoch, row.lease_epoch))
        return row

    def heartbeat(self, job_id, epoch, now):
        with self.session_factory() as s:
            row = self._fenced(s, job_id, epoch)
            row.locked_until = now + self.lease_sec
            s.commit()
            return row

    def complete(self, job_id, epoch, checkpoint=None):
        with self.session_factory() as s:
            row = self._fenced(s, job_id, epoch)
            state_machine.require_transition(row.status, "completed")
            row.status = "completed"
            if checkpoint is not None:
                row.checkpoint = checkpoint
            s.commit()
            return row

    def fail(self, job_id, epoch, error_class, error_code=None):
        with self.session_factory() as s:
            row = self._fenced(s, job_id, epoch)
            state_machine.require_transition(row.status, "failed")
            row.status = "failed"
            row.error_class = error_class
            row.error_code = error_code
            s.commit()
            return row

    def cancel(self, job_id, epoch):
        with self.session_factory() as s:
            row = self._fenced(s, job_id, epoch)
            state_machine.require_transition(row.status, "cancelled")
            row.status = "cancelled"
            s.commit()
            return row

    def wait_human(self, job_id, epoch):
        """门禁阻塞任务（M13.5-F01）：running → waiting_human，释放租约。"""
        with self.session_factory() as s:
            row = self._fenced(s, job_id, epoch)
            state_machine.require_transition(row.status, "waiting_human")
            row.status = "waiting_human"
            row.locked_until = None
            s.commit()
            return row

    def resolve_human(self, job_id, approve, reason_code=None):
        """人工裁决：通过→completed；驳回→failed(gate_rejected)。"""
        with self.session_factory() as s:
            row = s.get(Job, job_id)
            if row is None:
                raise QueueError("任务不存在：%s" % (job_id,))
            state_machine.require_transition(row.status, "completed" if approve else "failed")
            if approve:
                row.status = "completed"
            else:
                row.status = "failed"
                row.error_class = "gate_rejected"
                row.error_code = reason_code
            s.commit()
            return row

    def reclaim_stale(self, now):
        from sqlalchemy import select
        with self.session_factory() as s:
            rows = s.scalars(select(Job).where(
                Job.status == "running", Job.locked_until < now)).all()
            ids = []
            for row in rows:
                cp = row.checkpoint or {}
                if cp.get("produced_keys"):
                    row.status = "completed"
                elif row.attempts < row.attempt_limit + 1:
                    row.status = "queued"
                    row.lease_epoch += 1
                else:
                    row.status = "retry_exhausted"
                ids.append(row.id)
            s.commit()
            return ids
