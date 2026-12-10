"""AADO 控制面 API 薄入口（FastAPI 装配层：路由与编排已按领域拆入 apps/api/core.py、routers/* 与 services/orchestrator.py）。"""
from apps.api.core import *  # noqa: F401,F403
from apps.api.core import (
    _delete_shots_cascade,
    _get_fresh_model_config,
    _load_model_config,
    _model_config,
    _model_config_loaded_at,
    _models_payload,
    _project_aspect_spec,
    _project_character_anchor_packs,
    _project_location_image,
    _project_model_config,
    _project_production_policy,
    _record_usage,
    _reload_models,
    _resolve_project_image_cfg,
    _resolve_shot_video_cfg,
    _select_character_anchor_url,
    _submit_image_with_fallback,
    _sync_extracted_locations,
    _usage_summary,
    app,
    engine,
    Session,
)
from apps.api.routers import (
    casting_assets,
    compose_qc,
    models,
    operations,
    projects,
    season,
    shots,
)
from apps.api.services import orchestrator

# 按领域挂载全部 APIRouter（保证路由集合与拆分前 167/167 完全一致）
for _r in (
    projects.router,
    models.router,
    casting_assets.router,
    shots.router,
    compose_qc.router,
    orchestrator.router,
    season.router,
    operations.router,
):
    app.include_router(_r)

# 兼容既有调用与单测的公开符号透出
from apps.api.routers.projects import (  # noqa: E402,F401
    create_project,
    rewrite_episode_script,
    run_project,
    set_project_audio_mode,
    set_visual_constitution,
    update_project_quality_tier,
)
from apps.api.routers.casting_assets import (  # noqa: E402,F401
    auto_cast_project_voices,
    gen_character_portrait,
    gen_character_voice_sample,
    generate_location_anchors,
    generate_prop_anchors,
)
from apps.api.routers.shots import (  # noqa: E402,F401
    batch_shots,
    gen_shot_video,
    gen_shot_voice,
    generate_director_storyboard_ep,
    refresh_shot_video,
    safe_regenerate_shot,
    set_shot_render_mode,
    surgical_shot_lipsync,
)
from apps.api.routers.compose_qc import (  # noqa: E402,F401
    compose_episode_animatic,
    compose_episode_video,
    export_production_kit,
    get_episode_progress,
    get_preflight_qc,
    run_episode_release_gate_api,
)
from apps.api.services.orchestrator import (  # noqa: E402,F401
    _AUTO_PRODUCE_LEASE_SEC,
    _AUTO_PRODUCE_LOCK,
    _execute_persisted_auto_produce_impl,
    _get_auto_produce_state,
    _is_auto_produce_cancelled,
    _job_to_auto_produce_state,
    _update_auto_produce_job,
    _use_external_worker_queue,
    cancel_episode_auto_produce,
    execute_persisted_auto_produce,
    get_episode_auto_produce_status,
    start_episode_auto_produce,
)
from apps.api.routers.season import (  # noqa: E402,F401
    _STAGE_UNIT_COST_CNY,
    control_season_batch,
    create_season_plan,
    list_season_episodes,
    start_season_batch,
)
