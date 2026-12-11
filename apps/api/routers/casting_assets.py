"""M3/M4 选角定妆、3秒试音、场景母图、PROP_01 道具资产与跨项目资产库路由。"""
from fastapi import APIRouter
from apps.api.core import *  # noqa: F401,F403
from apps.api.core import (
    _DEFAULT_NEG_PROMPT, _apply_safety_prompt, _norm_loc_name, _paginate,
    _project_aspect_spec, _project_location_meta, _project_model_config,
    _project_production_policy, _project_visual_constitution, _record_usage,
    _resolve_project_image_cfg, _submit_image_with_fallback, resolve_hook,
)

from apps.api.core import _enforce_project_budget_guard, _project_character_maps

router = APIRouter()
_PROJECT_META_LOCK = threading.Lock()

@router.post("/api/dramas/{project_id}/characters/auto-cast-voices")
def auto_cast_project_voices(project_id: int, body: dict = None):
    """一键为项目全员分配差异化真实音色（支持 preserve_existing=True 断点续跑保声线，0 模型费用）。"""
    from film import acting as acting_mod
    preserve_existing = bool((body or {}).get("preserve_existing", False))
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        chars = s.scalars(select(jobs_db.Character).where(
            jobs_db.Character.project_id == project_id).order_by(jobs_db.Character.id)).all()
        used = []
        if preserve_existing:
            for c in chars:
                if c.voice_key and c.voice_key != "v1":
                    used.append(c.voice_key)
        mapping = []
        for c in chars:
            if preserve_existing and c.voice_key and c.voice_key != "v1":
                mapping.append({"id": c.id, "name": c.name, "voice_key": c.voice_key, "preserved": True})
                continue
            bib = ((c.source_meta or {}).get("bible") or {})
            vis = bib.get("visual") or {}
            per = bib.get("persona") or {}
            info = {
                "name": c.name,
                "gender": (c.source_meta or {}).get("gender") or per.get("gender") or bib.get("gender") or "",
                "age": (c.source_meta or {}).get("age") or per.get("age") or bib.get("age") or "",
                "archetype": per.get("archetype") or bib.get("archetype") or "",
                "appearance": vis.get("appearance") or "",
                "speech_style": per.get("speech_style") or bib.get("speech_style") or "",
                "voice_key": "",
            }
            vk = acting_mod.pick_distinct_voice(info, used_voices=used)
            used.append(vk)
            c.voice_key = vk
            mapping.append({"id": c.id, "name": c.name, "voice_key": vk, "preserved": False})
        s.commit()
    return {"project_id": project_id, "updated": len(mapping), "cast": mapping}


@router.get("/api/assets/summary")
def assets_summary(limit: int = 120, offset: int = 0):
    """跨项目资产聚合（角色 + 镜头），一次请求，避免前端 N+1。"""
    with Session() as s:
        projs = {p.id: p.title for p in s.scalars(select(jobs_db.Project)).all()}
        chars = s.scalars(select(jobs_db.Character).order_by(jobs_db.Character.id)).all()
        q = select(jobs_db.Shot).order_by(jobs_db.Shot.id)
        shots = s.scalars(q.offset(offset).limit(limit)).all()
        total_shots = s.query(jobs_db.Shot).count()
    return {"characters": [{"project": projs.get(c.project_id, ""), "name": c.name,
                            "voice": c.voice_key, "anchors": c.anchors or []} for c in chars],
            "shots": [{"project": projs.get(sh.project_id, ""), "shot_no": sh.shot_no,
                       "size": sh.size, "move": sh.move, "duration": sh.duration,
                       "status": sh.status, "episode_id": sh.episode_id} for sh in shots],
            "total_shots": total_shots, "limit": limit, "offset": offset}


@router.get("/api/assets")
def assets(project_id: Optional[int] = None, q: str = "", status: str = "",
           limit: int = 60, offset: int = 0):
    """资产库：跨项目角色 + 镜头，支持项目/关键词/状态筛选与分页。"""
    return _query_assets(project_id, q, status, limit, offset)


@router.get("/api/assets/export")
def export_assets(project_id: Optional[int] = None, q: str = ""):
    """导出当前筛选条件下的资产清单（角色 + 镜头）。"""
    from datetime import datetime
    d = _query_assets(project_id, q, "", 5000, 0)
    d["exported_at"] = datetime.utcnow().isoformat() + "Z"
    return d


def _char_json(c, projs):
    return {"id": c.id, "project_id": c.project_id, "project": projs.get(c.project_id, ""),
            "name": c.name, "voice": c.voice_key, "anchors": c.anchors or [],
            "status": c.status, "source_meta": c.source_meta or {}}


def _shot_json(sh, projs):
    return {"id": sh.id, "project_id": sh.project_id, "project": projs.get(sh.project_id, ""),
            "episode_id": sh.episode_id, "shot_no": sh.shot_no, "scene_no": sh.scene_no,
            "size": sh.size, "angle": sh.angle, "move": sh.move, "duration": sh.duration,
            "characters": sh.characters or [], "dialogue": sh.dialogue, "prompt": sh.prompt,
            "status": sh.status, "image_key": sh.image_key, "continuity": sh.continuity or {}}


def _query_assets(project_id=None, q="", status="", limit=60, offset=0):
    limit = max(1, min(limit, 5000))
    offset = max(0, offset)
    q = (q or "").strip()
    with Session() as s:
        projs = {p.id: p.title for p in s.scalars(select(jobs_db.Project)).all()}
        base_char = []
        if project_id:
            base_char.append(jobs_db.Character.project_id == project_id)
        if q:
            base_char.append(jobs_db.Character.name.ilike("%" + q + "%"))
        char_base_count = s.scalar(select(func.count()).select_from(jobs_db.Character)
                                   .where(*base_char)) or 0
        cc = list(base_char)
        if status and status != "__generated":
            cc.append(jobs_db.Character.status == status)
        char_total = s.scalar(select(func.count()).select_from(jobs_db.Character)
                              .where(*cc)) or 0
        chars = s.scalars(select(jobs_db.Character).where(*cc)
                          .order_by(jobs_db.Character.id.desc())
                          .offset(offset).limit(limit)).all()

        base = []
        if project_id:
            base.append(jobs_db.Shot.project_id == project_id)
        if q:
            like = "%" + q + "%"
            base.append(or_(jobs_db.Shot.prompt.ilike(like),
                            jobs_db.Shot.dialogue.ilike(like),
                            jobs_db.Shot.size.ilike(like),
                            jobs_db.Shot.move.ilike(like)))
        sc = list(base)
        if status == "__generated":
            sc.append(jobs_db.Shot.status.in_(("已生成", "已选定")))
        elif status:
            sc.append(jobs_db.Shot.status == status)
        shot_base_count = s.scalar(select(func.count()).select_from(jobs_db.Shot).where(*base)) or 0
        shot_total = s.scalar(select(func.count()).select_from(jobs_db.Shot).where(*sc)) or 0
        generated = s.scalar(select(func.count()).select_from(jobs_db.Shot).where(
            *(base + [jobs_db.Shot.status.in_(("已生成", "已选定"))]))) or 0
        selected = s.scalar(select(func.count()).select_from(jobs_db.Shot).where(
            *(base + [jobs_db.Shot.status == "已选定"]))) or 0
        shots = s.scalars(select(jobs_db.Shot).where(*sc).order_by(jobs_db.Shot.id.desc())
                          .offset(offset).limit(limit)).all()
    return {"characters": [_char_json(c, projs) for c in chars],
            "character_total": char_total,
            "shots": [_shot_json(sh, projs) for sh in shots],
            "shot_total": shot_total,
            "stats": {"characters": char_base_count, "shots": shot_base_count,
                      "generated": generated, "selected": selected},
            "limit": limit, "offset": offset}


@router.get("/api/assets/characters/{char_id}")
def asset_character(char_id: int):
    with Session() as s:
        c = s.get(jobs_db.Character, char_id)
        if c is None:
            raise HTTPException(status_code=404, detail="角色不存在")
        p = s.get(jobs_db.Project, c.project_id)
        projs = {c.project_id: p.title if p else ""}
        shots = s.scalars(select(jobs_db.Shot).where(
            jobs_db.Shot.project_id == c.project_id).order_by(jobs_db.Shot.id)).all()
    linked = [sh for sh in shots if c.name in (sh.characters or [])]
    return {**_char_json(c, projs), "shot_count": len(linked),
            "shots": [_shot_json(sh, projs) for sh in linked[:60]]}


@router.get("/api/assets/shots/{shot_id}")
def asset_shot(shot_id: int):
    with Session() as s:
        sh = s.get(jobs_db.Shot, shot_id)
        if sh is None:
            raise HTTPException(status_code=404, detail="镜头不存在")
        p = s.get(jobs_db.Project, sh.project_id)
        projs = {sh.project_id: p.title if p else ""}
        cands = s.scalars(select(jobs_db.Candidate).where(
            jobs_db.Candidate.shot_id == shot_id).order_by(jobs_db.Candidate.idx)).all()
    return {**_shot_json(sh, projs),
            "candidates": [{"id": c.id, "idx": c.idx, "image_key": c.image_key,
                            "score": c.score, "selected": bool(c.selected)} for c in cands]}


@router.post("/api/assets/characters/{char_id}/copy")
def copy_character(char_id: int, body: dict):
    """把角色资产复用到另一个项目（同项目同名幂等）。"""
    try:
        target = int(body.get("target_project_id"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="target_project_id 非法")
    with Session() as s:
        src = s.get(jobs_db.Character, char_id)
        if src is None:
            raise HTTPException(status_code=404, detail="角色不存在")
        tgt = s.get(jobs_db.Project, target)
        if tgt is None:
            raise HTTPException(status_code=404, detail="目标项目不存在")
        if src.project_id == target:
            raise HTTPException(status_code=409, detail="源项目与目标项目相同")
        existing = s.scalars(select(jobs_db.Character).where(
            jobs_db.Character.project_id == target,
            jobs_db.Character.name == src.name)).first()
        if existing:
            return {"created": False, "id": existing.id, "name": existing.name,
                    "project": tgt.title}
        import copy as _copy
        copied_meta = _copy.deepcopy(src.source_meta or {})
        copied_meta["copied_from"] = src.id
        copied_meta["source_project_id"] = src.project_id
        row = jobs_db.Character(project_id=target, name=src.name, voice_key=src.voice_key,
                                anchors=list(src.anchors or []), status=src.status or "已定妆",
                                source_meta=copied_meta)
        s.add(row)
        s.commit()
        return {"created": True, "id": row.id, "name": row.name, "project": tgt.title}


@router.get("/api/dramas/{project_id}/characters")
def list_characters(project_id: int):
    from film.casting import character as m3ch
    with Session() as s:
        rows = s.scalars(select(jobs_db.Character).where(
            jobs_db.Character.project_id == project_id).order_by(jobs_db.Character.id)).all()
    out = []
    for r in rows:
        meta = r.source_meta or {}
        bib = meta.get("bible") if isinstance(meta.get("bible"), dict) else m3ch.build_character_bible(r.name)
        out.append({
            "id": r.id, "name": r.name, "voice_key": r.voice_key,
            "anchors": r.anchors or [], "status": r.status,
            "portrait_url": meta.get("portrait_url") or "",
            "voice_sample_url": meta.get("voice_sample_url") or "",
            "voice_sample_text": meta.get("voice_sample_text") or "",
            "costume_variants": list(meta.get("costume_variants") or []),
            "bible": bib,
        })
    return out


@router.put("/api/dramas/{project_id}/characters/{char_id}")
def update_character(project_id: int, char_id: int, body: dict):
    """编辑角色圣经（人设反差/视觉锁定/服装/道具）与绑定音色。"""
    from film.casting import character as m3ch
    with Session() as s:
        c = s.get(jobs_db.Character, char_id)
        if c is None or c.project_id != project_id:
            raise HTTPException(status_code=404, detail="角色不存在")
        if body.get("name"):
            c.name = str(body["name"]).strip()[:64]
        if "voice_key" in body and body["voice_key"]:
            c.voice_key = str(body["voice_key"]).strip()[:64]
        meta = dict(c.source_meta or {})
        bib = dict(meta.get("bible") or m3ch.build_character_bible(c.name))
        bib["name"] = c.name
        per = dict(bib.get("persona") or {})
        vis = dict(bib.get("visual") or {})
        for k in ("archetype", "flaw_contrast", "obsession", "speech_style"):
            if k in body and body[k] is not None:
                per[k] = str(body[k]).strip()
        for k in ("appearance", "costume", "signature_prop", "art_style"):
            if k in body and body[k] is not None:
                vis[k] = str(body[k]).strip()
        bib["persona"] = per
        bib["visual"] = vis
        meta["bible"] = bib
        c.source_meta = meta
        # 同步最新角色外貌/服装到本项目尚未生成的分镜提示词（避免继续使用旧占位词）
        app_txt = (vis.get("appearance") or "").strip()
        cos_txt = (vis.get("costume") or "").strip()
        if app_txt:
            import re as _re
            new_lock = "角色锁定：%s%s" % (app_txt, ("，" + cos_txt) if cos_txt else "")
            pending_shots = s.scalars(select(jobs_db.Shot).where(
                jobs_db.Shot.project_id == project_id,
                jobs_db.Shot.status == "待生成")).all()
            for sh in pending_shots:
                if c.name in (sh.characters or []):
                    old_p = str(sh.prompt or "")
                    if "角色锁定：" in old_p:
                        sh.prompt = _re.sub(r"角色锁定：[^，]+(?:，[^，]+)?(?=(?:，(?:WS|LS|MLS|MS|MCU|CU|ECU|全景|远景|中远景|中景|中近景|特写|大特写))|$)", new_lock, old_p, count=1)
                    else:
                        sh.prompt = new_lock + ("，" + old_p if old_p else "")
        s.commit()
    return {"id": c.id, "name": c.name, "voice_key": c.voice_key,
            "portrait_url": meta.get("portrait_url") or "",
            "voice_sample_url": meta.get("voice_sample_url") or "",
            "voice_sample_text": meta.get("voice_sample_text") or "",
            "bible": bib}


@router.post("/api/dramas/{project_id}/characters/{char_id}/voice-sample")
def gen_character_voice_sample(project_id: int, char_id: int, body: dict = None):
    """V3.0 Gate 1 角色 3 秒试音卡：先听清声线、年龄感与童声保速变调效果，再放行进入后续分镜与视频阶段。"""
    from film import acting as acting_mod
    from film.suppliers import adapter as sup_adapter
    body = body or {}
    with Session() as s:
        c = s.get(jobs_db.Character, char_id)
        if c is None or c.project_id != project_id:
            raise HTTPException(status_code=404, detail="角色不存在")
        if body.get("voice_key"):
            c.voice_key = str(body["voice_key"]).strip()[:64]
        voice = str(c.voice_key or "longanlufeng").strip()
        if voice == "v1":
            voice = "longanlufeng"
        meta = dict(c.source_meta or {})
        bib = dict(meta.get("bible") or {})
        per = bib.get("persona") or {}
        char_persona = "、".join([x for x in (
            str(per.get("archetype") or bib.get("archetype") or "").strip(),
            str(per.get("speech_style") or bib.get("speech_style") or "").strip(),
        ) if x])[:36]

        sample_text = str(body.get("text") or "").strip()
        if not sample_text:
            # 优先抽取本角色第一句真实台词作为试音句，更贴近实际演戏效果
            all_sh = s.scalars(select(jobs_db.Shot).where(
                jobs_db.Shot.project_id == project_id,
            ).order_by(jobs_db.Shot.episode_id, jobs_db.Shot.shot_no)).all()
            for sh in all_sh:
                dl = str(sh.dialogue or "").strip()
                sp = str((sh.continuity or {}).get("speaker") or "").strip()
                if dl and (sp == c.name or (not sp and c.name in (sh.characters or []))):
                    sample_text = dl[:28]
                    break
        if not sample_text:
            sample_text = "你好，我是%s，今天这场戏我们正式开拍！" % c.name
        tts_text, clean_text, _ = acting_mod.normalize_tts_text(sample_text)
        tts_text = (tts_text or sample_text)[:40]

        tts_cfg = _project_model_config(project_id).get("tts", {})
        tts_ad = sup_adapter.make_adapter("tts", tts_cfg)
        real_mode = not isinstance(tts_ad, sup_adapter.MockProvider)
        acting_spec = acting_mod.resolve_vocal_acting(
            emotion="平静",
            dialogue=tts_text,
            vocal_delivery="",
            char_persona=char_persona,
            voice_key=voice,
        )
        pitch_ratio = acting_mod.get_voice_pitch_ratio(voice, tts_cfg.get("model", ""))
        if real_mode:
            try:
                with sup_call_logger.call_context(project_id=project_id, action="char_voice_sample"):
                    sub = tts_ad.submit({
                        "prompt": tts_text,
                        "voice": voice,
                        "instruction": acting_spec["instruction"],
                        "rate": acting_spec["rate"],
                    })
                raw_voice_url = str(sub.get("url") or "").strip()
                audio_bytes = sub.get("audio_bytes")
                if audio_bytes:
                    import tempfile as _tf_vs
                    with _tf_vs.TemporaryDirectory(prefix="aado_vs_") as _td_vs:
                        raw_mp3 = os.path.join(_td_vs, "char_%d_raw.mp3" % char_id)
                        with open(raw_mp3, "wb") as _fp_vs:
                            _fp_vs.write(audio_bytes)
                        sample_url = media_cache.persist_local_media(raw_mp3, kind="audio", default_ext=".mp3")
                else:
                    sample_url = media_cache.persist_remote_media(raw_voice_url, kind="audio", default_ext=".mp3", strict=True)
                local_in = media_cache.local_media_path(sample_url)
                if local_in:
                    import tempfile as _tf_vsp
                    with _tf_vsp.TemporaryDirectory(prefix="aado_vsp_") as _td_vsp:
                        proc_mp3 = os.path.join(_td_vsp, "char_%d_proc.mp3" % char_id)
                        if acting_mod.apply_vocal_timbre_shift(local_in, proc_mp3, pitch_ratio=pitch_ratio, trim_silence=True):
                            if os.path.exists(proc_mp3) and os.path.getsize(proc_mp3) > 256:
                                sample_url = media_cache.persist_local_media(proc_mp3, kind="audio", default_ext=".mp3")
                _record_usage(s, "tts", "char_voice_sample", tts_cfg.get("model", ""),
                              project_id=project_id, usage=sub.get("usage"),
                              audio_chars=sub.get("audio_chars") or len(tts_text),
                              elapsed_ms=sub.get("elapsed_ms") or 0)
            except Exception as e:  # noqa: BLE001
                raise HTTPException(status_code=502, detail="角色试音合成失败：%s" % e)
        else:
            sample_url = "mock://voice-sample/%d/%d/%s.mp3" % (project_id, char_id, voice)

        meta["voice_sample_url"] = sample_url
        meta["voice_sample_text"] = clean_text or tts_text
        meta["voice_sample_key"] = voice
        meta["voice_pitch_ratio"] = round(pitch_ratio, 3)
        c.source_meta = dict(meta)
        flag_modified(c, "source_meta")
        s.commit()
    return {
        "character_id": char_id,
        "name": c.name,
        "voice_key": voice,
        "voice_sample_url": sample_url,
        "voice_sample_text": clean_text or tts_text,
        "voice_pitch_ratio": round(pitch_ratio, 3),
        "real": real_mode,
    }


@router.delete("/api/dramas/{project_id}/characters/{char_id}")
def delete_character(project_id: int, char_id: int):
    """删除项目中的占位或冗余角色。"""
    with Session() as s:
        c = s.get(jobs_db.Character, char_id)
        if c is None or c.project_id != project_id:
            raise HTTPException(status_code=404, detail="角色不存在")
        name = c.name
        s.delete(c)
        s.commit()
    return {"deleted": char_id, "name": name}


@router.post("/api/dramas/{project_id}/characters/{char_id}/portrait")
def gen_character_portrait(project_id: int, char_id: int, body: dict = None):
    """V4.0 旗舰路由 + 统一视觉宪章净版定妆照（支持 front_neutral/clean 正面中性定妆与 full_body 全身立绘，经 A1 VLM 质检）。"""
    from film import aesthetic as aes_mod, art_bible as art_bible_mod
    from film.casting import anchors as m3anc, character as m3ch
    from film.qc import clip_qc as _clip_p, vlm_judge as _vlm_p
    from film.suppliers import adapter as sup_adapter
    body = body or {}
    view = str(body.get("view") or "clean")
    norm_pack_view = m3anc.normalize_anchor_view(view)
    costume_state_id = str(body.get("costume_state_id") or "").strip()
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        c = s.get(jobs_db.Character, char_id)
        if c is None or c.project_id != project_id:
            raise HTTPException(status_code=404, detail="角色不存在")
        meta = dict(c.source_meta or {})
        bib = meta.get("bible") if isinstance(meta.get("bible"), dict) else m3ch.build_character_bible(c.name)
        vc = _project_visual_constitution(p) if p else {}
        style_key = str(body.get("style_key") or vc.get("style_key") or "").strip()
        ab_p = art_bible_mod.resolve_art_bible(
            style_key=style_key,
            genre=(p.genre if p else ""),
            title=(p.title if p else ""),
            logline=(p.logline if p else ""),
            explicit_aesthetic=str(body.get("aesthetic_preset") or ((p.source_meta or {}).get("aesthetic_preset") if p else "") or ""),
        )
        aesthetic_preset = dict(ab_p["aesthetic_preset"])
        aesthetic_preset["style_clause"] = ab_p["style_clause"]
        bib = art_bible_mod.sanitize_character_bible_once(bib, preset_key=ab_p["aesthetic_key"])
        aspec_cp = _project_aspect_spec(p)
        aspect_hint = "9:16 竖构图" if "9:16" in aspec_cp["raw_aspect"] else "16:9 横构图"
        pack_refs = []
        if body.get("prompt"):
            raw_prompt = str(body["prompt"]).strip()
        elif norm_pack_view in ("front_neutral", "full_body"):
            raw_prompt = aes_mod.build_portrait_appeal_prompt(
                c.name, bib, preset=aesthetic_preset, aspect_hint=aspect_hint, view=norm_pack_view,
            )
            if norm_pack_view == "full_body":
                base_front = (meta.get("anchor_pack") or {}).get("front_neutral") or meta.get("portrait_url") or ""
                if media_cache.is_media_url(base_front):
                    pack_refs = [media_cache.resolve_for_provider(base_front)]
        elif norm_pack_view in ("side_3q", "back_ots"):
            # O4 无切片独立单图懒派生：以过审 front_neutral 为母图派生单人高精侧脸/背面过肩净图
            costume_desc = ""
            if costume_state_id:
                for cv in (meta.get("costume_variants") or []):
                    if isinstance(cv, dict) and str(cv.get("id") or "") == costume_state_id:
                        costume_desc = str(cv.get("costume") or cv.get("desc") or "").strip()
                        break
            raw_prompt = m3anc.build_derived_angle_prompt(
                c.name, norm_pack_view, bib,
                style_clause=aesthetic_preset["style_clause"],
                aspect_hint=aspect_hint,
                costume_desc=costume_desc,
            )
            base_front = (meta.get("anchor_pack") or {}).get("front_neutral") or meta.get("portrait_url") or ""
            if media_cache.is_media_url(base_front):
                pack_refs = [media_cache.resolve_for_provider(base_front)]
        else:
            raw_prompt = m3ch.compile_anchor_prompt(bib, view=view)
            if aesthetic_preset["style_clause"] not in raw_prompt:
                raw_prompt = aesthetic_preset["style_clause"] + "，" + raw_prompt
        bibles_all, _ = _project_character_maps(s, project_id)
        prompt = _apply_safety_prompt(raw_prompt, characters=[c.name], character_bibles=bibles_all)
        neg_p = (_DEFAULT_NEG_PROMPT + ", " + aesthetic_preset["negative_appeal"])[:390]
        img_cfg_p, fb_img_cfg_p = _resolve_project_image_cfg(project_id, quality_tier=body.get("quality_tier"))
        img_ad = sup_adapter.make_adapter("image", img_cfg_p)
        real_mode = not isinstance(img_ad, sup_adapter.MockProvider)
        text_cfg_p = _project_model_config(project_id).get("text", {}) if bool(body.get("enable_vlm_gate", True)) else None
        appeal_qc = None
        if real_mode:
            _enforce_project_budget_guard(project_id, est_add_cny=0.35)
            cur_p = prompt
            url = ""
            raw_url = ""
            for _att_p in range(2):
                try:
                    with sup_call_logger.call_context(project_id=project_id, action="character_portrait"):
                        sub, used_img_p, _fb_r = _submit_image_with_fallback(img_ad, img_cfg_p, fb_img_cfg_p, {
                            "prompt": cur_p,
                            "negative_prompt": neg_p,
                            "reference_images": pack_refs,
                            "n": 1,
                            "size": aspec_cp["img_size"],
                        })
                except Exception as e:  # noqa: BLE001
                    raise HTTPException(status_code=502, detail="生成定妆照失败：%s" % e)
                raw_url = str(sub.get("url") or "").strip()
                if not raw_url:
                    raise HTTPException(status_code=502, detail="生成定妆照返回空图片 URL")
                url = media_cache.persist_remote_media(raw_url, kind="portrait", default_ext=".png", strict=True)
                _record_usage(s, "image", "character_portrait",
                              used_img_p.get("model", ""),
                              project_id=project_id, usage=sub.get("usage"),
                              image_count=sub.get("image_count") or 1,
                              elapsed_ms=sub.get("elapsed_ms") or 0)
                local_cp = media_cache.local_media_path(url)
                # B4 机器硬门禁：严禁未裁切三视图/四宫格拼图混入 anchor_pack
                if local_cp:
                    mp_qc = _clip_p.check_is_multi_panel_sheet(local_cp)
                    if not mp_qc.get("ok"):
                        if _att_p == 0:
                            cur_p = prompt + "。强制单人完整构图，严禁分屏、三视图或宫格拼图。"
                            continue
                        raise HTTPException(status_code=422, detail="定妆图命中 B4 拼图拦截：%s" % "；".join(mp_qc.get("reasons") or []))
                if local_cp and text_cfg_p and norm_pack_view == "front_neutral":
                    vis_c = (bib.get("visual") or {})
                    with sup_call_logger.call_context(project_id=project_id, action="vlm_gate_character_appeal"):
                        appeal_qc = _vlm_p.judge_character_appeal(
                            local_cp,
                            char_meta={"name": c.name, "expect": str(vis_c.get("appearance") or "")[:48]},
                            aesthetic_label=aesthetic_preset["label"],
                            text_cfg=text_cfg_p,
                        )
                    if appeal_qc.get("usage"):
                        _record_usage(s, "text", "vlm_gate_character_appeal", text_cfg_p.get("model", ""),
                                      project_id=project_id, usage=appeal_qc.get("usage"))
                    if appeal_qc.get("verdict") == "fail" and _att_p == 0:
                        rh = appeal_qc.get("rewrite_hint") or "提升商业萌感与清澈大眼高光，柔化肤质更讨喜可爱，纯色单人净图"
                        cur_p = prompt + "。美学返工强化：" + rh[:120]
                        continue
                break
            meta["source_portrait_url"] = url if str(raw_url).startswith("data:") else raw_url
        else:
            url = "mock/portrait_%d_%s.png" % (c.id, norm_pack_view)
        anchor_pack = dict(meta.get("anchor_pack") or {})
        if costume_state_id:
            c_map = dict(anchor_pack.get("costumes") or {}) if isinstance(anchor_pack.get("costumes"), dict) else {}
            c_slot = dict(c_map.get(costume_state_id) or {})
            c_slot[norm_pack_view] = url
            c_map[costume_state_id] = c_slot
            anchor_pack["costumes"] = c_map
        else:
            anchor_pack[norm_pack_view] = url
        meta["anchor_pack"] = anchor_pack
        meta["bible"] = bib
        if norm_pack_view == "front_neutral" or not meta.get("portrait_url"):
            meta["portrait_url"] = url
        meta["portrait_view"] = view
        meta["portrait_style"] = style_key
        meta["aesthetic_preset"] = aesthetic_preset["key"]
        if appeal_qc is not None:
            meta["appeal_qc"] = appeal_qc
        meta["anchor_prompt"] = prompt
        c.source_meta = dict(meta)
        flag_modified(c, "source_meta")
        c.status = "已定妆"
        s.commit()
    return {"id": char_id, "portrait_url": meta["portrait_url"], "view_url": url,
            "anchor_pack": anchor_pack, "anchor_prompt": prompt, "view": view,
            "aesthetic_preset": aesthetic_preset["key"], "appeal_qc": appeal_qc, "status": "已定妆", "real": real_mode}


@router.post("/api/dramas/{project_id}/props/anchors")
def generate_prop_anchors(project_id: int, body: dict = None):
    """V4.0 题材无关核心道具/生物资产库（PROP_01..）：短事务逐项落盘 + 复用既有提取防重复调 LLM + 旗舰生图路由 + P1 VLM 质检。"""
    from film import art_bible as art_bible_mod, props as props_mod
    from film.qc import vlm_judge as _vlm_pr
    from film.suppliers import adapter as sup_adapter
    body = body or {}
    force = bool(body.get("force", False))
    re_extract = bool(body.get("re_extract", False))
    enable_vlm = bool(body.get("enable_vlm_gate", True))
    on_progress = body.get("_on_progress") if callable(body.get("_on_progress")) else None
    cancel_check = body.get("_cancel_check") if callable(body.get("_cancel_check")) else None

    def _emit_prog(ev: dict):
        if on_progress is not None:
            try:
                on_progress(ev)
            except Exception:  # noqa: BLE001
                pass

    # 短读事务：读取项目/小说/剧本快照后立刻释放数据库连接，严禁持事务调外部模型
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        sm = dict(p.source_meta or {})
        vc = _project_visual_constitution(p)
        p_title = p.title or ""
        p_logline = p.logline or ""
        p_genre = p.genre or ""
        p_style = str(vc.get("style_key") or p.style or "")
        ab_pr = art_bible_mod.resolve_art_bible(
            style_key=p_style,
            genre=p_genre, title=p_title, logline=p_logline,
            explicit_aesthetic=str(body.get("aesthetic_preset") or sm.get("aesthetic_preset") or ""),
        )
        aesthetic_preset = dict(ab_pr["aesthetic_preset"])
        aesthetic_preset["style_clause"] = ab_pr["style_clause"]
        nov_txt = ""
        nid = sm.get("novel_id")
        if nid:
            nov = s.get(jobs_db.Novel, int(nid))
            if nov is not None:
                nov_txt = str(nov.text or "")
        sc = s.scalars(select(jobs_db.Script).where(jobs_db.Script.project_id == project_id).order_by(jobs_db.Script.id.desc())).first()
        sc_scenes = list(sc.scenes) if (sc and isinstance(sc.scenes, list)) else None
        existing_props = [dict(x) for x in (sm.get("props") or []) if isinstance(x, dict)]
        aspec_pr = _project_aspect_spec(p)

    # 已有剧本阶段提取结果且未强制重提时直接复用，杜绝重复调用 prop_extract LLM
    if existing_props and (not force) and (not re_extract):
        merged_props = [dict(x) for x in existing_props]
        _emit_prog({
            "phase": "extract_skipped",
            "count": len(merged_props),
            "message": "复用剧本阶段已提取的 %d 项核心道具/生物，跳过重复 LLM 提取" % len(merged_props),
        })
    else:
        if cancel_check is not None:
            cancel_check()
        _emit_prog({"phase": "extract_start", "message": "正在提取核心道具/生物资产清单…"})
        text_ad_pr = sup_adapter.make_adapter("text", _project_model_config(project_id).get("text", {}))
        with sup_call_logger.call_context(project_id=project_id, action="prop_extract", label="提取核心道具/生物清单"):
            extracted = props_mod.extract_hero_props_with_llm(
                title=p_title, logline=p_logline, novel_text=nov_txt,
                scenes=sc_scenes,
                text_adapter=text_ad_pr,
            )
        by_name = {str(x.get("name") or ""): dict(x) for x in existing_props}
        merged_props = []
        for ex in extracted:
            if ex["name"] in by_name:
                cur_x = dict(by_name[ex["name"]])
                cur_x.setdefault("aliases", ex["aliases"])
                cur_x.setdefault("scale_anchor", ex["scale_anchor"])
                cur_x.setdefault("visual_anchor", ex["visual_anchor"])
                cur_x.setdefault("kinetic_cue", ex["kinetic_cue"])
                cur_x.setdefault("initial_state", ex.get("initial_state") or "intact")
                merged_props.append(cur_x)
            else:
                merged_props.append(ex)
        for ex in existing_props:
            if all(m.get("name") != ex.get("name") for m in merged_props):
                merged_props.append(dict(ex))

    if not merged_props:
        return {"project_id": project_id, "generated": 0, "props": [], "real": False}

    img_cfg, fb_img_cfg = _resolve_project_image_cfg(project_id, quality_tier=body.get("quality_tier"))
    img_ad = sup_adapter.make_adapter("image", img_cfg)
    real_mode = not isinstance(img_ad, sup_adapter.MockProvider)
    text_cfg_pr = _project_model_config(project_id).get("text", {}) if enable_vlm else None
    aspect_hint = "9:16 竖构图" if "9:16" in aspec_pr["raw_aspect"] else "16:9 横构图"
    neg_pr = (_DEFAULT_NEG_PROMPT + ", " + aesthetic_preset["negative_appeal"])[:390]

    gen_cnt = 0
    total_props = len(merged_props)
    if real_mode:
        todo_props = sum(1 for pr in merged_props if force or not (pr.get("image_key") and media_cache.is_media_url(pr["image_key"])))
        if todo_props > 0:
            _enforce_project_budget_guard(project_id, est_add_cny=0.35 * max(1, todo_props))

    for p_idx, prop in enumerate(merged_props, 1):
        if cancel_check is not None:
            cancel_check()
        p_name = str(prop.get("name") or prop.get("prop_id") or ("道具%d" % p_idx))
        if (not force) and prop.get("image_key") and media_cache.is_media_url(prop["image_key"]):
            _emit_prog({
                "phase": "prop_skipped",
                "idx": p_idx,
                "total": total_props,
                "name": p_name,
                "prop_id": prop.get("prop_id") or ("PROP_%02d" % p_idx),
                "artifact_url": prop["image_key"],
            })
            continue
        base_pr = props_mod.compile_prop_anchor_prompt(prop, aesthetic_preset=aesthetic_preset, aspect_hint=aspect_hint)
        _emit_prog({
            "phase": "prop_start",
            "idx": p_idx,
            "total": total_props,
            "name": p_name,
            "prop_id": prop.get("prop_id") or ("PROP_%02d" % p_idx),
            "model": img_cfg.get("model", ""),
        })
        usage_records = []
        retried = False
        if real_mode:
            cur_pr = base_pr
            url_pr = ""
            vlm_pr = None
            for _att_pr in range(2):
                if _att_pr > 0:
                    retried = True
                    _emit_prog({
                        "phase": "prop_vlm_retry",
                        "idx": p_idx,
                        "total": total_props,
                        "name": p_name,
                        "prop_id": prop.get("prop_id") or ("PROP_%02d" % p_idx),
                        "message": "道具「%s」未通过 VLM 质检，正在自动修正重绘（第 2 次）…" % p_name,
                    })
                with sup_call_logger.call_context(project_id=project_id, action="prop_anchor", label="道具「%s」锚点图" % p_name):
                    sub, used_img_pr, _fb_pr = _submit_image_with_fallback(img_ad, img_cfg, fb_img_cfg, {
                        "prompt": cur_pr,
                        "negative_prompt": neg_pr,
                        "n": 1,
                        "size": aspec_pr["img_size"],
                    })
                raw_u = str(sub.get("url") or "").strip()
                if not raw_u:
                    continue
                url_pr = media_cache.persist_remote_media(raw_u, kind="image", default_ext=".png", strict=True)
                usage_records.append((
                    "image", "prop_anchor", used_img_pr.get("model", ""),
                    sub.get("usage"), sub.get("image_count") or 1, sub.get("elapsed_ms") or 0,
                ))
                lp_pr = media_cache.local_media_path(url_pr)
                if lp_pr and text_cfg_pr:
                    with sup_call_logger.call_context(project_id=project_id, action="vlm_gate_prop_anchor", label="道具「%s」VLM质检" % p_name):
                        vlm_pr = _vlm_pr.judge_prop_anchor(lp_pr, prop_meta=prop, text_cfg=text_cfg_pr)
                    if vlm_pr.get("usage"):
                        usage_records.append((
                            "text", "vlm_gate_prop_anchor", text_cfg_pr.get("model", ""),
                            vlm_pr.get("usage"), 0, 0,
                        ))
                    if vlm_pr.get("verdict") == "fail" and _att_pr == 0:
                        rh = vlm_pr.get("rewrite_hint") or "鲜活饱满色彩、单一主体居中、严禁死气或出现人物文字"
                        cur_pr = base_pr + "。资产返工修正：" + rh[:120]
                        continue
                break
            if url_pr:
                prop["image_key"] = url_pr
                prop["vlm_qc"] = vlm_pr
                prop["anchor_prompt"] = base_pr
                gen_cnt += 1
        else:
            prop["image_key"] = "mock/prop_%s.png" % prop.get("prop_id", "01")
            prop["anchor_prompt"] = base_pr
            gen_cnt += 1

        # 短写事务（持进程级项目锁防场景/道具并行写 source_meta 丢键）：每完成 1 项道具立刻原子落盘产物与用量
        with _PROJECT_META_LOCK:
            with Session() as s_w:
                p_w = s_w.get(jobs_db.Project, project_id)
                if p_w is not None:
                    sm_w = dict(p_w.source_meta or {})
                    sm_w["props"] = [dict(x) for x in merged_props]
                    sm_w["aesthetic_preset"] = aesthetic_preset["key"]
                    p_w.source_meta = sm_w
                    flag_modified(p_w, "source_meta")
                for u_kind, u_act, u_mod, u_usage, u_imgs, u_ms in usage_records:
                    _record_usage(s_w, u_kind, u_act, u_mod,
                                  project_id=project_id, usage=u_usage,
                                  image_count=u_imgs, elapsed_ms=u_ms)
                s_w.commit()

        _emit_prog({
            "phase": "prop_done",
            "idx": p_idx,
            "total": total_props,
            "name": p_name,
            "prop_id": prop.get("prop_id") or ("PROP_%02d" % p_idx),
            "artifact_url": prop.get("image_key") or "",
            "retried": retried,
        })

    return {"project_id": project_id, "generated": gen_cnt, "props": merged_props, "aesthetic_preset": aesthetic_preset["key"], "real": real_mode}


@router.post("/api/dramas/{project_id}/locations/generate")
def generate_location_anchors(project_id: int, body: dict = None):
    """V4.0 旗舰路由 + 短事务逐张落盘定景基准图，并支持 ≤2 个高频对白场景生成 180° 反打墙面母图（reverse_image_key）。"""
    from film import art_bible as art_bible_mod, director_storyboard as dir_sb
    from film.suppliers import adapter as sup_adapter
    body = body or {}
    target_ids = set(body.get("location_ids") or [])
    force = bool(body.get("force", False))
    on_progress = body.get("_on_progress") if callable(body.get("_on_progress")) else None
    cancel_check = body.get("_cancel_check") if callable(body.get("_cancel_check")) else None

    def _emit_prog(ev: dict):
        if on_progress is not None:
            try:
                on_progress(ev)
            except Exception:  # noqa: BLE001
                pass

    # 短读事务：读取场景圣经与视觉宪章后立刻释放连接，绝不持事务等待外部生图
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        sm = dict(p.source_meta or {})
        locs = [dict(x) if isinstance(x, dict) else x for x in (sm.get("locations") or [])]
        if not locs:
            raise HTTPException(status_code=422, detail="当前项目暂无场景圣经，请先运行 AI 生成短剧剧本提取核心场景。")
        vc = _project_visual_constitution(p)
        style_key = vc.get("style_key") or "guoman_3d"
        ab_loc = art_bible_mod.resolve_art_bible(
            style_key=style_key,
            genre=p.genre or "",
            title=p.title or "",
            logline=p.logline or "",
            explicit_aesthetic=str(body.get("aesthetic_preset") or sm.get("aesthetic_preset") or ""),
        )
        eff_loc_tier = str(body.get("quality_tier") or sm.get("quality_tier") or "commercial_hybrid").strip().lower()
        want_reverse = bool(body.get("generate_reverse", eff_loc_tier in ("commercial_hybrid", "hd_flagship")))
        is_short_loc = (p.episode_seconds or 1800) <= 300
        raw_aspect_loc = str((p.delivery_spec or {}).get("master") or ("9:16" if is_short_loc else "16:9"))
        is_vert_loc = "9:16" in raw_aspect_loc
        loc_aspect_label = "9:16 竖构图" if is_vert_loc else ("%s 横构图" % raw_aspect_loc)
        loc_size = "1080*1920" if is_vert_loc else "1920*1080"
        bgm_mood_default = str(sm.get("bgm_mood") or "mystery_tension")

    img_cfg, fb_img_cfg = _resolve_project_image_cfg(project_id, quality_tier=eff_loc_tier)
    img_ad = sup_adapter.make_adapter("image", img_cfg)
    real_mode = not isinstance(img_ad, sup_adapter.MockProvider)
    generated = 0
    reverse_generated = 0
    if real_mode:
        _enforce_project_budget_guard(project_id, est_add_cny=0.35 * max(1, len(target_ids) or len(locs)))
    total_locs = len([x for x in locs if isinstance(x, dict)])
    loc_seq = 0
    for loc in locs:
        if not isinstance(loc, dict):
            continue
        loc_seq += 1
        if cancel_check is not None:
            cancel_check()
        lid = str(loc.get("location_id") or "")
        if target_ids and lid not in target_ids:
            continue
        need_master = force or (not media_cache.is_media_url(loc.get("image_key")))
        need_rev = want_reverse and (reverse_generated < 2) and (force or not media_cache.is_media_url(loc.get("reverse_image_key")))
        loc_name_str = str(loc.get("name") or "").strip()
        if not need_master and not need_rev:
            _emit_prog({"phase": "location_skipped", "idx": loc_seq, "total": total_locs, "location_id": lid, "name": loc_name_str})
            continue
        _emit_prog({
            "phase": "location_start",
            "idx": loc_seq,
            "total": total_locs,
            "location_id": lid,
            "name": loc_name_str or lid,
            "model": img_cfg.get("model", ""),
        })
        loc_anchor_str = str(loc.get("visual_anchor") or loc_name_str).strip()
        loc_probe = loc_name_str + " " + loc_anchor_str
        is_indoor_loc = any(k in loc_probe for k in (
            "室内", "内景", "房间", "卧室", "厨房", "客厅", "办公室", "会议室",
            "审讯室", "走廊", "教室", "礼堂", "大厅", "书房", "病房", "车内", "店内",
        ))
        is_water_loc = (not is_indoor_loc) and any(k in loc_probe for k in (
            "河", "湖", "江", "海", "溪", "水岸", "岸边", "水库", "码头", "渡口", "池塘", "水面",
        ))
        if is_water_loc:
            scale_clause = (
                "电影级广角大景深开阔构图：前景为宽敞岸边与核心陈设，中景为开阔舒展的大片水域（波光粼粼、空间纵深充足），"
                "远景为朦胧远岸与开阔天空层次，严禁将水域压缩成狭小溪沟或两侧夹岸紧逼"
            )
            loc_neg = _DEFAULT_NEG_PROMPT + ", 狭小溪沟, 水坑, 画面逼仄, 两岸紧逼"
        elif not is_indoor_loc:
            scale_clause = (
                "电影级广角全景大景深构图：前、中、远三层空间纵深开阔大气，环境尺度舒展留白充裕，严禁压缩成狭窄局促角落"
            )
            loc_neg = _DEFAULT_NEG_PROMPT + ", 狭窄局促, 空间逼仄, 牌匾文字, 招牌汉字, 墙面文字"
        else:
            scale_clause = (
                "电影级广角室内全景构图：完整展现房间纵深、建筑结构、道具陈设与固定主光方向，留足人物调度空间，严禁贴墙压迫；"
                "墙面、牌匾与展台严禁出现任何汉字或英文字母标牌，统一用抽象几何/浮雕纹理装饰（彻底杜绝跨镜文字畸变与 S2 违规）"
            )
            loc_neg = _DEFAULT_NEG_PROMPT + ", 牌匾文字, 招牌汉字, 墙面文字, 烫金字体, 霓虹字"
        ls_loc = dir_sb.resolve_lighting_script(
            bgm_mood=bgm_mood_default,
            tod=str(loc.get("time_of_day") or "日"),
            weather=str(loc.get("weather") or "阴"),
            loc_name=loc_name_str,
            loc_lighting=str(loc.get("lighting") or ""),
        )
        prompt = (
            "%s。纯空镜建筑与环境定景设定图（无人、无文字、无分格），%s。%s。"
            "场景：%s。环境陈设：%s。五维光影与时段：%s，%s/%s。"
        ) % (
            ab_loc["style_clause"],
            loc_aspect_label,
            scale_clause,
            loc_name_str,
            loc_anchor_str,
            ls_loc["prompt_clause"],
            loc.get("time_of_day") or "日",
            loc.get("weather") or "阴",
        )
        loc_usage_recs = []
        if need_master:
            if real_mode:
                from film.qc import clip_qc as _cqc_loc, vlm_judge as _vlm_loc
                enable_loc_vlm = bool(body.get("enable_vlm_gate", True))
                text_cfg_loc = _project_model_config(project_id).get("text", {}) if enable_loc_vlm else None
                cur_loc_prompt = prompt
                url = ""
                for _loc_att in range(2):
                    if _loc_att > 0:
                        _emit_prog({
                            "phase": "location_vlm_retry",
                            "idx": loc_seq,
                            "total": total_locs,
                            "location_id": lid,
                            "name": loc_name_str or lid,
                            "message": "场景「%s」未通过定景质检，正在自动修正重绘（第 2 次）…" % (loc_name_str or lid),
                        })
                    try:
                        with sup_call_logger.call_context(project_id=project_id, action="location_anchor", label="场景「%s」定景图" % (loc_name_str or lid)):
                            sub, used_img_loc, _fb_loc = _submit_image_with_fallback(img_ad, img_cfg, fb_img_cfg, {
                                "prompt": cur_loc_prompt,
                                "negative_prompt": loc_neg,
                                "reference_images": [],
                                "n": 1,
                                "size": loc_size,
                            })
                    except Exception as e:  # noqa: BLE001
                        raise HTTPException(status_code=502, detail="场景 %s 定景图生成失败：%s" % (loc.get("name"), e))
                    raw_loc_url = str(sub.get("url") or "").strip()
                    if not raw_loc_url:
                        raise HTTPException(status_code=502, detail="场景 %s 定景图返回空图片 URL" % loc.get("name"))
                    url = media_cache.persist_remote_media(raw_loc_url, kind="image", default_ext=".png", strict=True)
                    loc_usage_recs.append((
                        "image", "location_anchor", used_img_loc.get("model", ""),
                        sub.get("usage"), sub.get("image_count") or 1, sub.get("elapsed_ms") or 0,
                    ))
                    lp_loc = media_cache.local_media_path(url)
                    if not lp_loc:
                        break
                    loc_expected_aspect = "9:16" if is_vert_loc else "16:9"
                    t1_loc = _cqc_loc.check_keyframe_image(lp_loc, expected_aspect=loc_expected_aspect)
                    with sup_call_logger.call_context(project_id=project_id, action="vlm_gate_location", label="场景「%s」VLM质检" % (loc_name_str or lid)):
                        vlm_loc_res = _vlm_loc.judge_location_anchor(lp_loc, loc, text_cfg=text_cfg_loc) if enable_loc_vlm else {"verdict": "not_verified"}
                    if isinstance(vlm_loc_res, dict) and vlm_loc_res.get("usage") and text_cfg_loc:
                        loc_usage_recs.append((
                            "text", "vlm_gate_location", text_cfg_loc.get("model", ""),
                            vlm_loc_res.get("usage"), 0, 0,
                        ))
                    loc["anchor_qc"] = {"tier1": t1_loc, "vlm": vlm_loc_res}
                    if _loc_att == 0 and (t1_loc.get("verdict") == "fail" or vlm_loc_res.get("verdict") == "fail"):
                        hint = vlm_loc_res.get("rewrite_hint") or ("；".join((vlm_loc_res.get("reasons") or []) + (t1_loc.get("reasons") or [])))
                        cur_loc_prompt = prompt + "。门禁返工强修正：" + (hint[:160] or "画面必须更开阔大气、纯空镜无人无文字")
                        continue
                    break
                loc["image_key"] = url
                loc["style_key"] = style_key
            else:
                loc["image_key"] = "mock/location_%s.png" % (lid or "01")
                loc["style_key"] = style_key
            generated += 1

        if need_rev and loc.get("image_key"):
            rev_prompt = (
                "%s。基于图1同一空间材质、色调与时段光照的 180 度反方向视角空镜（反打背景墙/对岸背景板，纯空镜无人无文字），%s。"
                "保持与图1一致的%s色温与空间尺度，但镜头旋转180度展现对面环境纵深，供正反打右机位背景无缝衔接。"
            ) % (ab_loc["style_clause"], loc_aspect_label, ls_loc["prompt_clause"][:64])
            if real_mode:
                try:
                    rev_refs = [media_cache.resolve_for_provider(loc["image_key"])] if media_cache.is_media_url(loc["image_key"]) else []
                    with sup_call_logger.call_context(project_id=project_id, action="location_reverse_anchor", label="场景「%s」180°反打图" % (loc_name_str or lid)):
                        sub_r, used_img_r, _fb_r = _submit_image_with_fallback(img_ad, img_cfg, fb_img_cfg, {
                            "prompt": rev_prompt,
                            "negative_prompt": loc_neg,
                            "reference_images": rev_refs,
                            "n": 1,
                            "size": loc_size,
                        })
                    raw_ru = str(sub_r.get("url") or "").strip()
                    if raw_ru:
                        loc["reverse_image_key"] = media_cache.persist_remote_media(raw_ru, kind="image", default_ext=".png", strict=True)
                        loc_usage_recs.append((
                            "image", "location_reverse_anchor", used_img_r.get("model", ""),
                            sub_r.get("usage"), sub_r.get("image_count") or 1, sub_r.get("elapsed_ms") or 0,
                        ))
                        reverse_generated += 1
                except Exception:  # noqa: BLE001
                    pass
            else:
                loc["reverse_image_key"] = "mock/location_%s_reverse.png" % (lid or "01")
                reverse_generated += 1

        # 短写事务（持进程级项目锁防场景/道具并行写 source_meta 丢键）：每张定景图完成后立即原子落库产物与用量
        with _PROJECT_META_LOCK:
            with Session() as s_w:
                p_w = s_w.get(jobs_db.Project, project_id)
                if p_w is not None:
                    sm_w = dict(p_w.source_meta or {})
                    sm_w["locations"] = [dict(x) if isinstance(x, dict) else x for x in locs]
                    p_w.source_meta = sm_w
                    flag_modified(p_w, "source_meta")
                for u_kind, u_act, u_mod, u_usage, u_imgs, u_ms in loc_usage_recs:
                    _record_usage(s_w, u_kind, u_act, u_mod,
                                  project_id=project_id, usage=u_usage,
                                  image_count=u_imgs, elapsed_ms=u_ms)
                s_w.commit()

        _emit_prog({
            "phase": "location_done",
            "idx": loc_seq,
            "total": total_locs,
            "location_id": lid,
            "name": loc_name_str or lid,
            "artifact_url": loc.get("image_key") or "",
        })
    return {"generated": generated, "reverse_generated": reverse_generated, "locations": locs, "real": real_mode}


@router.post("/api/dramas/{project_id}/locations/recheck-qc")
def recheck_location_anchors_qc(project_id: int, body: dict = None):
    """无需重绘定景图，按当前规范刷新所有已有定景母图的 Tier-1 与 S1–S3 VLM 质检缓存（清除旧版误报缓存）。"""
    from film.qc import clip_qc as _cqc_loc, vlm_judge as _vlm_loc
    body = body or {}
    run_vlm = bool(body.get("run_vlm", True))
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        sm = dict(p.source_meta or {})
        locs = [dict(x) for x in (sm.get("locations") or []) if isinstance(x, dict)]
        aspec = _project_aspect_spec(p)
        loc_expected_aspect = "9:16" if aspec["is_vert"] else "16:9"
        text_cfg_loc = _project_model_config(project_id).get("text", {}) if run_vlm else None
        checked = 0
        for loc in locs:
            lp_loc = media_cache.local_media_path(loc.get("image_key") or "")
            if not lp_loc:
                continue
            t1_loc = _cqc_loc.check_keyframe_image(lp_loc, expected_aspect=loc_expected_aspect)
            with sup_call_logger.call_context(project_id=project_id, action="vlm_gate_location_recheck"):
                vlm_loc_res = _vlm_loc.judge_location_anchor(lp_loc, loc, text_cfg=text_cfg_loc) if run_vlm else {"verdict": "not_verified"}
            loc["anchor_qc"] = {"tier1": t1_loc, "vlm": vlm_loc_res}
            checked += 1
        sm["locations"] = locs
        p.source_meta = sm
        flag_modified(p, "source_meta")
        s.commit()
    return {"project_id": project_id, "checked": checked, "locations": locs}


@router.get("/api/dramas/{project_id}/props")
def list_project_props(project_id: int):
    """Wave 1 Gate 1 四资产包：返回项目级核心道具/活体资产（PROP_01..）清单供 M3 前端展示与精修。"""
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        sm = p.source_meta or {}
        return {"project_id": project_id, "props": list(sm.get("props") or [])}


@router.post("/api/dramas/{project_id}/locations/{loc_id}/redraw")
def redraw_single_location_anchor(project_id: int, loc_id: str, body: dict = None):
    """Wave 1 场景定景母图单张重抽：支持修改场景描述并单独重绘指定 LOC_XX（不再被 force:false 锁死）。"""
    body = body or {}
    new_desc = str(body.get("description") or "").strip()
    if new_desc:
        with Session() as s:
            p = s.get(jobs_db.Project, project_id)
            if p is None:
                raise HTTPException(status_code=404, detail="项目不存在")
            sm = dict(p.source_meta or {})
            locs = [dict(x) for x in (sm.get("locations") or []) if isinstance(x, dict)]
            for l_it in locs:
                if str(l_it.get("location_id") or "") == str(loc_id):
                    l_it["description"] = new_desc[:320]
                    l_it.pop("verified_hash", None)
                    break
            sm["locations"] = locs
            p.source_meta = sm
            flag_modified(p, "source_meta")
            s.commit()
    return generate_location_anchors(project_id, {
        "location_ids": [str(loc_id)],
        "force": True,
        "quality_tier": body.get("quality_tier"),
    })


@router.post("/api/dramas/{project_id}/assets/upload-ref")
def upload_asset_reference_image(project_id: int, body: dict):
    """Wave 1 Gate 1 外部精修参考图导入：支持为角色 / 场景 / 道具直接上传本地图片（data:image/...;base64,...）锁定母图资产。"""
    body = body or {}
    asset_type = str(body.get("asset_type") or "").strip().lower()
    asset_id = str(body.get("asset_id") or "").strip()
    data_uri = str(body.get("data_uri") or "").strip()
    if asset_type not in ("character", "location", "prop"):
        raise HTTPException(status_code=422, detail="asset_type 仅支持 character / location / prop")
    if not asset_id:
        raise HTTPException(status_code=422, detail="asset_id 必填")
    if not (data_uri.startswith("data:image/") and ";base64," in data_uri):
        raise HTTPException(status_code=422, detail="请上传有效的图片 data URI（data:image/...;base64,...）")
    if len(data_uri) > 12 * 1024 * 1024:
        raise HTTPException(status_code=422, detail="参考图体积不得超过 8MB")
    saved_url = media_cache.persist_remote_media(data_uri, kind="image", default_ext=".png", strict=True)
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        if asset_type == "character":
            ch = s.get(jobs_db.Character, int(asset_id))
            if ch is None or ch.project_id != project_id:
                raise HTTPException(status_code=404, detail="角色不存在")
            csm = dict(ch.source_meta or {})
            csm["portrait_url"] = saved_url
            ap = dict(csm.get("anchor_pack") or {})
            ap["front_neutral"] = saved_url
            csm["anchor_pack"] = ap
            ch.source_meta = csm
            ch.status = "已定妆"
            flag_modified(ch, "source_meta")
            s.commit()
        elif asset_type == "location":
            sm = dict(p.source_meta or {})
            locs = [dict(x) for x in (sm.get("locations") or []) if isinstance(x, dict)]
            found = False
            for l_it in locs:
                if str(l_it.get("location_id") or "") == asset_id:
                    l_it["image_key"] = saved_url
                    l_it.pop("verified_hash", None)
                    found = True
                    break
            if not found:
                raise HTTPException(status_code=404, detail="场景不存在")
            sm["locations"] = locs
            p.source_meta = sm
            flag_modified(p, "source_meta")
            s.commit()
        else:
            sm = dict(p.source_meta or {})
            props_l = [dict(x) for x in (sm.get("props") or []) if isinstance(x, dict)]
            found = False
            for pr_it in props_l:
                if str(pr_it.get("prop_id") or "") == asset_id:
                    pr_it["image_key"] = saved_url
                    found = True
                    break
            if not found:
                raise HTTPException(status_code=404, detail="道具不存在")
            sm["props"] = props_l
            p.source_meta = sm
            flag_modified(p, "source_meta")
            s.commit()
    return {"ok": True, "asset_type": asset_type, "asset_id": asset_id, "url": saved_url}


@router.post("/api/dramas/{project_id}/characters/{char_id}/costumes")
def upsert_character_costume_variant(project_id: int, char_id: int, body: dict):
    """Wave 2 角色多套服装变体管理（500 集长季换装不换脸：日常装 / 晚宴礼服 / 战损装）。"""
    import re as _re_cv
    body = body or {}
    label = str(body.get("label") or "").strip()[:48]
    costume_desc = str(body.get("costume_desc") or "").strip()[:240]
    if not label or not costume_desc:
        raise HTTPException(status_code=422, detail="label 与 costume_desc 均为必填")
    vid = str(body.get("variant_id") or "").strip()[:32]
    if not vid:
        slug = _re_cv.sub(r"[^a-zA-Z0-9\u4e00-\u9fff]+", "_", label).strip("_")[:18]
        vid = "cv_" + (slug or "v1")
    with Session() as s:
        ch = s.get(jobs_db.Character, char_id)
        if ch is None or ch.project_id != project_id:
            raise HTTPException(status_code=404, detail="角色不存在")
        csm = dict(ch.source_meta or {})
        variants = [dict(x) for x in (csm.get("costume_variants") or []) if isinstance(x, dict)]
        entry = {
            "variant_id": vid,
            "label": label,
            "costume_desc": costume_desc,
            "image_key": str(body.get("image_key") or "").strip(),
            "episodes": str(body.get("episodes") or "").strip()[:64],
        }
        updated = False
        for i, v in enumerate(variants):
            if str(v.get("variant_id") or "") == vid:
                if not entry["image_key"]:
                    entry["image_key"] = str(v.get("image_key") or "")
                variants[i] = entry
                updated = True
                break
        if not updated:
            variants.append(entry)
        csm["costume_variants"] = variants[:12]
        ch.source_meta = csm
        flag_modified(ch, "source_meta")
        s.commit()
    return {"character_id": char_id, "variant": entry, "costume_variants": csm["costume_variants"]}


@router.delete("/api/dramas/{project_id}/characters/{char_id}/costumes/{variant_id}")
def delete_character_costume_variant(project_id: int, char_id: int, variant_id: str):
    """Wave 2 删除指定角色服装变体。"""
    with Session() as s:
        ch = s.get(jobs_db.Character, char_id)
        if ch is None or ch.project_id != project_id:
            raise HTTPException(status_code=404, detail="角色不存在")
        csm = dict(ch.source_meta or {})
        variants = [dict(x) for x in (csm.get("costume_variants") or []) if isinstance(x, dict) and str(x.get("variant_id") or "") != str(variant_id)]
        csm["costume_variants"] = variants
        ch.source_meta = csm
        flag_modified(ch, "source_meta")
        s.commit()
    return {"character_id": char_id, "deleted": variant_id, "costume_variants": variants}


# =====================================================================
# O7 工作室级双层跨项目资产库（Studio Asset Vault，Copy-on-Import 不可变快照）
# =====================================================================

@router.get("/api/studio-vault")
def list_studio_vault(asset_type: str = "", style_key: str = "", q: str = "", limit: int = 80):
    from film.storage import vault as vault_mod
    with Session() as s:
        stmt = select(jobs_db.StudioAsset).order_by(jobs_db.StudioAsset.id.desc())
        if asset_type:
            stmt = stmt.where(jobs_db.StudioAsset.asset_type == str(asset_type).strip().lower())
        if style_key:
            stmt = stmt.where(jobs_db.StudioAsset.style_key == str(style_key).strip())
        rows = s.scalars(stmt.limit(max(1, min(200, int(limit or 80))))).all()
        items = [vault_mod.serialize_vault_asset(r) for r in rows]
        if q:
            ql = str(q).strip().lower()
            items = [x for x in items if ql in (x["name"] + " " + x["asset_key"]).lower()]
    return {"items": items, "total": len(items)}


@router.post("/api/studio-vault")
def promote_studio_vault_asset(body: dict):
    from film.storage import vault as vault_mod
    body = body or {}
    with Session() as s:
        try:
            row = vault_mod.promote_to_vault(
                s,
                asset_type=body.get("asset_type") or "",
                name=body.get("name") or "",
                payload=body.get("payload") if isinstance(body.get("payload"), dict) else {},
                style_key=body.get("style_key") or "",
                qc_passed=bool(body.get("qc_passed")),
                asset_key=body.get("asset_key") or "",
                aesthetic_preset=body.get("aesthetic_preset") or "",
                is_lead_character=bool(body.get("is_lead_character")),
                media_url=body.get("media_url") or "",
                source_project_id=body.get("source_project_id"),
            )
            s.commit()
            return vault_mod.serialize_vault_asset(row)
        except vault_mod.VaultError as e:
            raise HTTPException(status_code=422, detail=str(e))


@router.post("/api/studio-vault/{vault_id}/import/{project_id}")
def import_studio_vault_asset(vault_id: int, project_id: int, body: dict = None):
    from film.storage import vault as vault_mod
    body = body or {}
    with Session() as s:
        try:
            res = vault_mod.import_from_vault(
                s,
                vault_asset_id=vault_id,
                target_project_id=project_id,
                allow_lead_reuse=bool(body.get("allow_lead_reuse")),
                force_style_mismatch=bool(body.get("force_style_mismatch")),
            )
            s.commit()
            return res
        except vault_mod.VaultError as e:
            code = 404 if e.code in ("NOT_FOUND", "PROJECT_NOT_FOUND") else 422
            raise HTTPException(status_code=code, detail=str(e))


@router.delete("/api/studio-vault/{vault_id}")
def delete_studio_vault_asset(vault_id: int):
    """仅删除母库索引条目，绝不 unlink 任何可能仍被项目快照引用的共享磁盘文件。"""
    with Session() as s:
        row = s.get(jobs_db.StudioAsset, vault_id)
        if row is None:
            raise HTTPException(status_code=404, detail="母库资产不存在")
        s.delete(row)
        s.commit()
    return {"deleted": vault_id}

