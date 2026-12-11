"""M1/M13 500 集长季分季规划、Arc 导航与可恢复批次工厂路由。"""
from fastapi import APIRouter
from apps.api.core import *  # noqa: F401,F403
from apps.api.core import _project_model_config, _project_progress_stats, resolve_hook
from apps.api.routers.projects import rewrite_episode_script

router = APIRouter()

_STAGE_UNIT_COST_CNY = {
    "script": 0.06,
    "storyboard": 0.04,
    "keyframes": 1.60,
    "video": 6.00,
    "voice": 0.25,
    "compose": 0.0,
}


def _estimate_batch_cost(ep_count, stages):
    unit = sum(_STAGE_UNIT_COST_CNY.get(st, 0.0) for st in (stages or ["script", "storyboard"]))
    return round(unit * max(0, int(ep_count)), 2)


@router.post("/api/dramas/{project_id}/season/plan")
def create_season_plan(project_id: int, body: dict = None):
    """0 成本确定性规划整季 1–500 集（精准字节区间 + 10 集 Arc 曲线 + 初始化 O(1) 滚动记忆）。"""
    from film import memory as mem_mod, season_planner
    body = body or {}
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        target_eps = int(body.get("target_episodes") or p.episodes or 100)
        if not (1 <= target_eps <= 600):
            raise HTTPException(status_code=422, detail="目标集数需在 1–600")
        target_sec = int(body.get("target_episode_seconds") or p.episode_seconds or 180)
        if not (15 <= target_sec <= 2700):
            raise HTTPException(status_code=422, detail="单集目标秒数需在 15–2700")
        arc_size = max(5, min(20, int(body.get("arc_size") or 10)))

        nid = (p.source_meta or {}).get("novel_id")
        novel_text = ""
        if nid:
            nv = s.get(jobs_db.Novel, int(nid))
            if nv and nv.text:
                novel_text = nv.text
        if not novel_text and body.get("novel_text"):
            novel_text = str(body["novel_text"])

        if novel_text.strip():
            plan = season_planner.plan_season(
                novel_text,
                total_episodes=target_eps,
                target_episode_seconds=target_sec,
                arc_size=arc_size,
                genre=p.genre or "",
            )
            ep_plans = []
            for ep in plan["episodes"]:
                ch_s = ep.get("chapter_start") or 1
                ch_e = ep.get("chapter_end") or ch_s
                ch_rng = ("第%d–%d章" % (ch_s, ch_e)) if ch_e != ch_s else ("第%d章 %s" % (ch_s, (ep.get("chapter_title") or "")[:18]))
                ep_plans.append({
                    "episode_no": ep["episode_no"],
                    "arc_no": ep["arc_no"],
                    "beat_role": str(ep.get("emotion_tag") or "escalate")[:32],
                    "title": "第 %d 集 · %s" % (ep["episode_no"], ep.get("emotion_tag") or ""),
                    "chapter_range": ch_rng.strip(),
                    "char_start": ep["char_start"],
                    "char_end": ep["char_end"],
                    "char_count": ep["char_count"],
                    "target_seconds": ep.get("est_duration_sec") or target_sec,
                })
            novel_chars = plan["total_chars"]
            chapter_count = plan["chapter_count"]
            arcs_summary = plan["arcs"]
        else:
            # 原创项目（无小说全文）：按 10 集 Arc 节拍表生成骨架规划
            ep_plans = []
            arcs_summary = []
            total_arcs = (target_eps + arc_size - 1) // arc_size
            for arc_i in range(1, total_arcs + 1):
                a_start = (arc_i - 1) * arc_size + 1
                a_end = min(target_eps, arc_i * arc_size)
                arcs_summary.append({"arc_no": arc_i, "start_episode": a_start, "end_episode": a_end, "count": a_end - a_start + 1})
                for ep_no in range(a_start, a_end + 1):
                    pos = ((ep_no - 1) % arc_size) + 1
                    beat_key = min(10, max(1, int(round(pos * 10.0 / float(arc_size)))))
                    beat_tag = season_planner.ARC_BEAT_TABLE[beat_key][0]
                    ep_plans.append({
                        "episode_no": ep_no,
                        "arc_no": arc_i,
                        "beat_role": beat_tag,
                        "title": "第 %d 集 · %s" % (ep_no, beat_tag),
                        "chapter_range": "原创单元 %d" % arc_i,
                        "char_start": 0,
                        "char_end": 0,
                        "char_count": 0,
                        "target_seconds": target_sec,
                    })
            novel_chars = 0
            chapter_count = 0

        # 保留已有已合成/已精写状态，批量幂等落库
        existing_map = {
            r.episode_no: r for r in s.scalars(select(jobs_db.EpisodePlan).where(
                jobs_db.EpisodePlan.project_id == project_id)).all()
        }
        keep_nos = set()
        for ep in ep_plans:
            eno = int(ep["episode_no"])
            keep_nos.add(eno)
            ex = existing_map.get(eno)
            if ex is not None:
                ex.arc_no = int(ep.get("arc_no") or 1)
                ex.beat_role = str(ep.get("beat_role") or "escalate")[:32]
                ex.title = str(ep.get("title") or ("第 %d 集" % eno))[:160]
                ex.chapter_range = str(ep.get("chapter_range") or "")[:128]
                ex.char_start = int(ep.get("char_start") or 0)
                ex.char_end = int(ep.get("char_end") or 0)
                ex.char_count = int(ep.get("char_count") or 0)
                ex.target_seconds = int(ep.get("target_seconds") or target_sec)
            else:
                s.add(jobs_db.EpisodePlan(
                    project_id=project_id,
                    episode_no=eno,
                    arc_no=int(ep.get("arc_no") or 1),
                    beat_role=str(ep.get("beat_role") or "escalate")[:32],
                    title=str(ep.get("title") or ("第 %d 集" % eno))[:160],
                    chapter_range=str(ep.get("chapter_range") or "")[:128],
                    char_start=int(ep.get("char_start") or 0),
                    char_end=int(ep.get("char_end") or 0),
                    char_count=int(ep.get("char_count") or 0),
                    target_seconds=int(ep.get("target_seconds") or target_sec),
                    status="planned",
                ))
        for eno, ex in existing_map.items():
            if eno not in keep_nos and ex.status == "planned":
                s.delete(ex)

        # 更新项目集数与初始化滚动记忆
        p.episodes = len(ep_plans)
        p.episode_seconds = target_sec
        p.minutes = max(1, int(round(target_sec / 60.0)))
        sm = dict(p.source_meta or {})
        if not isinstance(sm.get("rolling_memory"), dict):
            chars = [c.name for c in s.scalars(select(jobs_db.Character).where(
                jobs_db.Character.project_id == project_id)).all() if c.name not in ("主角", "配角")]
            sm["rolling_memory"] = mem_mod.init_rolling_memory(world_bible=p.logline or "", pinned_entities=chars[:4])
        sm["season_plan_meta"] = {
            "total_episodes": len(ep_plans),
            "total_arcs": len(arcs_summary),
            "arc_size": arc_size,
            "novel_chars": novel_chars,
            "chapter_count": chapter_count,
            "target_seconds": target_sec,
        }
        p.source_meta = sm
        s.commit()

    return {
        "project_id": project_id,
        "total_episodes": len(ep_plans),
        "total_arcs": len(arcs_summary),
        "arc_size": arc_size,
        "novel_chars": novel_chars,
        "chapter_count": chapter_count,
        "target_seconds": target_sec,
        "arcs": arcs_summary,
        "sample_episodes": ep_plans[:10],
    }


@router.get("/api/dramas/{project_id}/season/episodes")
def list_season_episodes(
    project_id: int,
    arc_no: Optional[int] = None,
    status: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
):
    """500 集分页/按 Arc 查询接口（毫秒级响应，兼容已有未规划项目自动回退 SQL 聚合视图）。"""
    lim = max(1, min(100, int(limit or 50)))
    off = max(0, int(offset or 0))
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        total_planned = int(s.scalar(select(func.count(jobs_db.EpisodePlan.id)).where(
            jobs_db.EpisodePlan.project_id == project_id)) or 0)
        composed_map = (p.source_meta or {}).get("composed_episodes") or {}

        # SQL 聚合每集分镜/视频/剧本概览（只按当前页 episode_no 集合查）
        if total_planned > 0:
            q = select(jobs_db.EpisodePlan).where(jobs_db.EpisodePlan.project_id == project_id)
            if arc_no is not None:
                q = q.where(jobs_db.EpisodePlan.arc_no == int(arc_no))
            if status:
                q = q.where(jobs_db.EpisodePlan.status == status)
            total_filtered = int(s.scalar(select(func.count()).select_from(q.subquery())) or 0)
            rows = s.scalars(q.order_by(jobs_db.EpisodePlan.episode_no.asc()).offset(off).limit(lim)).all()

            ep_nos = [r.episode_no for r in rows]
            shot_counts = {}
            if ep_nos:
                for eno, cnt in s.execute(
                    select(jobs_db.Shot.episode_id, func.count(jobs_db.Shot.id))
                    .where(jobs_db.Shot.project_id == project_id, jobs_db.Shot.episode_id.in_(ep_nos))
                    .group_by(jobs_db.Shot.episode_id)
                ).all():
                    shot_counts[int(eno or 0)] = int(cnt or 0)

            summary = {"planned": 0, "scripted": 0, "storyboarded": 0, "composed": 0, "failed": 0}
            for st_name, cnt in s.execute(
                select(jobs_db.EpisodePlan.status, func.count(jobs_db.EpisodePlan.id))
                .where(jobs_db.EpisodePlan.project_id == project_id)
                .group_by(jobs_db.EpisodePlan.status)
            ).all():
                summary[st_name or "planned"] = int(cnt or 0)

            max_arc = int(s.scalar(select(func.coalesce(func.max(jobs_db.EpisodePlan.arc_no), 1)).where(
                jobs_db.EpisodePlan.project_id == project_id)) or 1)
            items = []
            for r in rows:
                comp = composed_map.get(str(r.episode_no)) or {}
                eff_status = "composed" if (r.composed_url or comp.get("url")) else (r.status or "planned")
                items.append({
                    "episode_no": r.episode_no,
                    "arc_no": r.arc_no,
                    "beat_role": r.beat_role,
                    "title": r.title or ("第 %d 集" % r.episode_no),
                    "chapter_range": r.chapter_range or "",
                    "char_count": r.char_count or 0,
                    "target_seconds": r.target_seconds or (p.episode_seconds or 180),
                    "status": eff_status,
                    "shots": shot_counts.get(r.episode_no, 0),
                    "retention_score": r.retention_score,
                    "composed_url": r.composed_url or comp.get("url") or "",
                })
            return {
                "project_id": project_id,
                "planned": True,
                "total_episodes": total_planned,
                "total_arcs": max_arc,
                "arc_no": arc_no,
                "total": total_filtered,
                "limit": lim,
                "offset": off,
                "summary": summary,
                "items": items,
            }

        # 未显式规划的既有项目：按 10 集/Arc 实时分页返回轻量状态视图
        total_eps = max(1, int(p.episodes or 6))
        arc_size = 10
        total_arcs = (total_eps + arc_size - 1) // arc_size
        if arc_no is not None:
            start_ep = (max(1, int(arc_no)) - 1) * arc_size + 1
            end_ep = min(total_eps, start_ep + arc_size - 1)
            page_eps = list(range(start_ep, end_ep + 1)) if start_ep <= total_eps else []
            total_filtered = len(page_eps)
            page_eps = page_eps[off:off + lim]
        else:
            all_start = off + 1
            all_end = min(total_eps, off + lim)
            page_eps = list(range(all_start, all_end + 1)) if all_start <= total_eps else []
            total_filtered = total_eps

        script_eps = set()
        shot_counts = {}
        if page_eps:
            for eno, in s.execute(
                select(jobs_db.Script.episode_id).where(
                    jobs_db.Script.project_id == project_id,
                    jobs_db.Script.episode_id.in_(page_eps),
                )
            ).all():
                script_eps.add(int(eno or 0))
            for eno, cnt in s.execute(
                select(jobs_db.Shot.episode_id, func.count(jobs_db.Shot.id))
                .where(jobs_db.Shot.project_id == project_id, jobs_db.Shot.episode_id.in_(page_eps))
                .group_by(jobs_db.Shot.episode_id)
            ).all():
                shot_counts[int(eno or 0)] = int(cnt or 0)

        items = []
        for eno in page_eps:
            comp = composed_map.get(str(eno)) or {}
            scnt = shot_counts.get(eno, 0)
            st_val = "composed" if comp.get("url") else ("storyboarded" if scnt > 0 else ("scripted" if eno in script_eps else "planned"))
            items.append({
                "episode_no": eno,
                "arc_no": ((eno - 1) // arc_size) + 1,
                "beat_role": "",
                "title": "第 %d 集" % eno,
                "chapter_range": "",
                "char_count": 0,
                "target_seconds": int(p.episode_seconds or (p.minutes or 3) * 60),
                "status": st_val,
                "shots": scnt,
                "retention_score": None,
                "composed_url": comp.get("url") or "",
            })
        return {
            "project_id": project_id,
            "planned": False,
            "total_episodes": total_eps,
            "total_arcs": total_arcs,
            "arc_no": arc_no,
            "total": total_filtered,
            "limit": lim,
            "offset": off,
            "summary": {"planned": total_eps - len(composed_map), "composed": len(composed_map)},
            "items": items,
        }


def _execute_batch_range(project_id, batch_id):
    """按集顺序执行可恢复批次任务（严格幂等跳过已完成集 + 预算熔断 + 实时持久化断点）。"""
    with Session() as s:
        br = s.get(jobs_db.BatchRun, batch_id)
        if br is None or br.project_id != project_id:
            return None
        if br.status in ("cancelled", "completed"):
            return br
        stages = list(br.stages or ["script", "storyboard"])
        unit_cost = _estimate_batch_cost(1, stages)
        cap = float(br.budget_cap_cny or 0.0)
        cursor = dict(br.cursor_state or {})
        done_eps = set(int(x) for x in (cursor.get("done_eps") or []))
        skipped_eps = set(int(x) for x in (cursor.get("skipped_eps") or []))
        failed_map = dict(cursor.get("failed_eps") or {})
        ep_start = int(br.ep_start)
        ep_end = int(br.ep_end)
        use_dir_llm = bool(cursor.get("use_director_llm", False))
        br.status = "running"
        s.commit()

    for ep in range(ep_start, ep_end + 1):
        with Session() as s:
            br = s.get(jobs_db.BatchRun, batch_id)
            if br is None or br.status in ("paused", "cancelled"):
                return br
            if ep in done_eps:
                continue
            # 幂等跳过：若本集已有真实 AI 精写剧本且仅需 script/storyboard
            existing_sc = s.scalars(select(jobs_db.Script).where(
                jobs_db.Script.project_id == project_id,
                jobs_db.Script.episode_id == ep,
            )).first()
            existing_shots_n = int(s.scalar(select(func.count(jobs_db.Shot.id)).where(
                jobs_db.Shot.project_id == project_id,
                jobs_db.Shot.episode_id == ep,
            )) or 0)
            already_done = bool(
                existing_sc
                and (existing_sc.structure or {}).get("real_llm")
                and ("storyboard" not in stages or existing_shots_n > 0)
            )
            if already_done:
                done_eps.add(ep)
                skipped_eps.add(ep)
                br.skipped_eps = len(skipped_eps)
                br.current_ep = ep
                br.cursor_state = {
                    "done_eps": sorted(done_eps),
                    "skipped_eps": sorted(skipped_eps),
                    "failed_eps": failed_map,
                    "use_director_llm": use_dir_llm,
                }
                s.commit()
                continue

            # 预算硬熔断：下一集执行前即拦截，绝不超预算付费
            if cap > 0 and round(float(br.spent_cny or 0.0) + unit_cost, 4) > cap:
                br.status = "budget_paused"
                br.current_ep = ep
                br.error_summary = "已触达预算上限 ¥%.2f（当前已消耗 ¥%.2f，下一集第 %d 集预估 ¥%.2f），已安全暂停等待调高预算或续跑。" % (
                    cap, float(br.spent_cny or 0.0), ep, unit_cost)
                br.cursor_state = {
                    "done_eps": sorted(done_eps),
                    "skipped_eps": sorted(skipped_eps),
                    "failed_eps": failed_map,
                    "use_director_llm": use_dir_llm,
                }
                s.commit()
                return br

        # 执行本集剧本 + 连续分镜生成（复用统一入口，自动推进 O(1) 滚动记忆）
        try:
            if "script" in stages or "storyboard" in stages:
                rewrite_episode_script(project_id, {
                    "episode": ep,
                    "sync_shots": ("storyboard" in stages),
                    "use_director_llm": use_dir_llm,
                })
            with Session() as s:
                br = s.get(jobs_db.BatchRun, batch_id)
                done_eps.add(ep)
                br.completed_eps = len(done_eps) - len(skipped_eps)
                br.spent_cny = round(float(br.spent_cny or 0.0) + unit_cost, 2)
                br.current_ep = ep
                failed_map.pop(str(ep), None)
                br.failed_eps = len(failed_map)
                br.cursor_state = {
                    "done_eps": sorted(done_eps),
                    "skipped_eps": sorted(skipped_eps),
                    "failed_eps": failed_map,
                    "use_director_llm": use_dir_llm,
                }
                s.commit()
        except Exception as e:  # noqa: BLE001
            with Session() as s:
                br = s.get(jobs_db.BatchRun, batch_id)
                failed_map[str(ep)] = str(e)[:200]
                br.failed_eps = len(failed_map)
                br.current_ep = ep
                br.error_summary = "第 %d 集执行失败：%s" % (ep, str(e)[:180])
                br.cursor_state = {
                    "done_eps": sorted(done_eps),
                    "skipped_eps": sorted(skipped_eps),
                    "failed_eps": failed_map,
                    "use_director_llm": use_dir_llm,
                }
                s.commit()

    with Session() as s:
        br = s.get(jobs_db.BatchRun, batch_id)
        if br and br.status == "running":
            br.status = "completed" if not failed_map else "failed"
            s.commit()
        return br


def _serialize_batch(br):
    return {
        "id": br.id,
        "project_id": br.project_id,
        "ep_start": br.ep_start,
        "ep_end": br.ep_end,
        "total_eps": max(0, int(br.ep_end) - int(br.ep_start) + 1),
        "stages": br.stages or [],
        "status": br.status,
        "budget_cap_cny": float(br.budget_cap_cny or 0.0),
        "spent_cny": float(br.spent_cny or 0.0),
        "completed_eps": int(br.completed_eps or 0),
        "skipped_eps": int(br.skipped_eps or 0),
        "failed_eps": int(br.failed_eps or 0),
        "current_ep": int(br.current_ep or 0),
        "cursor_state": br.cursor_state or {},
        "error_summary": br.error_summary or "",
        "created_at": br.created_at.isoformat() if br.created_at else "",
        "updated_at": br.updated_at.isoformat() if br.updated_at else "",
    }


def _use_external_worker_queue_season() -> bool:
    return os.environ.get("AADO_USE_WORKER_QUEUE", "").strip().lower() in ("1", "true", "yes")


def execute_persisted_season_batch(project_id: int, batch_id: int) -> dict:
    """持久化多集批次执行入口（供独立 Worker 进程消费 season_batch 队列任务）。"""
    br = _execute_batch_range(project_id, batch_id)
    if br is None:
        return {"batch_id": batch_id, "status": "not_found"}
    return _serialize_batch(br)


def _enqueue_season_batch_job(project_id: int, batch_id: int, ep_start: int, ep_end: int) -> dict:
    """将多集批量生产任务统一写入 PG jobs 表（type='season_batch'），消除 API 进程同步长阻塞。"""
    import time as _t
    with Session() as s:
        existing = s.scalars(select(jobs_db.Job).where(
            jobs_db.Job.project_id == str(int(project_id)),
            jobs_db.Job.batch_id == int(batch_id),
            jobs_db.Job.type == "season_batch",
            jobs_db.Job.status.in_(("queued", "running")),
        ).order_by(jobs_db.Job.id.desc())).first()
        if existing is not None:
            return {"job_id": existing.id, "queued": True}
        row = jobs_db.Job(
            project_id=str(int(project_id)),
            episode_id=int(ep_start),
            batch_id=int(batch_id),
            type="season_batch",
            status="queued",
            available_at=int(_t.time()),
            attempt_limit=2,
            priority=5,
            idempotency_key="season_batch:p%d:b%d:%d" % (project_id, batch_id, int(_t.time() * 1000)),
            payload={"project_id": int(project_id), "batch_id": int(batch_id), "ep_start": int(ep_start), "ep_end": int(ep_end)},
            checkpoint={"step": "queued", "message": "已入队第 %d–%d 集批量生产（Worker 队列）…" % (ep_start, ep_end)},
        )
        s.add(row)
        s.commit()
        return {"job_id": row.id, "queued": True}


@router.post("/api/dramas/{project_id}/season/batch-run")
def start_season_batch(project_id: int, body: dict = None):
    """按集区间发起可恢复批次生产（单批 ≤20 集护栏；支持 dry_run 费用预估、预算硬熔断与生产 Worker 异步队列）。"""
    body = body or {}
    ep_start = max(1, int(body.get("ep_start") or 1))
    ep_end = max(ep_start, int(body.get("ep_end") or ep_start))
    if (ep_end - ep_start + 1) > 20:
        raise HTTPException(status_code=422, detail="为防止失控扣费，单次批次最多 20 集，请分批运行（如 1–20、21–40）")
    raw_stages = [str(x).strip() for x in (body.get("stages") or ["script", "storyboard"]) if str(x).strip()]
    unsupported = [x for x in raw_stages if x not in ("script", "storyboard")]
    if unsupported and not bool(body.get("dry_run", False)):
        raise HTTPException(
            status_code=422,
            detail="批量区间任务当前仅执行 script/storyboard 阶段（不支持的阶段：%s）；单集完整出图/配音/视频/MP4 请使用「一键自动制作本集」" % ",".join(unsupported),
        )
    stages = [x for x in raw_stages if x in _STAGE_UNIT_COST_CNY]
    if not stages:
        stages = ["script", "storyboard"]
    budget_cap = max(0.0, float(body.get("budget_cap_cny") or 0.0))
    dry_run = bool(body.get("dry_run", False))
    use_dir_llm = bool(body.get("use_director_llm", False))
    use_async = bool(body.get("async_queue")) or (
        _use_external_worker_queue_season() and not bool(body.get("sync", False))
    )

    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        max_eps = max(1, int(p.episodes or 6))
        if ep_end > max_eps:
            ep_end = max_eps
        count = ep_end - ep_start + 1
        est_cny = _estimate_batch_cost(count, stages)
        if dry_run:
            return {
                "dry_run": True,
                "project_id": project_id,
                "ep_start": ep_start,
                "ep_end": ep_end,
                "total_eps": count,
                "stages": stages,
                "estimated_cny": est_cny,
                "budget_cap_cny": budget_cap,
                "within_budget": (budget_cap <= 0 or est_cny <= budget_cap),
            }
        br = jobs_db.BatchRun(
            project_id=project_id,
            ep_start=ep_start,
            ep_end=ep_end,
            stages=stages,
            status=("queued" if use_async else "running"),
            budget_cap_cny=budget_cap,
            spent_cny=0.0,
            current_ep=ep_start,
            cursor_state={"done_eps": [], "skipped_eps": [], "failed_eps": {}, "use_director_llm": use_dir_llm},
        )
        s.add(br)
        s.commit()
        bid = br.id
        br_snap = _serialize_batch(br)

    if use_async:
        qinfo = _enqueue_season_batch_job(project_id, bid, ep_start, ep_end)
        br_snap["queued"] = True
        br_snap["job_id"] = qinfo["job_id"]
        br_snap["worker_mode"] = "external_worker"
        return br_snap

    br_final = _execute_batch_range(project_id, bid)
    return _serialize_batch(br_final)


@router.get("/api/dramas/{project_id}/season/batch-runs")
def list_season_batches(project_id: int):
    with Session() as s:
        rows = s.scalars(select(jobs_db.BatchRun).where(
            jobs_db.BatchRun.project_id == project_id).order_by(jobs_db.BatchRun.id.desc()).limit(20)).all()
    return {"items": [_serialize_batch(r) for r in rows]}


@router.get("/api/dramas/{project_id}/season/batch-runs/{batch_id}")
def get_season_batch(project_id: int, batch_id: int):
    with Session() as s:
        br = s.get(jobs_db.BatchRun, batch_id)
        if br is None or br.project_id != project_id:
            raise HTTPException(status_code=404, detail="批次不存在")
        return _serialize_batch(br)


@router.post("/api/dramas/{project_id}/season/batch-runs/{batch_id}/{action}")
def control_season_batch(project_id: int, batch_id: int, action: str, body: dict = None):
    """控制批次状态：resume（支持调高预算后零重复续跑）/ pause / cancel。"""
    body = body or {}
    if action not in ("resume", "pause", "cancel"):
        raise HTTPException(status_code=422, detail="不支持的操作：%s" % action)
    with Session() as s:
        br = s.get(jobs_db.BatchRun, batch_id)
        if br is None or br.project_id != project_id:
            raise HTTPException(status_code=404, detail="批次不存在")
        if action == "pause":
            br.status = "paused"
            s.commit()
            return _serialize_batch(br)
        if action == "cancel":
            br.status = "cancelled"
            s.commit()
            return _serialize_batch(br)
        # resume
        use_async = bool(body.get("async_queue")) or (
            _use_external_worker_queue_season() and not bool(body.get("sync", False))
        )
        if body.get("budget_cap_cny") is not None:
            br.budget_cap_cny = max(0.0, float(body["budget_cap_cny"]))
        br.status = "queued" if use_async else "running"
        br.error_summary = ""
        s.commit()
        br_snap = _serialize_batch(br)
        ep_s, ep_e = int(br.ep_start), int(br.ep_end)
    if use_async:
        qinfo = _enqueue_season_batch_job(project_id, batch_id, ep_s, ep_e)
        br_snap["queued"] = True
        br_snap["job_id"] = qinfo["job_id"]
        br_snap["worker_mode"] = "external_worker"
        return br_snap
    br_final = _execute_batch_range(project_id, batch_id)
    return _serialize_batch(br_final)

