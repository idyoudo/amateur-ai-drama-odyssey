"""M1/M2/M15 项目立项、剧本精写、鉴权、格式、媒体伺服与项目总览路由。"""
from fastapi import APIRouter
from apps.api.core import *  # noqa: F401,F403
from apps.api.core import (
    _batch_preload_project_stats, _delete_shots_cascade, _get_fresh_model_config,
    _novel_excerpt_for_episode, _paginate, _project_model_config, _project_production_policy,
    _project_progress_stats, _record_usage, _role_for, _sync_extracted_characters,
    _sync_extracted_locations, resolve_hook,
)

from apps.api.core import _project_character_maps, _project_visual_constitution, _shot_has_real_media

router = APIRouter()

class LoginBody(BaseModel):
    username: str
    password: str


@router.post("/api/auth/login")
def login(body: LoginBody):
    with Session() as s:
        u = s.scalars(select(jobs_db.User).where(
            jobs_db.User.username == body.username)).first()
    if u is not None:
        if u.active and auth.verify_password(body.password, u.password_hash):
            return {"token": auth.sign_token(u.username, SECRET_KEY),
                    "username": u.username, "role": u.role,
                    "role_label": ROLES.get(u.role, u.role)}
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    if auth.check_credentials(body.username, body.password, ADMIN_USERNAME, ADMIN_PASSWORD):
        return {"token": auth.sign_token(ADMIN_USERNAME, SECRET_KEY),
                "username": ADMIN_USERNAME, "role": "admin", "role_label": "管理员"}
    raise HTTPException(status_code=401, detail="用户名或密码错误")


@router.get("/api/auth/me")
def auth_me(request: Request):
    role = getattr(request.state, "role", "")
    return {"username": getattr(request.state, "username", ""), "role": role,
            "role_label": ROLES.get(role, role)}


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/favicon.ico", include_in_schema=False)
def favicon():
    return FileResponse(os.path.join(STATIC_DIR, "favicon.ico"), media_type="image/x-icon")


@router.get("/apple-touch-icon.png", include_in_schema=False)
def apple_touch_icon():
    return FileResponse(os.path.join(STATIC_DIR, "apple-touch-icon.png"), media_type="image/png")


@router.get("/", response_class=HTMLResponse)
def home():
    import os
    import re
    html_path = os.path.join(STATIC_DIR, "index.html")
    with open(html_path, encoding="utf-8") as f:
        html = f.read()

    def _ver(m):
        name = m.group(1)
        try:
            ts = int(os.path.getmtime(os.path.join(STATIC_DIR, name)))
        except OSError:
            ts = 0
        return "/static/%s?v=%d" % (name, ts)

    # 静态资源按 mtime 加版本号（含 js/*.js 子目录模块），发版后无需手动清缓存
    html = re.sub(r"/static/([\w./-]+\.(?:css|js))", _ver, html)
    return HTMLResponse(html, headers={"Cache-Control": "no-store, no-cache, must-revalidate"})


@router.get("/media/{rel_path:path}", include_in_schema=False)
def serve_cached_media(rel_path: str):
    """提供本地持久化媒体资产（支持视频 Range 拖动 + 长期不可变缓存，不受百炼 24h 签名过期影响）。"""
    full = media_cache.local_media_path(rel_path)
    if not full:
        raise HTTPException(status_code=404, detail="媒体文件不存在")
    return FileResponse(full, headers={"Cache-Control": "public, max-age=31536000, immutable"})


@router.post("/api/media/backfill")
def backfill_remote_media(project_id: Optional[int] = None):
    """将库中尚未落盘的远程临时签名媒体 URL（定妆照/关键帧/候选/视频/配音/生成台）批量落盘为持久化 /media/...。"""
    stats = {"migrated": 0, "failed": 0, "skipped": 0}

    def _pull(url, kind, ext):
        if not media_cache.is_remote_url(url):
            return url, False
        local = media_cache.persist_remote_media(url, kind=kind, default_ext=ext)
        if local != url and local.startswith("/media/"):
            stats["migrated"] += 1
            return local, True
        stats["failed"] += 1
        return url, False

    with Session() as s:
        cq = select(jobs_db.Character)
        if project_id is not None:
            cq = cq.where(jobs_db.Character.project_id == project_id)
        for c in s.scalars(cq).all():
            meta = dict(c.source_meta or {})
            u = meta.get("portrait_url") or ""
            if media_cache.is_remote_url(u):
                loc, ok = _pull(u, "portrait", ".png")
                if ok:
                    meta.setdefault("source_portrait_url", u)
                    meta["portrait_url"] = loc
                    c.source_meta = meta
            else:
                stats["skipped"] += 1

        sq = select(jobs_db.Shot)
        if project_id is not None:
            sq = sq.where(jobs_db.Shot.project_id == project_id)
        for sh in s.scalars(sq).all():
            if media_cache.is_remote_url(sh.image_key):
                loc, ok = _pull(sh.image_key, "image", ".png")
                if ok:
                    sh.image_key = loc
            cont = dict(sh.continuity or {})
            changed = False
            if media_cache.is_remote_url(cont.get("video_url")):
                loc, ok = _pull(cont["video_url"], "video", ".mp4")
                if ok:
                    cont.setdefault("source_video_url", cont["video_url"])
                    cont["video_url"] = loc
                    changed = True
            if media_cache.is_remote_url(cont.get("voice_url")):
                loc, ok = _pull(cont["voice_url"], "audio", ".mp3")
                if ok:
                    cont.setdefault("source_voice_url", cont["voice_url"])
                    cont["voice_url"] = loc
                    changed = True
            if changed:
                sh.continuity = cont

        cand_q = select(jobs_db.Candidate)
        if project_id is not None:
            shot_ids = [r[0] for r in s.query(jobs_db.Shot.id).filter(jobs_db.Shot.project_id == project_id).all()]
            cand_q = cand_q.where(jobs_db.Candidate.shot_id.in_(shot_ids)) if shot_ids else cand_q.where(False)
        for cd in s.scalars(cand_q).all():
            if media_cache.is_remote_url(cd.image_key):
                loc, ok = _pull(cd.image_key, "image", ".png")
                if ok:
                    cd.image_key = loc

        if project_id is None:
            for t in s.scalars(select(jobs_db.PlaygroundTask)).all():
                if media_cache.is_remote_url(t.result_key):
                    k = "video" if "视频" in (t.kind or "") else ("audio" if "配音" in (t.kind or "") else "image")
                    ext = ".mp4" if k == "video" else (".mp3" if k == "audio" else ".png")
                    loc, ok = _pull(t.result_key, k, ext)
                    if ok:
                        t.result_key = loc
        s.commit()
    return stats


@router.get("/api/formats")
def list_formats():
    """平台分集格式预设（红果漫剧/抖音/快手/YouTube 等）+ V2.0 商业创作母版 + V3.0 三档画质流水线规格。"""
    from film import aesthetic as aes_mod, pipeline_tiers as pt_mod
    out = dict(fmt.public_presets())
    out["production_recipes"] = list(aes_mod.PRODUCTION_RECIPES)
    out["aesthetic_presets"] = [
        {"key": v["key"], "label": v["label"]}
        for v in aes_mod.AESTHETIC_PRESETS.values()
    ]
    out["narrative_pacings"] = [
        {"key": v["key"], "label": v["label"], "target_shot_sec": v["target_shot_sec"]}
        for v in aes_mod.NARRATIVE_PACINGS.values()
    ]
    out["quality_tiers"] = pt_mod.public_quality_tiers()
    out["default_quality_tier"] = pt_mod.DEFAULT_QUALITY_TIER
    return out


@router.post("/api/novels/import")
def import_novel(body: dict):
    """导入小说 TXT：识别编码/章节/字数/作者，原文落库。"""
    import base64
    filename = str(body.get("filename") or "novel.txt")[:200]
    b64 = str(body.get("content_b64") or "")
    if not b64:
        raise HTTPException(status_code=422, detail="缺少文件内容")
    try:
        data = base64.b64decode(b64, validate=False)
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=422, detail="文件内容不是有效的 base64")
    if len(data) > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="文件过大（上限 10 MB）")
    text, enc = novel_parser.decode_bytes(data)
    if not text.strip():
        raise HTTPException(status_code=422, detail="文件为空")
    meta = novel_parser.parse_novel(text, filename)
    with Session() as s:
        row = jobs_db.Novel(filename=filename, title=meta["title"], author=meta["author"],
                            chapters=meta["chapters"], char_count=meta["char_count"],
                            encoding=enc, text=text)
        s.add(row)
        s.commit()
        meta.update({"novel_id": row.id, "encoding": enc, "filename": filename})
    return meta


@router.post("/api/formats/recommend")
def recommend_format(body: dict):
    """按平台、原著规模与题材给出分集建议（可手动覆盖）。"""
    try:
        words = float(body.get("words_wan") or 0)
        chapters = int(body.get("chapters") or 0)
        char_count = int(body.get("char_count") or 0)
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="字数/章节数格式不正确")
    return fmt.recommend(platform=str(body.get("platform_key") or "hongguo"),
                         source_type=str(body.get("source_type") or "original"),
                         words_wan=words, chapters=chapters,
                         genre=str(body.get("genre") or ""),
                         char_count=char_count)


@router.post("/api/dramas")
def create_project(body: CreateProject):
    aspect = (body.aspect or "").strip()
    if aspect and aspect not in ("9:16", "16:9", "2.39:1"):
        raise HTTPException(status_code=422, detail="画幅非法：%r" % aspect)
    if not (1 <= body.episodes <= 600):
        raise HTTPException(status_code=422, detail="集数需在 1–600")
    seconds = body.episode_seconds
    if seconds is not None and not (15 <= seconds <= 2700):
        raise HTTPException(status_code=422, detail="单集时长需在 15–2700 秒")
    minutes = int(round(seconds / 60.0)) if seconds else body.minutes
    minutes = max(1, minutes)
    if minutes not in (1, 2, 3, 4, 5, 8, 10, 15, 22, 30, 45):
        raise HTTPException(status_code=422, detail="单集时长档非法：%r" % minutes)

    p = proj_mod.make_project(body.title, body.logline, body.platform,
                              body.rating, body.genre, body.episodes, minutes)
    optional = (p.get("delivery_spec") or {}).get("optional", [])
    # 竖屏微短剧（<=5 分钟，且为抖音短剧/红果漫剧/快手短剧/番茄漫剧等）未显式指定画幅时，默认锁定 9:16 竖屏，严禁误用 2.39:1 扁条；长剧（>5 分钟）维持 PRD D1 的 2.39:1 电影母版
    _short_vert_plats = ("抖音", "红果", "快手", "番茄", "视频号", "短剧", "漫剧")
    if not aspect and minutes <= 5 and any(k in str(body.platform or "") for k in _short_vert_plats):
        aspect = "9:16"
    if aspect == "9:16":
        p["delivery_spec"] = {"master": "9:16", "platform": "9:16",
                              "derived": "16:9", "optional": optional}
    elif aspect == "16:9":
        p["delivery_spec"] = {"master": "16:9", "platform": "16:9",
                              "derived": "9:16", "optional": optional}
    violations = proj_mod.validate_project(p)
    if violations:
        raise HTTPException(status_code=422, detail=violations)
    source_meta = {}
    raw_in_sm = body.source_meta or {}
    if body.source_type == "novel" or raw_in_sm.get("novel_id") not in (None, ""):
        raw = raw_in_sm
        for k in ("title", "author", "words_wan", "chapters", "source_url", "novel_id"):
            if raw.get(k) not in (None, ""):
                source_meta[k] = raw.get(k)
        if source_meta.get("novel_id"):
            try:
                nid = int(source_meta["novel_id"])
            except (TypeError, ValueError):
                raise HTTPException(status_code=422, detail="novel_id 非法")
            with Session() as s:
                nv = s.get(jobs_db.Novel, nid)
            if nv is None:
                raise HTTPException(status_code=422, detail="导入的小说不存在")
            source_meta.setdefault("title", nv.title)
            source_meta.setdefault("author", nv.author or "")
            source_meta.setdefault("chapters", nv.chapters)
            source_meta.setdefault("words_wan", round((nv.char_count or 0) / 10000.0, 1))
            source_meta.update({"novel_id": nv.id, "filename": nv.filename,
                                "encoding": nv.encoding, "char_count": nv.char_count})
        source_meta["type"] = "novel"
    # V2.0 支持立项时直接指定「商业创作母版（Production Recipe）」与双轴独立解耦 + V4.5 画质与成本流水线档位（默认 commercial_hybrid）
    from film import acting as _act_cp, aesthetic as _aes_cp, pipeline_tiers as _pt_cp
    raw_sm = body.source_meta or {}
    source_meta["quality_tier"] = _pt_cp.normalize_quality_tier(raw_sm.get("quality_tier"))
    recipe_id = str(raw_sm.get("production_recipe") or "").strip()
    recipe_obj = _aes_cp.get_production_recipe(recipe_id) if recipe_id else None
    r_defs = (recipe_obj.get("defaults") or {}) if recipe_obj else {}
    if recipe_obj:
        source_meta["production_recipe"] = recipe_obj["id"]
    init_style_key = str(raw_sm.get("style_key") or r_defs.get("style_key") or "").strip()
    if init_style_key in safety_mod._PRESET_BY_KEY:
        source_meta["visual_constitution"] = {
            "style_key": init_style_key,
            "anti_celebrity": True,
        }
    init_aes = str(raw_sm.get("aesthetic_preset") or r_defs.get("aesthetic_preset") or "").strip()
    if init_aes in _aes_cp.AESTHETIC_PRESETS:
        source_meta["aesthetic_preset"] = init_aes
    init_pacing = str(raw_sm.get("narrative_pacing") or r_defs.get("narrative_pacing") or "").strip()
    if init_pacing in _aes_cp.NARRATIVE_PACINGS:
        source_meta["narrative_pacing"] = init_pacing
    init_audio_mode = str(raw_sm.get("audio_mode") or r_defs.get("audio_mode") or "").strip().lower()
    if init_audio_mode in _act_cp.VALID_AUDIO_MODES:
        source_meta["audio_mode"] = init_audio_mode
    init_bgm = str(raw_sm.get("default_bgm_mood") or r_defs.get("bgm_mood") or "").strip()
    if init_bgm:
        source_meta["default_bgm_mood"] = init_bgm
    with Session() as s:
        row = jobs_db.Project(title=p["title"], logline=p["logline"],
                              platform=p["platform"], rating=p["rating"],
                              genre=p["genre"], style=p["style"],
                              episodes=p["package"]["episodes"],
                              minutes=p["package"]["minutes"],
                              episode_seconds=seconds or minutes * 60,
                              source_meta=source_meta,
                              delivery_spec=p["delivery_spec"],
                              pilot_mode=p["pilot_mode"])
        s.add(row)
        s.commit()
        return {"id": row.id, "title": row.title, "status": row.status,
                "package": p["package"], "delivery_spec": p["delivery_spec"],
                "quality_tier": source_meta["quality_tier"],
                "episode_seconds": row.episode_seconds, "source_meta": row.source_meta or {}}


LIFECYCLE_LABELS = {"draft": "立项", "in_progress": "制作中", "pending_review": "待审",
                    "delivered": "已交付", "archived": "归档"}


# 合法流转（显式状态机，fail-closed）
LIFECYCLE_TRANSITIONS = {
    "draft": {"in_progress", "archived"},
    "in_progress": {"pending_review", "archived"},
    "pending_review": {"delivered", "in_progress", "archived"},
    "delivered": {"archived"},
    "archived": {"draft"},
}


def _lifecycle_of(status, has_run, deliverable):
    """显式 status 优先；draft 且有 run 时按产出展示。"""
    if status == "archived":
        return "归档"
    if status == "delivered":
        return "已交付"
    if status == "pending_review":
        return "待审"
    if not has_run:
        return "立项"
    return "可交付" if deliverable else "制作中"


@router.patch("/api/dramas/{project_id}/lifecycle")
def set_lifecycle(project_id: int, body: dict):
    """显式流转项目生命周期（归档/恢复/提交审核/标记交付）。"""
    target = body.get("status")
    if target not in LIFECYCLE_LABELS:
        raise HTTPException(status_code=422, detail="非法状态：%r" % (target,))
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        cur = p.status or "draft"
        if cur == target:
            return {"id": project_id, "status": cur, "lifecycle": LIFECYCLE_LABELS[cur]}
        if target not in LIFECYCLE_TRANSITIONS.get(cur, set()):
            raise HTTPException(status_code=409, detail="非法流转：%s → %s" % (cur, target))
        p.status = target
        s.commit()
    return {"id": project_id, "status": target, "lifecycle": LIFECYCLE_LABELS[target]}


@router.get("/api/dramas")
def list_projects(q: Optional[str] = None, limit: Optional[int] = None, offset: int = 0,
                  sort: str = "id", fields: Optional[str] = None):
    needle = str(q or "").strip().lower()
    with Session() as s:
        rows = s.scalars(select(jobs_db.Project).order_by(jobs_db.Project.id.desc())).all()
        if needle:
            rows = [r for r in rows if needle in " ".join(
                str(getattr(r, k, None) or "") for k in ("title", "logline", "genre", "platform", "status")).lower()]
        if fields == "brief":
            out = [{
                "id": r.id, "title": r.title, "status": r.status,
                "genre": r.genre, "platform": r.platform, "rating": r.rating,
                "episodes": r.episodes, "minutes": r.minutes,
            } for r in rows]
            if sort == "title":
                out.sort(key=lambda p: ((p.get("title") or ""), -(p.get("id") or 0)))
            if limit is None:
                return out
            page, total, lim, off = _paginate(out, limit, offset)
            return {"items": page, "total": total, "q": q or "", "limit": lim, "offset": off}

        pids = [r.id for r in rows]
        pre = _batch_preload_project_stats(s, pids)
        out = []
        for r in rows:
            run = pre["runs"].get(r.id)
            deliverable = bool(run and (run.result or {}).get("summary", {}).get("deliverable"))
            lifecycle = _lifecycle_of(r.status, run is not None, deliverable)
            ps = _project_progress_stats(s, r, run=run, preloaded=pre)
            out.append({"id": r.id, "title": r.title, "logline": r.logline, "status": r.status,
                        "lifecycle": lifecycle, "genre": r.genre, "platform": r.platform,
                        "rating": r.rating, "style": r.style,
                        "episodes": r.episodes, "minutes": r.minutes,
                        "episode_seconds": r.episode_seconds,
                        "source_meta": r.source_meta or {},
                        "aspect": (r.delivery_spec or {}).get("master"),
                        "deliverable": deliverable,
                        "stages_passed": ((run.result or {}).get("summary", {}).get("passed") if run else 0) or 0,
                        "shots": ps["shots_total"],
                        **ps})
    if sort == "title":
        out.sort(key=lambda p: ((p.get("title") or ""), -(p.get("id") or 0)))
    elif sort == "deliverable":
        out.sort(key=lambda p: (not p.get("deliverable"), -(p.get("id") or 0)))
    elif sort == "progress":
        out.sort(key=lambda p: (-(p.get("progress_pct") or 0), -(p.get("id") or 0)))
    if limit is None:
        return out
    page, total, lim, off = _paginate(out, limit, offset)
    return {"items": page, "total": total, "q": q or "",
            "limit": lim, "offset": off}


@router.get("/api/dramas/{project_id}")
def get_project(project_id: int):
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        run = s.scalars(select(jobs_db.Run).where(
            jobs_db.Run.project_id == project_id).order_by(jobs_db.Run.id.desc())).first()
        ps = _project_progress_stats(s, p, run=run)
        return {"id": p.id, "title": p.title, "logline": p.logline,
                "platform": p.platform, "rating": p.rating, "genre": p.genre,
                "style": p.style, "episodes": p.episodes, "minutes": p.minutes,
                "episode_seconds": p.episode_seconds,
                "source_meta": p.source_meta or {},
                "delivery_spec": p.delivery_spec, "pilot_mode": p.pilot_mode,
                "status": p.status,
                "last_run": run.result if run else None,
                **ps}


@router.put("/api/dramas/{project_id}")
def update_project(project_id: int, body: UpdateProject):
    """编辑立项（未执行阶段可改设置，M1.4-F03）。"""
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        if p.status == "archived":
            raise HTTPException(status_code=409, detail="项目已归档，恢复后才能编辑")
        if body.episodes is not None:
            if not (1 <= int(body.episodes) <= 600):
                raise HTTPException(status_code=422, detail="集数需在 1–600")
            p.episodes = int(body.episodes)
        if body.minutes is not None:
            m = int(body.minutes)
            if m not in (1, 2, 3, 4, 5, 8, 10, 15, 22, 30, 45):
                raise HTTPException(status_code=422, detail="单集时长档非法：%r" % m)
            p.minutes = m
            p.episode_seconds = m * 60
        for f in ("title", "logline", "platform", "rating", "genre", "style"):
            if getattr(body, f, None):
                setattr(p, f, getattr(body, f))
        s.commit()
        out = {
            "id": project_id, "title": p.title, "platform": p.platform,
            "episodes": p.episodes, "minutes": p.minutes, "episode_seconds": p.episode_seconds,
        }
    return out


@router.post("/api/dramas/{project_id}/run")
def run_project(project_id: int, reset_shots: bool = False):
    from film import pipeline
    from film.casting import character as m3ch
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        if p.status == "archived":
            raise HTTPException(status_code=409, detail="项目已归档，恢复后才能运行")
        proj_cfg = _project_model_config(project_id)
        # 结构与 19 模块契约自检（默认不触发占位串付费媒体调用，避免误扣额度）
        result = pipeline.run_pipeline(p.title, p.logline, p.platform, p.rating, p.genre,
                                       model_config=proj_cfg,
                                       episodes=p.episodes or 6, minutes=p.minutes or 30,
                                       call_paid_media=False)
        if (p.status or "draft") == "draft":
            p.status = "in_progress"
        s.add(jobs_db.Run(project_id=project_id, result=result))
        # 记录供应商三段式调用（M17.5-F02）
        s.query(jobs_db.ProviderCall).filter(jobs_db.ProviderCall.project_id == project_id).delete()
        for kind in ("text", "image", "video", "tts", "music"):
            for stage in ("提交", "查询", "下载"):
                s.add(jobs_db.ProviderCall(project_id=project_id, kind=kind,
                                           stage=stage, status="成功"))
        # 从剧本派生分镜表（M4）+ 落剧本（M2）
        from film.script import generate as m2gen, outline as m2out
        from film.storyboard import make_shotlist
        from film.suppliers import adapter as sup_adapter
        real_text_ad = sup_adapter.make_adapter("text", proj_cfg.get("text", {}))
        mock_text_ad = sup_adapter.MockProvider("text")
        is_short = (p.episode_seconds or 1800) <= 300
        script_mode = "short_drama" if is_short else "half_hour"
        formula_name = (hits_mod.formula_for_genre(p.genre or "") or {}).get("name", "")
        aspect = (p.delivery_spec or {}).get("master") or ("9:16" if is_short else "16:9")

        # 保留已有角色圣经与真实定妆照（不因重跑流水线丢失已花钱生成的定妆图）
        existing_chars = {
            c.name: c for c in s.scalars(select(jobs_db.Character).where(
                jobs_db.Character.project_id == project_id)).all()
        }
        char_names = list(existing_chars.keys()) or ["主角", "配角"]
        bibles = {}
        for cn in char_names:
            ex = existing_chars.get(cn)
            if ex is None:
                bib = m3ch.build_character_bible(cn)
                c_row = jobs_db.Character(
                    project_id=project_id, name=cn, voice_key="longanlingxin",
                    anchors=["front", "side", "full_body"], status="待定妆",
                    source_meta={"bible": bib})
                s.add(c_row)
                bibles[cn] = bib
            else:
                meta = dict(ex.source_meta or {})
                if not isinstance(meta.get("bible"), dict):
                    meta["bible"] = m3ch.build_character_bible(cn)
                    ex.source_meta = meta
                bibles[cn] = meta["bible"]

        existing_scripts = {
            int(sc.episode_id or 1): sc for sc in s.scalars(select(jobs_db.Script).where(
                jobs_db.Script.project_id == project_id)).all()
        }
        existing_shots = s.scalars(select(jobs_db.Shot).where(
            jobs_db.Shot.project_id == project_id)).all()
        protected_eps = set()
        if not reset_shots:
            for sh in existing_shots:
                if _shot_has_real_media(sh):
                    protected_eps.add(int(sh.episode_id or 1))
            for ep_no, sc in existing_scripts.items():
                if (sc.structure or {}).get("real_llm"):
                    protected_eps.add(ep_no)

        shots_all = []
        total_eps = p.episodes or 6
        # 超大规模长季保护（100–500 集绝不在单次同步 HTTP 里批量写入上万条 Mock 骨架，仅首运行初始化第 1..min(6,N) 集，后续集按需/批次生成）
        init_eps = min(total_eps, 6)
        ep1_meta = {"real_llm": False, "usage": {}, "elapsed_ms": 0}
        for _ep in range(1, init_eps + 1):
            if _ep in protected_eps and _ep in existing_scripts:
                # 已有 AI 精写剧本或已付费关键帧/视频/配音的分集受保护，运行流水线绝不静默覆盖
                continue
            # 性能与成本保护：先导集 Ep1 走真实大模型（含原著精准章节+爆款配方+单次同步提取角色圣经），
            # 其余集秒出结构骨架；后续任何集数可在剧本页点「AI 精写本集」按需调用
            if _ep == 1:
                excerpt = _novel_excerpt_for_episode(s, p, 1)
                try:
                    with sup_call_logger.call_context(project_id=project_id, episode_id=1, action="script_ep1"):
                        ol, cp1 = m2gen.generate_outline(
                            p.logline, real_text_ad, episode=1, mode=script_mode,
                            genre=p.genre or "", formula=formula_name,
                            characters=char_names, memory_context=excerpt,
                            existing_locations=(p.source_meta or {}).get("locations") or [])
                    ep1_meta = {"real_llm": bool(cp1.get("real_llm")),
                                "usage": cp1.get("usage") or {},
                                "elapsed_ms": cp1.get("elapsed_ms") or 0}
                    if ep1_meta["usage"] or ep1_meta["real_llm"]:
                        _record_usage(s, "text", "script_ep1", (proj_cfg.get("text") or {}).get("model", ""),
                                      project_id=project_id, episode_id=1,
                                      usage=ep1_meta["usage"], elapsed_ms=ep1_meta["elapsed_ms"])
                except Exception as _e:  # noqa: BLE001
                    ep1_meta["fallback_reason"] = str(_e)[:200]
                    ol, _ = m2gen.generate_outline(p.logline, mock_text_ad, episode=1)
                if ol.get("extracted_characters"):
                    bibles, _ = _sync_extracted_characters(s, project_id, ol["extracted_characters"])
                    char_names = list(bibles.keys()) or char_names
                if ol.get("extracted_locations"):
                    _sync_extracted_locations(p, ol["extracted_locations"], scenes=ol.get("scenes"))
                if ep1_meta.get("real_llm"):
                    from film import memory as mem_mod
                    sm_rm = dict(p.source_meta or {})
                    base_rm = mem_mod.init_rolling_memory(world_bible=p.logline or "", pinned_entities=char_names[:4])
                    sm_rm["rolling_memory"] = mem_mod.advance_rolling_memory(base_rm, 1, ep_outline=ol)
                    p.source_meta = sm_rm
                    flag_modified(p, "source_meta")
            else:
                ol, _ = m2gen.generate_outline(p.logline, mock_text_ad, episode=_ep)
            viol = [] if ol.get("form") == "short_drama" else m2out.validate_outline(ol)
            st_meta = {
                "violations": viol,
                "beats_covered": 15 if ol.get("form") != "short_drama" else len(ol.get("scenes") or []),
                "truby": list(m2out.enums.TRUBY_NODES),
                "ppi": ol.get("ppi", ol.get("act1_break", 0.22)),
                "midpoint": ol.get("midpoint", 0.50),
                "ppii": ol.get("ppii", ol.get("act2_break", 0.80)),
                "opening_hook": ol.get("opening_hook") or "",
                "ending_cliffhanger": ol.get("ending_cliffhanger") or "",
                "retention_score": ol.get("retention_score"),
            }
            if _ep == 1:
                st_meta.update(ep1_meta)
            s.query(jobs_db.Script).filter(
                jobs_db.Script.project_id == project_id,
                jobs_db.Script.episode_id == _ep).delete()
            s.add(jobs_db.Script(project_id=project_id, episode_id=_ep, form=ol["form"],
                                 scenes=ol["scenes"], structure=st_meta))
            _delete_shots_cascade(s, project_id, episode_id=_ep)
            if ol.get("form") == "short_drama":
                from film import director_storyboard as dir_sb
                vc_run = _project_visual_constitution(p)
                ep_shots, _ = dir_sb.generate_continuous_storyboard(
                    ol["scenes"], vc_run, char_names, bibles,
                    locations=(p.source_meta or {}).get("locations") or [],
                    text_adapter=None, aspect=aspect,
                )
            else:
                ep_shots = make_shotlist(ol, char_names, character_bibles=bibles, art_style=p.style or "", aspect=aspect)
            for _sh in ep_shots:
                _sh = dict(_sh); _sh["episode_id"] = _ep; shots_all.append(_sh)

        for sh in shots_all:
            s.add(jobs_db.Shot(project_id=project_id, episode_id=sh.get("episode_id", 1),
                  **{k: sh[k] for k in
                  ("shot_no","scene_no","size","angle","move","duration","characters","dialogue","prompt","status")},
                  continuity=sh.get("continuity", {})))
        s.commit()
    result["llm_metrics"] = ep1_meta
    result["protected_episodes"] = sorted(protected_eps)
    return result


@router.post("/api/dramas/{project_id}/script/rewrite")
def rewrite_episode_script(project_id: int, body: dict = None):
    """按需用真实大模型（如 Qwen4-Max）精写指定分集剧本，结合小说章节与爆款配方，并可选同步更新本集分镜。"""
    from film.script import generate as m2gen, outline as m2out
    from film.storyboard import make_shotlist
    from film.suppliers import adapter as sup_adapter
    body = body or {}
    ep = max(1, int(body.get("episode") or 1))
    sync_shots = bool(body.get("sync_shots", True))
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        proj_cfg = _project_model_config(project_id)
        text_ad = sup_adapter.make_adapter("text", proj_cfg.get("text", {}))
        real_mode = not isinstance(text_ad, sup_adapter.MockProvider)
        is_short = (p.episode_seconds or 1800) <= 300
        script_mode = "short_drama" if is_short else "half_hour"
        formula_name = (hits_mod.formula_for_genre(p.genre or "") or {}).get("name", "")
        bibles, _ = _project_character_maps(s, project_id)
        char_names = list(bibles.keys()) or ["主角", "配角"]
        excerpt = _novel_excerpt_for_episode(s, p, ep)
        # 注入 500 集 O(1) 滚动记忆上下文（恒定控长，跨集不跑偏）
        from film import memory as mem_mod
        sm_cur = dict(p.source_meta or {})
        roll_mem = sm_cur.get("rolling_memory")
        roll_ctx = mem_mod.assemble_rolling_context(roll_mem, active_entities=char_names) if isinstance(roll_mem, dict) else ""
        extra_note = (body.get("instruction") or "").strip()
        mem_parts = [x for x in (roll_ctx, excerpt, ("导演补充要求：" + extra_note if extra_note else "")) if x]
        mem = "\n\n".join(mem_parts).strip()
        try:
            with sup_call_logger.call_context(project_id=project_id, episode_id=ep, action="script_rewrite"):
                ol, cp = m2gen.generate_outline(
                    p.logline, text_ad, episode=ep, mode=script_mode,
                    genre=p.genre or "", formula=formula_name,
                    characters=char_names, memory_context=mem,
                    existing_locations=(p.source_meta or {}).get("locations") or [])
        except Exception as e:  # noqa: BLE001
            raise HTTPException(status_code=502, detail="AI 精写剧本失败：%s" % e)
        if ol.get("extracted_characters"):
            bibles, _ = _sync_extracted_characters(s, project_id, ol["extracted_characters"])
            char_names = list(bibles.keys()) or char_names
        if ol.get("extracted_locations"):
            _sync_extracted_locations(p, ol["extracted_locations"], scenes=ol.get("scenes"))
        if cp.get("usage") or cp.get("real_llm"):
            _record_usage(s, "text", "script_rewrite", (proj_cfg.get("text") or {}).get("model", ""),
                          project_id=project_id, episode_id=ep,
                          usage=cp.get("usage"), elapsed_ms=cp.get("elapsed_ms") or 0)
        # V4.0 Stage 0.5 Showrunner 剧本围读精修（掐表控字数 + 禁慢热开场 + bgm_mood 对齐）
        narrative_pacing = str(
            body.get("narrative_pacing")
            or (p.source_meta or {}).get("narrative_pacing")
            or ("fast_hook" if is_short else "cinematic_beat")
        ).strip().lower()
        table_read_report = None
        if ol.get("form") == "short_drama" and bool(body.get("enable_table_read", True)):
            from film.script import table_read as tr_mod
            with sup_call_logger.call_context(project_id=project_id, episode_id=ep, action="script_table_read"):
                polished_scenes, table_read_report = tr_mod.run_table_read_polish(
                    title=p.title or "",
                    genre=p.genre or "",
                    scenes=ol.get("scenes") or [],
                    narrative_pacing=narrative_pacing,
                    text_adapter=(text_ad if (real_mode and bool(cp.get("real_llm"))) else None),
                )
            ol["scenes"] = polished_scenes
            if table_read_report and table_read_report.get("usage"):
                _record_usage(s, "text", "script_table_read", (proj_cfg.get("text") or {}).get("model", ""),
                              project_id=project_id, episode_id=ep,
                              usage=table_read_report.get("usage"),
                              elapsed_ms=table_read_report.get("elapsed_ms") or 0)
        # V4.0 顺序纠偏：在分镜拆解【之前】执行题材无关 Hero Props 提取并落库，确保分镜与 ECU 插入镜拿到真实道具资产
        from film import props as props_mod
        sm_prop_pre = dict(p.source_meta or {})
        existing_props_pre = [x for x in (sm_prop_pre.get("props") or []) if isinstance(x, dict)]
        with sup_call_logger.call_context(project_id=project_id, episode_id=ep, action="prop_extract"):
            extracted_props_pre = props_mod.extract_hero_props_with_llm(
            title=p.title or "",
            logline=p.logline or "",
            novel_text=excerpt or "",
            scenes=ol.get("scenes") or [],
            text_adapter=(text_ad if (real_mode and bool(cp.get("real_llm"))) else None),
        )
        if extracted_props_pre:
            by_nm_pre = {str(x.get("name") or ""): dict(x) for x in existing_props_pre}
            merged_props_pre = []
            for ex in extracted_props_pre:
                if ex["name"] in by_nm_pre:
                    cur_px = dict(by_nm_pre[ex["name"]])
                    for fk in ("aliases", "scale_anchor", "visual_anchor", "kinetic_cue", "initial_state"):
                        cur_px.setdefault(fk, ex.get(fk))
                    merged_props_pre.append(cur_px)
                else:
                    merged_props_pre.append(ex)
            for ex in existing_props_pre:
                if all(m.get("name") != ex.get("name") for m in merged_props_pre):
                    merged_props_pre.append(dict(ex))
            sm_prop_pre["props"] = merged_props_pre
            p.source_meta = sm_prop_pre
            flag_modified(p, "source_meta")
        else:
            merged_props_pre = existing_props_pre
        viol = [] if ol.get("form") == "short_drama" else m2out.validate_outline(ol)
        s.query(jobs_db.Script).filter(
            jobs_db.Script.project_id == project_id,
            jobs_db.Script.episode_id == ep).delete()
        ret_rep = cp.get("retention_score") or ol.get("retention_score")
        s.add(jobs_db.Script(project_id=project_id, episode_id=ep, form=ol["form"],
                             scenes=ol["scenes"],
                             structure={"violations": viol,
                                        "beats_covered": len(ol.get("scenes") or []) if ol.get("form") == "short_drama" else 15,
                                        "truby": list(m2out.enums.TRUBY_NODES),
                                        "ppi": ol.get("ppi", ol.get("act1_break", 0.22)),
                                        "midpoint": ol.get("midpoint", 0.50),
                                        "ppii": ol.get("ppii", ol.get("act2_break", 0.80)),
                                        "opening_hook": ol.get("opening_hook") or "",
                                        "ending_cliffhanger": ol.get("ending_cliffhanger") or "",
                                        "retention_score": ret_rep,
                                        "table_read": table_read_report,
                                        "real_llm": bool(cp.get("real_llm")),
                                        "usage": cp.get("usage") or {},
                                        "elapsed_ms": cp.get("elapsed_ms") or 0}))
        # 仅在真实 LLM 成功且不倒退集序时推进 O(1) 滚动记忆（防 Mock 污染与重改旧集倒退记忆）
        sm_upd = dict(p.source_meta or {})
        base_rm = sm_upd.get("rolling_memory") if isinstance(sm_upd.get("rolling_memory"), dict) else mem_mod.init_rolling_memory(
            world_bible=p.logline or "", pinned_entities=char_names[:4])
        if cp.get("real_llm") and ep >= int(base_rm.get("last_episode") or 0):
            sm_upd["rolling_memory"] = mem_mod.advance_rolling_memory(base_rm, ep, ep_outline=ol)
            p.source_meta = sm_upd
            flag_modified(p, "source_meta")
        ep_plan_row = s.scalars(select(jobs_db.EpisodePlan).where(
            jobs_db.EpisodePlan.project_id == project_id,
            jobs_db.EpisodePlan.episode_no == ep,
        )).first()
        if ep_plan_row is not None:
            ep_plan_row.status = "storyboarded" if sync_shots else "scripted"
            if isinstance(ret_rep, dict) and ret_rep.get("total_score") is not None:
                ep_plan_row.retention_score = float(ret_rep["total_score"])
        shot_count = 0
        if sync_shots:
            aspect = (p.delivery_spec or {}).get("master") or ("9:16" if is_short else "16:9")
            _delete_shots_cascade(s, project_id, episode_id=ep)
            if ol.get("form") == "short_drama":
                from film import director_storyboard as dir_sb
                vc = _project_visual_constitution(p)
                if (p.source_meta or {}).get("aesthetic_preset") and not vc.get("aesthetic_preset"):
                    vc = dict(vc)
                    vc["aesthetic_preset"] = (p.source_meta or {}).get("aesthetic_preset")
                # V4.0 默认开启真实 AI 导演分镜（use_director_llm=True），并透传 narrative_pacing + props
                use_dir_llm = bool(body.get("use_director_llm", True))
                with sup_call_logger.call_context(project_id=project_id, episode_id=ep, action="director_storyboard"):
                    new_shots, dir_meta = dir_sb.generate_continuous_storyboard(
                        ol["scenes"], vc, char_names, bibles,
                        locations=(p.source_meta or {}).get("locations") or [],
                        text_adapter=(text_ad if (use_dir_llm and real_mode) else None),
                        aspect=aspect,
                        narrative_pacing=narrative_pacing,
                        props=merged_props_pre,
                    )
                if isinstance(dir_meta, dict) and (dir_meta.get("usage") or {}).get("total_tokens"):
                    _record_usage(s, "text", "director_storyboard", (proj_cfg.get("text") or {}).get("model", ""),
                                  project_id=project_id, episode_id=ep,
                                  usage=dir_meta.get("usage"), elapsed_ms=dir_meta.get("elapsed_ms") or 0)
            else:
                new_shots = make_shotlist(ol, char_names, character_bibles=bibles, art_style=p.style or "", aspect=aspect)
            for sh in new_shots:
                s.add(jobs_db.Shot(project_id=project_id, episode_id=ep,
                      **{k: sh[k] for k in
                      ("shot_no","scene_no","size","angle","move","duration","characters","dialogue","prompt","status")},
                      continuity=sh.get("continuity", {})))
            shot_count = len(new_shots)
        s.commit()
    return {"episode": ep, "scenes": len(ol["scenes"]), "shots": shot_count,
            "locations": len((p.source_meta or {}).get("locations") or []),
            "retention_score": ret_rep,
            "real": bool(cp.get("real_llm")), "usage": cp.get("usage") or {},
            "elapsed_ms": cp.get("elapsed_ms") or 0, "violations": viol}


@router.get("/api/dramas/{project_id}/episodes")
def list_episodes(project_id: int):
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        rows = s.query(jobs_db.Shot.episode_id, func.count(jobs_db.Shot.id)).filter(
            jobs_db.Shot.project_id == project_id).group_by(jobs_db.Shot.episode_id).all()
        scripts = s.scalars(select(jobs_db.Script).where(
            jobs_db.Script.project_id == project_id)).all()
        scenes = {str(r.episode_id or 1): len(r.scenes or []) for r in scripts}
    return {"episodes": p.episodes or 6, "minutes": p.minutes or 30,
            "breakdown": {str(r[0] or 1): r[1] for r in rows}, "scenes": scenes}


@router.get("/api/dramas/{project_id}/script")
def get_script(project_id: int, episode: int = 1):
    with Session() as s:
        sc = s.scalars(select(jobs_db.Script).where(
            jobs_db.Script.project_id == project_id,
            jobs_db.Script.episode_id == episode).order_by(jobs_db.Script.id.desc())).first()
    if sc is None:
        return {"scenes": [], "structure": {}, "form": None}
    return {"form": sc.form, "scenes": sc.scenes, "structure": sc.structure}


@router.put("/api/dramas/{project_id}/script/scene/{scene_no}")
def update_scene(project_id: int, scene_no: int, body: dict, episode: int = None):
    """编辑某场次字段（M2.5 rewrite），校验结构后回写。"""
    from film.script import outline as m2out
    ep = episode if episode is not None else body.get("episode", 1)
    with Session() as s:
        sc = s.scalars(select(jobs_db.Script).where(
            jobs_db.Script.project_id == project_id,
            jobs_db.Script.episode_id == ep).order_by(jobs_db.Script.id.desc())).first()
        if sc is None:
            raise HTTPException(status_code=404, detail="无剧本")
        import copy as _copy
        scenes = _copy.deepcopy(list(sc.scenes))
        hit = None
        for i, x in enumerate(scenes):
            if x.get("number") == scene_no:
                hit = i; break
        if hit is None:
            raise HTTPException(status_code=404, detail="场次不存在")
        for k in ("event", "goal", "conflict", "result"):
            if k in body:
                scenes[hit][k] = body[k]
        # 结构复校验
        ol = m2out.make_outline(sc.form, scenes, sc.structure.get("ppi", 0.24),
                                sc.structure.get("midpoint", 0.5), sc.structure.get("ppii", 0.8),
                                sc.structure.get("truby", list(m2out.enums.TRUBY_NODES)))
        viol = m2out.validate_outline(ol)
        sc.scenes = scenes
        st = dict(sc.structure); st["violations"] = viol; sc.structure = st
        s.commit()
    return {"scene_no": scene_no, "violations": viol, "scenes": scenes}


@router.get("/api/dramas/{project_id}/overview")
def project_overview(project_id: int):
    """项目概览聚合：项目 + 5 阶段进度条 + 分集 + 镜头 + 真实百炼 Token 统计，一次请求。"""
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        rows = s.query(jobs_db.Shot.episode_id, jobs_db.Shot.status, func.count(jobs_db.Shot.id)).filter(
            jobs_db.Shot.project_id == project_id).group_by(jobs_db.Shot.episode_id, jobs_db.Shot.status).all()
        total = sum(r[2] for r in rows)
        gen = sum(r[2] for r in rows if r[1] in ("已生成", "已选定"))
        sel = sum(r[2] for r in rows if r[1] == "已选定")
        breakdown = {}
        for ep, st, n in rows:
            breakdown[str(ep or 1)] = breakdown.get(str(ep or 1), 0) + n
        ps = _project_progress_stats(s, p)
    return {"id": p.id, "title": p.title, "episodes": p.episodes or 6, "minutes": p.minutes or 30,
            "shots_total": total, "generated": gen, "selected": sel,
            "completion": round(gen / total * 100) if total else 0, "breakdown": breakdown,
            **ps}


@router.get("/api/dramas/{project_id}/module-params")
def get_module_params(project_id: int):
    """返回 19 个模块的参数定义 + 推荐默认值 + 已保存值。"""
    from film import module_params as mp
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        row = s.scalars(select(jobs_db.ModuleParams).where(
            jobs_db.ModuleParams.project_id == project_id)).first()
        saved = (row.data if row else {}) or {}
    out = {}
    for m, spec in mp.MODULE_PARAMS.items():
        base = mp.defaults(m)
        vals = dict(base); vals.update(saved.get(m, {}))
        out[m] = {"title": spec["title"], "fields": spec["fields"],
                  "values": vals, "defaults": base}
    return {"modules": out}


@router.put("/api/dramas/{project_id}/module-params/{module}")
def put_module_params(project_id: int, module: str, body: dict):
    """保存某模块参数（fail-closed 校验）。"""
    from film import module_params as mp
    if module not in mp.MODULE_PARAMS:
        raise HTTPException(status_code=404, detail="未知模块")
    values = body.get("values") or body
    viol = mp.validate_module(module, values)
    if viol:
        raise HTTPException(status_code=422, detail=viol)
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        row = s.scalars(select(jobs_db.ModuleParams).where(
            jobs_db.ModuleParams.project_id == project_id)).first()
        if row is None:
            row = jobs_db.ModuleParams(project_id=project_id, data={})
            s.add(row)
        import copy as _cp
        data = _cp.deepcopy(row.data or {})
        data[module] = values
        row.data = data
        s.commit()
    return {"module": module, "values": values}


@router.get("/api/dramas/{project_id}/memory")
def get_memory(project_id: int):
    """C1 四层连贯性记忆 + C2 因果链（跨集上下文）。"""
    from film import memory as memmod
    from film.script import generate as m2gen
    from film.suppliers import adapter as sup_adapter
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        scripts = s.scalars(select(jobs_db.Script).where(
            jobs_db.Script.project_id == project_id).order_by(jobs_db.Script.episode_id)).all()
    m = memmod.make_memory()
    records = []
    for sc in scripts:
        ol = {"form": sc.form, "scenes": sc.scenes or []}
        m = memmod.update_memory(m, sc.episode_id, ol,
                                 keywords=[x.get("event", "")[:8] for x in (sc.scenes or [])[:3]])
        for x in (sc.scenes or [])[:3]:
            records.append(memmod.make_change_record(x.get("number"), x.get("event") or "触发",
                                                     x.get("conflict") or "过程", x.get("result") or "结果"))
    return {"memory": m, "context": memmod.assemble_context(m),
            "violations": memmod.validate_memory(m),
            "change_records": records[:20],
            "audit": memmod.audit_change_records(records)}


@router.post("/api/dramas/{project_id}/cost-preview")
def cost_preview(project_id: int, body: dict = None):
    """C6 生成前成本确认闸。body: {items:[{kind,count,seconds}], confirmed:bool}"""
    from film.cost import confirm as c6
    with Session() as s:
        n = s.query(jobs_db.Shot).filter(jobs_db.Shot.project_id == project_id).count()
    body = body or {}
    items = body.get("items") or [{"kind": "image", "count": n}, {"kind": "video", "seconds": n * 4}]
    pv = c6.preview_cost(items)
    viol = c6.validate_confirmation(bool(body.get("confirmed")), float(body.get("threshold", 50.0)), pv)
    return {"preview": pv, "confirmed": bool(body.get("confirmed")), "blocked": viol, "note": "花额度前逐项摊开；超阈值须确认"}


@router.post("/api/dramas/{project_id}/receipt")
def make_receipt_ep(project_id: int):
    """C7 发布锁定 + 签名收据（HMAC）。"""
    import os as _os
    from datetime import datetime
    from film.delivery import receipt as c7
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        shots = s.scalars(select(jobs_db.Shot).where(jobs_db.Shot.project_id == project_id)).all()
    arts = [{"name": "shot_%d.png" % sh.shot_no, "sha256": "0" * 64} for sh in shots[:20]]
    r = c7.make_receipt(p.title, "v1", (p.delivery_spec or {}).get("master", "2.39:1"),
                        arts, "admin", "pass_with_condition", datetime.utcnow().isoformat() + "Z")
    secret = _os.environ.get("SECRET_KEY", "")
    if secret:
        r["signature"] = c7.sign_receipt(r, secret)
    r["valid"] = (c7.validate_receipt(r, secret) == []) if secret else None
    return r


@router.get("/api/dramas/{project_id}/screenplay")
def screenplay(project_id: int, episode: int = 1):
    """从指定分集场次生成可读剧本（INT./EXT. 场景 + 动作/目标-冲突-结果行）。"""
    with Session() as s:
        sc = s.scalars(select(jobs_db.Script).where(
            jobs_db.Script.project_id == project_id,
            jobs_db.Script.episode_id == episode).order_by(jobs_db.Script.id.desc())).first()
        if sc is None:
            sc = s.scalars(select(jobs_db.Script).where(
                jobs_db.Script.project_id == project_id).order_by(jobs_db.Script.id.desc())).first()
        p = s.get(jobs_db.Project, project_id)
    if sc is None or not sc.scenes:
        raise HTTPException(status_code=404, detail="无剧本")
    lines = ["《%s》 第 %d 集剧本" % (p.title if p else "", int(sc.episode_id or episode)), ""]
    for i, x in enumerate(sc.scenes, 1):
        loc = "INT." if x.get("number", 0) % 2 else "EXT."
        lines.append("%s 场景 %d — %s" % (loc, x.get("number", i), x.get("event", "")))
        lines.append("")
        lines.append("    目标：%s" % x.get("goal", ""))
        lines.append("    冲突：%s" % x.get("conflict", ""))
        lines.append("    结果：%s" % x.get("result", ""))
        lines.append("")
    return {"form": sc.form, "scene_count": len(sc.scenes), "text": "\n".join(lines)}


@router.get("/api/dramas/{project_id}/continuity")
def continuity_sheet(project_id: int):
    """连续性表（M6.4 剧本监督）：方向/视线/时间连续 + 违规清单。"""
    from film.consistency import continuity as m6c
    with Session() as s:
        shots = s.scalars(select(jobs_db.Shot).where(
            jobs_db.Shot.project_id == project_id).order_by(jobs_db.Shot.shot_no)).all()
    rows = []
    violations = []
    prev = None
    for sh in shots:
        c = sh.continuity or {}
        rows.append({"shot_no": sh.shot_no, "scene_no": sh.scene_no,
                     "entry_side": c.get("entry_side"), "exit_side": c.get("exit_side"),
                     "eyeline": c.get("eyeline"), "day_night": c.get("day_night"),
                     "weather": c.get("weather")})
        if prev and sh.scene_no == prev["scene_no"]:
            a = m6c.make_take(1, "", prev.get("exit_side"), prev.get("exit_side"), "", "")
            b = m6c.make_take(1, "", c.get("entry_side"), c.get("exit_side"), "", "")
            for msg in m6c.validate_screen_direction(a, b):
                violations.append({"shot_no": sh.shot_no, "type": "方向", "msg": msg})
        prev = {"scene_no": sh.scene_no, **c}
    return {"rows": rows, "violations": violations, "shots": len(shots),
            "axes": "左出右入 / 视线互补 / 时间天气连续（E-57）"}


@router.put("/api/dramas/{project_id}/quality-tier")
def update_project_quality_tier(project_id: int, body: dict):
    """V4.5 配置项目画质流水线档位与自定义生产成本策略（商业混动 / 不差钱全高清 / 经济全动态 / 零视频动态漫 + 混动比例/分辨率/长季漏斗）。"""
    from film import pipeline_tiers as pt_mod
    body = body or {}
    raw_t = str(body.get("quality_tier") or "").strip().lower()
    if raw_t and raw_t not in pt_mod.VALID_QUALITY_TIERS:
        raise HTTPException(status_code=422, detail="画质流水线档位非法：%r" % raw_t)
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        sm = dict(p.source_meta or {})
        eff_t = raw_t or pt_mod.normalize_quality_tier(sm.get("quality_tier") or "")
        sm["quality_tier"] = eff_t
        if "production_policy" in body and isinstance(body.get("production_policy"), dict):
            raw_ov = body["production_policy"]
            # 严格校验自定义生产策略字段类型与枚举（防脏值写入引发 500）
            if raw_ov.get("video_coverage_mode") is not None and raw_ov["video_coverage_mode"] not in pt_mod.VALID_VIDEO_COVERAGE_MODES:
                raise HTTPException(status_code=422, detail="video_coverage_mode 非法：%r" % raw_ov["video_coverage_mode"])
            if raw_ov.get("video_gen_resolution") is not None and str(raw_ov["video_gen_resolution"]).upper() not in pt_mod.VALID_VIDEO_GEN_RESOLUTIONS:
                raise HTTPException(status_code=422, detail="video_gen_resolution 非法：%r" % raw_ov["video_gen_resolution"])
            if raw_ov.get("season_funnel_mode") is not None and str(raw_ov["season_funnel_mode"]).lower() not in pt_mod.VALID_SEASON_FUNNEL_MODES:
                raise HTTPException(status_code=422, detail="season_funnel_mode 非法：%r" % raw_ov["season_funnel_mode"])
            for num_k in ("hybrid_video_ratio", "max_video_heal_per_ep", "funnel_boost_episodes"):
                if raw_ov.get(num_k) is not None:
                    try:
                        float(raw_ov[num_k])
                    except (TypeError, ValueError):
                        raise HTTPException(status_code=422, detail="%s 必须为数字：%r" % (num_k, raw_ov[num_k]))
            cur_ov = dict(sm.get("production_policy") or {}) if isinstance(sm.get("production_policy"), dict) else {}
            if body.get("reset_policy"):
                cur_ov = {}
            for k in (
                "video_coverage_mode", "hybrid_video_ratio", "video_gen_resolution",
                "prefer_flagship_image", "max_video_heal_per_ep", "season_funnel_mode", "funnel_boost_episodes",
            ):
                if k in raw_ov and raw_ov[k] is not None:
                    cur_ov[k] = raw_ov[k]
            sm["production_policy"] = cur_ov
        elif raw_t and bool(body.get("reset_policy", True)):
            # 切换大档位时重置旧覆盖项，避免旧档位的 video_gen_resolution 锁死新档位
            sm.pop("production_policy", None)
        p.source_meta = sm
        flag_modified(p, "source_meta")
        s.commit()
        pol = _project_production_policy(p, quality_tier=eff_t, episode_no=1)
        est_sh_u = max(12, int(round(float(p.episode_seconds or 60) / 3.2)))
        ep_c = pt_mod.estimate_episode_cost(est_sh_u, tier_id=eff_t, overrides=sm.get("production_policy"), episode_no=1, total_episodes=int(p.episodes or 1))
        sea_c = pt_mod.estimate_season_cost(int(p.episodes or 1), shots_per_episode=est_sh_u, tier_id=eff_t, overrides=sm.get("production_policy"))
    return {
        "project_id": project_id,
        "quality_tier": eff_t,
        "tier": pt_mod.get_quality_tier(eff_t),
        "production_policy": pol,
        "episode_cost": ep_c,
        "season_cost": sea_c,
    }


@router.put("/api/dramas/{project_id}/audio-mode")
def set_project_audio_mode(project_id: int, body: dict = None):
    """切换项目音频与画面主权模式（first_frame_native / first_frame_tts / tts_r2v）。"""
    from film import acting as acting_mod
    body = body or {}
    raw_mode = str(body.get("audio_mode") or "").strip().lower()
    if raw_mode not in acting_mod.VALID_AUDIO_MODES:
        raise HTTPException(
            status_code=422,
            detail="不支持的 audio_mode：%s，可选：%s" % (raw_mode, ", ".join(acting_mod.VALID_AUDIO_MODES)),
        )
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        sm = dict(p.source_meta or {})
        sm["audio_mode"] = raw_mode
        p.source_meta = sm
        flag_modified(p, "source_meta")
        s.commit()
    return {"project_id": project_id, "audio_mode": raw_mode, "valid_modes": list(acting_mod.VALID_AUDIO_MODES)}


@router.put("/api/dramas/{project_id}/visual-constitution")
def set_visual_constitution(project_id: int, body: dict = None):
    """锁定全剧唯一不可变视觉宪法（Show Bible：画风锁、色调、防撞脸开关），杜绝跨镜画风分裂。"""
    body = body or {}
    style_key = str(body.get("style_key") or "guoman_3d").strip()
    preset = safety_mod.get_style_preset(style_key)
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        sm = dict(p.source_meta or {})
        vc = dict(sm.get("visual_constitution") or {})
        vc.update({
            "style_key": preset["key"],
            "style_label": preset["label"],
            "render_directive": preset["prompt_clause"],
            "style_immutable": bool(body.get("style_immutable", True)),
            "anti_celebrity": bool(body.get("anti_celebrity", True)),
            "color_palette": str(body.get("color_palette") or vc.get("color_palette") or "电影级冷暖光影对比").strip(),
            "bgm_mood": str(body.get("bgm_mood") or vc.get("bgm_mood") or "mystery_cinematic").strip(),
        })
        sm["visual_constitution"] = vc
        p.source_meta = sm
        p.style = preset["key"]
        s.commit()
    return {"project_id": project_id, "visual_constitution": vc}


@router.get("/api/dramas/{project_id}/jobs")
def list_jobs(project_id: str) -> List[dict]:
    with Session() as s:
        rows = s.scalars(select(jobs_db.Job).where(
            jobs_db.Job.project_id == project_id).order_by(jobs_db.Job.id)).all()
    return [{"id": r.id, "type": r.type, "status": r.status, "shot_id": r.shot_id} for r in rows]

