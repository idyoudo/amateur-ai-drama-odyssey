"""M13 持久化单集全自动制片编排服务（API 与 Worker 共同入口，解耦 Worker 对 apps.api.main 的反向依赖）。"""
from fastapi import APIRouter
from apps.api.core import *  # noqa: F401,F403
from apps.api.core import (
    _project_model_config, _project_production_policy, _resolve_project_image_cfg,
    resolve_hook,
)
from apps.api.routers.projects import rewrite_episode_script
from apps.api.routers.casting_assets import (
    auto_cast_project_voices, gen_character_portrait, gen_character_voice_sample,
    generate_location_anchors, generate_prop_anchors,
)
from apps.api.routers.shots import (
    batch_shots, gen_shot_video, gen_shot_voice, refresh_shot_video, safe_regenerate_shot,
)
from apps.api.routers.compose_qc import (
    compose_episode_animatic, compose_episode_video, get_preflight_qc, run_episode_release_gate_api,
)

from apps.api.core import _record_usage, _shot_has_real_media

router = APIRouter()

_AUTO_PRODUCE_LOCK = threading.Lock()


_AUTO_PRODUCE_LEASE_SEC = 180


def _use_external_worker_queue() -> bool:
    return os.environ.get("AADO_USE_WORKER_QUEUE", "").strip().lower() in ("1", "true", "yes")


def _job_to_auto_produce_state(row) -> dict:
    if row is None:
        return {"status": "idle", "queue_status": "idle", "job_id": None, "step": "", "message": "", "error": "",
                "composed_url": "", "animatic_url": "", "quality_tier": "", "cancel_requested": False, "worker_backed": True}
    cp = dict(row.checkpoint or {})
    pl = dict(row.payload or {})
    jst = str(row.status or "idle")
    if jst in ("queued", "running"):
        ui_status = "running"
    elif jst == "completed":
        ui_status = "blocked" if str(cp.get("step") or "") == "blocked" else "done"
    elif jst == "cancelled":
        ui_status = "cancelled"
    else:
        ui_status = "failed"
    return {
        "job_id": row.id,
        "status": ui_status,
        "queue_status": jst,
        "step": str(cp.get("step") or ("queued" if jst == "queued" else "")),
        "message": str(cp.get("message") or ("已入队等待 Worker 领取…" if jst == "queued" else "")),
        "error": str(cp.get("error") or row.error_code or ""),
        "composed_url": str(cp.get("composed_url") or ""),
        "animatic_url": str(cp.get("animatic_url") or ""),
        "assets_snapshot": cp.get("assets_snapshot"),
        "quality_tier": str(pl.get("quality_tier") or cp.get("quality_tier") or ""),
        "pause_after_assets": bool(pl.get("pause_after_assets")),
        "pause_after_animatic": bool(pl.get("pause_after_animatic")),
        "cancel_requested": bool(pl.get("cancel_requested")),
        "updated_at": cp.get("updated_at") or (round(row.updated_at.timestamp(), 1) if row.updated_at else 0),
        "worker_backed": True,
    }


def _get_auto_produce_state(project_id: int, episode_no: int) -> dict:
    """从持久化 jobs 表读取本集最新自动制片任务状态（重启不丢失）。"""
    with Session() as s:
        row = s.scalars(select(jobs_db.Job).where(
            jobs_db.Job.project_id == str(int(project_id)),
            jobs_db.Job.episode_id == int(episode_no),
            jobs_db.Job.type == "auto_produce",
        ).order_by(jobs_db.Job.id.desc())).first()
        return _job_to_auto_produce_state(row)


def _update_auto_produce_job(job_id: int, status_override: str = "", lease_epoch: int = None, **kwargs):
    """写回持久化 Job.checkpoint 并执行 lease_epoch fencing 校验与租约续期（防脑裂重复扣费）。"""
    import time as _t
    if not job_id:
        return
    now_f = round(_t.time(), 1)
    with Session() as s:
        row = s.get(jobs_db.Job, int(job_id))
        if row is None:
            return
        if lease_epoch is not None and int(lease_epoch) > 0 and row.lease_epoch != int(lease_epoch):
            raise jobs_db.QueueError(
                "fencing 拒绝：job=%d 租约代际已变（本地=%d，DB=%d），停止旧执行防重复付费"
                % (int(job_id), int(lease_epoch), int(row.lease_epoch))
            )
        cp = dict(row.checkpoint or {})
        for k, v in kwargs.items():
            if v is not None:
                cp[k] = v
        cp["updated_at"] = now_f
        row.checkpoint = cp
        flag_modified(row, "checkpoint")
        if status_override:
            row.status = status_override
            if status_override in ("completed", "failed", "cancelled"):
                row.locked_until = None
        elif row.status == "running":
            row.locked_until = int(_t.time()) + _AUTO_PRODUCE_LEASE_SEC
        s.commit()


def _is_auto_produce_cancelled(project_id: int, episode_no: int, job_id: int = None) -> bool:
    with Session() as s:
        row = None
        if job_id:
            row = s.get(jobs_db.Job, int(job_id))
        if row is None:
            row = s.scalars(select(jobs_db.Job).where(
                jobs_db.Job.project_id == str(int(project_id)),
                jobs_db.Job.episode_id == int(episode_no),
                jobs_db.Job.type == "auto_produce",
            ).order_by(jobs_db.Job.id.desc())).first()
        if row is None:
            return False
        if row.status == "cancelled":
            return True
        return bool((row.payload or {}).get("cancel_requested"))


def execute_persisted_auto_produce(project_id: int, episode_no: int, job_id: int = None, lease_epoch: int = 0) -> dict:
    """持久化单集全自动制片执行器（供独立 worker 进程与本地内联队列共用；自动绑定项目/分集/工作流运行日志上下文）。"""
    with sup_call_logger.call_context(project_id=int(project_id), episode_id=int(episode_no), default_action="auto_produce", replace=True):
        return _execute_persisted_auto_produce_impl(project_id, episode_no, job_id=job_id, lease_epoch=lease_epoch)


def _execute_persisted_auto_produce_impl(project_id: int, episode_no: int, job_id: int = None, lease_epoch: int = 0) -> dict:
    """持久化单集全自动制片执行器实现：
    单集剧本/分镜 → 显式资产锚定（短事务逐项落盘）→ 7 项门禁 → 关键帧 → 配音 → 视频与自愈 → 4轨MP4合成与门禁。
    """
    import time as _t
    from film import acting as acting_mod, pipeline_tiers as pt_mod
    from film.jobs import worker as jobs_worker
    from film.jobs import workflow as wf_mod

    worker_deadline = _t.time() + 45 * 60.0  # 45 分钟总上限，绝不无限死锁

    # 读取本任务的 V3.0 画质流水线档位与 Gate 1 / Gate 2 停顿开关
    job_payload_init = {}
    if job_id:
        with Session() as _s_jp:
            _jr_init = _s_jp.get(jobs_db.Job, int(job_id))
            if _jr_init and isinstance(_jr_init.payload, dict):
                job_payload_init = dict(_jr_init.payload)
    pause_after_assets = bool(job_payload_init.get("pause_after_assets"))
    pause_after_animatic = bool(job_payload_init.get("pause_after_animatic"))

    # 预读项目策略并初始化四层工作流追踪器（Run → Stage → Item → Event）
    with Session() as s:
        p_cur = s.get(jobs_db.Project, project_id)
        audio_mode = acting_mod.normalize_audio_mode(((p_cur.source_meta or {}).get("audio_mode")) if p_cur else "")
        quality_tier = pt_mod.normalize_quality_tier(
            job_payload_init.get("quality_tier") or (((p_cur.source_meta or {}).get("quality_tier")) if p_cur else "")
        )
        tier_obj = pt_mod.get_quality_tier(quality_tier)
        tier_spec = _project_production_policy(
            p_cur,
            quality_tier=quality_tier,
            episode_no=episode_no,
            overrides=job_payload_init.get("production_policy"),
        )
        if str(tier_spec.get("video_coverage_mode") or "") == "hybrid_hero" and audio_mode == "first_frame_native":
            audio_mode = "tts_r2v"
        sc = s.scalars(select(jobs_db.Script).where(
            jobs_db.Script.project_id == project_id,
            jobs_db.Script.episode_id == episode_no,
        )).first()
        ep_shots_cur = s.scalars(select(jobs_db.Shot).where(
            jobs_db.Shot.project_id == project_id,
            jobs_db.Shot.episode_id == episode_no,
        )).all()
        is_real_sc = bool(sc and isinstance(sc.structure, dict) and sc.structure.get("real_llm"))
        has_paid_media = any(_shot_has_real_media(x) for x in ep_shots_cur)
        est_cny = 0.0
        try:
            est_ep = pt_mod.estimate_episode_cost(
                max(1, len(ep_shots_cur) or 20),
                tier_id=quality_tier,
                overrides=(p_cur.source_meta or {}).get("production_policy") if p_cur else None,
                episode_no=episode_no,
                total_episodes=int((p_cur.episodes if p_cur else 1) or 1),
            )
            est_cny = float(est_ep.get("estimated_cny") or 0.0)
        except Exception:  # noqa: BLE001
            est_cny = 0.0

    cov_mode = str(tier_spec.get("video_coverage_mode") or "hybrid_hero")
    run_kind = "gate1_assets" if pause_after_assets else ("gate2_animatic" if pause_after_animatic else "episode_produce")
    tracker = wf_mod.WorkflowTracker(
        Session,
        project_id=project_id,
        episode_id=episode_no,
        job_id=job_id,
        quality_tier=quality_tier,
        cov_mode=cov_mode,
        run_kind=run_kind,
        policy_snapshot=dict(tier_spec),
        estimated_cny=est_cny,
    )

    def _beat(step=None, message=None, error=None, composed_url=None):
        _update_auto_produce_job(
            job_id,
            lease_epoch=lease_epoch if lease_epoch else None,
            run_id=tracker.run_id,
            step=step,
            message=message,
            error=error,
            composed_url=composed_url,
        )

    def _abort_if_cancelled():
        if _is_auto_produce_cancelled(project_id, episode_no, job_id=job_id):
            tracker.finish_run("cancelled", message="已手动取消自动制片（已完成资产均保留）")
            _update_auto_produce_job(
                job_id,
                status_override="cancelled",
                lease_epoch=lease_epoch if lease_epoch else None,
                run_id=tracker.run_id,
                step="cancelled",
                message="已手动取消自动制片（已完成资产均保留）",
                error="",
            )
            raise jobs_worker.JobCancelled("cancelled")

    def _fail(step: str, message: str, error: str):
        stage_map = {
            "script": "script", "qc": "assets", "keyframes": "keyframes",
            "voice": "voice", "video": "video", "compose": "compose",
        }
        tracker.complete_stage(stage_map.get(step, step), status="failed", detail=error[:240])
        tracker.finish_run("failed", message=message, error=error[:280])
        _update_auto_produce_job(
            job_id,
            lease_epoch=lease_epoch if lease_epoch else None,
            run_id=tracker.run_id,
            step=step,
            message=message,
            error=error[:280],
        )
        raise jobs_worker.JobError("business", error[:64], error[:240])

    # 在整个执行周期内绑定 run_id + inflight_hook，自动捕获全部模型调用实时状态与耗时
    with sup_call_logger.call_context(
        project_id=int(project_id),
        episode_id=int(episode_no),
        run_id=tracker.run_id,
        stage_key="script",
        inflight_hook=tracker.inflight_hook,
        default_action="auto_produce",
        replace=True,
    ):
        try:
            return _run_auto_produce_stages(
                project_id=project_id,
                episode_no=episode_no,
                job_id=job_id,
                lease_epoch=lease_epoch,
                worker_deadline=worker_deadline,
                pause_after_assets=pause_after_assets,
                pause_after_animatic=pause_after_animatic,
                audio_mode=audio_mode,
                quality_tier=quality_tier,
                tier_obj=tier_obj,
                tier_spec=tier_spec,
                cov_mode=cov_mode,
                sc=sc,
                ep_shots_cur=ep_shots_cur,
                is_real_sc=is_real_sc,
                has_paid_media=has_paid_media,
                tracker=tracker,
                _beat=_beat,
                _abort_if_cancelled=_abort_if_cancelled,
                _fail=_fail,
            )
        except jobs_worker.JobCancelled:
            raise
        except jobs_worker.JobError:
            raise
        except Exception as _unhandled:  # noqa: BLE001
            tracker.finish_run("failed", message="自动制片异常中断", error=str(_unhandled)[:280])
            raise


def _run_auto_produce_stages(
    *,
    project_id: int,
    episode_no: int,
    job_id: int,
    lease_epoch: int,
    worker_deadline: float,
    pause_after_assets: bool,
    pause_after_animatic: bool,
    audio_mode: str,
    quality_tier: str,
    tier_obj: dict,
    tier_spec: dict,
    cov_mode: str,
    sc,
    ep_shots_cur: list,
    is_real_sc: bool,
    has_paid_media: bool,
    tracker,
    _beat,
    _abort_if_cancelled,
    _fail,
) -> dict:
    import time as _t
    from film import pipeline_tiers as pt_mod

    # 1) 单集剧本与连续分镜（严禁调全季 run_project(reset_shots=True) 误删第 2..N 集付费媒体！）
    _abort_if_cancelled()
    _beat(step="script", message="正在检查/生成 AI 剧本与连续分镜…", error="")
    if ((sc is None) or (not is_real_sc) or not ep_shots_cur) and not has_paid_media:
        tracker.start_stage("script", total_items=1, detail="正在精写第 %d 集 AI 剧本与拆解连续分镜…" % episode_no)
        with sup_call_logger.call_context(stage_key="script"):
            rw = rewrite_episode_script(project_id, {"episode": episode_no, "sync_shots": True, "use_director_llm": True})
        if not rw.get("real"):
            _fail("script", "剧本生成未命中真实大模型", "当前未配置有效文本大模型或模型返回异常，已阻断后续付费生图/视频")
        tracker.complete_stage("script", status="completed", done_items=1, total_items=1, detail="AI 剧本精写完成")
        tracker.complete_stage("storyboard", status="completed", done_items=1, total_items=1, detail="连续分镜已同步拆解")
    else:
        tracker.complete_stage("script", status="skipped", done_items=0, skipped_items=1, total_items=1, detail="复用既有精写剧本")
        tracker.complete_stage("storyboard", status="skipped", done_items=0, skipped_items=1, total_items=1, detail="复用既有连续分镜（%d 镜）" % len(ep_shots_cur))

    _abort_if_cancelled()

    # 2) 显式一等阶段「3. 资产锚定」：音色选角 + 角色定妆 + 场景母图 + 核心道具/生物 + 3 秒试音
    with sup_call_logger.call_context(stage_key="assets"):
        _beat(step="casting", message="正在分配差异化音色并梳理待锁定资产清单…")
        auto_cast_project_voices(project_id, {"preserve_existing": True})
        with Session() as s:
            shots_ep = s.scalars(select(jobs_db.Shot).where(
                jobs_db.Shot.project_id == project_id,
                jobs_db.Shot.episode_id == episode_no,
            ).order_by(jobs_db.Shot.shot_no)).all()
            used_names = set()
            for sh in shots_ep:
                for cn in (sh.characters or []):
                    used_names.add(cn)
            chars = s.scalars(select(jobs_db.Character).where(
                jobs_db.Character.project_id == project_id)).all()
            missing_char_ids = [
                (c.id, c.name) for c in chars
                if (not used_names or c.name in used_names)
                and not media_cache.is_media_url(((c.source_meta or {}).get("portrait_url") or ""))
            ]
            p_meta_snap = dict((s.get(jobs_db.Project, project_id).source_meta or {}) if s.get(jobs_db.Project, project_id) else {})
            locs_snap = [x for x in (p_meta_snap.get("locations") or []) if isinstance(x, dict)]
            props_snap = [x for x in (p_meta_snap.get("props") or []) if isinstance(x, dict)]
            missing_locs_est = sum(1 for l in locs_snap if not media_cache.is_media_url(l.get("image_key")))
            missing_props_est = sum(1 for pr in props_snap if not media_cache.is_media_url(pr.get("image_key"))) if props_snap else 1
            missing_kf_est = sum(1 for sh in shots_ep if not media_cache.is_media_url(sh.image_key))
            missing_dlg_est = sum(
                1 for sh in shots_ep
                if (sh.dialogue or "").strip() and not media_cache.is_media_url(((sh.continuity or {}).get("voice_url") or ""))
            )
            est_vid_cnt = 0 if cov_mode == "none_animatic" else (
                max(1, int(round(len(shots_ep) * float(tier_spec.get("hybrid_video_ratio") or 0.3))))
                if cov_mode == "hybrid_hero" else len(shots_ep)
            )

        assets_total = max(1, len(missing_char_ids) + missing_locs_est + missing_props_est)
        assets_done = 0
        assets_lock = threading.Lock()
        tracker.update_plan_counts({
            "script": 0,
            "storyboard": 0,
            "assets": assets_total,
            "keyframes": missing_kf_est,
            "voice": missing_dlg_est,
            "video": est_vid_cnt,
            "compose": 1,
        })
        tracker.start_stage(
            "assets",
            total_items=assets_total,
            detail="三路并发锁定：角色 %d / 场景 %d / 道具 %d" % (len(missing_char_ids), missing_locs_est, missing_props_est),
        )

        def _bump_assets_done():
            nonlocal assets_done
            with assets_lock:
                assets_done += 1
                return assets_done

        def _task_characters():
            for cid, cname in missing_char_ids:
                _abort_if_cancelled()
                msg_c = "正在生成角色「%s」正面中性定妆照…" % cname
                _beat(step="casting", message=msg_c)
                tracker.upsert_item("assets", "char_%d" % cid, item_type="character_portrait", label="角色「%s」定妆" % cname, status="running")
                with sup_call_logger.call_context(label="角色「%s」定妆照" % cname):
                    res_cp = gen_character_portrait(project_id, cid, {"view": "front_neutral", "quality_tier": quality_tier})
                dn = _bump_assets_done()
                tracker.upsert_item("assets", "char_%d" % cid, status="completed", artifact_url=(res_cp or {}).get("portrait_url") or "")
                tracker.advance_stage_progress(
                    "assets", done_items=dn, total_items=max(assets_total, dn),
                    detail="角色「%s」定妆已完成（资产 %d/%d）" % (cname, dn, max(assets_total, dn)),
                    event_message="完成角色「%s」正面中性定妆照" % cname,
                    severity="ok",
                )
            # V4.5 前置重投母图：commercial_hybrid 与 hd_flagship 对前 ≤2 位主角补齐全身装束立绘
            if quality_tier in ("commercial_hybrid", "hd_flagship"):
                with Session() as s_lc:
                    _lead_chars = s_lc.scalars(select(jobs_db.Character).where(
                        jobs_db.Character.project_id == project_id).order_by(jobs_db.Character.id)).all()
                    _lead_todo = [
                        (c.id, c.name) for c in _lead_chars
                        if (not used_names or c.name in used_names)
                        and media_cache.is_media_url(((c.source_meta or {}).get("portrait_url") or ""))
                        and not media_cache.is_media_url((((c.source_meta or {}).get("anchor_pack") or {}).get("full_body") or ""))
                    ][:2]
                for lcid, lcname in _lead_todo:
                    _abort_if_cancelled()
                    _beat(step="casting", message="正在生成主角「%s」全身装束定妆立绘…" % lcname)
                    tracker.upsert_item("assets", "char_fb_%d" % lcid, item_type="character_full_body", label="主角「%s」全身立绘" % lcname, status="running")
                    try:
                        with sup_call_logger.call_context(label="主角「%s」全身立绘" % lcname):
                            gen_character_portrait(project_id, lcid, {"view": "full_body", "quality_tier": quality_tier})
                        dn = _bump_assets_done()
                        tracker.upsert_item("assets", "char_fb_%d" % lcid, status="completed")
                        tracker.advance_stage_progress(
                            "assets", done_items=dn, total_items=max(assets_total, dn),
                            detail="主角「%s」全身立绘完成（资产 %d/%d）" % (lcname, dn, max(assets_total, dn)),
                            event_message="完成主角「%s」全身装束立绘" % lcname,
                            severity="ok",
                        )
                    except Exception as _fb_e:  # noqa: BLE001
                        tracker.upsert_item("assets", "char_fb_%d" % lcid, status="failed", error_message=str(_fb_e)[:200])

        def _on_loc_progress(ev: dict):
            ph = ev.get("phase")
            lname = ev.get("name") or ev.get("location_id") or "场景"
            lkey = "loc_%s" % (ev.get("location_id") or ev.get("idx") or "1")
            if ph == "location_start":
                msg = "正在绘制场景定景图 %d/%d「%s」…" % (ev.get("idx", 1), ev.get("total", 1), lname)
                _beat(step="locations", message=msg)
                tracker.upsert_item("assets", lkey, item_type="location_anchor", label="场景「%s」" % lname, status="running", active_model=ev.get("model") or "")
                tracker.advance_stage_progress("assets", detail=msg)
            elif ph == "location_vlm_retry":
                msg = ev.get("message") or ("场景「%s」触发定景质检重绘…" % lname)
                _beat(step="locations", message=msg)
                tracker.emit_event("vlm_retry", msg, stage_key="assets", severity="warn")
            elif ph == "location_done":
                dn = _bump_assets_done()
                msg = "场景「%s」定景图已锁定（%d/%d）" % (lname, ev.get("idx", 1), ev.get("total", 1))
                _beat(step="locations", message=msg)
                tracker.upsert_item("assets", lkey, status="completed", artifact_url=ev.get("artifact_url") or "")
                tracker.advance_stage_progress(
                    "assets", done_items=dn, total_items=max(assets_total, dn),
                    detail=msg, event_message=msg, severity="ok",
                )

        def _task_locations():
            try:
                generate_location_anchors(project_id, {
                    "quality_tier": quality_tier,
                    "generate_reverse": (quality_tier in ("commercial_hybrid", "hd_flagship")),
                    "_on_progress": _on_loc_progress,
                    "_cancel_check": _abort_if_cancelled,
                })
            except HTTPException as _loc_he:
                if _loc_he.status_code != 422:
                    raise

        def _on_prop_progress(ev: dict):
            ph = ev.get("phase")
            pname = ev.get("name") or ev.get("prop_id") or "道具"
            pkey = "prop_%s" % (ev.get("prop_id") or ev.get("idx") or "1")
            if ph == "extract_skipped":
                msg = ev.get("message") or "复用剧本阶段已提取的核心道具/生物清单"
                _beat(step="props", message=msg)
                tracker.emit_event("asset_reused", msg, stage_key="assets", severity="ok")
            elif ph == "extract_start":
                msg = ev.get("message") or "正在提取核心道具/生物资产清单…"
                _beat(step="props", message=msg)
                tracker.advance_stage_progress("assets", detail=msg)
            elif ph == "prop_start":
                msg = "正在绘制核心道具/生物 %d/%d「%s」…" % (ev.get("idx", 1), ev.get("total", 1), pname)
                _beat(step="props", message=msg)
                tracker.upsert_item("assets", pkey, item_type="prop_anchor", label="道具「%s」" % pname, status="running", active_model=ev.get("model") or "")
                tracker.advance_stage_progress("assets", detail=msg)
            elif ph == "prop_vlm_retry":
                msg = ev.get("message") or ("道具「%s」触发 VLM 质检重绘…" % pname)
                _beat(step="props", message=msg)
                tracker.emit_event("vlm_retry", msg, stage_key="assets", severity="warn")
            elif ph == "prop_skipped":
                tracker.upsert_item("assets", pkey, item_type="prop_anchor", label="道具「%s」" % pname, status="skipped", artifact_url=ev.get("artifact_url") or "")
            elif ph == "prop_done":
                dn = _bump_assets_done()
                msg = "道具/生物「%s」锚点已锁定（%d/%d）" % (pname, ev.get("idx", 1), ev.get("total", 1))
                _beat(step="props", message=msg)
                tracker.upsert_item("assets", pkey, status="completed", artifact_url=ev.get("artifact_url") or "")
                tracker.advance_stage_progress(
                    "assets", done_items=dn, total_items=max(assets_total, dn),
                    detail=msg, event_message=msg, severity="ok",
                )

        def _task_props():
            for _pr_att in range(2):
                try:
                    generate_prop_anchors(project_id, {
                        "quality_tier": quality_tier,
                        "_on_progress": _on_prop_progress,
                        "_cancel_check": _abort_if_cancelled,
                    })
                    return
                except jobs_worker.JobCancelled:
                    raise
                except Exception as _pr_e:  # noqa: BLE001
                    if _pr_att == 0:
                        tracker.emit_event("prop_anchor_retry", "核心道具锚点遇瞬态异常，冷却 4s 后重试（防缺失核心道具参考图）：%s" % str(_pr_e)[:120], stage_key="assets", severity="warn")
                        _t.sleep(4.0)
                        _abort_if_cancelled()
                        continue
                    tracker.emit_event("prop_anchor_warn", "核心道具锚点重试后仍异常（已容错继续）：%s" % str(_pr_e)[:140], stage_key="assets", severity="warn")

        # Phase 2 受控并发：角色定妆 + 场景母图 + 道具锚点三路并行（contextvars 透传 run_id/inflight_hook，Project.source_meta 写锁防丢键）
        import contextvars as _cv_a
        from concurrent.futures import ThreadPoolExecutor as _TPE_a
        _beat(step="casting", message="正在并行锁定角色定妆、场景母图与核心道具锚点…")
        with _TPE_a(max_workers=3) as _pool_a:
            _futs_a = [
                _pool_a.submit(_cv_a.copy_context().run, _task_characters),
                _pool_a.submit(_cv_a.copy_context().run, _task_locations),
                _pool_a.submit(_cv_a.copy_context().run, _task_props),
            ]
            for _fa in _futs_a:
                _fa.result()

        # 2.6) V3.0 Gate 1 角色 3 秒试音卡：为出场核心角色自动生成 3 秒音色试听样本（仅 1 次短 TTS）
        with Session() as s:
            _chars_vs = s.scalars(select(jobs_db.Character).where(
                jobs_db.Character.project_id == project_id)).all()
            _missing_vs = [
                (c.id, c.name) for c in _chars_vs
                if (not used_names or c.name in used_names)
                and not ((c.source_meta or {}).get("voice_sample_url") or "")
            ]
        for cid_vs, cname_vs in _missing_vs[:6]:
            _abort_if_cancelled()
            _beat(step="casting", message="正在生成角色「%s」3 秒声线试听样本…" % cname_vs)
            try:
                with sup_call_logger.call_context(label="角色「%s」3秒试音" % cname_vs):
                    gen_character_voice_sample(project_id, cid_vs, {})
            except Exception:  # noqa: BLE001
                pass

        tracker.complete_stage(
            "assets",
            status="completed",
            done_items=max(assets_done, 1) if assets_done else 0,
            skipped_items=(0 if assets_done else 1),
            total_items=max(assets_total, assets_done, 1),
            detail="角色定妆、场景母图、核心道具与试音锚点已就绪",
        )

    # 2.8) V3.0 Gate 1 四资产审核卡点（HITL）：仅花 5% 成本先出角色定妆 + 3 秒试音 + 场景母图 + 核心生物道具，确认无误再放行
    if pause_after_assets:
        with Session() as s:
            _p_pa = s.get(jobs_db.Project, project_id)
            _ch_pa = s.scalars(select(jobs_db.Character).where(jobs_db.Character.project_id == project_id)).all()
            assets_snap = {
                "characters": [
                    {"id": c.id, "name": c.name, "voice_key": c.voice_key,
                     "portrait_url": ((c.source_meta or {}).get("portrait_url") or ""),
                     "voice_sample_url": ((c.source_meta or {}).get("voice_sample_url") or ""),
                     "voice_sample_text": ((c.source_meta or {}).get("voice_sample_text") or ""),
                     "appeal_score": (((c.source_meta or {}).get("appeal_qc") or {}).get("score"))}
                    for c in _ch_pa
                ],
                "locations": [
                    {"location_id": l.get("location_id"), "name": l.get("name"), "image_key": l.get("image_key")}
                    for l in (((_p_pa.source_meta or {}).get("locations") or []) if _p_pa else []) if isinstance(l, dict)
                ],
                "props": [
                    {"prop_id": pr.get("prop_id"), "name": pr.get("name"), "image_key": pr.get("image_key")}
                    for pr in (((_p_pa.source_meta or {}).get("props") or []) if _p_pa else []) if isinstance(pr, dict)
                ],
            }
        review_cp = {
            "step": "assets_review",
            "run_id": tracker.run_id,
            "quality_tier": quality_tier,
            "message": "Gate 1 四资产包已就绪（角色 %d 含 3s 试音 / 场景 %d / 核心生物道具 %d），确认形象与声线后放行"
                       % (len(assets_snap["characters"]), len(assets_snap["locations"]), len(assets_snap["props"])),
            "assets_snapshot": assets_snap,
            "composed_url": "",
            "error": "",
            "updated_at": round(_t.time(), 1),
        }
        tracker.finish_run("waiting_human", message=review_cp["message"])
        _update_auto_produce_job(job_id, lease_epoch=lease_epoch if lease_epoch else None, **review_cp)
        return review_cp

    # 3) 连续性 7 项严格门禁自检（strict=True，真实付费前严拦截）
    qc = get_preflight_qc(project_id, episode=episode_no, strict=True)
    if not qc.get("ok") and qc.get("blockers"):
        msg = "；".join(str(b.get("detail") or b.get("message") or b) for b in qc["blockers"][:2])
        _fail("qc", "门禁拦截", msg[:240])

    # 3.5) V4.5 前置混动分镜标定（在关键帧生成前确定每镜 render_mode，省去动态漫镜的无谓 last_frame 尾帧生图费！）
    with Session() as s:
        pre_shots = s.scalars(select(jobs_db.Shot).where(
            jobs_db.Shot.project_id == project_id,
            jobs_db.Shot.episode_id == episode_no,
        ).order_by(jobs_db.Shot.shot_no)).all()
        if pre_shots:
            pre_plan = pt_mod.select_hybrid_video_shots(
                [{"shot_no": sh.shot_no, "size": sh.size, "angle": sh.angle, "move": sh.move,
                  "dialogue": sh.dialogue or "", "prompt": sh.prompt or "", "continuity": sh.continuity or {}}
                 for sh in pre_shots],
                policy=tier_spec,
            )
            for sh in pre_shots:
                cont = dict(sh.continuity or {})
                vst = cont.get("video_status") or ""
                vurl = cont.get("video_url") or ""
                if sh.shot_no in pre_plan["video_shot_nos"] or (vst == "已完成" and media_cache.is_media_url(vurl)):
                    cont["render_mode"] = "i2v"
                else:
                    cont["render_mode"] = "animatic_hybrid"
                cont["hybrid_plan_reason"] = pre_plan["reasons"].get(sh.shot_no) or ""
                sh.continuity = cont
                flag_modified(sh, "continuity")
            s.commit()

    # 4 & 5) Phase 2 关键帧（整集跨场 3 路并发）与情感配音（独立 3 路 TTS 池）流水线并行！
    with Session() as s:
        _all_ep_rows = s.scalars(select(jobs_db.Shot).where(
            jobs_db.Shot.project_id == project_id,
            jobs_db.Shot.episode_id == episode_no,
        ).order_by(jobs_db.Shot.shot_no)).all()
        total_kf_all = len(_all_ep_rows)
        todo_kf = [sh.id for sh in _all_ep_rows if not media_cache.is_media_url(sh.image_key)]
        already_kf = total_kf_all - len(todo_kf)
        total_dlg_all = sum(1 for sh in _all_ep_rows if (sh.dialogue or "").strip())
        todo_tts = [
            (sh.id, sh.shot_no) for sh in _all_ep_rows
            if (sh.dialogue or "").strip()
            and not media_cache.is_media_url(((sh.continuity or {}).get("voice_url") or ""))
        ]
    already_tts = max(0, total_dlg_all - len(todo_tts))
    need_ep_tts = (
        audio_mode in ("first_frame_tts", "tts_r2v")
        or str(tier_spec.get("video_coverage_mode") or "") in ("hybrid_hero", "none_animatic")
        or bool(tier_spec.get("skip_video_generation"))
        or pause_after_animatic
    )

    kf_failed = []
    tts_failed = []

    def _run_keyframes_stage():
        if not todo_kf:
            tracker.complete_stage(
                "keyframes", status="skipped",
                done_items=0, skipped_items=total_kf_all, total_items=total_kf_all,
                detail="复用既有 %d 镜关键帧" % total_kf_all,
            )
            return
        tracker.start_stage(
            "keyframes",
            total_items=total_kf_all,
            skipped_items=already_kf,
            detail="跨场并发绘制 %d 镜关键帧（已复用 %d 镜）" % (len(todo_kf), already_kf),
        )
        kf_done_now = [0]
        kf_lock = threading.Lock()
        with sup_call_logger.call_context(stage_key="keyframes"):
            def _on_kf_progress(ev: dict):
                ph = ev.get("phase")
                sno = ev.get("shot_no") or 0
                ikey = "shot_%d" % sno
                if ph == "shot_start":
                    with kf_lock:
                        cur_n = already_kf + kf_done_now[0] + 1
                    msg = "跨场并发绘制镜 %d 关键帧（进度 %d/%d · %s）…" % (
                        sno, min(total_kf_all, cur_n), total_kf_all, tier_obj["label"]
                    )
                    _beat(step="keyframes", message=msg)
                    tracker.upsert_item("keyframes", ikey, item_type="keyframe", label="镜 %d 关键帧" % sno, status="running", active_model=ev.get("model") or "")
                    tracker.advance_stage_progress("keyframes", done_items=kf_done_now[0], total_items=total_kf_all, skipped_items=already_kf, detail=msg)
                elif ph == "shot_vlm_retry":
                    msg = ev.get("message") or ("镜 %d 触发视觉审片返工重绘…" % sno)
                    _beat(step="keyframes", message=msg)
                    tracker.emit_event("vlm_retry", msg, stage_key="keyframes", severity="warn")
                elif ph == "shot_done":
                    with kf_lock:
                        kf_done_now[0] += 1
                        dn_now = kf_done_now[0]
                    msg = "镜 %d 关键帧已完成（%d/%d）" % (sno, already_kf + dn_now, total_kf_all)
                    _beat(step="keyframes", message=msg)
                    tracker.upsert_item("keyframes", ikey, status="completed", artifact_url=ev.get("artifact_url") or "")
                    tracker.advance_stage_progress(
                        "keyframes", done_items=dn_now, total_items=total_kf_all, skipped_items=already_kf,
                        detail=msg, event_message=msg, severity="ok",
                    )
                elif ph == "shot_failed":
                    err_s = str(ev.get("error") or "关键帧失败")[:160]
                    tracker.upsert_item("keyframes", ikey, status="failed", error_message=err_s)
                    tracker.emit_event("shot_failed", "镜 %d 关键帧生成失败：%s" % (sno, err_s), stage_key="keyframes", severity="warn")

            _abort_if_cancelled()
            _beat(step="keyframes", message="正在跨场并发生成 %d 镜关键帧（%s · 3 路并发）…" % (len(todo_kf), tier_obj["label"]))
            kf_body = {
                "shot_ids": list(todo_kf),
                "episode": episode_no,
                "quality_tier": quality_tier,
                "best_of_n": int(tier_spec.get("keyframe_best_of_n") or 1),
                "enable_vlm_gate": bool(tier_spec.get("run_vlm_qc", True)),
                "max_workers": 3,
                "_on_progress": _on_kf_progress,
                "_cancel_check": _abort_if_cancelled,
            }
            res_kf = batch_shots(project_id, kf_body)
            if res_kf.get("failed"):
                retry_ids = [f["shot_id"] for f in res_kf["failed"] if f.get("shot_id")]
                if retry_ids:
                    _t.sleep(2.0)
                    kf_body_r = dict(kf_body, shot_ids=retry_ids, best_of_n=1, max_workers=2)
                    res_kf2 = batch_shots(project_id, kf_body_r)
                    if res_kf2.get("failed"):
                        kf_failed.extend(res_kf2["failed"])
        if not kf_failed:
            tracker.complete_stage(
                "keyframes", status="completed",
                done_items=kf_done_now[0], skipped_items=already_kf, total_items=total_kf_all,
                detail="全部 %d 镜关键帧已就绪" % total_kf_all,
            )

    def _run_voice_stage():
        if not need_ep_tts:
            tracker.complete_stage("voice", status="skipped", detail="原生音画模式，跳过独立配音阶段")
            return
        if not todo_tts:
            tracker.complete_stage("voice", status="skipped", done_items=0, skipped_items=total_dlg_all, total_items=total_dlg_all, detail="复用既有配音（%d 句）" % total_dlg_all)
            return
        tracker.start_stage(
            "voice", total_items=total_dlg_all, skipped_items=already_tts,
            detail="并发合成 %d 句台词配音（已复用 %d 句）" % (len(todo_tts), already_tts),
        )
        tts_done = [0]
        tts_lock = threading.Lock()
        with sup_call_logger.call_context(stage_key="voice"):
            def _do_one_tts(pair):
                sid, sno = pair
                _abort_if_cancelled()
                tracker.upsert_item("voice", "voice_%d" % sno, item_type="tts", label="镜 %d 台词配音" % sno, status="running")
                ok_t = False
                for _att in range(2):
                    try:
                        with sup_call_logger.call_context(shot_id=sid, label="镜 %d 配音" % sno):
                            gen_shot_voice(sid, {})
                        ok_t = True
                        break
                    except Exception:  # noqa: BLE001
                        _t.sleep(1.2)
                if not ok_t:
                    with tts_lock:
                        tts_failed.append(sno)
                    tracker.upsert_item("voice", "voice_%d" % sno, status="failed", error_message="配音重试失败")
                else:
                    with tts_lock:
                        tts_done[0] += 1
                        cur_v = tts_done[0]
                    tracker.upsert_item("voice", "voice_%d" % sno, status="completed")
                    tracker.advance_stage_progress(
                        "voice", done_items=cur_v, total_items=total_dlg_all, skipped_items=already_tts,
                        detail="已完成 %d/%d 句配音（镜 %d）" % (already_tts + cur_v, total_dlg_all, sno),
                    )

            import contextvars as _cv_v
            from concurrent.futures import ThreadPoolExecutor as _TPE_v
            with _TPE_v(max_workers=min(3, max(1, len(todo_tts)))) as _pool_v:
                _vfuts = [_pool_v.submit(_cv_v.copy_context().run, _do_one_tts, pair) for pair in todo_tts]
                for _vf in _vfuts:
                    _vf.result()
        if not tts_failed:
            tracker.complete_stage("voice", status="completed", done_items=len(todo_tts), skipped_items=already_tts, total_items=total_dlg_all, detail="全部 %d 句台词配音已就绪" % total_dlg_all)

    # 关键帧与台词配音无前后依赖，满足条件时直接双阶段并行重叠执行
    if todo_kf and need_ep_tts and todo_tts:
        import contextvars as _cv_kv
        from concurrent.futures import ThreadPoolExecutor as _TPE_kv
        tracker.emit_event("pipeline_overlap", "启动关键帧（%d镜）与台词配音（%d句）双阶段并行流水线" % (len(todo_kf), len(todo_tts)), stage_key="keyframes", severity="info")
        with _TPE_kv(max_workers=2) as _pool_kv:
            _f_kf = _pool_kv.submit(_cv_kv.copy_context().run, _run_keyframes_stage)
            _f_vo = _pool_kv.submit(_cv_kv.copy_context().run, _run_voice_stage)
            _f_kf.result()
            _f_vo.result()
    else:
        _run_keyframes_stage()
        _run_voice_stage()

    if kf_failed:
        f_nos = "、".join("镜%s" % x.get("shot_no") for x in kf_failed[:5])
        _fail("keyframes", "关键帧生成存在失败镜", "以下镜头关键帧重试仍失败（已阻断进入视频阶段）：%s" % f_nos)
    if tts_failed:
        _fail("voice", "情感配音存在失败镜", "以下镜头配音重试仍失败：镜 %s" % "、".join(str(x) for x in tts_failed[:6]))

    # 5.5) V3.0 Gate 2 零视频费动态漫预演 / animatic_preview 终态（0 视频大模型费用，审完故事、声画与字幕后再放行烧视频！）
    if bool(tier_spec.get("skip_video_generation")) or pause_after_animatic:
        _abort_if_cancelled()
        tracker.complete_stage("video", status="skipped", detail="零视频费动态漫档，跳过云端视频渲染（¥0）")
        tracker.start_stage("compose", total_items=1, detail="正在合成 1080P 动态漫成片与字幕轨…")
        _beat(step="animatic", message="正在合成零视频费动态漫预演（1080P 关键帧推拉 + 真实配音 + 字级字幕）…")
        with sup_call_logger.call_context(stage_key="compose"):
            anim_res = compose_episode_animatic(project_id, episode_no, {
                "quality_tier": quality_tier,
                "ensure_voices": False,
            })
        anim_url = anim_res.get("url") or ""
        anim_dur = anim_res.get("duration_sec") or anim_res.get("estimated_duration_sec") or 0
        if bool(tier_spec.get("skip_video_generation")):
            done_anim = {
                "step": "done",
                "run_id": tracker.run_id,
                "quality_tier": quality_tier,
                "message": "第 %d 集零视频费动态漫已完工（%s 秒 · 消耗 0 视频模型 Token）" % (episode_no, anim_dur),
                "composed_url": anim_url,
                "animatic_url": anim_url,
                "produced_keys": [anim_url or ("episode_%d_animatic.mp4" % episode_no)],
                "video_tokens_used": 0,
                "error": "",
                "updated_at": round(_t.time(), 1),
            }
            tracker.complete_stage("compose", status="completed", done_items=1, total_items=1, detail="动态漫成片已合成（%s 秒）" % anim_dur)
            tracker.finish_run("completed", message=done_anim["message"])
            _update_auto_produce_job(job_id, lease_epoch=lease_epoch if lease_epoch else None, **done_anim)
            return done_anim
        review_anim = {
            "step": "animatic_review",
            "run_id": tracker.run_id,
            "quality_tier": quality_tier,
            "message": "Gate 2 零视频费动态漫预演已就绪（%s 秒 · 0 视频费用），请预览节奏、配音与字幕，满意后放行视频渲染" % anim_dur,
            "composed_url": anim_url,
            "animatic_url": anim_url,
            "video_tokens_used": 0,
            "error": "",
            "updated_at": round(_t.time(), 1),
        }
        tracker.complete_stage("compose", status="completed", done_items=1, total_items=1, detail="动态漫预演已就绪（%s 秒）" % anim_dur)
        tracker.finish_run("waiting_human", message=review_anim["message"])
        _update_auto_produce_job(job_id, lease_epoch=lease_epoch if lease_epoch else None, **review_anim)
        return review_anim

    # 6) 整集视频渲染（支持 V4.5 商业混动爆点精选：仅对选中爆点镜调云端 I2V，其余镜头 0 视频费走 1080P 精修动态漫！）
    with Session() as s:
        all_ep_shots = s.scalars(select(jobs_db.Shot).where(
            jobs_db.Shot.project_id == project_id,
            jobs_db.Shot.episode_id == episode_no,
        ).order_by(jobs_db.Shot.shot_no)).all()
        hybrid_plan = pt_mod.select_hybrid_video_shots(
            [
                {
                    "shot_no": sh.shot_no, "size": sh.size, "angle": sh.angle, "move": sh.move,
                    "dialogue": sh.dialogue or "", "prompt": sh.prompt or "",
                    "continuity": sh.continuity or {},
                }
                for sh in all_ep_shots
            ],
            policy=tier_spec,
        )
        target_vid_nos = hybrid_plan["video_shot_nos"]
        pending_vid = []   # list of (sid, sno)
        running_vid = []   # list of (sid, sno)
        submitted_at = {}
        for sh in all_ep_shots:
            cont = dict(sh.continuity or {})
            vst = cont.get("video_status") or ""
            vurl = cont.get("video_url") or ""
            if sh.shot_no not in target_vid_nos:
                if not (vst == "已完成" and (media_cache.is_media_url(vurl) or media_cache.is_remote_url(vurl))):
                    cont["render_mode"] = "animatic_hybrid"
                    cont["hybrid_plan_reason"] = hybrid_plan["reasons"].get(sh.shot_no) or "1080P 精修关键帧动态漫"
                    sh.continuity = cont
                    flag_modified(sh, "continuity")
                continue
            cont["render_mode"] = "i2v"
            cont["hybrid_plan_reason"] = hybrid_plan["reasons"].get(sh.shot_no) or "爆点镜真视频"
            sh.continuity = cont
            flag_modified(sh, "continuity")
            if vst == "已完成" and (media_cache.is_media_url(vurl) or media_cache.is_remote_url(vurl)):
                continue
            if vst == "生成中" and cont.get("video_task_id"):
                running_vid.append((sh.id, sh.shot_no))
                submitted_at[sh.id] = float(cont.get("video_submitted_at") or _t.time())
            else:
                pending_vid.append((sh.id, sh.shot_no))
        s.commit()

    total_v = max(1, len(target_vid_nos)) if target_vid_nos else 0
    already_vid_done = max(0, total_v - len(pending_vid) - len(running_vid))
    if pending_vid or running_vid:
        tracker.start_stage(
            "video",
            total_items=total_v,
            skipped_items=already_vid_done,
            detail="待渲染 %d 镜云端视频（已复用 %d 镜）" % (len(pending_vid) + len(running_vid), already_vid_done),
        )
    else:
        tracker.complete_stage("video", status="skipped", skipped_items=total_v, total_items=total_v, detail="云端视频镜已全部就绪（%d 镜）" % total_v)
    retries = {}
    fallback_primary = {}
    face_healed = set()
    err_streak = {}
    perm_failed = []
    cooldown_until = 0.0
    rate_limit_streak = 0
    from film.jobs import rate_limit as _rl_mod
    _vid_cfg_eff = resolve_hook("_project_model_config", _project_model_config)(project_id).get("video") or {}
    _primary_vid_pid = _vid_cfg_eff.get("profile_id")
    _vid_vendor = sup_call_logger.detect_vendor(_vid_cfg_eff.get("api_url"), _vid_cfg_eff.get("model"), "video")

    def _is_rl_err(exc_obj):
        msg_l = str(exc_obj).lower()
        if any(k in msg_l for k in ("402", "余额不足", "balance not enough", "insufficient", "1102")):
            return False
        return ("429" in msg_l) or ("throttl" in msg_l) or ("rate limit" in msg_l) or ("too many requests" in msg_l)

    while pending_vid or running_vid:
        _abort_if_cancelled()
        now_loop = _t.time()
        if now_loop > worker_deadline:
            for sid, sno in pending_vid:
                perm_failed.append((sno, "整集渲染超过 45 分钟上限"))
            for sid, sno in running_vid:
                perm_failed.append((sno, "整集渲染超过 45 分钟上限"))
            break

        # 融合跨任务共享供应商冷却窗（provider_quotas），避免多集同时撞 429
        shared_rem = _rl_mod.get_cooldown_remaining(Session, _vid_vendor, "video", now_ts=now_loop)
        if shared_rem > 0:
            cooldown_until = max(cooldown_until, now_loop + shared_rem)

        # 429 限流冷却窗内暂停新派发，避免热循环刷爆接口且不消耗业务重试次数
        while pending_vid and len(running_vid) < 4 and _t.time() >= cooldown_until:
            sid, sno = pending_vid.pop(0)
            try:
                _gen_body = {
                    "audio_mode": audio_mode,
                    "quality_tier": quality_tier,
                    "resolution": str(tier_spec.get("video_gen_resolution") or "720P"),
                    "tight_duration": True,
                    "force_primary_video": (not bool(tier_spec.get("use_multi_model_video", True))),
                }
                if sid in fallback_primary:
                    _gen_body["fallback_to_primary"] = True
                    _gen_body["fallback_reason"] = fallback_primary[sid]
                res_v = gen_shot_video(sid, _gen_body)
                rate_limit_streak = 0
                _rl_mod.clear_rate_limit(Session, _vid_vendor, "video")
                if res_v.get("status") == "生成中":
                    running_vid.append((sid, sno))
                    submitted_at[sid] = _t.time()
                    tracker.upsert_item("video", "video_%d" % sno, item_type="video", label="镜 %d 云端视频" % sno, status="running", active_model=res_v.get("model") or "")
            except Exception as _ve:  # noqa: BLE001
                if _is_rl_err(_ve):
                    rate_limit_streak = min(rate_limit_streak + 1, 4)
                    rl_info = _rl_mod.record_rate_limit(Session, _vid_vendor, "video", base_sec=10.0, max_sec=60.0, error=str(_ve)[:160])
                    cool_sec = float(rl_info.get("cool_sec") or min(60.0, 10.0 * (2 ** (rate_limit_streak - 1))))
                    cooldown_until = max(_t.time() + cool_sec, float(rl_info.get("cooldown_until") or 0.0))
                    pending_vid.insert(0, (sid, sno))
                    rl_msg = "触发 %s 视频限流，跨任务共享冷却 %.0fs 后继续派发（%d 镜云端生成中）…" % (_vid_vendor, cool_sec, len(running_vid))
                    _beat(step="video", message=rl_msg)
                    tracker.set_rate_limit(cooldown_until, message=rl_msg)
                    break
                if retries.get(sid, 0) < 1:
                    retries[sid] = retries.get(sid, 0) + 1
                    pending_vid.insert(0, (sid, sno))
                else:
                    perm_failed.append((sno, str(_ve)[:80]))
            _t.sleep(0.4)

        if not running_vid:
            if not pending_vid:
                break
            wait_s = max(1.0, min(10.0, cooldown_until - _t.time()))
            _t.sleep(wait_s)
            continue

        _t.sleep(6.0)
        still = []
        now_t = _t.time()
        for sid, sno in running_vid:
            if (now_t - float(submitted_at.get(sid, now_t))) > 15 * 60.0:
                perm_failed.append((sno, "单镜云端渲染超过 15 分钟超时"))
                continue
            try:
                rq = refresh_shot_video(sid)
                err_streak[sid] = 0
                st_v = rq.get("status") or ""
                if st_v == "生成中":
                    still.append((sid, sno))
                elif st_v == "失败":
                    err_str = str(rq.get("error") or "上游返回失败")
                    # FaceDetectionSuspect 自动自愈（单镜最多 1 次：安全重写提示词 + 无旧脸参考重抽关键帧 + 重提视频）
                    if "FaceDetectionSuspect" in err_str and sid not in face_healed:
                        face_healed.add(sid)
                        try:
                            _beat(step="video", message="镜 %d 触发肖像风控，自动执行去脸安全重写与重抽…" % sno)
                            sr_res = safe_regenerate_shot(sid, {
                                "regenerate_image": True,
                                "regenerate_video": True,
                                "use_ai_rewrite": True,
                                "audio_mode": audio_mode,
                            })
                            if sr_res.get("video_status") == "生成中":
                                still.append((sid, sno))
                                submitted_at[sid] = _t.time()
                                continue
                            if sr_res.get("video_status") == "已完成":
                                continue
                        except Exception as _he_e:  # noqa: BLE001
                            perm_failed.append((sno, "风控自愈失败：%s" % str(_he_e)[:60]))
                            continue
                    if retries.get(sid, 0) < 1:
                        retries[sid] = retries.get(sid, 0) + 1
                        _vpid_failed = rq.get("video_profile_id")
                        if _vpid_failed is not None and _primary_vid_pid is not None and str(_vpid_failed) != str(_primary_vid_pid):
                            fallback_primary[sid] = "专精方案(%s)异步失败自动降级主方案：%s" % (
                                rq.get("video_model") or "specialist", err_str[:120]
                            )
                        pending_vid.insert(0, (sid, sno))
                    else:
                        perm_failed.append((sno, err_str[:80]))
            except Exception as _qe:  # noqa: BLE001
                err_streak[sid] = err_streak.get(sid, 0) + 1
                if err_streak[sid] >= 5:
                    perm_failed.append((sno, "连续查询失败 5 次：%s" % str(_qe)[:60]))
                else:
                    still.append((sid, sno))
        running_vid = still
        done_cnt = max(0, total_v - len(pending_vid) - len(running_vid) - len(perm_failed))
        v_msg = "视频并发渲染 %d/%d（模式 %s · %d 镜云端生成中）…" % (done_cnt, total_v, audio_mode, len(running_vid))
        _beat(step="video", message=v_msg)
        tracker.advance_stage_progress(
            "video",
            done_items=max(0, done_cnt - already_vid_done),
            total_items=total_v,
            skipped_items=already_vid_done,
            failed_items=len(perm_failed),
            detail=v_msg,
        )

    if perm_failed:
        f_desc = "；".join("镜%d(%s)" % (sno, reason) for sno, reason in perm_failed[:4])
        _fail("video", "部分镜头视频渲染失败（共 %d 镜），未合成残缺成片" % len(perm_failed), f_desc[:260])
    if total_v > 0:
        tracker.complete_stage("video", status="completed", done_items=max(0, total_v - already_vid_done), skipped_items=already_vid_done, total_items=total_v, detail="云端视频渲染与质检完成（%d 镜）" % total_v)

    # 6.5) 闭环自愈红线 R3 与 R5 共享同一个全集视频自愈额度计数器 ep_heal_used <= _max_heal_ep，绝不双倍超支！
    _abort_if_cancelled()
    _max_heal_ep = int(tier_spec["max_video_heal_per_ep"]) if tier_spec.get("max_video_heal_per_ep") is not None else 2
    ep_heal_used = 0
    cached_r3_for_gate = None
    cached_r5_for_gate = None
    for _r3_run in ((1,) if (bool(tier_spec.get("enable_r3_r5_heal", True)) and _max_heal_ep > 0 and target_vid_nos) else ()):
      try:
        from film.qc import release_gate as _rg_pipe
        _beat(step="video_qc", message="正在执行红线 R3 原始视频抽帧巡检（防 AI 乱码字/场景缩水/分身）…")
        with Session() as s:
            _p_r3 = s.get(jobs_db.Project, project_id)
            _chars_r3 = s.scalars(select(jobs_db.Character).where(jobs_db.Character.project_id == project_id)).all()
            _cast_sum_r3 = "；".join(
                "%s(%s)" % (c.name, str((((c.source_meta or {}).get("bible") or {}).get("visual") or {}).get("costume") or "")[:18])
                for c in _chars_r3[:4]
            )
            _sh_rows_r3 = s.scalars(select(jobs_db.Shot).where(
                jobs_db.Shot.project_id == project_id,
                jobs_db.Shot.episode_id == episode_no,
            ).order_by(jobs_db.Shot.shot_no)).all()
            _r3_inputs = [
                {
                    "shot_id": sh.id,
                    "shot_no": sh.shot_no,
                    "duration": sh.duration or 3,
                    "video_path": media_cache.local_media_path((sh.continuity or {}).get("video_url") or "") or "",
                }
                for sh in _sh_rows_r3
                if sh.shot_no in target_vid_nos
            ]
            _sno_to_id = {sh.shot_no: sh.id for sh in _sh_rows_r3 if sh.shot_no in target_vid_nos}
            _text_cfg_r3 = resolve_hook("_project_model_config", _project_model_config)(project_id).get("text", {})
            _ep_meta_r3 = {
                "title": _p_r3.title if _p_r3 else "",
                "episode": episode_no,
                "genre": (_p_r3.genre or "") if _p_r3 else "",
                "cast_summary": _cast_sum_r3,
            }
        with sup_call_logger.call_context(project_id=project_id, episode_id=episode_no, action="vlm_gate_r3_raw_video"):
            r3_res = _rg_pipe.audit_raw_video_clips(_r3_inputs, episode_meta=_ep_meta_r3, text_cfg=_text_cfg_r3)
        if r3_res.get("usage") and _text_cfg_r3:
            with Session() as s:
                _record_usage(s, "text", "vlm_gate_r3_raw_video", _text_cfg_r3.get("model", ""),
                              project_id=project_id, episode_id=episode_no, usage=r3_res.get("usage"))
                s.commit()
        if r3_res.get("verdict") == "pass":
            cached_r3_for_gate = r3_res
        if r3_res.get("verdict") == "fail" and r3_res.get("shot_issues"):
            heal_targets = []
            seen_sno = set()
            r3_rem = max(0, _max_heal_ep - ep_heal_used)
            for iss in (r3_res.get("shot_issues") or []):
                if not isinstance(iss, dict):
                    continue
                try:
                    sno_i = int(iss.get("shot_no") or 0)
                except (TypeError, ValueError):
                    continue
                if sno_i in _sno_to_id and sno_i not in seen_sno:
                    seen_sno.add(sno_i)
                    heal_targets.append((_sno_to_id[sno_i], sno_i, str(iss.get("code") or ""), str(iss.get("detail") or "")))
                if len(heal_targets) >= r3_rem:
                    break
            ep_heal_used += len(heal_targets)
            if heal_targets:
                _beat(step="video_qc", message="R3 拦截 %d 镜问题视频（%s），自动重拍自愈中…" % (
                    len(heal_targets), "、".join("镜%d" % x[1] for x in heal_targets)
                ))
                heal_running = []
                heal_sub_at = {}
                r3_hint = str(r3_res.get("rewrite_hint") or "").strip()[:120]
                for h_sid, h_sno, h_code, h_det in heal_targets:
                    _abort_if_cancelled()
                    need_kf = any(k in h_code.upper() for k in ("SCENE", "CLONE", "DRIFT", "CROP", "DAY_NIGHT"))
                    if need_kf:
                        fix_note = ("严禁场景缩水或人物分身，%s %s" % (h_det[:50], r3_hint[:60])).strip()
                        with Session() as s:
                            _hsh = s.get(jobs_db.Shot, h_sid)
                            if _hsh is not None and fix_note and fix_note[:16] not in (_hsh.prompt or ""):
                                _hsh.prompt = ((_hsh.prompt or "") + "。" + fix_note).strip("。")
                                s.commit()
                        try:
                            batch_shots(project_id, {"shot_ids": [h_sid], "episode": episode_no, "quality_tier": quality_tier})
                        except Exception:  # noqa: BLE001
                            pass
                    try:
                        hv = gen_shot_video(h_sid, {
                            "force": True, "audio_mode": audio_mode,
                            "quality_tier": quality_tier,
                            "resolution": str(tier_spec.get("video_gen_resolution") or "720P"),
                            "tight_duration": True,
                            "force_primary_video": (not bool(tier_spec.get("use_multi_model_video", True))),
                        })
                        if hv.get("status") == "生成中":
                            heal_running.append((h_sid, h_sno))
                            heal_sub_at[h_sid] = _t.time()
                    except Exception:  # noqa: BLE001
                        pass
                heal_deadline = _t.time() + 10 * 60.0
                while heal_running and _t.time() < heal_deadline:
                    _abort_if_cancelled()
                    _t.sleep(6.0)
                    still_h = []
                    for h_sid, h_sno in heal_running:
                        try:
                            hrq = refresh_shot_video(h_sid)
                            if hrq.get("status") == "生成中":
                                still_h.append((h_sid, h_sno))
                        except Exception:  # noqa: BLE001
                            still_h.append((h_sid, h_sno))
                    heal_running = still_h
      except Exception:  # noqa: BLE001
        pass

    # 6.6) 闭环自愈红线 R5：受 max_video_heal_per_ep 封顶，且透传档位与 720P/1080P 分辨率
    _abort_if_cancelled()
    for _r5_run in ((1,) if (bool(tier_spec.get("enable_r3_r5_heal", True)) and _max_heal_ep > 0 and target_vid_nos) else ()):
      try:
        from film.qc import release_gate as _rg_r5
        _beat(step="video_qc", message="正在执行红线 R5 语音听写保真核验（防模型尾段串词/漏句）…")
        with Session() as s:
            _sh_rows_r5 = s.scalars(select(jobs_db.Shot).where(
                jobs_db.Shot.project_id == project_id,
                jobs_db.Shot.episode_id == episode_no,
            ).order_by(jobs_db.Shot.shot_no)).all()
            _r5_inputs = [
                {
                    "shot_no": sh.shot_no,
                    "dialogue": sh.dialogue or "",
                    "duration": sh.duration or 3,
                    "video_path": media_cache.local_media_path((sh.continuity or {}).get("video_url") or "") or "",
                    "voice_path": media_cache.local_media_path((sh.continuity or {}).get("voice_url") or "") or "",
                    "use_native_audio": bool((sh.continuity or {}).get("use_native_audio")),
                }
                for sh in _sh_rows_r5
            ]
            _sno_to_id_r5 = {sh.shot_no: sh.id for sh in _sh_rows_r5 if sh.shot_no in target_vid_nos}
        r5_res = _rg_r5.check_asr_speech_fidelity(_r5_inputs)
        if r5_res.get("verdict") == "pass":
            cached_r5_for_gate = r5_res
        if r5_res.get("verdict") == "fail" and r5_res.get("failed_shots"):
            r5_rem = max(0, _max_heal_ep - ep_heal_used)
            r5_targets = []
            for fitem in (r5_res.get("failed_shots") or [])[:r5_rem]:
                sno_i = int(fitem.get("shot_no") or 0)
                if sno_i in _sno_to_id_r5:
                    r5_targets.append((_sno_to_id_r5[sno_i], sno_i))
            ep_heal_used += len(r5_targets)
            if r5_targets:
                _beat(step="video_qc", message="R5 拦截 %d 镜串词/听写不符（%s），自动收紧秒数防加词重拍中…" % (
                    len(r5_targets), "、".join("镜%d" % x[1] for x in r5_targets)
                ))
                r5_running = []
                for h_sid, h_sno in r5_targets:
                    _abort_if_cancelled()
                    try:
                        hv = gen_shot_video(h_sid, {
                            "force": True, "audio_mode": audio_mode,
                            "quality_tier": quality_tier,
                            "resolution": str(tier_spec.get("video_gen_resolution") or "720P"),
                            "force_primary_video": (not bool(tier_spec.get("use_multi_model_video", True))),
                            "tight_duration": True, "anti_adlib": True,
                        })
                        if hv.get("status") == "生成中":
                            r5_running.append((h_sid, h_sno))
                    except Exception:  # noqa: BLE001
                        pass
                r5_deadline = _t.time() + 10 * 60.0
                while r5_running and _t.time() < r5_deadline:
                    _abort_if_cancelled()
                    _t.sleep(6.0)
                    still_r5 = []
                    for h_sid, h_sno in r5_running:
                        try:
                            hrq = refresh_shot_video(h_sid)
                            if hrq.get("status") == "生成中":
                                still_r5.append((h_sid, h_sno))
                        except Exception:  # noqa: BLE001
                            still_r5.append((h_sid, h_sno))
                    r5_running = still_r5
      except Exception:  # noqa: BLE001
        pass

    # 7) 合成完整 4 轨 MP4 成片 + 自动回写 SubtitleTrack
    _abort_if_cancelled()
    tracker.start_stage("compose", total_items=2, detail="正在合成第 %d 集 4 轨 MP4 成片与字幕轨…" % episode_no)
    _beat(step="compose", message="正在合成第 %d 集完整 4 轨 MP4 成片并同步字幕轨（%s）…" % (episode_no, tier_obj["label"]))
    with sup_call_logger.call_context(stage_key="compose"):
        comp = compose_episode_video(project_id, episode_no, {
            "burn_subtitles": True, "mix_voice": True, "enable_bgm": True,
            "enable_ambience": True, "enable_sfx": True, "enable_color_grade": True,
            "quality_tier": quality_tier,
        })
    tracker.advance_stage_progress("compose", done_items=1, total_items=2, detail="4 轨 MP4 合成完成，进入全量发版验收门禁…", event_message="4 轨 MP4 成片合成完成（%s 秒）" % comp.get("duration_sec", 0), severity="ok")

    # 8) 自动运行全量发版门禁（V4.0 Fail-Closed：BLOCK 必阻断并置 step="blocked"，严禁静默标 done 放行废片！）
    rg_summary_txt = ""
    full_rg = {}
    rg_blocked = False
    rg_blockers = []
    try:
        _beat(step="release_gate", message="正在运行第 %d 集全量发版验收门禁（复用 Step 6 已验 R3/R5 零重复扣费）…" % episode_no)
        with sup_call_logger.call_context(stage_key="compose"):
            full_rg = run_episode_release_gate_api(project_id, episode_no, {
                "run_vlm": bool(tier_spec.get("run_vlm_qc", True)),
                "cached_r3": cached_r3_for_gate,
                "cached_r5": cached_r5_for_gate,
            })
        rg_v = str(full_rg.get("verdict") or "PARTIAL").upper()
        rg_s = full_rg.get("summary") or {}
        rg_summary_txt = " · 门禁 %s(%d/%d)" % (rg_v, rg_s.get("passed", 0), rg_s.get("total", 0))
        if rg_v == "BLOCK":
            rg_blocked = True
            rg_blockers = list(full_rg.get("blockers") or [])
    except Exception as _rg_exc:  # noqa: BLE001
        # Fail-Closed：发版门禁本身运行异常时严禁静默标记 deliverable=True 放行
        rg_blocked = True
        rg_blockers.append("发版门禁运行异常（Fail-Closed 阻断）：%s" % str(_rg_exc)[:120])
        rg_summary_txt = " · 门禁异常(%s)" % str(_rg_exc)[:60]

    if rg_blocked:
        block_msg = "；".join(str(b) for b in rg_blockers[:3]) or "发版门禁判定 BLOCK，已阻断交付"
        blocked_cp = {
            "step": "blocked",
            "run_id": tracker.run_id,
            "deliverable": False,
            "quality_tier": quality_tier,
            "message": "第 %d 集被发版门禁拦截（BLOCK · %s 秒%s），请先修复阻断项再交付" % (episode_no, comp.get("duration_sec", 0), rg_summary_txt),
            "composed_url": comp.get("url") or "",
            "produced_keys": [comp.get("url") or "episode_%d.mp4" % episode_no],
            "blockers": rg_blockers[:8],
            "error": block_msg[:260],
            "updated_at": round(_t.time(), 1),
        }
        tracker.complete_stage("compose", status="failed", done_items=1, total_items=2, failed_items=1, detail=block_msg[:240])
        tracker.finish_run("blocked", message=blocked_cp["message"], error=block_msg[:260])
        _update_auto_produce_job(job_id, lease_epoch=lease_epoch if lease_epoch else None, **blocked_cp)
        return blocked_cp

    done_cp = {
        "step": "done",
        "run_id": tracker.run_id,
        "deliverable": True,
        "quality_tier": quality_tier,
        "message": "第 %d 集已 100%% 完工（%s · %s 秒%s）" % (episode_no, tier_obj["label"], comp.get("duration_sec", 0), rg_summary_txt),
        "composed_url": comp.get("url") or "",
        "produced_keys": [comp.get("url") or "episode_%d.mp4" % episode_no],
        "error": "",
        "updated_at": round(_t.time(), 1),
    }
    tracker.complete_stage("compose", status="completed", done_items=2, total_items=2, detail="成片合成与发版门禁通过（%s 秒%s）" % (comp.get("duration_sec", 0), rg_summary_txt))
    tracker.finish_run("completed", message=done_cp["message"])
    _update_auto_produce_job(job_id, lease_epoch=lease_epoch if lease_epoch else None, **done_cp)
    return done_cp


def _run_inline_auto_produce_thread(project_id: int, episode_no: int, job_id: int):
    """非外部 worker 模式（本地 SQLite/开发测试）的持久化内联执行器，完整走完 SqlQueue 状态流转。"""
    import time as _t
    from film.jobs import worker as jobs_worker
    q = jobs_db.SqlQueue(Session, lease_sec=_AUTO_PRODUCE_LEASE_SEC)
    epoch = 0
    with Session() as s:
        row = s.get(jobs_db.Job, int(job_id))
        if row is None or row.status != "queued":
            return
        row.status = "running"
        row.attempts += 1
        row.lease_epoch += 1
        row.locked_until = int(_t.time()) + _AUTO_PRODUCE_LEASE_SEC
        epoch = row.lease_epoch
        s.commit()
    try:
        cp = execute_persisted_auto_produce(project_id, episode_no, job_id=job_id, lease_epoch=epoch)
        q.complete(job_id, epoch, cp)
    except jobs_worker.JobCancelled:
        pass
    except jobs_worker.JobError as je:
        try:
            q.fail(job_id, epoch, je.error_class, je.error_code)
        except Exception:  # noqa: BLE001
            _update_auto_produce_job(job_id, status_override="failed", error=str(je)[:260])
    except Exception as e:  # noqa: BLE001
        _update_auto_produce_job(job_id, status_override="failed", error=str(e)[:280],
                                 message="自动制片中断：%s" % str(e)[:80])


@router.post("/api/dramas/{project_id}/episodes/{episode_no}/auto-produce")
def start_episode_auto_produce(project_id: int, episode_no: int, body: dict = None):
    """启动单集持久化全自动制片（支持 V4.5 四档可配置混动流水线 + Gate 1 四资产审核 + Gate 2 零视频费动态漫预演卡点）。"""
    import time as _t
    from film import pipeline_tiers as pt_mod
    body = body or {}
    pause_after_assets = bool(body.get("pause_after_assets", False))
    pause_after_animatic = bool(body.get("pause_after_animatic", False))
    req_tier = str(body.get("quality_tier") or "").strip().lower()
    ep = max(1, int(episode_no))
    with _AUTO_PRODUCE_LOCK:
        with Session() as s:
            p = s.get(jobs_db.Project, project_id)
            if p is None:
                raise HTTPException(status_code=404, detail="项目不存在")
            eff_tier = pt_mod.normalize_quality_tier(req_tier or ((p.source_meta or {}).get("quality_tier") or ""))
            if req_tier in pt_mod.VALID_QUALITY_TIERS:
                sm_u = dict(p.source_meta or {})
                if sm_u.get("quality_tier") != eff_tier:
                    sm_u.pop("production_policy", None)
                sm_u["quality_tier"] = eff_tier
                p.source_meta = sm_u
                flag_modified(p, "source_meta")
            req_pol_ov = body.get("production_policy") if isinstance(body.get("production_policy"), dict) else None
            existing = s.scalars(select(jobs_db.Job).where(
                jobs_db.Job.project_id == str(int(project_id)),
                jobs_db.Job.episode_id == ep,
                jobs_db.Job.type == "auto_produce",
                jobs_db.Job.status.in_(("queued", "running")),
            ).order_by(jobs_db.Job.id.desc())).first()
            if existing is not None:
                return {"started": False, "already_running": True,
                        "job_id": existing.id, "state": _job_to_auto_produce_state(existing)}
            now_i = int(_t.time())
            tier_lbl = pt_mod.get_quality_tier(eff_tier)["label"]
            if pause_after_assets:
                q_msg = "已入队 Gate 1 四资产审核包（角色定妆+3s试音/场景/道具 · %s）…" % tier_lbl
            elif pause_after_animatic:
                q_msg = "已入队 Gate 2 零视频费动态漫预演（%s）…" % tier_lbl
            else:
                q_msg = "已入队第 %d 集全自动制片（%s · 持久化 Worker 队列）…" % (ep, tier_lbl)
            row = jobs_db.Job(
                project_id=str(int(project_id)),
                episode_id=ep,
                type="auto_produce",
                status="queued",
                available_at=now_i,
                attempt_limit=2,
                priority=10,
                idempotency_key="auto_produce:p%d:e%d:%d" % (project_id, ep, int(_t.time() * 1000)),
                payload={
                    "project_id": int(project_id),
                    "episode_no": ep,
                    "cancel_requested": False,
                    "quality_tier": eff_tier,
                    "production_policy": req_pol_ov,
                    "pause_after_assets": pause_after_assets,
                    "pause_after_animatic": pause_after_animatic,
                },
                checkpoint={
                    "step": "queued",
                    "quality_tier": eff_tier,
                    "message": q_msg,
                    "error": "",
                    "composed_url": "",
                    "animatic_url": "",
                    "updated_at": round(_t.time(), 1),
                },
            )
            s.add(row)
            s.commit()
            jid = row.id
            st = _job_to_auto_produce_state(row)
    if not resolve_hook("_use_external_worker_queue", _use_external_worker_queue)():
        th = threading.Thread(target=_run_inline_auto_produce_thread, args=(project_id, ep, jid), daemon=True)
        th.start()
    return {"started": True, "already_running": False, "job_id": jid,
            "worker_mode": "external_worker" if resolve_hook("_use_external_worker_queue", _use_external_worker_queue)() else "inline_persisted",
            "state": st}


@router.post("/api/dramas/{project_id}/episodes/{episode_no}/auto-produce/cancel")
def cancel_episode_auto_produce(project_id: int, episode_no: int):
    """安全中止正在排队或运行中的单集持久化自动制片任务（已完成阶段与资产均保留）。"""
    import time as _t
    ep = max(1, int(episode_no))
    with Session() as s:
        row = s.scalars(select(jobs_db.Job).where(
            jobs_db.Job.project_id == str(int(project_id)),
            jobs_db.Job.episode_id == ep,
            jobs_db.Job.type == "auto_produce",
            jobs_db.Job.status.in_(("queued", "running")),
        ).order_by(jobs_db.Job.id.desc())).first()
        if row is None:
            latest = s.scalars(select(jobs_db.Job).where(
                jobs_db.Job.project_id == str(int(project_id)),
                jobs_db.Job.episode_id == ep,
                jobs_db.Job.type == "auto_produce",
            ).order_by(jobs_db.Job.id.desc())).first()
            return {"cancelled": False, "state": _job_to_auto_produce_state(latest)}
        pl = dict(row.payload or {})
        pl["cancel_requested"] = True
        row.payload = pl
        flag_modified(row, "payload")
        cp = dict(row.checkpoint or {})
        cp["updated_at"] = round(_t.time(), 1)
        if row.status == "queued":
            row.status = "cancelled"
            row.locked_until = None
            cp["step"] = "cancelled"
            cp["message"] = "已取消排队中的自动制片任务"
        else:
            cp["message"] = "正在安全停止当前步骤…"
        row.checkpoint = cp
        flag_modified(row, "checkpoint")
        s.commit()
        st = _job_to_auto_produce_state(row)
    return {"cancelled": True, "job_id": st.get("job_id"), "state": st}


@router.get("/api/dramas/{project_id}/episodes/{episode_no}/auto-produce/status")
def get_episode_auto_produce_status(project_id: int, episode_no: int):
    return _get_auto_produce_state(project_id, max(1, int(episode_no)))


@router.get("/api/runs/{run_id}")
def get_workflow_run_detail(run_id: int, include_items: bool = True, event_limit: int = 30):
    """查询指定工作流运行实例的四层监控快照（Run + Stages + Items + Events）。"""
    from film.jobs import workflow as wf_mod
    with Session() as s:
        row = s.get(jobs_db.WorkflowRun, int(run_id))
        if row is None:
            raise HTTPException(status_code=404, detail="工作流运行记录不存在")
        return wf_mod.serialize_run_snapshot(s, row, event_limit=event_limit, include_items=include_items)


@router.get("/api/runs/{run_id}/events")
def get_workflow_run_events(run_id: int, after_id: int = 0, limit: int = 50):
    """按游标增量拉取工作流执行事件流（支撑高频轻量监控与后续 SSE）。"""
    from film.jobs import workflow as wf_mod
    lim = max(1, min(200, int(limit or 50)))
    with Session() as s:
        row = s.get(jobs_db.WorkflowRun, int(run_id))
        if row is None:
            raise HTTPException(status_code=404, detail="工作流运行记录不存在")
        q = (
            select(jobs_db.WorkflowEvent)
            .where(jobs_db.WorkflowEvent.run_id == int(run_id), jobs_db.WorkflowEvent.id > int(after_id or 0))
            .order_by(jobs_db.WorkflowEvent.id.asc())
            .limit(lim)
        )
        evs = s.scalars(q).all()
        items = [
            {
                "id": ev.id,
                "stage_key": ev.stage_key or "",
                "item_id": ev.item_id,
                "event_type": ev.event_type,
                "severity": ev.severity,
                "message": ev.message,
                "meta": ev.meta or {},
                "created_at": wf_mod._iso_utc(ev.created_at),
            }
            for ev in evs
        ]
        last_id = items[-1]["id"] if items else int(after_id or 0)
        return {"run_id": int(run_id), "status": row.status, "after_id": int(after_id or 0), "last_id": last_id, "items": items}


@router.get("/api/dramas/{project_id}/episodes/{episode_no}/runs")
def list_episode_workflow_runs(project_id: int, episode_no: int, limit: int = 10):
    """列出指定分集最近的工作流运行历史（耗时/状态/费用/阶段汇总）。"""
    from film.jobs import workflow as wf_mod
    lim = max(1, min(30, int(limit or 10)))
    with Session() as s:
        rows = s.scalars(
            select(jobs_db.WorkflowRun)
            .where(
                jobs_db.WorkflowRun.project_id == int(project_id),
                jobs_db.WorkflowRun.episode_id == max(1, int(episode_no)),
            )
            .order_by(jobs_db.WorkflowRun.id.desc())
            .limit(lim)
        ).all()
        return {
            "project_id": int(project_id),
            "episode": max(1, int(episode_no)),
            "items": [wf_mod.serialize_run_snapshot(s, r, event_limit=5, include_items=False) for r in rows],
        }


@router.post("/api/runs/{run_id}/retry-failed")
def retry_workflow_failed_items(run_id: int, body: dict = None):
    """Phase 2 单 Item 失败精准重试：仅重跑失败的镜头/配音/资产项（已完成项 0 重复付费），可选仅重跑指定 item_ids。"""
    body = body or {}
    target_item_ids = set(int(x) for x in (body.get("item_ids") or []) if str(x).isdigit())
    resume_pipeline = bool(body.get("resume_pipeline", False))

    with Session() as s:
        run = s.get(jobs_db.WorkflowRun, int(run_id))
        if run is None:
            raise HTTPException(status_code=404, detail="工作流运行记录不存在")
        pid = int(run.project_id)
        ep = int(run.episode_id or 1)
        q_tier = str(run.quality_tier or "commercial_hybrid")
        failed_items = s.scalars(
            select(jobs_db.WorkflowItem)
            .where(jobs_db.WorkflowItem.run_id == int(run_id), jobs_db.WorkflowItem.status == "failed")
            .order_by(jobs_db.WorkflowItem.id.asc())
        ).all()
        if target_item_ids:
            failed_items = [it for it in failed_items if it.id in target_item_ids]
        failed_meta = [
            {"id": it.id, "stage_key": it.stage_key, "item_key": it.item_key, "item_type": it.item_type, "label": it.label}
            for it in failed_items
        ]
        # 建立 shot_no -> shot_id 映射，便于精准单镜重跑
        ep_shots = s.scalars(select(jobs_db.Shot).where(
            jobs_db.Shot.project_id == pid,
            jobs_db.Shot.episode_id == ep,
        )).all()
        sno_to_sid = {int(sh.shot_no): int(sh.id) for sh in ep_shots}

    if not failed_meta:
        if resume_pipeline:
            res_ap = start_episode_auto_produce(pid, ep, {"quality_tier": q_tier})
            return {"run_id": int(run_id), "retried": 0, "succeeded": 0, "failed": 0, "resumed": True, "auto_produce": res_ap}
        return {"run_id": int(run_id), "retried": 0, "succeeded": 0, "failed": 0, "message": "本次运行无失败项"}

    retried = 0
    succeeded = 0
    still_failed = []
    kf_shot_ids = []
    kf_item_by_sid = {}
    voice_targets = []
    for it in failed_meta:
        sk = it["stage_key"]
        ik = str(it["item_key"] or "")
        if sk == "keyframes" and ik.startswith("shot_"):
            try:
                sno = int(ik.split("_", 1)[1])
                sid = sno_to_sid.get(sno)
                if sid:
                    kf_shot_ids.append(sid)
                    kf_item_by_sid[sid] = it["id"]
            except ValueError:
                pass
        elif sk == "voice" and ik.startswith("voice_"):
            try:
                sno = int(ik.split("_", 1)[1])
                sid = sno_to_sid.get(sno)
                if sid:
                    voice_targets.append((sid, sno, it["id"]))
            except ValueError:
                pass

    # 1) 精准重试失败关键帧（继承本档位 keyframe_best_of_n，画质标准与主流程 100% 对齐，已完成镜头 0 重复付费）
    if kf_shot_ids:
        from film import pipeline_tiers as _pt_retry
        _retry_tier_spec = _pt_retry.get_quality_tier(q_tier)["spec"]
        _retry_best_of_n = max(1, int(_retry_tier_spec.get("keyframe_best_of_n") or 1))
        retried += len(kf_shot_ids)
        res_kf = batch_shots(pid, {
            "shot_ids": kf_shot_ids,
            "episode": ep,
            "quality_tier": q_tier,
            "best_of_n": _retry_best_of_n,
        })
        failed_sids = {int(f["shot_id"]) for f in (res_kf.get("failed") or []) if f.get("shot_id")}
        with Session() as s:
            for sid in kf_shot_ids:
                iid = kf_item_by_sid.get(sid)
                row_it = s.get(jobs_db.WorkflowItem, iid) if iid else None
                if sid in failed_sids:
                    still_failed.append(iid)
                    if row_it is not None:
                        row_it.attempt = int(row_it.attempt or 0) + 1
                else:
                    succeeded += 1
                    if row_it is not None:
                        row_it.status = "completed"
                        row_it.error_message = ""
                        row_it.attempt = int(row_it.attempt or 0) + 1
            s.add(jobs_db.WorkflowEvent(
                run_id=int(run_id),
                stage_key="keyframes",
                event_type="items_retried",
                severity=("ok" if not failed_sids else "warn"),
                message="精准重试 %d 个失败关键帧（成功 %d / 仍失败 %d，已完成镜头 0 重复付费）" % (
                    len(kf_shot_ids), len(kf_shot_ids) - len(failed_sids), len(failed_sids),
                ),
            ))
            s.commit()

    # 2) 精准重试失败配音
    for sid, sno, iid in voice_targets:
        retried += 1
        try:
            gen_shot_voice(sid, {})
            succeeded += 1
            with Session() as s:
                row_it = s.get(jobs_db.WorkflowItem, iid)
                if row_it is not None:
                    row_it.status = "completed"
                    row_it.error_message = ""
                    row_it.attempt = int(row_it.attempt or 0) + 1
                s.commit()
        except Exception as _ve:  # noqa: BLE001
            still_failed.append(iid)
            with Session() as s:
                row_it = s.get(jobs_db.WorkflowItem, iid)
                if row_it is not None:
                    row_it.error_message = str(_ve)[:240]
                    row_it.attempt = int(row_it.attempt or 0) + 1
                s.commit()

    res_out = {
        "run_id": int(run_id),
        "retried": retried,
        "succeeded": succeeded,
        "failed": len(still_failed),
        "failed_item_ids": still_failed,
    }
    if resume_pipeline and not still_failed:
        res_out["resumed"] = True
        res_out["auto_produce"] = start_episode_auto_produce(pid, ep, {"quality_tier": q_tier})
    return res_out

