"""运营与协同工作台路由：团队/RBAC、任务队列、生成台、分发、审片、字幕、模板、结算、营销与爆款库。"""
from fastapi import APIRouter
from apps.api.core import *  # noqa: F401,F403
from apps.api.core import (
    _active_admin_count, _model_config, _paginate, _project_model_config,
    _record_usage, _require_admin, _role_for, _user_json, resolve_hook,
)
from apps.api.routers.projects import run_project

router = APIRouter()

@router.get("/api/team")
def list_team(limit: Optional[int] = None, offset: int = 0):
    with Session() as s:
        users = s.scalars(select(jobs_db.User).order_by(jobs_db.User.id)).all()
    items = [_user_json(u) for u in users]
    page, total, lim, off = _paginate(items, limit, offset)
    return {"items": page, "total": total, "limit": lim, "offset": off,
            "summary": {"active": sum(1 for u in items if u["active"]),
                        "admins": sum(1 for u in items if u["role"] == "admin"),
                        "inactive": sum(1 for u in items if not u["active"])},
            "roles": ROLES}


@router.post("/api/team")
def create_member(body: dict, request: Request):
    _require_admin(request)
    username = str(body.get("username") or "").strip()
    password = str(body.get("password") or "")
    role = str(body.get("role") or "writer")
    if len(username) < 3:
        raise HTTPException(status_code=422, detail="用户名至少 3 个字符")
    if len(password) < 6:
        raise HTTPException(status_code=422, detail="密码至少 6 个字符")
    if role not in ROLES:
        raise HTTPException(status_code=422, detail="角色非法")
    with Session() as s:
        existing = s.scalars(select(jobs_db.User).where(
            jobs_db.User.username == username)).first()
        if existing:
            raise HTTPException(status_code=409, detail="用户名已存在")
        u = jobs_db.User(username=username, password_hash=auth.hash_password(password),
                         role=role, active=True)
        s.add(u)
        s.commit()
        return _user_json(u)


@router.patch("/api/team/{user_id}")
def update_member(user_id: int, body: dict, request: Request):
    _require_admin(request)
    with Session() as s:
        u = s.get(jobs_db.User, user_id)
        if u is None:
            raise HTTPException(status_code=404, detail="成员不存在")
        current = getattr(request.state, "username", "")
        new_role = str(body.get("role") or u.role)
        if new_role not in ROLES:
            raise HTTPException(status_code=422, detail="角色非法")
        new_active = bool(body.get("active", u.active))
        if u.username == current and (not new_active or new_role != "admin"):
            raise HTTPException(status_code=409, detail="不能停用或降级当前登录账户")
        if u.role == "admin" and (new_role != "admin" or not new_active):
            if _active_admin_count(s) <= 1:
                raise HTTPException(status_code=409, detail="必须保留至少一名启用中的管理员")
        u.role = new_role
        u.active = new_active
        if body.get("password"):
            password = str(body.get("password"))
            if len(password) < 6:
                raise HTTPException(status_code=422, detail="密码至少 6 个字符")
            u.password_hash = auth.hash_password(password)
        s.commit()
        return _user_json(u)


@router.delete("/api/team/{user_id}")
def delete_member(user_id: int, request: Request):
    _require_admin(request)
    with Session() as s:
        u = s.get(jobs_db.User, user_id)
        if u is None:
            raise HTTPException(status_code=404, detail="成员不存在")
        if u.username == getattr(request.state, "username", ""):
            raise HTTPException(status_code=409, detail="不能删除当前登录账户")
        if u.role == "admin" and _active_admin_count(s) <= 1:
            raise HTTPException(status_code=409, detail="必须保留至少一名启用中的管理员")
        s.delete(u)
        s.commit()
    return {"deleted": True, "id": user_id}


@router.post("/api/drama-jobs")
def enqueue_job(body: CreateJob):
    q = jobs_db.SqlQueue(Session)
    row = q.enqueue(project_id=body.project_id, episode_id=body.episode_id,
                    shot_id=body.shot_id, type=body.type,
                    idempotency_key=body.idempotency_key, priority=body.priority)
    return {"id": row.id, "status": row.status}


class ResolveJob(BaseModel):
    approve: bool
    reason_code: Optional[str] = None


class CancelJob(BaseModel):
    epoch: int


@router.post("/api/drama-jobs/{job_id}/retry")
def retry_job(job_id: int):
    q = jobs_db.SqlQueue(Session)
    try:
        ok = q.retry(job_id)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=409, detail=str(e))
    if not ok:
        raise HTTPException(status_code=409, detail="重试预算耗尽")
    return {"id": job_id, "status": "queued"}


@router.post("/api/drama-jobs/{job_id}/cancel")
def cancel_job(job_id: int, body: CancelJob):
    q = jobs_db.SqlQueue(Session)
    try:
        q.cancel(job_id, body.epoch)
    except jobs_db.QueueError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=409, detail=str(e))
    return {"id": job_id, "status": "cancelled"}


@router.post("/api/drama-jobs/{job_id}/resolve")
def resolve_job(job_id: int, body: ResolveJob):
    q = jobs_db.SqlQueue(Session)
    try:
        q.resolve_human(job_id, body.approve, body.reason_code)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=409, detail=str(e))
    return {"id": job_id, "status": "completed" if body.approve else "failed"}


PLAYGROUND_KINDS = ("图像生成", "文生视频", "图生视频", "参考生视频", "配音", "配乐")


_PG_KIND_MAP = {
    "图像生成": "image",
    "文生视频": "video",
    "图生视频": "video",
    "参考生视频": "video",
    "配音": "tts",
    "配乐": "music",
}


@router.get("/api/playground/kinds")
def playground_kinds():
    return {"kinds": list(PLAYGROUND_KINDS)}


@router.post("/api/playground/generate")
def playground_generate(body: dict):
    from film.suppliers import adapter as sup_adapter
    kind = body.get("kind", "图像生成")
    prompt = (body.get("prompt") or "").strip()
    if kind not in PLAYGROUND_KINDS:
        raise HTTPException(status_code=422, detail="非法生成类型")
    if not prompt:
        raise HTTPException(status_code=422, detail="提示词必填")
    refs = [str(u).strip() for u in (body.get("reference_images") or []) if str(u).strip()]
    if body.get("reference_image"):
        refs.insert(0, str(body["reference_image"]).strip())
    sup_kind = _PG_KIND_MAP[kind]
    cfg = _model_config.get(sup_kind, {})
    ad = sup_adapter.make_adapter(sup_kind, cfg)
    real_mode = not isinstance(ad, sup_adapter.MockProvider)
    import hashlib
    key = "mock/pg_%s.png" % hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:10]
    model_used = body.get("model") or (cfg.get("model") if real_mode else "演示数据")
    status = "已完成"
    if real_mode:
        try:
            payload = {"prompt": prompt, "reference_images": refs}
            if body.get("voice"):
                payload["voice"] = body["voice"]
            with sup_call_logger.call_context(action="playground_" + sup_kind):
                sub = ad.submit(payload)
            if sub.get("status") == "done" and sub.get("url"):
                _mk = "audio" if sup_kind == "tts" else ("video" if sup_kind == "video" else "image")
                _ext = ".mp3" if _mk == "audio" else (".mp4" if _mk == "video" else ".png")
                key = media_cache.persist_remote_media(sub["url"], kind=_mk, default_ext=_ext)
                status = "已完成"
            elif sub.get("task_id") and sub.get("status") == "submitted":
                key = "task:%s" % sub["task_id"]
                status = "生成中"
            else:
                key = sub.get("url") or key
        except Exception as e:  # noqa: BLE001
            raise HTTPException(status_code=502, detail="调用真实模型失败：%s" % e)
    with Session() as s:
        t = jobs_db.PlaygroundTask(kind=kind, prompt=prompt, model=model_used,
                                   status=status, result_key=key)
        s.add(t)
        if real_mode and status == "已完成":
            _record_usage(s, sup_kind, "playground_" + kind, model_used,
                          usage=sub.get("usage") if isinstance(sub, dict) else None,
                          image_count=(sub.get("image_count") or 1) if sup_kind == "image" else 0,
                          audio_chars=(sub.get("audio_chars") or len(prompt)) if sup_kind == "tts" else 0,
                          elapsed_ms=(sub.get("elapsed_ms") or 0) if isinstance(sub, dict) else 0)
        s.commit()
        tid = t.id
    return {"id": tid, "status": status, "result_key": key, "model": model_used, "real": real_mode}


@router.post("/api/playground/tasks/{task_id}/refresh")
def playground_refresh(task_id: int):
    """刷新异步视频/音频生成任务状态；完成后回填真实媒体 URL。"""
    from film.suppliers import adapter as sup_adapter
    with Session() as s:
        t = s.get(jobs_db.PlaygroundTask, task_id)
        if t is None:
            raise HTTPException(status_code=404, detail="任务不存在")
        rk = str(t.result_key or "")
        if not rk.startswith("task:"):
            return {"id": t.id, "status": t.status, "result_key": rk}
        remote_id = rk[5:]
        sup_kind = _PG_KIND_MAP.get(t.kind, "video")
        ad = sup_adapter.make_adapter(sup_kind, _model_config.get(sup_kind, {}))
        if isinstance(ad, sup_adapter.MockProvider):
            t.status = "已完成"
            s.commit()
            return {"id": t.id, "status": t.status, "result_key": rk}
        try:
            with sup_call_logger.call_context(action="playground_" + sup_kind + "_poll"):
                q = ad.query(remote_id)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(status_code=502, detail="查询任务状态失败：%s" % e)
        if q.get("status") == "done":
            was_done = (t.status == "已完成")
            t.status = "已完成"
            if q.get("url"):
                _mk = "video" if sup_kind == "video" else ("audio" if sup_kind == "tts" else "image")
                _ext = ".mp4" if _mk == "video" else (".mp3" if _mk == "audio" else ".png")
                t.result_key = media_cache.persist_remote_media(q["url"], kind=_mk, default_ext=_ext)
            if not was_done:
                _record_usage(s, sup_kind, "playground_" + t.kind, t.model or "",
                              usage=q.get("usage"),
                              video_seconds=(q.get("usage") or {}).get("video_duration") or (5.0 if sup_kind == "video" else 0.0))
        elif q.get("status") == "failed":
            t.status = "失败"
        s.commit()
        return {"id": t.id, "status": t.status, "result_key": t.result_key}


@router.get("/api/playground/tasks")
def playground_tasks():
    with Session() as s:
        rows = s.scalars(select(jobs_db.PlaygroundTask).order_by(
            jobs_db.PlaygroundTask.id.desc()).limit(50)).all()
    return [{"id": r.id, "kind": r.kind, "prompt": r.prompt, "model": r.model,
             "status": r.status, "result_key": r.result_key,
             "created_at": r.created_at.isoformat() if r.created_at else ""} for r in rows]


@router.post("/api/demos/seed")
def seed_demo():
    """创建示例项目（幂等）：一键体验 19 阶段全流程。"""
    with Session() as s:
        existing = s.scalars(select(jobs_db.Project).where(
            jobs_db.Project.title == "示例 · 回声")).first()
        if existing:
            return {"id": existing.id, "created": False}
        p = jobs_db.Project(title="示例 · 回声", logline="都市悬疑：失忆调音师卷入命案，真相藏在自己失忆的那一夜",
                            platform="短剧平台", rating="12+", genre="悬疑", style="写实",
                            episodes=6, minutes=30,
                            delivery_spec={"master": "2.39:1", "platform": "16:9", "derived": "9:16", "optional": []},
                            pilot_mode=False, status="draft")
        s.add(p); s.commit(); pid = p.id
    run_project(pid)
    return {"id": pid, "created": True}


@router.get("/api/notifications")
def notifications():
    """待办聚合：失败/待人工任务、未运行项目、预算预警。"""
    items = []
    with Session() as s:
        projs = {p.id: p for p in s.scalars(select(jobs_db.Project)).all()}
        rows = s.scalars(select(jobs_db.Job).where(
            jobs_db.Job.status.in_(("failed", "waiting_human", "retry_exhausted")))
            .order_by(jobs_db.Job.id.desc()).limit(30)).all()
        for r in rows:
            p = projs.get(r.project_id)
            items.append({"type": "job", "severity": "bad" if r.status in ("failed", "retry_exhausted") else "warn",
                          "title": "任务" + ("失败" if r.status == "failed" else ("待人工" if r.status == "waiting_human" else "重试耗尽")),
                          "detail": "%s · %s" % ((p.title if p else ""), r.type),
                          "link_project": r.project_id})
        ran_pids = {r[0] for r in s.query(jobs_db.Run.project_id).distinct().all()}
        for pid, p in projs.items():
            if pid not in ran_pids:
                items.append({"type": "project", "severity": "warn", "title": "项目尚未运行流水线",
                              "detail": p.title, "link_project": pid})
    return {"items": items, "count": len(items)}


@router.get("/api/distributions/channels")
def distribution_channels():
    return fmt.public_channels()


def _parse_dt(v):
    if not v:
        return None
    s = str(v).strip().replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        raise HTTPException(status_code=422, detail="时间格式不正确")


def _dist_json(r, projs):
    m = r.metrics or {}
    return {"id": r.id, "project_id": r.project_id, "project": projs.get(r.project_id, ""),
            "channel_key": r.channel_key, "channel_name": r.channel_name, "status": r.status,
            "scheduled_at": r.scheduled_at.isoformat() if r.scheduled_at else "",
            "published_at": r.published_at.isoformat() if r.published_at else "",
            "external_url": r.external_url or "",
            "metrics": {"views": int(m.get("views") or 0), "likes": int(m.get("likes") or 0),
                        "completion_rate": float(m.get("completion_rate") or 0),
                        "revenue": float(m.get("revenue") or 0)},
            "note": r.note or "",
            "updated_at": r.updated_at.isoformat() if r.updated_at else ""}


@router.get("/api/distributions")
def list_distributions(project_id: Optional[int] = None, channel_key: str = "",
                       status: str = "", limit: Optional[int] = None, offset: int = 0):
    with Session() as s:
        projs = {p.id: p.title for p in s.scalars(select(jobs_db.Project)).all()}
        q = select(jobs_db.Distribution)
        if project_id:
            q = q.where(jobs_db.Distribution.project_id == project_id)
        if channel_key:
            q = q.where(jobs_db.Distribution.channel_key == channel_key)
        if status:
            q = q.where(jobs_db.Distribution.status == status)
        rows = s.scalars(q.order_by(jobs_db.Distribution.updated_at.desc())).all()
        items = [_dist_json(r, projs) for r in rows]
    total_views = sum(i["metrics"]["views"] for i in items)
    total_revenue = sum(i["metrics"]["revenue"] for i in items)
    by_channel = []
    for ch in fmt.DISTRIBUTION_CHANNELS:
        sub = [i for i in items if i["channel_key"] == ch]
        by_channel.append({"key": ch, "name": fmt.PLATFORMS[ch]["name"],
                           "count": len(sub),
                           "views": sum(i["metrics"]["views"] for i in sub),
                           "revenue": sum(i["metrics"]["revenue"] for i in sub)})
    page, total, lim, off = _paginate(items, limit, offset)
    return {"items": page, "total": total, "limit": lim, "offset": off,
            "channels": fmt.public_channels()["channels"],
            "summary": {"total": total,
                        "published": sum(1 for i in items if i["status"] == "已发布"),
                        "scheduled": sum(1 for i in items if i["status"] == "已排期"),
                        "views": total_views, "revenue": round(total_revenue, 2),
                        "by_channel": by_channel}}


@router.post("/api/distributions")
def create_distribution(body: dict):
    try:
        project_id = int(body.get("project_id"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="project_id 非法")
    channel = str(body.get("channel_key") or "")
    if channel not in fmt.DISTRIBUTION_CHANNELS:
        raise HTTPException(status_code=422, detail="分发渠道非法")
    scheduled = _parse_dt(body.get("scheduled_at"))
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        row = jobs_db.Distribution(project_id=project_id, channel_key=channel,
                                   channel_name=fmt.PLATFORMS[channel]["name"],
                                   status="已排期" if scheduled else "待排期",
                                   scheduled_at=scheduled, metrics={},
                                   note=str(body.get("note") or "")[:512])
        s.add(row)
        s.commit()
        projs = {p.id: p.title}
        return _dist_json(row, projs)


@router.patch("/api/distributions/{dist_id}")
def update_distribution(dist_id: int, body: dict):
    with Session() as s:
        r = s.get(jobs_db.Distribution, dist_id)
        if r is None:
            raise HTTPException(status_code=404, detail="分发记录不存在")
        if "status" in body:
            st = str(body.get("status") or "")
            if st not in ("待排期", "已排期", "已发布", "已下架"):
                raise HTTPException(status_code=422, detail="分发状态非法")
            r.status = st
            if st == "已发布" and not r.published_at:
                r.published_at = datetime.utcnow()
        if "scheduled_at" in body:
            r.scheduled_at = _parse_dt(body.get("scheduled_at"))
        if "external_url" in body:
            r.external_url = str(body.get("external_url") or "")[:512]
        if "note" in body:
            r.note = str(body.get("note") or "")[:512]
        if "metrics" in body:
            m = dict(r.metrics or {})
            src = body.get("metrics") or {}
            for k in ("views", "likes"):
                if k in src:
                    try:
                        m[k] = max(0, int(src[k]))
                    except (TypeError, ValueError):
                        raise HTTPException(status_code=422, detail="%s 需为非负整数" % k)
            if "revenue" in src:
                try:
                    m["revenue"] = max(0.0, float(src["revenue"]))
                except (TypeError, ValueError):
                    raise HTTPException(status_code=422, detail="revenue 需为非负数")
            if "completion_rate" in src:
                try:
                    m["completion_rate"] = max(0.0, min(100.0, float(src["completion_rate"])))
                except (TypeError, ValueError):
                    raise HTTPException(status_code=422, detail="completion_rate 需为 0–100")
            r.metrics = m
        s.commit()
        projs = {p.id: p.title for p in s.scalars(select(jobs_db.Project)).all()}
        return _dist_json(r, projs)


@router.delete("/api/distributions/{dist_id}")
def delete_distribution(dist_id: int):
    with Session() as s:
        r = s.get(jobs_db.Distribution, dist_id)
        if r is None:
            raise HTTPException(status_code=404, detail="分发记录不存在")
        s.delete(r)
        s.commit()
    return {"deleted": True, "id": dist_id}


REVIEW_TARGETS = {"project": "项目", "episode": "剧集", "shot": "镜头", "delivery": "交付"}


def _review_json(r, projs):
    return {"id": r.id, "project_id": r.project_id, "project": projs.get(r.project_id, ""),
            "target_type": r.target_type, "target_label": REVIEW_TARGETS.get(r.target_type, r.target_type),
            "target_ref": r.target_ref or "", "title": r.title, "status": r.status,
            "reviewer": r.reviewer or "", "comment": r.comment or "",
            "created_at": r.created_at.isoformat() if r.created_at else "",
            "updated_at": r.updated_at.isoformat() if r.updated_at else ""}


@router.get("/api/reviews")
def list_reviews(project_id: Optional[int] = None, status: str = "",
                 limit: Optional[int] = None, offset: int = 0):
    with Session() as s:
        projs = {p.id: p.title for p in s.scalars(select(jobs_db.Project)).all()}
        q = select(jobs_db.Review)
        if project_id:
            q = q.where(jobs_db.Review.project_id == project_id)
        if status:
            q = q.where(jobs_db.Review.status == status)
        rows = s.scalars(q.order_by(jobs_db.Review.updated_at.desc())).all()
        items = [_review_json(r, projs) for r in rows]
    page, total, lim, off = _paginate(items, limit, offset)
    return {"items": page, "total": total, "limit": lim, "offset": off,
            "summary": {"total": total,
                        "pending": sum(1 for i in items if i["status"] == "待审"),
                        "approved": sum(1 for i in items if i["status"] == "通过"),
                        "rejected": sum(1 for i in items if i["status"] == "驳回")}}


@router.post("/api/reviews")
def create_review(body: dict):
    try:
        project_id = int(body.get("project_id"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="project_id 非法")
    target_type = str(body.get("target_type") or "project")
    if target_type not in REVIEW_TARGETS:
        raise HTTPException(status_code=422, detail="审核对象类型非法")
    title = str(body.get("title") or "").strip()
    if not title:
        raise HTTPException(status_code=422, detail="审核标题必填")
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        row = jobs_db.Review(project_id=project_id, target_type=target_type,
                             target_ref=str(body.get("target_ref") or "")[:64],
                             title=title[:128], status="待审",
                             comment=str(body.get("comment") or "")[:1024])
        s.add(row)
        s.commit()
        return _review_json(row, {p.id: p.title})


@router.patch("/api/reviews/{review_id}")
def update_review(review_id: int, body: dict):
    with Session() as s:
        r = s.get(jobs_db.Review, review_id)
        if r is None:
            raise HTTPException(status_code=404, detail="审核记录不存在")
        if "status" in body:
            st = str(body.get("status") or "")
            if st not in ("待审", "通过", "驳回"):
                raise HTTPException(status_code=422, detail="审核状态非法")
            r.status = st
            r.reviewer = str(body.get("reviewer") or ADMIN_USERNAME)[:64]
        if "comment" in body:
            r.comment = str(body.get("comment") or "")[:1024]
        s.commit()
        projs = {p.id: p.title for p in s.scalars(select(jobs_db.Project)).all()}
        return _review_json(r, projs)


@router.delete("/api/reviews/{review_id}")
def delete_review(review_id: int):
    with Session() as s:
        r = s.get(jobs_db.Review, review_id)
        if r is None:
            raise HTTPException(status_code=404, detail="审核记录不存在")
        s.delete(r)
        s.commit()
    return {"deleted": True, "id": review_id}


SUBTITLE_STATUSES = ("待翻译", "翻译中", "待校对", "已完成")


SUBTITLE_LANGUAGES = {"zh": "中文", "en": "English", "ja": "日本語",
                      "ko": "한국어", "es": "Español", "pt": "Português"}


def _sub_json(t, projs):
    cues = t.cues or []
    duration = max([float(c.get("end") or 0) for c in cues] or [0])
    return {"id": t.id, "project_id": t.project_id, "project": projs.get(t.project_id, ""),
            "episode_id": t.episode_id, "language": t.language,
            "language_name": SUBTITLE_LANGUAGES.get(t.language, t.language),
            "source_language": t.source_language or "", "status": t.status,
            "cue_count": len(cues), "duration": round(duration, 2),
            "updated_at": t.updated_at.isoformat() if t.updated_at else ""}


def _get_track(s, track_id):
    t = s.get(jobs_db.SubtitleTrack, track_id)
    if t is None:
        raise HTTPException(status_code=404, detail="字幕轨不存在")
    return t


@router.get("/api/subtitles")
def list_subtitles(project_id: Optional[int] = None, episode_id: Optional[int] = None,
                   limit: Optional[int] = None, offset: int = 0):
    with Session() as s:
        projs = {p.id: p.title for p in s.scalars(select(jobs_db.Project)).all()}
        q = select(jobs_db.SubtitleTrack)
        if project_id:
            q = q.where(jobs_db.SubtitleTrack.project_id == project_id)
        if episode_id:
            q = q.where(jobs_db.SubtitleTrack.episode_id == episode_id)
        rows = s.scalars(q.order_by(jobs_db.SubtitleTrack.updated_at.desc())).all()
        items = [_sub_json(t, projs) for t in rows]
    page, total, lim, off = _paginate(items, limit, offset)
    return {"items": page, "total": total, "limit": lim, "offset": off,
            "languages": SUBTITLE_LANGUAGES, "statuses": list(SUBTITLE_STATUSES)}


@router.get("/api/subtitles/{track_id}")
def get_subtitle(track_id: int):
    with Session() as s:
        t = _get_track(s, track_id)
        projs = {p.id: p.title for p in s.scalars(select(jobs_db.Project)).all()}
        return {**_sub_json(t, projs), "cues": t.cues or []}


@router.post("/api/subtitles")
def create_subtitle(body: dict):
    try:
        project_id = int(body.get("project_id"))
        episode_id = int(body.get("episode_id") or 1)
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="project_id / episode_id 非法")
    language = str(body.get("language") or "zh")
    if language not in SUBTITLE_LANGUAGES:
        raise HTTPException(status_code=422, detail="语言不支持")
    try:
        cues = subtitle_mod.validate_cues(body.get("cues") or [])
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        existing = s.scalars(select(jobs_db.SubtitleTrack).where(
            jobs_db.SubtitleTrack.project_id == project_id,
            jobs_db.SubtitleTrack.episode_id == episode_id,
            jobs_db.SubtitleTrack.language == language)).first()
        if existing:
            raise HTTPException(status_code=409, detail="该集该语言字幕轨已存在")
        t = jobs_db.SubtitleTrack(project_id=project_id, episode_id=episode_id,
                                  language=language, source_language=language,
                                  status="已完成" if cues else "待翻译", cues=cues)
        s.add(t)
        s.commit()
        return _sub_json(t, {p.id: p.title})


@router.post("/api/subtitles/import")
def import_subtitle(body: dict):
    import base64
    try:
        project_id = int(body.get("project_id"))
        episode_id = int(body.get("episode_id") or 1)
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="project_id / episode_id 非法")
    language = str(body.get("language") or "zh")
    if language not in SUBTITLE_LANGUAGES:
        raise HTTPException(status_code=422, detail="语言不支持")
    try:
        data = base64.b64decode(str(body.get("content_b64") or ""), validate=False)
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=422, detail="文件内容不是有效的 base64")
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="SRT 文件过大（上限 5 MB）")
    text, _enc = novel_parser.decode_bytes(data)
    cues = subtitle_mod.parse_srt(text)
    if not cues:
        raise HTTPException(status_code=422, detail="未识别到有效字幕")
    try:
        cues = subtitle_mod.validate_cues(cues)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        t = s.scalars(select(jobs_db.SubtitleTrack).where(
            jobs_db.SubtitleTrack.project_id == project_id,
            jobs_db.SubtitleTrack.episode_id == episode_id,
            jobs_db.SubtitleTrack.language == language)).first()
        if t is None:
            t = jobs_db.SubtitleTrack(project_id=project_id, episode_id=episode_id,
                                      language=language, source_language=language)
            s.add(t)
        t.cues = cues
        t.status = "待校对"
        s.commit()
        return {**_sub_json(t, {p.id: p.title}), "imported": len(cues)}


@router.patch("/api/subtitles/{track_id}")
def update_subtitle(track_id: int, body: dict):
    with Session() as s:
        t = _get_track(s, track_id)
        if "status" in body:
            st = str(body.get("status") or "")
            if st not in SUBTITLE_STATUSES:
                raise HTTPException(status_code=422, detail="字幕状态非法")
            t.status = st
        if "source_language" in body:
            t.source_language = str(body.get("source_language") or "")[:16]
        if "cues" in body:
            try:
                t.cues = subtitle_mod.validate_cues(body.get("cues") or [])
            except ValueError as e:
                raise HTTPException(status_code=422, detail=str(e))
        s.commit()
        projs = {p.id: p.title for p in s.scalars(select(jobs_db.Project)).all()}
        return {**_sub_json(t, projs), "cues": t.cues or []}


@router.post("/api/subtitles/{track_id}/duplicate")
def duplicate_subtitle(track_id: int, body: dict):
    language = str(body.get("language") or "")
    if language not in SUBTITLE_LANGUAGES:
        raise HTTPException(status_code=422, detail="语言不支持")
    with Session() as s:
        src = _get_track(s, track_id)
        if src.language == language:
            raise HTTPException(status_code=409, detail="目标语言与源语言相同")
        existing = s.scalars(select(jobs_db.SubtitleTrack).where(
            jobs_db.SubtitleTrack.project_id == src.project_id,
            jobs_db.SubtitleTrack.episode_id == src.episode_id,
            jobs_db.SubtitleTrack.language == language)).first()
        if existing:
            raise HTTPException(status_code=409, detail="该语言字幕轨已存在")
        t = jobs_db.SubtitleTrack(project_id=src.project_id, episode_id=src.episode_id,
                                  language=language, source_language=src.language,
                                  status="待翻译", cues=src.cues or [])
        s.add(t)
        s.commit()
        projs = {p.id: p.title for p in s.scalars(select(jobs_db.Project)).all()}
        return _sub_json(t, projs)


@router.get("/api/subtitles/{track_id}/srt")
def export_subtitle(track_id: int):
    with Session() as s:
        t = _get_track(s, track_id)
        text = subtitle_mod.to_srt(t.cues or [])
    filename = "ep%d-%s.srt" % (t.episode_id, t.language)
    return PlainTextResponse(text, media_type="text/plain; charset=utf-8",
                             headers={"Content-Disposition": 'attachment; filename="%s"' % filename})


@router.delete("/api/subtitles/{track_id}")
def delete_subtitle(track_id: int):
    with Session() as s:
        t = _get_track(s, track_id)
        s.delete(t)
        s.commit()
    return {"deleted": True, "id": track_id}


TEMPLATE_CATEGORIES = ("分镜", "运镜", "风格", "对白", "提示词", "其他")


def _template_json(t):
    return {"id": t.id, "name": t.name, "category": t.category,
            "content": t.content, "tags": t.tags or [],
            "updated_at": t.updated_at.isoformat() if t.updated_at else ""}


def _norm_tags(v):
    if isinstance(v, str):
        v = [x.strip() for x in v.replace("，", ",").split(",")]
    if not isinstance(v, list):
        return []
    return [str(x).strip()[:24] for x in v if str(x).strip()][:10]


@router.get("/api/templates")
def list_templates(q: str = "", category: str = "",
                   limit: Optional[int] = None, offset: int = 0):
    with Session() as s:
        query = select(jobs_db.Template)
        if q.strip():
            like = "%" + q.strip() + "%"
            query = query.where(or_(jobs_db.Template.name.ilike(like),
                                    jobs_db.Template.content.ilike(like)))
        if category:
            query = query.where(jobs_db.Template.category == category)
        rows = s.scalars(query.order_by(jobs_db.Template.updated_at.desc())).all()
    items = [_template_json(t) for t in rows]
    page, total, lim, off = _paginate(items, limit, offset)
    return {"items": page, "total": total, "limit": lim, "offset": off,
            "categories": list(TEMPLATE_CATEGORIES)}


@router.post("/api/templates")
def create_template(body: dict):
    name = str(body.get("name") or "").strip()
    content = str(body.get("content") or "").strip()
    if not name:
        raise HTTPException(status_code=422, detail="模板名称必填")
    if not content:
        raise HTTPException(status_code=422, detail="模板内容必填")
    category = str(body.get("category") or "分镜")
    if category not in TEMPLATE_CATEGORIES:
        category = "其他"
    with Session() as s:
        t = jobs_db.Template(name=name[:128], category=category,
                             content=content[:4000], tags=_norm_tags(body.get("tags")))
        s.add(t)
        s.commit()
        return _template_json(t)


@router.patch("/api/templates/{template_id}")
def update_template(template_id: int, body: dict):
    with Session() as s:
        t = s.get(jobs_db.Template, template_id)
        if t is None:
            raise HTTPException(status_code=404, detail="模板不存在")
        if "name" in body:
            name = str(body.get("name") or "").strip()
            if not name:
                raise HTTPException(status_code=422, detail="模板名称必填")
            t.name = name[:128]
        if "content" in body:
            content = str(body.get("content") or "").strip()
            if not content:
                raise HTTPException(status_code=422, detail="模板内容必填")
            t.content = content[:4000]
        if "category" in body:
            category = str(body.get("category") or "其他")
            t.category = category if category in TEMPLATE_CATEGORIES else "其他"
        if "tags" in body:
            t.tags = _norm_tags(body.get("tags"))
        s.commit()
        return _template_json(t)


@router.delete("/api/templates/{template_id}")
def delete_template(template_id: int):
    with Session() as s:
        t = s.get(jobs_db.Template, template_id)
        if t is None:
            raise HTTPException(status_code=404, detail="模板不存在")
        s.delete(t)
        s.commit()
    return {"deleted": True, "id": template_id}


SETTLEMENT_TYPES = ("IAP", "IAA", "订阅", "分成", "其他")


def _settlement_json(s, projs):
    return {"id": s.id, "project_id": s.project_id, "project": projs.get(s.project_id, ""),
            "channel_key": s.channel_key, "channel_name": s.channel_name,
            "revenue_type": s.revenue_type, "amount": round(float(s.amount or 0), 2),
            "currency": s.currency or "CNY", "period": s.period or "",
            "note": s.note or "",
            "updated_at": s.updated_at.isoformat() if s.updated_at else ""}


@router.get("/api/settlements")
def list_settlements(project_id: Optional[int] = None, channel_key: str = "",
                     period: str = "", limit: Optional[int] = None, offset: int = 0):
    with Session() as s:
        projs = {p.id: p.title for p in s.scalars(select(jobs_db.Project)).all()}
        q = select(jobs_db.Settlement)
        if project_id:
            q = q.where(jobs_db.Settlement.project_id == project_id)
        if channel_key:
            q = q.where(jobs_db.Settlement.channel_key == channel_key)
        if period:
            q = q.where(jobs_db.Settlement.period == period)
        rows = s.scalars(q.order_by(jobs_db.Settlement.updated_at.desc())).all()
        items = [_settlement_json(x, projs) for x in rows]
    total = round(sum(i["amount"] for i in items), 2)
    by_type = [{"type": t, "amount": round(sum(i["amount"] for i in items
                                             if i["revenue_type"] == t), 2)}
               for t in SETTLEMENT_TYPES]
    by_channel = []
    for ch in fmt.DISTRIBUTION_CHANNELS:
        sub = [i for i in items if i["channel_key"] == ch]
        by_channel.append({"key": ch, "name": fmt.PLATFORMS[ch]["name"],
                           "count": len(sub),
                           "amount": round(sum(i["amount"] for i in sub), 2)})
    page, total_count, lim, off = _paginate(items, limit, offset)
    return {"items": page, "total": total_count, "limit": lim, "offset": off,
            "types": list(SETTLEMENT_TYPES),
            "channels": fmt.public_channels()["channels"],
            "summary": {"total": total, "by_type": by_type, "by_channel": by_channel}}


@router.post("/api/settlements")
def create_settlement(body: dict):
    try:
        project_id = int(body.get("project_id"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="project_id 非法")
    channel = str(body.get("channel_key") or "")
    if channel not in fmt.DISTRIBUTION_CHANNELS:
        raise HTTPException(status_code=422, detail="渠道非法")
    rtype = str(body.get("revenue_type") or "IAP")
    if rtype not in SETTLEMENT_TYPES:
        raise HTTPException(status_code=422, detail="收入类型非法")
    try:
        amount = float(body.get("amount") or 0)
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="金额非法")
    if amount < 0:
        raise HTTPException(status_code=422, detail="金额需为非负数")
    period = str(body.get("period") or "")[:7]
    if period and not (len(period) == 7 and period[4] == "-"):
        raise HTTPException(status_code=422, detail="账期格式应为 YYYY-MM")
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        row = jobs_db.Settlement(project_id=project_id, channel_key=channel,
                                 channel_name=fmt.PLATFORMS[channel]["name"],
                                 revenue_type=rtype, amount=amount, period=period,
                                 note=str(body.get("note") or "")[:512])
        s.add(row)
        s.commit()
        return _settlement_json(row, {p.id: p.title})


@router.patch("/api/settlements/{settlement_id}")
def update_settlement(settlement_id: int, body: dict):
    with Session() as s:
        r = s.get(jobs_db.Settlement, settlement_id)
        if r is None:
            raise HTTPException(status_code=404, detail="结算记录不存在")
        if "revenue_type" in body:
            rtype = str(body.get("revenue_type") or "")
            if rtype not in SETTLEMENT_TYPES:
                raise HTTPException(status_code=422, detail="收入类型非法")
            r.revenue_type = rtype
        if "amount" in body:
            try:
                amount = float(body.get("amount") or 0)
            except (TypeError, ValueError):
                raise HTTPException(status_code=422, detail="金额非法")
            if amount < 0:
                raise HTTPException(status_code=422, detail="金额需为非负数")
            r.amount = amount
        if "period" in body:
            period = str(body.get("period") or "")[:7]
            if period and not (len(period) == 7 and period[4] == "-"):
                raise HTTPException(status_code=422, detail="账期格式应为 YYYY-MM")
            r.period = period
        if "note" in body:
            r.note = str(body.get("note") or "")[:512]
        s.commit()
        projs = {p.id: p.title for p in s.scalars(select(jobs_db.Project)).all()}
        return _settlement_json(r, projs)


@router.delete("/api/settlements/{settlement_id}")
def delete_settlement(settlement_id: int):
    with Session() as s:
        r = s.get(jobs_db.Settlement, settlement_id)
        if r is None:
            raise HTTPException(status_code=404, detail="结算记录不存在")
        s.delete(r)
        s.commit()
    return {"deleted": True, "id": settlement_id}


def _marketing_kit(project_id):
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        shots = s.scalars(select(jobs_db.Shot).where(
            jobs_db.Shot.project_id == project_id).order_by(
            jobs_db.Shot.episode_id, jobs_db.Shot.shot_no)).all()
        scripts = s.scalars(select(jobs_db.Script).where(
            jobs_db.Script.project_id == project_id).order_by(
            jobs_db.Script.episode_id)).all()
    project = {"id": p.id, "title": p.title, "logline": p.logline, "genre": p.genre,
               "rating": p.rating, "platform": p.platform, "episodes": p.episodes,
               "minutes": p.minutes, "delivery_spec": p.delivery_spec or {},
               "episode_seconds": p.episode_seconds}
    shot_rows = [{"episode_id": sh.episode_id, "shot_no": sh.shot_no,
                  "characters": sh.characters or [], "dialogue": sh.dialogue,
                  "prompt": sh.prompt, "duration": sh.duration,
                  "status": sh.status} for sh in shots]
    scenes = [{**sc, "episode_id": script.episode_id}
              for script in scripts for sc in (script.scenes or [])]
    return marketing_mod.build_kit(project, scenes, shot_rows)


@router.get("/api/dramas/{project_id}/marketing-kit")
def marketing_kit(project_id: int):
    return _marketing_kit(project_id)


@router.get("/api/dramas/{project_id}/marketing-kit/promo.html")
def marketing_promo(project_id: int):
    kit = _marketing_kit(project_id)
    return HTMLResponse(marketing_mod.build_promo_html(kit))


@router.get("/api/dramas/{project_id}/marketing-kit.zip")
def marketing_zip(project_id: int):
    import io
    import zipfile
    kit = _marketing_kit(project_id)
    promo = marketing_mod.build_promo_html(kit)
    copy_lines = ["《%s》营销文案" % kit["project"]["title"], ""]
    copy_lines += ["标题："] + ["  " + t for t in kit["titles"]] + [""]
    copy_lines += ["钩子："] + ["  " + h for h in kit["hooks"]] + [""]
    for key, c in kit["captions"].items():
        copy_lines += ["[%s] %s" % (c["channel"], c["title"]), "  " + c["body"].replace("\n", " / "), ""]
    copy_lines += ["话题：%s" % kit["hashtags"], "", kit["disclaimer"]]
    trailer = {"beats": kit["trailer"]["beats"], "total_seconds": kit["trailer"]["total_seconds"],
               "disclaimer": kit["disclaimer"]}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("poster-9x16.svg", kit["posters"]["portrait"])
        z.writestr("poster-16x9.svg", kit["posters"]["landscape"])
        z.writestr("copy.txt", "\n".join(copy_lines))
        z.writestr("copy.json", json.dumps({"titles": kit["titles"], "hooks": kit["hooks"],
                                            "captions": kit["captions"],
                                            "hashtags": kit["hashtags"]},
                                           ensure_ascii=False, indent=2))
        z.writestr("trailer.json", json.dumps(trailer, ensure_ascii=False, indent=2))
        z.writestr("promo.html", promo)
        z.writestr("README.txt", kit["disclaimer"] + "\n")
    filename = "marketing-%s.zip" % project_id
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="%s"' % filename})


def _hit_json(c, full=False):
    f = hits_mod.FORMULAS.get(c.formula or "", {})
    d = {"id": c.id, "title": c.title, "platform": c.platform, "genre": c.genre,
         "heat_note": c.heat_note or "", "play_count": c.play_count,
         "verified": bool(c.verified),
         "formula": c.formula or "", "formula_name": f.get("name", ""),
         "formula_desc": f.get("desc", ""),
         "hook_type": c.hook_type or "", "cliffhanger_type": c.cliffhanger_type or "",
         "structure": c.structure or {}, "visual": c.visual or "",
         "why": c.why_text or "", "source_note": c.source_note or "",
         "confidence": (c.analysis_meta or {}).get("confidence"),
         "assessed": bool((c.analysis_meta or {}).get("bands")),
         "assessable": (c.analysis_meta or {}).get("assessable"),
         "missing": (c.analysis_meta or {}).get("missing", []),
         "has_summary": bool(c.summary),
         "updated_at": c.updated_at.isoformat() if c.updated_at else ""}
    if full:
        d["summary"] = c.summary or ""
        d["analysis_meta"] = c.analysis_meta or {}
    return d


def _hit_payload(body):
    formula = str(body.get("formula") or "")
    if formula and formula not in hits_mod.FORMULAS:
        raise HTTPException(status_code=422, detail="爆款配方非法")
    play_count = body.get("play_count")
    if play_count not in (None, ""):
        try:
            play_count = max(0, int(play_count))
        except (TypeError, ValueError):
            raise HTTPException(status_code=422, detail="播放量需为非负整数")
    else:
        play_count = None
    return {"title": str(body.get("title") or "").strip()[:128],
            "platform": str(body.get("platform") or "红果漫剧")[:64],
            "genre": str(body.get("genre") or "")[:64],
            "heat_note": str(body.get("heat_note") or "")[:512],
            "play_count": play_count, "verified": bool(body.get("verified")),
            "formula": formula,
            "hook_type": str(body.get("hook_type") or "")[:32],
            "cliffhanger_type": str(body.get("cliffhanger_type") or "")[:32],
            "structure": body.get("structure") if isinstance(body.get("structure"), dict) else {},
            "visual": str(body.get("visual") or "")[:512],
            "why_text": str(body.get("why") or body.get("why_text") or "")[:1024],
            "source_note": str(body.get("source_note") or "")[:512],
            "summary": str(body.get("summary") or "")[:4000],
            "analysis_meta": body.get("analysis_meta") if isinstance(body.get("analysis_meta"), dict) else {}}


@router.get("/api/hits")
def list_hits(q: str = "", genre: str = "", formula: str = "",
              limit: int = 12, offset: int = 0):
    limit = max(1, min(limit, 50))
    offset = max(0, offset)
    conds = []
    if q.strip():
        like = "%" + q.strip() + "%"
        conds.append(or_(jobs_db.HitCase.title.ilike(like),
                         jobs_db.HitCase.genre.ilike(like),
                         jobs_db.HitCase.why_text.ilike(like)))
    if genre.strip():
        conds.append(jobs_db.HitCase.genre.ilike("%" + genre.strip() + "%"))
    if formula:
        conds.append(jobs_db.HitCase.formula == formula)
    with Session() as s:
        total = s.scalar(select(func.count()).select_from(jobs_db.HitCase)
                         .where(*conds)) or 0
        rows = s.scalars(select(jobs_db.HitCase).where(*conds)
                         .order_by(jobs_db.HitCase.updated_at.desc())
                         .offset(offset).limit(limit)).all()
        genres = [g for g in s.scalars(select(jobs_db.HitCase.genre).distinct()).all() if g]
    return {"items": [_hit_json(c) for c in rows], "total": total,
            "limit": limit, "offset": offset,
            "filters": {"genres": genres,
                        "formulas": [{"key": k, "name": v["name"]}
                                     for k, v in hits_mod.FORMULAS.items()]},
            "playbook": hits_mod.playbook()}


@router.post("/api/hits/analyze")
def analyze_hit(body: dict):
    import base64
    title = str(body.get("title") or "").strip()[:128]
    platform = str(body.get("platform") or "红果漫剧")[:64]
    genre = str(body.get("genre") or "")[:64]
    summary = str(body.get("summary") or "")[:4000]
    script_text = str(body.get("script_text") or "")[:200000]
    if body.get("content_b64"):
        try:
            data = base64.b64decode(str(body["content_b64"]), validate=False)
        except Exception:  # noqa: BLE001
            raise HTTPException(status_code=422, detail="文件内容不是有效的 base64")
        if len(data) > 5 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="文件过大（上限 5 MB）")
        text, _enc = novel_parser.decode_bytes(data)
        script_text = (script_text + "\n" + text)[-200000:]
    if not (summary or script_text):
        raise HTTPException(status_code=422, detail="请填写简介或导入剧本文本")
    return hits_mod.analyze_submission(title, platform, genre, summary,
                                       script_text, str(body.get("filename") or ""))


@router.get("/api/hits/playbook")
def hit_playbook():
    return hits_mod.playbook()


@router.get("/api/hits/{hit_id}")
def get_hit(hit_id: int):
    with Session() as s:
        c = s.get(jobs_db.HitCase, hit_id)
        if c is None:
            raise HTTPException(status_code=404, detail="案例不存在")
        return _hit_json(c, full=True)


@router.post("/api/hits")
def create_hit(body: dict):
    data = _hit_payload(body)
    if not data["title"]:
        raise HTTPException(status_code=422, detail="案例标题必填")
    with Session() as s:
        c = jobs_db.HitCase(**data)
        s.add(c)
        s.commit()
        return _hit_json(c, full=True)


@router.patch("/api/hits/{hit_id}")
def update_hit(hit_id: int, body: dict):
    data = _hit_payload(body)
    with Session() as s:
        c = s.get(jobs_db.HitCase, hit_id)
        if c is None:
            raise HTTPException(status_code=404, detail="案例不存在")
        for k, v in data.items():
            if k == "title" and not v:
                continue
            setattr(c, k, v)
        s.commit()
        return _hit_json(c, full=True)


@router.delete("/api/hits/{hit_id}")
def delete_hit(hit_id: int):
    with Session() as s:
        c = s.get(jobs_db.HitCase, hit_id)
        if c is None:
            raise HTTPException(status_code=404, detail="案例不存在")
        s.delete(c)
        s.commit()
    return {"deleted": True, "id": hit_id}


@router.get("/api/dramas/{project_id}/hit-check")
def hit_check(project_id: int):
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        scripts = s.scalars(select(jobs_db.Script).where(
            jobs_db.Script.project_id == project_id).order_by(jobs_db.Script.episode_id)).all()
        shots = s.scalars(select(jobs_db.Shot).where(
            jobs_db.Shot.project_id == project_id)).all()
    project = {"id": p.id, "title": p.title, "logline": p.logline, "genre": p.genre,
               "episodes": p.episodes, "minutes": p.minutes,
               "delivery_spec": p.delivery_spec or {}}
    scenes = [{**sc, "episode_id": script.episode_id}
              for script in scripts for sc in (script.scenes or [])]
    shot_rows = [{"size": sh.size, "move": sh.move, "duration": sh.duration,
                  "characters": sh.characters or []} for sh in shots]
    return hits_mod.analyze_project(project, scenes, shot_rows)


@router.get("/api/jobs/summary")
def jobs_summary(limit: int = 100, offset: int = 0, status: str = ""):
    """跨项目任务聚合：状态 + 真实进度 / 失败原因 / 尝试次数 / 租约 epoch。"""
    limit = max(1, min(limit, 200))
    offset = max(0, offset)
    with Session() as s:
        projs = {p.id: p.title for p in s.scalars(select(jobs_db.Project)).all()}
        q = select(jobs_db.Job)
        cq = s.query(jobs_db.Job)
        if status:
            q = q.where(jobs_db.Job.status == status)
            cq = cq.filter(jobs_db.Job.status == status)
        rows = s.scalars(q.order_by(jobs_db.Job.id.desc())
                         .offset(offset).limit(limit)).all()
        total = cq.count()
    def _title(pid):
        try:
            return projs.get(int(pid), "")
        except (TypeError, ValueError):
            return projs.get(pid, "")
    return {"jobs": [{"id": r.id, "project": _title(r.project_id), "type": r.type,
                      "status": r.status, "shot_id": r.shot_id,
                      "progress": r.progress or 0,
                      "error_code": r.error_code, "error_class": r.error_class,
                      "attempts": r.attempts or 0, "attempt_limit": r.attempt_limit or 0,
                      "lease_epoch": r.lease_epoch or 0,
                      "updated_at": r.updated_at.isoformat() if r.updated_at else ""}
                     for r in rows],
            "total": total, "limit": limit, "offset": offset}

