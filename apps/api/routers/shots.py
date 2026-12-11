"""M4/M5 分镜、AI 导演拆镜、关键帧批量生成、视频/配音/防撞脸重生与手术级口型修复路由。"""
from fastapi import APIRouter
from apps.api.core import *  # noqa: F401,F403
from apps.api.core import (
    _DEFAULT_NEG_PROMPT, _apply_safety_prompt, _delete_shots_cascade,
    _project_aspect_spec, _project_character_anchor_packs, _project_character_maps,
    _project_location_image, _project_location_meta, _project_model_config,
    _project_production_policy, _project_visual_constitution, _record_usage,
    _resolve_project_image_cfg, _resolve_shot_video_cfg, _select_character_anchor_url,
    _shot_has_real_media, _submit_image_with_fallback, resolve_hook,
)

from apps.api.core import _enforce_project_budget_guard, _profiles_raw_map

router = APIRouter()
_SHOT_WRITE_LOCK = threading.Lock()

@router.post("/api/dramas/{project_id}/shots/generate")
def gen_shots(project_id: int, episode: Optional[int] = None, force: bool = False):
    """从库中已有剧本本地派生分镜表（M4，0 模型费用）：默认保护已有真实媒体的分集，级联清理候选。"""
    from film.script import generate as m2gen
    from film.storyboard import make_shotlist, validate_shot
    from film.suppliers import adapter as sup_adapter
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        bibles, _ = _project_character_maps(s, project_id)
        char_names = list(bibles.keys()) or ["主角", "配角"]
        is_short = (p.episode_seconds or 1800) <= 300
        aspect = (p.delivery_spec or {}).get("master") or ("9:16" if is_short else "16:9")
        existing_scripts = {
            int(sc.episode_id or 1): sc for sc in s.scalars(select(jobs_db.Script).where(
                jobs_db.Script.project_id == project_id)).all()
        }
        mock_ad = sup_adapter.MockProvider("text")
        target_eps = [episode] if episode is not None else list(range(1, (p.episodes or 6) + 1))
        written = 0
        skipped_eps = []
        for _ep in target_eps:
            if not force:
                ep_shots = s.scalars(select(jobs_db.Shot).where(
                    jobs_db.Shot.project_id == project_id,
                    jobs_db.Shot.episode_id == _ep)).all()
                if any(_shot_has_real_media(x) for x in ep_shots):
                    skipped_eps.append(_ep)
                    continue
            sc = existing_scripts.get(_ep)
            if sc is not None and sc.scenes:
                ol = {"form": sc.form, "scenes": sc.scenes}
            else:
                ol, _ = m2gen.generate_outline(p.logline, mock_ad, episode=_ep)
            ep_new = make_shotlist(ol, char_names, character_bibles=bibles, art_style=p.style or "", aspect=aspect)
            for sh in ep_new:
                v = validate_shot(sh)
                if v:
                    raise HTTPException(status_code=422, detail=v)
            _delete_shots_cascade(s, project_id, episode_id=_ep)
            for sh in ep_new:
                s.add(jobs_db.Shot(project_id=project_id, episode_id=_ep,
                      **{k: sh[k] for k in
                      ("shot_no","scene_no","size","angle","move","duration","characters","dialogue","prompt","status")},
                      continuity=sh.get("continuity", {})))
                written += 1
        s.commit()
    return {"count": written, "skipped_episodes": skipped_eps}


@router.get("/api/dramas/{project_id}/shots")
def list_shots(project_id: int, episode: int = None):
    from film import pipeline_tiers as pt_mod
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        q = select(jobs_db.Shot).where(jobs_db.Shot.project_id == project_id)
        if episode:
            q = q.where(jobs_db.Shot.episode_id == episode)
        rows = s.scalars(q.order_by(jobs_db.Shot.episode_id, jobs_db.Shot.shot_no)).all()
        by_ep = {}
        for r in rows:
            by_ep.setdefault(int(r.episode_id or 1), []).append(r)
        plan_by_key = {}
        for ep_k, ep_rows in by_ep.items():
            pol_ep = _project_production_policy(p, episode_no=ep_k)
            pl = pt_mod.select_hybrid_video_shots(
                [{"shot_no": x.shot_no, "size": x.size, "angle": x.angle, "move": x.move,
                  "dialogue": x.dialogue or "", "prompt": x.prompt or "", "continuity": x.continuity or {}}
                 for x in ep_rows],
                policy=pol_ep,
            )
            for x in ep_rows:
                rm = "i2v" if x.shot_no in pl["video_shot_nos"] else "animatic_hybrid"
                plan_by_key[(ep_k, x.shot_no)] = (rm, pl["reasons"].get(x.shot_no) or "")
    out = []
    for r in rows:
        ep_k = int(r.episode_id or 1)
        p_mode, p_reason = plan_by_key.get((ep_k, r.shot_no), ("i2v", ""))
        out.append({
            "id": r.id, "episode_id": r.episode_id, "shot_no": r.shot_no, "scene_no": r.scene_no, "size": r.size,
            "angle": r.angle, "move": r.move, "duration": r.duration,
            "characters": r.characters or [], "dialogue": r.dialogue,
            "prompt": r.prompt, "status": r.status, "image_key": r.image_key,
            "planned_render_mode": p_mode, "planned_reason": p_reason,
            "continuity": r.continuity or {},
        })
    return out


@router.put("/api/shots/{shot_id}/render-mode")
def set_shot_render_mode(shot_id: int, body: dict):
    """V4.5 导演单镜混动锁定：一键将某镜置顶升级为「真视频 I2V」、切回「1080P 动态漫」省钱，或恢复自动分配。"""
    pin = str((body or {}).get("pin_render_mode") or "").strip().lower()
    if pin not in ("", "i2v", "animatic_hybrid"):
        raise HTTPException(status_code=422, detail="pin_render_mode 仅支持 i2v / animatic_hybrid / 空串")
    with Session() as s:
        sh = s.get(jobs_db.Shot, shot_id)
        if sh is None:
            raise HTTPException(status_code=404, detail="镜头不存在")
        cont = dict(sh.continuity or {})
        if pin:
            cont["pin_render_mode"] = pin
            cont["render_mode"] = pin
        else:
            cont.pop("pin_render_mode", None)
        sh.continuity = cont
        flag_modified(sh, "continuity")
        s.commit()
    return {"shot_id": shot_id, "pin_render_mode": pin, "render_mode": cont.get("render_mode") or ""}


@router.post("/api/dramas/{project_id}/shots/batch")
def batch_shots(project_id: int, body: dict):
    """批量生成所选镜头关键帧（限定 project_id，支持 Wave 2 Plan-Before-Paint 藏嘴构图联动、跨场 3 路并发、短事务落库与进度回调）。"""
    import threading as _thr_b
    from concurrent.futures import ThreadPoolExecutor as _TPE_b, as_completed as _as_comp_b
    from film import art_bible as _ab_b, pipeline_tiers as pt_mod, preflight_qc as _pqc
    from film.qc import clip_qc as _clip_qc, release_gate as _rg, vlm_judge as _vlm_j
    from film.suppliers import adapter as sup_adapter

    ids = body.get("shot_ids") or []
    req_tier = body.get("quality_tier")
    img_cfg, fb_img_cfg = resolve_hook("_resolve_project_image_cfg", _resolve_project_image_cfg)(project_id, quality_tier=req_tier)
    img_ad = sup_adapter.make_adapter("image", img_cfg)
    real_mode = not isinstance(img_ad, sup_adapter.MockProvider)
    if real_mode:
        _enforce_project_budget_guard(project_id, est_add_cny=max(0.25, len(ids) * 0.28))

    on_progress = body.get("_on_progress") if callable(body.get("_on_progress")) else None
    cancel_check = body.get("_cancel_check") if callable(body.get("_cancel_check")) else None
    _prog_lock = _thr_b.Lock()
    _done_counter = [0]

    def _emit_shot_prog(ev: dict):
        if on_progress is not None:
            with _prog_lock:
                try:
                    on_progress(ev)
                except Exception:  # noqa: BLE001
                    pass

    # Phase 1（短事务只读快照）：一次性读出项目/角色/镜头快照并立即释放 DB 连接，绝不跨外部 HTTP 持有 Session
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        p_sm = dict(p.source_meta or {}) if p else {}
        p_style = (p.style if p else "") or ""
        p_genre = (p.genre if p else "") or ""
        p_title = (p.title if p else "") or ""
        p_logline = (p.logline if p else "") or ""
        eff_tier = pt_mod.normalize_quality_tier(req_tier or p_sm.get("quality_tier") or "")
        tier_spec = pt_mod.get_quality_tier(eff_tier)["spec"]
        prod_pol = pt_mod.resolve_production_policy(eff_tier, overrides=p_sm.get("production_policy"))
        explicit_best_of_n = body.get("best_of_n")
        base_best_of_n = max(1, min(2, int(explicit_best_of_n or tier_spec.get("keyframe_best_of_n") or 1)))
        bibles, portraits = _project_character_maps(s, project_id)
        anchor_packs = _project_character_anchor_packs(s, project_id)
        rows = s.scalars(select(jobs_db.Shot).where(
            jobs_db.Shot.project_id == project_id,
            jobs_db.Shot.id.in_(ids)).order_by(jobs_db.Shot.episode_id, jobs_db.Shot.shot_no)).all()
        aspec = _project_aspect_spec(p, quality_tier=eff_tier)
        p_aspect = aspec["img_aspect"]
        img_size = aspec["img_size"]

        # Wave 2 Plan-Before-Paint：在生图前先跑混动选择器，提前识别 2.5D 动态漫镜头并注入藏嘴构图锁
        ep_ids_set = sorted({int(r.episode_id or 1) for r in rows})
        planned_anim_keys = set()
        planned_i2v_keys = set()
        for ep_i in ep_ids_set:
            ep_all_rows = s.scalars(select(jobs_db.Shot).where(
                jobs_db.Shot.project_id == project_id,
                jobs_db.Shot.episode_id == ep_i,
            ).order_by(jobs_db.Shot.shot_no)).all()
            ep_dicts = [{
                "shot_no": sh.shot_no, "size": sh.size, "angle": sh.angle,
                "dialogue": sh.dialogue, "prompt": sh.prompt, "continuity": dict(sh.continuity or {}),
            } for sh in ep_all_rows]
            hplan = pt_mod.select_hybrid_video_shots(ep_dicts, policy=prod_pol)
            for sno in hplan.get("animatic_shot_nos") or ():
                planned_anim_keys.add((ep_i, int(sno)))
            for sno in hplan.get("video_shot_nos") or ():
                planned_i2v_keys.add((ep_i, int(sno)))

        shot_snaps = []
        pre_prev_refs = {}
        for r_idx, r in enumerate(rows, 1):
            sc_k = (int(r.episode_id or 1), int(r.scene_no or 1))
            if sc_k not in pre_prev_refs:
                prev_row = s.scalars(select(jobs_db.Shot).where(
                    jobs_db.Shot.project_id == project_id,
                    jobs_db.Shot.episode_id == r.episode_id,
                    jobs_db.Shot.scene_no == r.scene_no,
                    jobs_db.Shot.shot_no < r.shot_no,
                ).order_by(jobs_db.Shot.shot_no.desc())).first()
                cand_ref = ""
                if prev_row:
                    pcont = prev_row.continuity or {}
                    cand_ref = pcont.get("extracted_tail_frame") or prev_row.image_key or ""
                pre_prev_refs[sc_k] = cand_ref if media_cache.is_media_url(cand_ref) else ""
            shot_snaps.append({
                "idx": r_idx,
                "id": r.id,
                "episode_id": int(r.episode_id or 1),
                "scene_no": int(r.scene_no or 1),
                "shot_no": int(r.shot_no or 1),
                "size": r.size or "MCU",
                "angle": r.angle or "",
                "characters": list(r.characters or []),
                "dialogue": r.dialogue or "",
                "prompt": r.prompt or "",
                "continuity": dict(r.continuity or {}),
            })

        class _ProjSnap(object):
            def __init__(self, sm):
                self.source_meta = sm
        p_snap = _ProjSnap(p_sm) if p is not None else None

    total_rows = len(shot_snaps)
    if not shot_snaps:
        return {"generated": 0, "failed": [], "real": real_mode}

    if not real_mode:
        with Session() as s:
            for snap in shot_snaps:
                if cancel_check is not None:
                    cancel_check()
                _emit_shot_prog({
                    "phase": "shot_start", "idx": snap["idx"], "total": total_rows,
                    "shot_id": snap["id"], "shot_no": snap["shot_no"], "model": img_cfg.get("model", ""),
                })
                r = s.get(jobs_db.Shot, snap["id"])
                if r is None:
                    continue
                cont_m = dict(r.continuity or {})
                ek = (snap["episode_id"], snap["shot_no"])
                if ek in planned_anim_keys:
                    cont_m["planned_render_mode"] = "animatic_hybrid"
                elif ek in planned_i2v_keys:
                    cont_m["planned_render_mode"] = "i2v"
                r.continuity = cont_m
                flag_modified(r, "continuity")
                r.status = "已生成"
                r.image_key = "mock/shot_%d.png" % snap["shot_no"]
                s.commit()
                _emit_shot_prog({
                    "phase": "shot_done", "idx": snap["idx"], "total": total_rows,
                    "shot_id": snap["id"], "shot_no": snap["shot_no"], "artifact_url": r.image_key or "",
                })
        return {"generated": len(shot_snaps), "failed": [], "real": False}

    enable_vlm_gate = bool(body.get("enable_vlm_gate", tier_spec.get("run_vlm_qc", True)))
    text_cfg_kf = resolve_hook("_project_model_config", _project_model_config)(project_id).get("text", {}) if enable_vlm_gate else None
    portrait_keys = list(portraits.keys())
    ab_kf = _ab_b.resolve_art_bible(
        style_key=str((p_sm.get("visual_constitution") or {}).get("style_key") or p_style),
        genre=p_genre, title=p_title, logline=p_logline,
        explicit_aesthetic=str(p_sm.get("aesthetic_preset") or ""),
    )
    neg_kf = (_DEFAULT_NEG_PROMPT + ", " + ab_kf["negative_prompt"])[:390]
    proj_props = list(p_sm.get("props") or [])
    _proj_am_b = str(p_sm.get("audio_mode") or "").strip().lower()
    is_sqlite_db = str(getattr(engine, "url", "")).startswith("sqlite")
    _db_lock = _thr_b.Lock()

    def _bokeh_crop_loc(loc_u):
        """为特写/中近景裁切 2.2× 放大背景虚化切片（去地面与全身比例锚），防止生图模型强行退回广角全身舞台构图。"""
        lp_src = media_cache.local_media_path(loc_u)
        if not lp_src:
            return loc_u
        try:
            from PIL import Image as _PilImg, ImageFilter as _PilFilt
            import tempfile as _tf_b
            with _PilImg.open(lp_src) as raw_im:
                im = raw_im.convert("RGB")
                iw, ih = im.size
                x0, x1 = int(iw * 0.24), int(iw * 0.78)
                y0, y1 = int(ih * 0.14), int(ih * 0.66)
                crop = im.crop((x0, y0, x1, y1)).resize((iw, ih), _PilImg.LANCZOS)
                crop = crop.filter(_PilFilt.GaussianBlur(radius=3.5))
                with _tf_b.NamedTemporaryFile(suffix=".png", delete=False) as tfp:
                    crop.save(tfp.name, format="PNG")
                    tmp_b = tfp.name
                try:
                    return media_cache.persist_local_media(tmp_b, kind="image", default_ext=".png")
                finally:
                    try:
                        os.unlink(tmp_b)
                    except OSError:
                        pass
        except Exception:  # noqa: BLE001
            return loc_u

    def _run_scene_group(sc_key, group_snaps):
        """同场顺序执行以保证同场视觉接力；跨场最多 3 路并发提速 3×；每镜短事务落库零长锁。"""
        from film import props as _props_b, storyboard_grid as _sg_mod
        sc_generated = 0
        sc_failed = []
        last_frame_url = pre_prev_refs.get(sc_key) or ""
        grid_done_ids = set()

        # O1 Opt-in 4K 2×2 宫格试点通道（默认关闭，仅当显式 enable_2x2_grid=True 且命中原生 4K 非英雄同景别白名单时尝试；
        # 单格质检不通过自动落入下方单镜主链路重绘，绝不推翻已通过格）
        if bool(body.get("enable_2x2_grid", False)) and _sg_mod.is_4k_grid_capable_model(img_cfg.get("model") or ""):
            _g_groups = _sg_mod.select_2x2_grid_groups(group_snaps, model_name=img_cfg.get("model") or "")
            for _gg in _g_groups:
                try:
                    import contextlib as _cl_g, tempfile as _tf_g
                    _g_prompt = _sg_mod.compile_2x2_grid_prompt(_gg, style_clause=ab_kf.get("style_clause") or "")
                    with sup_call_logger.call_context(project_id=project_id, episode_id=_gg[0]["episode_id"], action="shot_batch_2x2_grid"):
                        _g_sub, _g_cfg, _ = resolve_hook("_submit_image_with_fallback", _submit_image_with_fallback)(img_ad, img_cfg, fb_img_cfg, {
                            "prompt": _g_prompt,
                            "negative_prompt": neg_kf,
                            "reference_images": [],
                            "n": 1,
                            "size": "2160*3840" if "9:16" in p_aspect else "3840*2160",
                        })
                    _g_raw = str(_g_sub.get("url") or "").strip()
                    if _g_raw:
                        _g_url = media_cache.persist_remote_media(_g_raw, kind="image", default_ext=".png", strict=True)
                        _g_lp = media_cache.local_media_path(_g_url)
                        if _g_lp:
                            with _tf_g.TemporaryDirectory(prefix="aado_2x2_") as _td_g:
                                _sl_res = _sg_mod.slice_2x2_storyboard_grid(
                                    _g_lp, _td_g, expected_aspect=p_aspect, panel_count=len(_gg),
                                )
                                for _pi in (_sl_res.get("passed_indices") or []):
                                    if _pi < len(_gg):
                                        _p_info = _sl_res["panels"][_pi]
                                        _p_url = media_cache.persist_local_media(_p_info["path"], kind="image", default_ext=".png")
                                        _gs = _gg[_pi]
                                        with (_db_lock if is_sqlite_db else _cl_g.nullcontext()):
                                            with Session() as _sw_g:
                                                _rw_g = _sw_g.get(jobs_db.Shot, _gs["id"])
                                                if _rw_g is not None:
                                                    _cg = dict(_rw_g.continuity or {})
                                                    _cg["grid_2x2_sliced"] = True
                                                    _cg["image_model"] = _g_cfg.get("model", "")
                                                    _rw_g.image_key = _p_url
                                                    _rw_g.status = "已出图"
                                                    _rw_g.continuity = _cg
                                                    flag_modified(_rw_g, "continuity")
                                                    _sw_g.commit()
                                        grid_done_ids.add(_gs["id"])
                                        last_frame_url = _p_url
                                        sc_generated += 1
                except Exception:  # noqa: BLE001
                    pass

        for snap in group_snaps:
            if snap["id"] in grid_done_ids:
                continue
            if cancel_check is not None:
                cancel_check()
            _emit_shot_prog({
                "phase": "shot_start", "idx": snap["idx"], "total": total_rows,
                "shot_id": snap["id"], "shot_no": snap["shot_no"], "model": img_cfg.get("model", ""),
            })
            cont = dict(snap["continuity"] or {})
            ek = (snap["episode_id"], snap["shot_no"])
            is_planned_anim = (ek in planned_anim_keys) or (str(cont.get("render_mode") or "") == "animatic_hybrid")
            cont["planned_render_mode"] = "animatic_hybrid" if is_planned_anim else "i2v"

            shot_side = str(cont.get("screen_side") or "").strip().lower()
            loc_meta = _project_location_meta(p_snap, cont.get("location_id") or "", cont.get("location") or "") if p_snap else None
            loc_img = _project_location_image(
                p_snap, cont.get("location_id") or "", cont.get("location") or "", screen_side=shot_side,
            ) if p_snap else ""
            speaker_nm = str(cont.get("speaker") or "").strip()
            raw_chars = list(snap["characters"] or [])
            if speaker_nm and speaker_nm in raw_chars:
                raw_chars = [speaker_nm] + [x for x in raw_chars if x != speaker_nm]
            elif speaker_nm and not (bool(cont.get("is_lcut_reaction")) and bool(cont.get("mouth_closed_listener"))):
                raw_chars = [speaker_nm] + raw_chars
            sh_size_u = str(snap["size"] or "MCU").upper()
            char_pairs = []
            seen_pu = set()
            sh_angle_s = str(cont.get("angle") or snap.get("angle") or "").strip()
            ots_fg_nm = str(cont.get("ots_fg") or "").strip()
            sh_costume_id = str(cont.get("costume_state_id") or "").strip()
            for cn in raw_chars:
                m_cn = _pqc._match_char_name(cn, portrait_keys) if cn else ""
                eff_cn = cn if cn in portraits or cn in anchor_packs else (m_cn or cn)
                pu = _select_character_anchor_url(
                    eff_cn, sh_size_u, portraits, anchor_packs,
                    angle=sh_angle_s,
                    is_ots_fg=bool(ots_fg_nm and (cn == ots_fg_nm or eff_cn == ots_fg_nm)),
                    costume_state_id=sh_costume_id,
                )
                if pu and pu not in seen_pu:
                    seen_pu.add(pu)
                    char_pairs.append((cn, pu))

            ordered_raw_refs = []
            bind_clauses = []
            char_slot_map = {}
            sh_size_lbl = {"WS": "全景", "LS": "远景", "MLS": "中远景", "MS": "中景", "MCU": "中近景", "CU": "特写", "ECU": "大特写"}.get(sh_size_u, sh_size_u)
            is_closeup = sh_size_u in ("CU", "ECU", "MCU") and bool(char_pairs)
            loc_desc_parts = []
            if isinstance(loc_meta, dict):
                if loc_meta.get("name"):
                    loc_desc_parts.append("场景「%s」" % str(loc_meta["name"])[:24])
                tod_w = "/".join(x for x in (str(loc_meta.get("time_of_day") or "").strip(), str(loc_meta.get("weather") or "").strip()) if x)
                if tod_w:
                    loc_desc_parts.append("时段天气%s" % tod_w)
                if loc_meta.get("visual_anchor"):
                    loc_desc_parts.append("核心空间特征：%s" % str(loc_meta["visual_anchor"])[:40])
            loc_desc = "、".join(loc_desc_parts) or "同一固定场景环境与时段光线"

            slot_labels = ["人物A", "人物B", "人物C"]
            bound_chars = char_pairs[:2] if sh_size_u in ("CU", "ECU") else char_pairs[:3]
            if is_closeup:
                for c_idx, (cn, pu) in enumerate(bound_chars):
                    ordered_raw_refs.append(pu)
                    idx_ref = len(ordered_raw_refs)
                    slot_lbl = slot_labels[c_idx] if c_idx < len(slot_labels) else ("人物%d" % (c_idx + 1))
                    char_slot_map[cn] = "图%d%s" % (idx_ref, slot_lbl)
                    bind_clauses.append("图%d为%s唯一外貌发型与服装参考" % (idx_ref, slot_lbl))
                if loc_img:
                    bg_ref = _bokeh_crop_loc(loc_img)
                    ordered_raw_refs.append(bg_ref)
                    idx_bg = len(ordered_raw_refs)
                    if sh_size_u in ("CU", "ECU"):
                        bind_clauses.append(
                            "严格按「%s」大特写构图：主角头部与肩部占画面60%%以上，浅景深虚化背景，严禁拍成全身远景或露出脚部地面；图%d仅作%s的光影色温与虚化背景参考"
                            % (sh_size_lbl, idx_bg, loc_desc)
                        )
                    else:
                        bind_clauses.append(
                            "严格按「%s」胸上/腰上中近景构图（可带自然侧身或过肩正反打角度），浅景深虚化背景，严禁退回全身全景拍脚部和草地；图%d仅作%s的光影色温与环境参考"
                            % (sh_size_lbl, idx_bg, loc_desc)
                        )
            else:
                if loc_img:
                    ordered_raw_refs.append(loc_img)
                    bind_clauses.append(
                        "图1为固定空镜场景设定图，严格继承图1的%s、空间尺度、陈设道具与色温，严禁改变场景结构或时段天色；按本镜「%s」与剧情动作自然调度人物姿态" % (loc_desc, sh_size_lbl)
                    )
                for c_idx, (cn, pu) in enumerate(bound_chars):
                    ordered_raw_refs.append(pu)
                    idx_ref = len(ordered_raw_refs)
                    slot_lbl = slot_labels[c_idx] if c_idx < len(slot_labels) else ("人物%d" % (c_idx + 1))
                    char_slot_map[cn] = "图%d%s" % (idx_ref, slot_lbl)
                    bind_clauses.append("图%d为%s唯一外貌发型与服装参考" % (idx_ref, slot_lbl))

            if last_frame_url and last_frame_url not in ordered_raw_refs and len(ordered_raw_refs) < 4:
                if not loc_img:
                    ordered_raw_refs.insert(0, last_frame_url)
                    bind_clauses.insert(0, "图1为同场上一镜环境背景参考，保持空间与光线连续")
                else:
                    ordered_raw_refs.append(last_frame_url)
                    bind_clauses.append("图%d为同场上一镜画面接力参考，严格延续服装褶皱、持握道具与光影状态" % len(ordered_raw_refs))

            # Wave 2 Plan-Before-Paint 藏嘴构图锁（混动静态动态漫 + 对白 → 过肩/听者/手部局部，杜绝静态闭嘴腹语感）
            mouth_hint = pt_mod.build_hybrid_composition_hint(snap, is_animatic=is_planned_anim)
            if mouth_hint:
                bind_clauses.append(mouth_hint)
                cont["mouth_hidden_planned"] = True

            if bound_chars:
                bind_clauses.append("画面严格仅含本镜指定的 %d 位人物，每人仅出现一次，严禁克隆分身或凭空新增背景路人" % len(bound_chars))
            elif not snap["characters"]:
                bind_clauses.append("本镜为空镜或静物镜，画面严禁凭空出现多余人物")

            shot_probe_txt = " ".join([str(snap["prompt"] or ""), str(snap["dialogue"] or ""), str(cont.get("physical_beat") or "")])
            matched_props = _props_b.match_shot_props(shot_probe_txt, proj_props)
            is_kinetic = _props_b.is_kinetic_action_shot(
                prompt=snap["prompt"] or "", dialogue=snap["dialogue"] or "",
                physical_beat=str(cont.get("physical_beat") or ""), matched_props=matched_props,
            )
            bound_prop_imgs = []
            for mp in matched_props[:1]:
                p_img = str(mp.get("image_key") or "").strip()
                if p_img and media_cache.is_media_url(p_img):
                    if len(ordered_raw_refs) >= 4:
                        ordered_raw_refs = ordered_raw_refs[:3]
                    ordered_raw_refs.append(p_img)
                    bound_prop_imgs.append(p_img)
                    p_idx = len(ordered_raw_refs)
                    bind_clauses.append(
                        "图%d为核心主体「%s」的唯一花色、形态与体型比例参考（%s），跨镜严禁缩小或更换物种颜色"
                        % (p_idx, str(mp.get("name") or ""), str(mp.get("scale_anchor") or "")[:44])
                    )
                if mp.get("kinetic_cue"):
                    bind_clauses.append(str(mp["kinetic_cue"])[:68])
            bind_clauses.append("画风与颜值锁定：%s" % ab_kf["style_clause"][:64])

            is_hero_or_dlg_closeup = (
                (snap["shot_no"] in (1, 2))
                or bool(cont.get("is_hook"))
                or bool(cont.get("is_cliffhanger"))
                or (sh_size_u in ("CU", "ECU", "MCU") and bool(str(snap["dialogue"] or "").strip()))
            )
            shot_best_of_n = (
                base_best_of_n
                if (explicit_best_of_n is not None or is_hero_or_dlg_closeup)
                else 1
            )

            refs = [media_cache.resolve_for_provider(u) for u in ordered_raw_refs[:4]]
            try:
                local_loc_anchor = media_cache.local_media_path(loc_img) if loc_img else None
                local_prop_anchor = media_cache.local_media_path(bound_prop_imgs[0]) if bound_prop_imgs else ""
                local_portraits = [
                    (cn, media_cache.local_media_path(pu))
                    for cn, pu in bound_chars[:2]
                    if media_cache.local_media_path(pu)
                ]
                base_safe = _apply_safety_prompt(
                    snap["prompt"] or ("镜头 %d" % snap["shot_no"]),
                    characters=snap["characters"],
                    character_bibles=bibles,
                    compact_slots=char_slot_map,
                    aesthetic_preset_key=ab_kf["aesthetic_key"],
                )
                bind_header = safety_mod.scrub_ip_names(
                    "；".join(bind_clauses),
                    characters=snap["characters"],
                    character_bibles=bibles,
                    compact_slots=char_slot_map,
                    aesthetic_preset_key=ab_kf["aesthetic_key"],
                ) if bind_clauses else ""
                safe_prompt = ("【多图参考强锁定：%s。】%s" % (bind_header, base_safe)) if bind_header else base_safe
                cur_prompt = safe_prompt
                url = ""
                vlm_final_failed = False
                vlm_fail_reasons = []

                def _short_commit(fn):
                    if is_sqlite_db:
                        with _db_lock:
                            with Session() as sw:
                                fn(sw)
                                sw.commit()
                    else:
                        with Session() as sw:
                            fn(sw)
                            sw.commit()

                cur_refs = list(refs)
                _batch_style_lock = str((p_sm.get("visual_constitution") or {}).get("style_key") or p_style or "").strip()
                for _kf_att in range(2):
                    if _kf_att > 0:
                        _emit_shot_prog({
                            "phase": "shot_vlm_retry", "idx": snap["idx"], "total": total_rows,
                            "shot_id": snap["id"], "shot_no": snap["shot_no"],
                            "message": "镜 %d 触发视觉审片返工重绘（第 2 次）…" % snap["shot_no"],
                        })
                    req_n = shot_best_of_n if _kf_att == 0 else 1
                    with sup_call_logger.call_context(project_id=project_id, episode_id=snap["episode_id"], shot_id=snap["id"], action="shot_batch", label="镜 %d 关键帧" % snap["shot_no"]):
                        sub, used_img_cfg, fb_img_reason = resolve_hook("_submit_image_with_fallback", _submit_image_with_fallback)(img_ad, img_cfg, fb_img_cfg, {
                            "prompt": cur_prompt,
                            "negative_prompt": neg_kf,
                            "reference_images": cur_refs,
                            "n": req_n,
                            "size": img_size,
                            "style_lock": _batch_style_lock,
                            "is_animatic": bool(is_planned_anim),
                        })
                    if fb_img_reason:
                        cont["image_fallback_reason"] = fb_img_reason
                    cont["image_model"] = used_img_cfg.get("model", "")
                    raw_urls = [str(u).strip() for u in (sub.get("urls") or ([sub.get("url")] if sub.get("url") else [])) if str(u or "").strip()]
                    if not raw_urls:
                        raise RuntimeError("供应商返回空图片 URL")
                    persisted_urls = [media_cache.persist_remote_media(ru, kind="image", default_ext=".png", strict=True) for ru in raw_urls]

                    shot_meta_vlm = {
                        "size": snap["size"],
                        "characters": snap["characters"],
                        "time_of_day": (loc_meta or {}).get("time_of_day") if isinstance(loc_meta, dict) else "日",
                        "action": str(cont.get("visual_action") or snap["prompt"] or "")[:120],
                    }
                    pairwise_vlm_res = None
                    scored_kf = None
                    best_i = 0
                    if len(persisted_urls) >= 2:
                        cand_local_paths = [media_cache.local_media_path(pu_c) for pu_c in persisted_urls]
                        if enable_vlm_gate and text_cfg_kf and all(cand_local_paths[:2]):
                            with sup_call_logger.call_context(project_id=project_id, episode_id=snap["episode_id"], shot_id=snap["id"], action="vlm_gate_pairwise"):
                                pairwise_vlm_res = _vlm_j.judge_keyframe_pairwise(
                                    cand_local_paths[:2],
                                    loc_img_path=local_loc_anchor or "",
                                    portrait_paths=local_portraits,
                                    prop_img_path=local_prop_anchor or "",
                                    shot_meta=shot_meta_vlm,
                                    text_cfg=text_cfg_kf,
                                )
                        if pairwise_vlm_res and pairwise_vlm_res.get("verified"):
                            best_i = int(pairwise_vlm_res.get("winner_idx") or 0)
                            pw_scores = pairwise_vlm_res.get("scores") or [None, None]
                            scored_kf = [
                                (pu_c, (float(pw_scores[ki]) if ki < len(pw_scores) and pw_scores[ki] is not None else None))
                                for ki, pu_c in enumerate(persisted_urls)
                            ]
                            cont["best_selector"] = "pairwise_vlm"
                        else:
                            scored_kf = []
                            for pu_c in persisted_urls:
                                lp_c = media_cache.local_media_path(pu_c)
                                sc_c = _clip_qc.score_keyframe_candidate(lp_c, expected_aspect=p_aspect) if lp_c else None
                                scored_kf.append((pu_c, sc_c))
                            best_s = -1.0
                            for ki, (_pu_c, sc_c) in enumerate(scored_kf):
                                if sc_c is not None and float(sc_c) > best_s:
                                    best_s = float(sc_c)
                                    best_i = ki
                            cont["best_selector"] = "cv_fallback"
                        url = scored_kf[best_i][0]
                        cont["best_of_n"] = len(persisted_urls)
                        cont["best_candidate_idx"] = best_i + 1
                    else:
                        url = persisted_urls[0]

                    def _save_attempt(sw):
                        _record_usage(sw, "image", "shot_batch", used_img_cfg.get("model", ""),
                                      project_id=project_id, episode_id=snap["episode_id"],
                                      usage=sub.get("usage"), image_count=sub.get("image_count") or len(persisted_urls),
                                      elapsed_ms=sub.get("elapsed_ms") or 0)
                        if pairwise_vlm_res and pairwise_vlm_res.get("usage") and text_cfg_kf:
                            _record_usage(sw, "text", "vlm_gate_pairwise", text_cfg_kf.get("model", ""),
                                          project_id=project_id, episode_id=snap["episode_id"],
                                          usage=pairwise_vlm_res.get("usage"))
                        if scored_kf is not None:
                            sw.query(jobs_db.Candidate).filter(jobs_db.Candidate.shot_id == snap["id"]).delete()
                            for ki, (pu_c, sc_c) in enumerate(scored_kf, 1):
                                sw.add(jobs_db.Candidate(shot_id=snap["id"], idx=ki, image_key=pu_c, score=sc_c, selected=(ki - 1 == best_i)))
                    _short_commit(_save_attempt)

                    local_kf = media_cache.local_media_path(url)
                    if not local_kf:
                        break
                    kf_qc = _clip_qc.check_keyframe_image(local_kf, expected_aspect=p_aspect)
                    cont["keyframe_qc"] = kf_qc
                    if kf_qc.get("verdict") == "fail":
                        if _kf_att == 0:
                            cur_prompt = safe_prompt + "。修正要求：严禁黑屏、纯色或画幅异常，保持主体清晰饱满。"
                            continue
                        def _mark_t1_fail(sw):
                            rw = sw.get(jobs_db.Shot, snap["id"])
                            if rw is not None:
                                rw.continuity = dict(cont)
                                rw.status = "质检拦截"
                                flag_modified(rw, "continuity")
                        _short_commit(_mark_t1_fail)
                        raise RuntimeError("关键帧 Tier-1 QC 拦截：%s" % "；".join(kf_qc.get("reasons") or []))

                    retry_hints = []
                    if local_loc_anchor and not bool(cont.get("is_flashback")):
                        cd_qc = _rg.check_frame_color_against_anchor(local_kf, local_loc_anchor)
                        cont["color_drift_qc"] = cd_qc
                        if cd_qc.get("verdict") == "fail":
                            retry_hints.append("严格锁定图1同一时段与光色色温，严禁跳成夕阳或改变明暗")
                    vlm_qc = None
                    if pairwise_vlm_res and pairwise_vlm_res.get("verified"):
                        vlm_qc = pairwise_vlm_res
                        cont["keyframe_vlm_qc"] = vlm_qc
                    elif enable_vlm_gate and text_cfg_kf and not (retry_hints and _kf_att == 0):
                        with sup_call_logger.call_context(project_id=project_id, episode_id=snap["episode_id"], shot_id=snap["id"], action="vlm_gate_keyframe"):
                            vlm_qc = _vlm_j.judge_keyframe_continuity(
                                local_kf,
                                loc_img_path=local_loc_anchor or "",
                                portrait_paths=local_portraits,
                                prop_img_path=local_prop_anchor or "",
                                shot_meta=shot_meta_vlm,
                                text_cfg=text_cfg_kf,
                            )
                        cont["keyframe_vlm_qc"] = vlm_qc
                        if vlm_qc.get("usage"):
                            _short_commit(lambda sw: _record_usage(
                                sw, "text", "vlm_gate_keyframe", text_cfg_kf.get("model", ""),
                                project_id=project_id, episode_id=snap["episode_id"],
                                usage=vlm_qc.get("usage"),
                            ))
                    if vlm_qc and vlm_qc.get("verdict") == "fail":
                        hint = vlm_qc.get("rewrite_hint") or ("；".join(vlm_qc.get("reasons") or []))
                        if hint:
                            retry_hints.append(hint[:140])
                        if _kf_att >= 1:
                            vlm_final_failed = True
                            vlm_fail_reasons = list(vlm_qc.get("reasons") or ["VLM 审片二次返工仍不通过"])
                    if retry_hints and _kf_att == 0:
                        # O2 外科手术式局部修补：仅当 VLM 判定纯局部瑕疵且无色温漂移时，以当前候选图为母图定点修补，严禁整图重抽换脸！
                        _has_cd_fail = bool((cont.get("color_drift_qc") or {}).get("verdict") == "fail")
                        _vlm_fm = _vlm_j.classify_vlm_fix_mode(
                            (vlm_qc or {}).get("defects") or [],
                            str((vlm_qc or {}).get("fix_mode") or ""),
                            has_color_drift=_has_cd_fail,
                        ) if (vlm_qc and vlm_qc.get("verdict") == "fail") else "structural_reroll"
                        if _vlm_fm == "local_patch" and url and media_cache.is_media_url(url):
                            cont["pre_edit_image_key"] = url
                            cont["surgical_patch_attempted"] = True
                            cont["edit_depth"] = 1
                            _u_res = media_cache.resolve_for_provider(url)
                            cur_refs = [_u_res] + [r for r in refs[:2] if r != _u_res]
                            cur_prompt = (
                                "外科手术式局部微调：严格锁定图1现有构图、人物五官、服装、场景布局与光色色温不变，仅定点修正以下局部瑕疵："
                                + "；".join(retry_hints)
                            )
                        else:
                            cur_refs = list(refs)
                            cur_prompt = safe_prompt + "。视觉审片返工修正：" + "；".join(retry_hints)
                        continue
                    break

                if vlm_final_failed:
                    cont["keyframe_blocked_reasons"] = vlm_fail_reasons
                    def _mark_vlm_fail(sw):
                        rw = sw.get(jobs_db.Shot, snap["id"])
                        if rw is not None:
                            rw.continuity = dict(cont)
                            rw.image_key = url
                            rw.status = "质检拦截"
                            flag_modified(rw, "continuity")
                    _short_commit(_mark_vlm_fail)
                    raise RuntimeError("关键帧 VLM 连续 2 次审片拦截：%s" % "；".join(vlm_fail_reasons[:3]))

                cont["is_kinetic"] = bool(is_kinetic)
                cont["matched_props"] = [mp.get("prop_id") for mp in matched_props if mp.get("prop_id")]
                _need_last_frame = (
                    is_kinetic and url and (not is_planned_anim)
                    and (not (snap["dialogue"] or "").strip() or _proj_am_b in ("", "first_frame_native", "first_frame_tts"))
                    and bool(body.get("enable_kinetic_last_frame", True))
                )
                lf_usage_pack = None
                if _need_last_frame:
                    try:
                        lf_refs = [media_cache.resolve_for_provider(url)]
                        for _bp_u in bound_prop_imgs[:1]:
                            lf_refs.append(media_cache.resolve_for_provider(_bp_u))
                        lf_prompt = _props_b.compile_kinetic_end_frame_prompt(base_safe, matched_props=matched_props)
                        with sup_call_logger.call_context(project_id=project_id, episode_id=snap["episode_id"], shot_id=snap["id"], action="shot_kinetic_last_frame"):
                            lf_sub, lf_used_cfg, _lf_fb = resolve_hook("_submit_image_with_fallback", _submit_image_with_fallback)(img_ad, img_cfg, fb_img_cfg, {
                                "prompt": lf_prompt,
                                "negative_prompt": neg_kf,
                                "reference_images": lf_refs,
                                "n": 1,
                                "size": img_size,
                            })
                        lf_raw = str(lf_sub.get("url") or "").strip()
                        if lf_raw:
                            lf_url = media_cache.persist_remote_media(lf_raw, kind="image", default_ext=".png", strict=True)
                            cont["last_frame_key"] = lf_url
                            lf_usage_pack = (lf_used_cfg.get("model", ""), lf_sub)
                    except Exception:  # noqa: BLE001
                        pass

                def _save_final(sw):
                    if lf_usage_pack is not None:
                        _lf_m, _lf_s = lf_usage_pack
                        _record_usage(sw, "image", "shot_kinetic_last_frame", _lf_m,
                                      project_id=project_id, episode_id=snap["episode_id"],
                                      usage=_lf_s.get("usage"), image_count=_lf_s.get("image_count") or 1,
                                      elapsed_ms=_lf_s.get("elapsed_ms") or 0)
                    rw = sw.get(jobs_db.Shot, snap["id"])
                    if rw is not None:
                        prev_c = dict(rw.continuity or {})
                        merged_c = dict(prev_c)
                        merged_c.update(cont)
                        # 保护并发配音线程已写入的 voice_* 键，杜绝关键帧/配音并行流水线互相覆盖 continuity
                        for _vk in ("voice_url", "voice_key", "voice_duration_sec", "voice_pitch_ratio", "voice_emotion", "voice_words", "voice_text"):
                            if prev_c.get(_vk) and not cont.get(_vk):
                                merged_c[_vk] = prev_c[_vk]
                        rw.continuity = merged_c
                        flag_modified(rw, "continuity")
                        rw.image_key = url
                        rw.status = "已生成"
                with _SHOT_WRITE_LOCK:
                    _short_commit(_save_final)
                if media_cache.is_media_url(url):
                    last_frame_url = url
                sc_generated += 1
                with _prog_lock:
                    _done_counter[0] += 1
                    cur_done = _done_counter[0]
                _emit_shot_prog({
                    "phase": "shot_done", "idx": cur_done, "total": total_rows,
                    "shot_id": snap["id"], "shot_no": snap["shot_no"], "artifact_url": url or "",
                })
            except Exception as e:  # noqa: BLE001
                _emit_shot_prog({
                    "phase": "shot_failed", "idx": snap["idx"], "total": total_rows,
                    "shot_id": snap["id"], "shot_no": snap["shot_no"], "error": str(e)[:200],
                })
                sc_failed.append({"shot_id": snap["id"], "shot_no": snap["shot_no"], "error": str(e)[:200]})
        return sc_generated, sc_failed

    scene_groups = {}
    for snap in shot_snaps:
        sk = (snap["episode_id"], snap["scene_no"])
        scene_groups.setdefault(sk, []).append(snap)

    generated = 0
    failed = []
    max_workers = max(1, min(3, int(body.get("max_workers") or 3), len(scene_groups)))
    if max_workers == 1 or len(scene_groups) <= 1:
        for sk, grp in scene_groups.items():
            g, fl = _run_scene_group(sk, grp)
            generated += g
            failed.extend(fl)
    else:
        import contextvars as _cv_b
        with _TPE_b(max_workers=max_workers) as pool:
            futs = [pool.submit(_cv_b.copy_context().run, _run_scene_group, sk, grp) for sk, grp in scene_groups.items()]
            for fut in _as_comp_b(futs):
                g, fl = fut.result()
                generated += g
                failed.extend(fl)

    if len(shot_snaps) == 1 and failed:
        raise HTTPException(status_code=502, detail="镜头 %d 生图失败：%s" % (failed[0]["shot_no"], failed[0]["error"]))
    return {"generated": generated, "failed": failed, "real": real_mode, "concurrency": max_workers}


@router.put("/api/shots/{shot_id}")
def update_shot(shot_id: int, body: dict):
    """导演单镜编辑：修改提示词、台词、景别、角度、运镜、时长并校验契约。"""
    from film.storyboard import validate_shot
    with Session() as s:
        sh = s.get(jobs_db.Shot, shot_id)
        if sh is None:
            raise HTTPException(status_code=404, detail="镜头不存在")
        for k in ("prompt", "dialogue", "size", "angle", "move"):
            if k in body and body[k] is not None:
                setattr(sh, k, str(body[k]).strip())
        if "duration" in body and body["duration"] is not None:
            try:
                sh.duration = int(body["duration"])
            except Exception:
                raise HTTPException(status_code=422, detail="时长必须为正整数")
        v = validate_shot({"size": sh.size, "angle": sh.angle, "move": sh.move, "duration": sh.duration})
        if v:
            raise HTTPException(status_code=422, detail="；".join(v))
        s.commit()
        return {"id": sh.id, "shot_no": sh.shot_no, "size": sh.size, "angle": sh.angle,
                "move": sh.move, "duration": sh.duration, "dialogue": sh.dialogue, "prompt": sh.prompt}


def _resolve_public_audio_url(cont):
    """获取可被 Wan 2.5/2.6 音频驱动访问的公网音频 URL（优先公网基址 + 本地持久化音频，其次上游 OSS URL）。"""
    pub_base = (os.environ.get("AADO_PUBLIC_BASE_URL") or os.environ.get("PUBLIC_BASE_URL") or "").strip().rstrip("/")
    vurl = str((cont or {}).get("voice_url") or "").strip()
    if pub_base and vurl.startswith("/media/"):
        return pub_base + vurl
    src = str((cont or {}).get("source_voice_url") or "").strip()
    if src.startswith(("http://", "https://")):
        return src
    if vurl.startswith(("http://", "https://")):
        return vurl
    return ""


def _synthesize_shot_voice_in_session(s, sh, body=None):
    """在当前 DB 会话内为镜头生成带情绪演戏控制的 TTS 配音（清洗舞台指令、兼容 URL/字节双格式、统一去头尾静音）。"""
    from film import acting as acting_mod, preflight_qc as _pqc
    from film.suppliers import adapter as sup_adapter
    body = body or {}
    raw_text = (body.get("text") or sh.dialogue or "").strip()
    if not raw_text:
        return None, False
    tts_text, sub_text, extra_cues = acting_mod.normalize_tts_text(raw_text)
    if not tts_text:
        return None, False
    sh.dialogue = sub_text or raw_text
    tts_cfg = resolve_hook("_project_model_config", _project_model_config)(sh.project_id).get("tts", {})
    tts_ad = sup_adapter.make_adapter("tts", tts_cfg)
    real_mode = not isinstance(tts_ad, sup_adapter.MockProvider)
    voice = (body.get("voice") or "").strip()
    cont = dict(sh.continuity or {})
    speaker_name = str(cont.get("speaker") or "").strip()
    lookup_names = ([speaker_name] if speaker_name else []) + list(sh.characters or [])
    char_persona = ""
    if lookup_names:
        all_chars = s.scalars(select(jobs_db.Character).where(
            jobs_db.Character.project_id == sh.project_id)).all()
        by_cname = {c.name: c for c in all_chars if c.name}
        ckeys = list(by_cname.keys())
        for cand_name in lookup_names:
            c_row = by_cname.get(cand_name)
            if c_row is None and cand_name:
                m_nm = _pqc._match_char_name(cand_name, ckeys)
                if m_nm:
                    c_row = by_cname.get(m_nm)
            if c_row is not None:
                if not voice and c_row.voice_key and c_row.voice_key != "v1":
                    voice = c_row.voice_key
                bib = ((c_row.source_meta or {}).get("bible") or {})
                per = bib.get("persona") or {}
                parts = [str(per.get("archetype") or bib.get("archetype") or "").strip(),
                         str(per.get("speech_style") or bib.get("speech_style") or "").strip()]
                char_persona = "、".join([x for x in parts if x])[:36]
                if voice:
                    break
    merged_delivery = "，".join(x for x in (
        str(body.get("vocal_delivery") or cont.get("vocal_delivery") or "").strip(),
        extra_cues,
    ) if x)
    acting_spec = acting_mod.resolve_vocal_acting(
        emotion=str(body.get("emotion") or cont.get("emotion") or ""),
        dialogue=tts_text,
        vocal_delivery=merged_delivery,
        char_persona=char_persona,
        voice_key=voice,
    )
    if real_mode:
        with sup_call_logger.call_context(project_id=sh.project_id, episode_id=sh.episode_id, shot_id=sh.id, action="shot_voice"):
            sub = tts_ad.submit({
                "prompt": tts_text,
                "voice": voice or "longanlufeng",
                "instruction": acting_spec["instruction"],
                "rate": acting_spec["rate"],
            })
        raw_voice_url = str(sub.get("url") or "").strip()
        audio_bytes = sub.get("audio_bytes")
        cont["source_voice_url"] = raw_voice_url
        if audio_bytes:
            import tempfile as _tf_ab
            with _tf_ab.TemporaryDirectory(prefix="aado_ttsb_") as _td_ab:
                raw_mp3 = os.path.join(_td_ab, "shot_%d_raw.mp3" % sh.shot_no)
                with open(raw_mp3, "wb") as _fp_ab:
                    _fp_ab.write(audio_bytes)
                persisted_voice_url = media_cache.persist_local_media(raw_mp3, kind="audio", default_ext=".mp3")
        else:
            persisted_voice_url = media_cache.persist_remote_media(
                raw_voice_url, kind="audio", default_ext=".mp3", strict=True
            )
        # 统一做前导静音修剪 + 必要时的童声/声道保速微变调（彻底消除起音滞后与童声老气问题）
        pitch_ratio = acting_mod.get_voice_pitch_ratio(voice or "longanlufeng", tts_cfg.get("model", ""))
        pitch_applied = False
        local_v_in = media_cache.local_media_path(persisted_voice_url)
        if local_v_in:
            import tempfile as _tf_vp
            with _tf_vp.TemporaryDirectory(prefix="aado_vpitch_") as _td_vp:
                shifted_mp3 = os.path.join(_td_vp, "shot_%d_proc.mp3" % sh.shot_no)
                if acting_mod.apply_vocal_timbre_shift(local_v_in, shifted_mp3, pitch_ratio=pitch_ratio, trim_silence=True):
                    if os.path.exists(shifted_mp3) and os.path.getsize(shifted_mp3) > 256:
                        persisted_voice_url = media_cache.persist_local_media(
                            shifted_mp3, kind="audio", default_ext=".mp3")
                        pitch_applied = abs(pitch_ratio - 1.0) >= 0.025
        cont["voice_url"] = persisted_voice_url
        cont["voice_status"] = "已完成"
        cont["voice_key"] = voice or "longanlufeng"
        cont["voice_actual_key"] = sub.get("actual_voice") or cont["voice_key"]
        cont["voice_pitch_ratio"] = round(pitch_ratio, 3)
        cont["voice_pitch_applied"] = pitch_applied
        cont["acting_applied"] = bool(sub.get("acting_applied", True))
        cont["tts_fallback_reason"] = sub.get("fallback_reason") or ""
        cont["acting_instruction"] = acting_spec["instruction"]
        cont["acting_rate"] = acting_spec["rate"]
        _record_usage(s, "tts", "shot_voice", tts_cfg.get("model", ""),
                      project_id=sh.project_id, episode_id=sh.episode_id,
                      usage=sub.get("usage"), audio_chars=sub.get("audio_chars") or len(tts_text),
                      elapsed_ms=sub.get("elapsed_ms") or 0)
    else:
        pitch_ratio = acting_mod.get_voice_pitch_ratio(voice or "longanlufeng", tts_cfg.get("model", ""))
        cont["voice_url"] = "mock/shot_%d_voice.mp3" % sh.shot_no
        cont["voice_status"] = "已完成"
        cont["voice_key"] = voice or "longanlufeng"
        cont["voice_actual_key"] = cont["voice_key"]
        cont["voice_pitch_ratio"] = round(pitch_ratio, 3)
        cont["voice_pitch_applied"] = False
        cont["acting_applied"] = True
        cont["tts_fallback_reason"] = ""
        cont["acting_instruction"] = acting_spec["instruction"]
        cont["acting_rate"] = acting_spec["rate"]
    sh.continuity = dict(cont)
    flag_modified(sh, "continuity")
    return dict(cont), real_mode


@router.post("/api/shots/{shot_id}/video")
def gen_shot_video(shot_id: int, body: dict = None):
    """导演单镜音频驱动图生视频（Audio-First）：有台词镜先出情感配音，再传入 Wan 3.0 reference_audio 与演戏指令实现口型表演合一。"""
    from film import acting as acting_mod
    from film.suppliers import adapter as sup_adapter
    body = body or {}
    with Session() as s:
        sh = s.get(jobs_db.Shot, shot_id)
        if sh is None:
            raise HTTPException(status_code=404, detail="镜头不存在")
        cont = dict(sh.continuity or {})
        # 防重复扣费护栏：已在云端渲染中的镜头默认返回既有 task_id，除非显式传 force=True
        if cont.get("video_status") == "生成中" and cont.get("video_task_id") and not bool(body.get("force")):
            return {"shot_id": shot_id, "status": cont["video_status"],
                    "task_id": cont.get("video_task_id"), "video_url": cont.get("video_url"),
                    "audio_driven": bool(cont.get("audio_driven")),
                    "use_native_audio": bool(cont.get("use_native_audio")),
                    "already_running": True, "real": not str(cont.get("video_task_id")).startswith("mock:")}
        p_row_pre = s.get(jobs_db.Project, sh.project_id)
        from film import pipeline_tiers as _pt_vid
        _vid_tier = _pt_vid.normalize_quality_tier(
            body.get("quality_tier") or (((p_row_pre.source_meta or {}).get("quality_tier")) if p_row_pre else "")
        )
        _vid_tier_spec = _pt_vid.get_quality_tier(_vid_tier)["spec"]
        _force_primary_v = bool(body.get("force_primary_video")) or (not bool(_vid_tier_spec.get("use_multi_model_video", True)))
        route_res = _resolve_shot_video_cfg(sh, explicit_profile_id=body.get("profile_id"), force_primary=_force_primary_v)
        _forced_fb_reason = ""
        if bool(body.get("fallback_to_primary")) and route_res.get("routed"):
            _base_cfg_fb = resolve_hook("_project_model_config", _project_model_config)(sh.project_id).get("video", {})
            if _base_cfg_fb.get("model") and _base_cfg_fb.get("api_key"):
                _forced_fb_reason = str(body.get("fallback_reason") or "专精方案异步失败自动降级主方案")[:200]
                route_res = dict(route_res, video_cfg=_base_cfg_fb,
                                 profile_id=_base_cfg_fb.get("profile_id"),
                                 profile_name=_base_cfg_fb.get("profile_name") or "主方案降级",
                                 routed=False, fallback=True)
        vid_cfg = route_res["video_cfg"]
        vid_ad = sup_adapter.make_adapter("video", vid_cfg)
        real_mode = not isinstance(vid_ad, sup_adapter.MockProvider)
        if real_mode:
            _enforce_project_budget_guard(sh.project_id, est_add_cny=2.8)
        bibles_v, portraits_v = _project_character_maps(s, sh.project_id)
        p_row = s.get(jobs_db.Project, sh.project_id)
        audio_mode = acting_mod.normalize_audio_mode(
            body.get("audio_mode") or (((p_row.source_meta or {}).get("audio_mode")) if p_row else "")
        )

        # 查找说话人角色声线与人设（供原生音画模式明确指定年龄/童声，防止 8 岁小孩开口变老气男声）
        speaker_name = str(cont.get("speaker") or "").strip()
        sp_vk = str(cont.get("voice_key") or "").strip()
        sp_persona = ""
        for _cand_sp in ([speaker_name] if speaker_name else []) + list(sh.characters or []):
            _cr = s.scalars(select(jobs_db.Character).where(
                jobs_db.Character.project_id == sh.project_id,
                jobs_db.Character.name == _cand_sp)).first()
            if _cr is not None:
                if not sp_vk and _cr.voice_key and _cr.voice_key != "v1":
                    sp_vk = _cr.voice_key
                _cbib = ((_cr.source_meta or {}).get("bible") or {})
                _cper = _cbib.get("persona") or {}
                sp_persona = "、".join([x for x in (
                    str(_cper.get("archetype") or _cbib.get("archetype") or "").strip(),
                    str((_cbib.get("visual") or {}).get("appearance") or "").strip()[:36],
                ) if x])
                break
        speaker_timbre = acting_mod.get_speaker_vocal_timbre(sp_vk, sp_persona)

        # Audio-First 铁律：在 first_frame_tts / tts_r2v 模式下，有台词镜先生成情感+童声变调配音并立即落库
        auto_audio_drive = bool(body.get("auto_audio_drive", True))
        need_tts_first = (audio_mode in ("first_frame_tts", "tts_r2v"))
        if real_mode and auto_audio_drive and need_tts_first and (sh.dialogue or "").strip() and not _resolve_public_audio_url(cont):
            try:
                upd_cont, _ = _synthesize_shot_voice_in_session(s, sh, {})
                if upd_cont:
                    s.commit()
                    cont = dict(upd_cont)
            except Exception as _tts_e:  # noqa: BLE001
                cont["tts_fallback_reason"] = str(_tts_e)[:180]

        drive_audio_url = (
            _resolve_public_audio_url(cont)
            if (audio_mode == "tts_r2v" and auto_audio_drive and (sh.dialogue or "").strip())
            else ""
        )
        base_prompt = _apply_safety_prompt(
            (body.get("prompt") or sh.prompt or ("镜头 %d" % sh.shot_no)).strip(),
            characters=sh.characters or [],
            character_bibles=bibles_v,
        )
        refs = []
        if body.get("first_frame_url") and media_cache.is_media_url(body.get("first_frame_url")):
            refs.append(media_cache.resolve_for_provider(body.get("first_frame_url")))
        elif media_cache.is_media_url(sh.image_key):
            refs.append(media_cache.resolve_for_provider(sh.image_key))
        # 已有本镜真实关键帧时，I2V 仅以关键帧为首帧（不附带多格角色三视图，防止文字格子污染画面及放大 FaceDetectionSuspect）
        if (not refs) or bool(body.get("include_portrait_refs")):
            for cn in (sh.characters or []):
                if portraits_v.get(cn):
                    resolved = media_cache.resolve_for_provider(portraits_v[cn])
                    if resolved not in refs:
                        refs.append(resolved)
        # V2.0：若本镜含核心生物/道具（PROP_01），在 tts_r2v 模式下附带其资产参考图并注入活体动势物理指令，防运动中变死鱼/缩水
        from film import props as _props_v
        _proj_props_v = list(((p_row.source_meta or {}).get("props") or [])) if p_row else []
        _sh_matched_props = _props_v.match_shot_props(
            " ".join([str(sh.prompt or ""), str(sh.dialogue or ""), str(cont.get("physical_beat") or "")]),
            _proj_props_v,
        )
        _prop_kinetic_hint = ""
        _routed_vnd = str(route_res.get("vendor") or "")
        if _sh_matched_props:
            _p0 = _sh_matched_props[0]
            _want_prop_ref = (_routed_vnd in ("kling", "seedance")) or (audio_mode == "tts_r2v" and bool((sh.dialogue or "").strip()))
            if _want_prop_ref and _p0.get("image_key") and media_cache.is_media_url(_p0["image_key"]):
                _p0_res = media_cache.resolve_for_provider(_p0["image_key"])
                if _p0_res not in refs:
                    refs.append(_p0_res)
            if _p0.get("kinetic_cue"):
                _prop_kinetic_hint = str(_p0["kinetic_cue"])[:56]

        # 按实测配音时长动态决定视频生成秒数，防止长台词硬挤进 5 秒导致超速或腰斩
        import math as _math
        base_dur_sec = float(body.get("duration") or sh.duration or 5)
        voice_dur_sec = 0.0
        local_v_chk = media_cache.local_media_path(cont.get("voice_url") or "")
        if local_v_chk:
            try:
                from film.timeline import compose as _m9p
                if _m9p.ffmpeg_available():
                    voice_dur_sec = float(_m9p._probe_media(local_v_chk).get("duration") or 0.0)
            except Exception:  # noqa: BLE001
                voice_dur_sec = 0.0
        target_dur_sec = max(base_dur_sec, (voice_dur_sec + 0.6) if voice_dur_sec > 0.2 else base_dur_sec)

        # 编译演戏级动态视频提示词（注入运镜/时长/前后镜动作衔接桥接 + 角色声线年龄指示 + I2V 精简指令）
        prompt = acting_mod.compile_performance_video_prompt(
            base_prompt,
            dialogue=sh.dialogue or "",
            speaker=speaker_name,
            emotion=str(body.get("emotion") or cont.get("emotion") or ""),
            physical_beat="，".join(x for x in (
                str(body.get("physical_beat") or cont.get("physical_beat") or cont.get("visual_action") or "").strip(),
                _prop_kinetic_hint,
            ) if x),
            vocal_delivery=str(body.get("vocal_delivery") or cont.get("vocal_delivery") or ""),
            characters=sh.characters or [],
            size=sh.size or "MCU",
            move=sh.move or "固定",
            target_sec=target_dur_sec,
            audio_driven=bool(drive_audio_url),
            prev_state=str(cont.get("prev_state") or ""),
            end_state=str(cont.get("end_state") or ""),
            speaker_timbre=speaker_timbre,
            native_speech=(audio_mode != "first_frame_tts"),
            compact_i2v=bool(refs),
        )
        if real_mode:
            has_dlg_v = bool((sh.dialogue or "").strip())
            _vid_m_low = str(vid_cfg.get("model") or "").lower()
            is_wan3_v = _vid_m_low.startswith("wan3")
            is_kling4_v = ("kling-4" in _vid_m_low) or ("kling-v4" in _vid_m_low) or ("kling-video-v4" in _vid_m_low)
            is_seedance25_v = ("seedance" in _vid_m_low)
            # V4.5 精准控秒（含无 TTS 原生对白按字数估算防 3 秒截断）+ 可配置云端视频分辨率（720P 超分 1080P 省 60% / 原生 1080P）
            _pad_s = 0.25 if bool(body.get("tight_duration", True)) else 0.35
            _clean_dlg_v = re.sub(r"[\s，。！？；：、,.!?;:…—\"'“”]+", "", str(sh.dialogue or ""))
            _dlg_est_sec = max(3.0, min(6.5, len(_clean_dlg_v) / 4.2 + 0.65)) if has_dlg_v else min(base_dur_sec, 3.0)
            if is_wan3_v or is_kling4_v:
                min_d = 3 if is_wan3_v else 4
                tight_sec = (voice_dur_sec + _pad_s) if (has_dlg_v and voice_dur_sec > 0.2) else (
                    _dlg_est_sec if has_dlg_v else min(base_dur_sec, 4.0 if is_kling4_v else 3.0)
                )
                dur = min(max(int(_math.ceil(tight_sec)), min_d), 7)
            elif is_seedance25_v:
                tight_sec = (voice_dur_sec + _pad_s) if (has_dlg_v and voice_dur_sec > 0.2) else (
                    _dlg_est_sec if has_dlg_v else min(base_dur_sec, 4.0)
                )
                dur = min(max(int(_math.ceil(tight_sec)), 4), 7)
            else:
                dur = min(max(int(_math.ceil(max(target_dur_sec, _dlg_est_sec if has_dlg_v else 0.0))), 4), 8)
            if bool(body.get("anti_adlib")) and has_dlg_v:
                prompt = (prompt + "。严格按原台词说完后立即闭嘴保持静默，严禁尾段加词、重复或自言自语。").strip("。")
            aspec_v = _project_aspect_spec(p_row, quality_tier=_vid_tier)
            vid_ratio = aspec_v["vid_ratio"]
            pol_v = _project_production_policy(p_row, quality_tier=_vid_tier, episode_no=sh.episode_id)
            vid_resolution = str(body.get("resolution") or pol_v.get("video_gen_resolution") or "720P").upper()
            if vid_resolution not in ("720P", "1080P"):
                vid_resolution = "720P"
            submit_payload = {
                "prompt": prompt,
                "negative_prompt": _DEFAULT_NEG_PROMPT,
                "reference_images": refs,
                "duration": dur,
                "ratio": vid_ratio,
                "aspect_ratio": vid_ratio,
                "resolution": vid_resolution,
                "audio_mode": audio_mode,
                "prompt_extend": False,
                "is_kinetic": bool(cont.get("is_kinetic")),
            }
            # 静音/无对白镜头显式关闭模型原生音频（audio=False），彻底根除模型在空镜/结尾镜自言自语乱码声！
            if not has_dlg_v:
                submit_payload["audio"] = False
            if body.get("last_frame_url") and media_cache.is_media_url(body.get("last_frame_url")):
                submit_payload["last_frame_url"] = media_cache.resolve_for_provider(body.get("last_frame_url"))
            elif (not drive_audio_url) and cont.get("last_frame_key") and media_cache.is_media_url(cont.get("last_frame_key")):
                submit_payload["last_frame_url"] = media_cache.resolve_for_provider(cont.get("last_frame_key"))
            if drive_audio_url:
                submit_payload["audio_url"] = drive_audio_url
            # O5 模型方言编译：按目标视频厂商编译确定性方言（保留无方言 raw_prompt 供降级重编译，防跨厂商脏标记泄漏）
            from film.suppliers import dialect as _sup_dialect
            _vc_vid = _project_visual_constitution(p_row) if p_row else {}
            _style_lock_v = str(_vc_vid.get("style_key") or "").strip()
            _user_ov_v = bool(body.get("prompt"))
            raw_video_ir_prompt = prompt
            compiled_vid_payload = _sup_dialect.recompile_video_payload_for_vendor(
                submit_payload,
                vid_cfg,
                raw_prompt=raw_video_ir_prompt,
                style_lock=_style_lock_v,
                move=sh.move or "固定",
                size=sh.size or "MCU",
                user_override=_user_ov_v,
            )
            _spec_fb_reason = _forced_fb_reason
            with sup_call_logger.call_context(project_id=sh.project_id, episode_id=sh.episode_id, shot_id=sh.id, action="shot_video"):
                try:
                    sub = vid_ad.submit(compiled_vid_payload)
                except Exception as e:  # noqa: BLE001
                    # 仅在专精路由遇确定性 4xx 拒单（零扣费，如额度不足/参数拒收）时自动降级回主方案，网络超时绝不重复提交防双扣！
                    _emsg = str(e)
                    _is_det_reject = any(code in _emsg for code in (" 400", " 401", " 402", " 403", " 404", " 422"))
                    _base_vid_cfg = resolve_hook("_project_model_config", _project_model_config)(sh.project_id).get("video", {})
                    if route_res.get("routed") and _is_det_reject and _base_vid_cfg.get("model") and _base_vid_cfg.get("api_key"):
                        _fb_ad = sup_adapter.make_adapter("video", _base_vid_cfg)
                        if not isinstance(_fb_ad, sup_adapter.MockProvider):
                            try:
                                # O5 强制降级重编译：严禁把上游专精方言 payload 透传给降级主方案！
                                fb_vid_payload = _sup_dialect.recompile_video_payload_for_vendor(
                                    submit_payload,
                                    _base_vid_cfg,
                                    raw_prompt=raw_video_ir_prompt,
                                    style_lock=_style_lock_v,
                                    move=sh.move or "固定",
                                    size=sh.size or "MCU",
                                    user_override=_user_ov_v,
                                )
                                with sup_call_logger.call_context(action="shot_video_fallback"):
                                    sub = _fb_ad.submit(fb_vid_payload)
                                compiled_vid_payload = fb_vid_payload
                                _spec_fb_reason = "专精方案拒单已自动降级主方案：%s" % _emsg[:120]
                                vid_cfg = _base_vid_cfg
                                route_res = dict(route_res, profile_id=_base_vid_cfg.get("profile_id"),
                                                 profile_name=_base_vid_cfg.get("profile_name") or "主方案降级",
                                                 fallback=True)
                            except Exception as e2:  # noqa: BLE001
                                raise HTTPException(status_code=502, detail="单镜视频提交失败（专精:%s；降级:%s）" % (_emsg[:120], str(e2)[:120]))
                        else:
                            raise HTTPException(status_code=502, detail="单镜视频提交失败：%s" % e)
                    else:
                        raise HTTPException(status_code=502, detail="单镜视频提交失败：%s" % e)
            prompt = compiled_vid_payload["prompt"]
            import time as _time
            cont["video_task_id"] = sub.get("task_id")
            cont["video_status"] = "生成中"
            cont["render_mode"] = "i2v"
            cont["video_model"] = vid_cfg.get("model") or ""
            cont["video_profile_id"] = route_res.get("profile_id")
            cont["video_profile_name"] = route_res.get("profile_name") or ""
            cont["routed_tier"] = route_res.get("tier") or "standard"
            cont["routed_reason"] = route_res.get("reason") or ""
            cont["video_duration_req"] = dur
            cont["video_submitted_at"] = _time.time()
            cont["video_prompt"] = prompt
            cont["audio_mode"] = audio_mode
            cont["audio_driven"] = bool(sub.get("audio_driven"))
            cont["use_native_audio"] = bool(sub.get("native_audio"))
            cont["video_fallback_reason"] = _spec_fb_reason or sub.get("fallback_reason") or ""
            cont["usage_logged"] = False
            cont.pop("video_error", None)
            cont.pop("video_url", None)
        else:
            cont["video_task_id"] = "mock:shot_%d" % sh.shot_no
            cont["video_status"] = "已完成"
            cont["render_mode"] = "i2v"
            cont["video_url"] = "mock/shot_%d.mp4" % sh.shot_no
            cont["video_model"] = "演示数据"
            cont["video_prompt"] = prompt
            cont["audio_mode"] = audio_mode
            cont["audio_driven"] = bool(audio_mode == "tts_r2v" and (sh.dialogue or "").strip())
            cont["use_native_audio"] = (audio_mode == "first_frame_native")
            cont["video_fallback_reason"] = ""
            cont.pop("video_error", None)
        sh.continuity = dict(cont)
        flag_modified(sh, "continuity")
        s.commit()
    return {"shot_id": shot_id, "status": cont["video_status"],
            "task_id": cont.get("video_task_id"), "video_url": cont.get("video_url"),
            "audio_mode": cont.get("audio_mode") or audio_mode,
            "audio_driven": bool(cont.get("audio_driven")),
            "use_native_audio": bool(cont.get("use_native_audio")),
            "fallback_reason": cont.get("video_fallback_reason") or "",
            "real": real_mode}


@router.post("/api/shots/{shot_id}/video/refresh")
def refresh_shot_video(shot_id: int):
    """轮询单镜异步视频任务状态；完成后将真实 MP4 URL 写入 continuity.video_url。"""
    from film.suppliers import adapter as sup_adapter
    with Session() as s:
        sh = s.get(jobs_db.Shot, shot_id)
        if sh is None:
            raise HTTPException(status_code=404, detail="镜头不存在")
        cont = dict(sh.continuity or {})
        tid = cont.get("video_task_id")
        if not tid or str(tid).startswith("mock:"):
            return {"shot_id": shot_id, "status": cont.get("video_status") or "未生成",
                    "video_url": cont.get("video_url")}
        poll_cfg = resolve_hook("_project_model_config", _project_model_config)(sh.project_id).get("video", {})
        vpid = cont.get("video_profile_id")
        if vpid not in (None, "", 0):
            try:
                prof = _profiles_raw_map().get(int(vpid))
            except (TypeError, ValueError):
                prof = None
            if prof:
                pv = sup_config.resolve_profile_config(prof).get("video")
                if pv and sup_config.is_configured(pv):
                    poll_cfg = pv
        vid_ad = sup_adapter.make_adapter("video", poll_cfg)
        if isinstance(vid_ad, sup_adapter.MockProvider):
            return {"shot_id": shot_id, "status": cont.get("video_status") or "已完成",
                    "video_url": cont.get("video_url")}
        try:
            with sup_call_logger.call_context(project_id=sh.project_id, episode_id=sh.episode_id, shot_id=sh.id, action="shot_video_poll"):
                q = vid_ad.query(tid)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(status_code=502, detail="查询单镜视频状态失败：%s" % e)
        if q.get("status") == "done":
            if not q.get("url"):
                cont["video_status"] = "失败"
                cont["video_error"] = "视频供应商返回 done 但未返回有效 video_url（请检查适配器字段解析）"
            else:
                cont["video_status"] = "已完成"
                cont.pop("video_error", None)
                cont.setdefault("source_video_url", q["url"])
                cont["video_url"] = media_cache.persist_remote_media(
                    q["url"], kind="video", default_ext=".mp4", strict=True
                )
                local_vid = media_cache.local_media_path(cont["video_url"])
                if local_vid:
                    from film.qc import clip_qc as _clip_qc
                    from film.timeline import compose as _m9comp
                    p_rf = s.get(jobs_db.Project, sh.project_id)
                    aspec_rf = _project_aspect_spec(p_rf)
                    req_sp = bool(cont.get("use_native_audio") and (sh.dialogue or "").strip())
                    vqc = _clip_qc.check_video_clip(
                        local_vid,
                        expected_aspect=aspec_rf["vid_ratio"],
                        require_speech=req_sp,
                    )
                    cont["video_qc"] = vqc
                    if vqc.get("verdict") == "fail":
                        cont["video_status"] = "失败"
                        cont["video_error"] = "Tier-1 QC 拦截：%s" % "；".join(vqc.get("reasons") or [])
                    else:
                        import tempfile as _tf_tail
                        with _tf_tail.TemporaryDirectory(prefix="aado_tail_") as td_tail:
                            tail_png = os.path.join(td_tail, "tail_%d.png" % sh.shot_no)
                            if _m9comp.extract_tail_frame(local_vid, tail_png, offset_from_end=0.35):
                                cont["extracted_tail_frame"] = media_cache.persist_local_media(
                                    tail_png, kind="image", default_ext=".png")
            if cont.get("video_status") == "已完成" and not cont.get("usage_logged"):
                import time as _time
                cont["usage_logged"] = True
                billed_sec = (q.get("usage") or {}).get("video_duration") or cont.get("video_duration_req") or max(5, sh.duration or 5)
                sub_at = cont.get("video_submitted_at")
                el_ms = int((_time.time() - float(sub_at)) * 1000) if sub_at else 0
                _record_usage(s, "video", "shot_video", cont.get("video_model") or "",
                              project_id=sh.project_id, episode_id=sh.episode_id,
                              usage=q.get("usage"),
                              video_seconds=billed_sec, elapsed_ms=max(0, el_ms))
        elif q.get("status") == "failed":
            cont["video_status"] = "失败"
            raw = q.get("raw") or {}
            err_obj = raw.get("error") if isinstance(raw.get("error"), dict) else {}
            code = str(raw.get("code") or err_obj.get("code") or "")
            msg = str(raw.get("message") or err_obj.get("message") or "")
            if code == "FaceDetectionSuspect":
                cont["video_error"] = (
                    "FaceDetectionSuspect：画面疑似触发知名影视/公众人物肖像风控，建议在「角色圣经」中强调原创虚构面孔或国漫/电影风格，重抽该镜关键帧后再生成视频。"
                )
            elif code or msg:
                cont["video_error"] = ("%s：%s" % (code, msg)).strip("：")
        sh.continuity = dict(cont)
        flag_modified(sh, "continuity")
        s.commit()
    return {"shot_id": shot_id, "status": cont.get("video_status"),
            "video_url": cont.get("video_url"), "error": cont.get("video_error"),
            "video_model": cont.get("video_model") or "",
            "video_profile_id": cont.get("video_profile_id"),
            "routed_tier": cont.get("routed_tier") or ""}


@router.get("/api/safe-style-presets")
def list_safe_style_presets():
    """返回 AI 防撞脸视觉风格预设列表（供 FaceDetectionSuspect 一键选风格重生使用）。"""
    return {"presets": safety_mod.SAFE_STYLE_PRESETS}


@router.post("/api/shots/{shot_id}/safe-regenerate")
def safe_regenerate_shot(shot_id: int, body: dict = None):
    """AI 一键防撞脸重生：选风格 -> AI 自动去 IP 人名改写安全提示词 -> 无旧脸参考重抽关键帧 -> 自动重提交视频。"""
    from film.suppliers import adapter as sup_adapter
    body = body or {}
    style_key = str(body.get("style_key") or "guoman_3d").strip()
    custom_hint = str(body.get("custom_hint") or "").strip()
    use_ai_rewrite = bool(body.get("use_ai_rewrite", True))
    regen_img = bool(body.get("regenerate_image", True))
    regen_vid = bool(body.get("regenerate_video", True))
    preset = safety_mod.get_style_preset(style_key)

    with Session() as s:
        sh = s.get(jobs_db.Shot, shot_id)
        if sh is None:
            raise HTTPException(status_code=404, detail="镜头不存在")
        p_sr = s.get(jobs_db.Project, sh.project_id)
        vc_sr = _project_visual_constitution(p_sr) if p_sr else {}
        # 优先继承全剧不可变画风母锁，严禁单镜静默切画风造成混剪
        eff_style_key = str(body.get("style_key") or vc_sr.get("style_key") or "guoman_3d").strip()
        if vc_sr.get("style_key") and vc_sr.get("style_immutable") and not body.get("allow_style_override"):
            eff_style_key = vc_sr["style_key"]
        preset = safety_mod.get_style_preset(eff_style_key)
        proj_cfg = resolve_hook("_project_model_config", _project_model_config)(sh.project_id)
        bibles, _ = _project_character_maps(s, sh.project_id)

        text_ad = sup_adapter.make_adapter("text", proj_cfg.get("text", {})) if use_ai_rewrite else None
        with sup_call_logger.call_context(project_id=sh.project_id, episode_id=sh.episode_id, shot_id=sh.id, action="safe_prompt_rewrite"):
            safe_prompt, ai_rewritten, rw_usage, rw_ms = safety_mod.de_celebrity_prompt(
                sh.prompt or ("镜头 %d" % sh.shot_no),
                characters=sh.characters or [],
                character_bibles=bibles,
                style_key=preset["key"],
                custom_hint=custom_hint,
                text_adapter=text_ad,
            )
        sh.prompt = safe_prompt
        cont = dict(sh.continuity or {})
        cont["safe_style"] = preset["key"]
        if ai_rewritten and rw_usage:
            _record_usage(s, "text", "safe_prompt_rewrite", (proj_cfg.get("text") or {}).get("model", ""),
                          project_id=sh.project_id, episode_id=sh.episode_id,
                          usage=rw_usage, elapsed_ms=rw_ms)
        sh.continuity = dict(cont)
        flag_modified(sh, "continuity")
        s.commit()

        aspec_sr = _project_aspect_spec(p_sr)
        # 第 2 步：不带易撞脸旧定妆参考图，以全新原创风格重抽关键帧（保持画幅与负向词一致）
        img_cfg = proj_cfg.get("image", {})
        img_ad = sup_adapter.make_adapter("image", img_cfg)
        real_img = not isinstance(img_ad, sup_adapter.MockProvider)
        if regen_img:
            if real_img:
                try:
                    with sup_call_logger.call_context(project_id=sh.project_id, episode_id=sh.episode_id, shot_id=sh.id, action="safe_regen_image"):
                        sub = img_ad.submit({
                            "prompt": safe_prompt,
                            "negative_prompt": _DEFAULT_NEG_PROMPT,
                            "reference_images": [],
                            "n": 1,
                            "size": aspec_sr["img_size"],
                        })
                except Exception as e:  # noqa: BLE001
                    emsg = str(e)
                    if "Arrearage" in emsg or "overdue" in emsg.lower():
                        raise HTTPException(status_code=402, detail="百炼账号余额/套餐额度不足（Arrearage）。已保存 AI 防撞脸安全提示词，充值后点重试即可立即生成。")
                    raise HTTPException(status_code=502, detail="防撞脸重抽关键帧失败：%s" % emsg)
                raw_url_sr = str(sub.get("url") or "").strip()
                if not raw_url_sr:
                    raise HTTPException(status_code=502, detail="防撞脸重抽关键帧返回空图片 URL")
                url = media_cache.persist_remote_media(raw_url_sr, kind="image", default_ext=".png", strict=True)
                sh.image_key = url
                sh.status = "已生成"
                _record_usage(s, "image", "safe_regen_image", img_cfg.get("model", ""),
                              project_id=sh.project_id, episode_id=sh.episode_id,
                              usage=sub.get("usage"), image_count=sub.get("image_count") or 1,
                              elapsed_ms=sub.get("elapsed_ms") or 0)
            else:
                sh.image_key = "mock/shot_%d_safe.png" % sh.shot_no
                sh.status = "已生成"
            s.commit()

        # 第 3 步：用新关键帧与安全提示词立即重提交视频（遵循同一套混编路由与 video_profile_id 记录，防跨厂商轮询错位）
        sr_route = _resolve_shot_video_cfg(sh, explicit_profile_id=body.get("profile_id"))
        vid_cfg = sr_route["video_cfg"]
        vid_ad = sup_adapter.make_adapter("video", vid_cfg)
        real_vid = not isinstance(vid_ad, sup_adapter.MockProvider)
        if regen_vid:
            from film import acting as _act_sr
            cont = dict(sh.continuity or {})
            sr_audio_mode = _act_sr.normalize_audio_mode(
                body.get("audio_mode") or (((p_sr.source_meta or {}).get("audio_mode")) if p_sr else "")
            )
            if real_vid:
                refs = [media_cache.resolve_for_provider(sh.image_key)] if media_cache.is_media_url(sh.image_key) else []
                dur = min(max(int(body.get("duration") or sh.duration or 5), 4), 10)
                vpayload = {
                    "prompt": safe_prompt,
                    "negative_prompt": _DEFAULT_NEG_PROMPT,
                    "reference_images": refs,
                    "duration": dur,
                    "ratio": aspec_sr["vid_ratio"],
                    "aspect_ratio": aspec_sr["vid_ratio"],
                    "resolution": "720P",
                    "audio_mode": sr_audio_mode,
                    "prompt_extend": False,
                    "is_kinetic": bool(cont.get("is_kinetic")),
                }
                if not (sh.dialogue or "").strip():
                    vpayload["audio"] = False
                if sr_audio_mode == "tts_r2v" and (sh.dialogue or "").strip():
                    drv_u = _resolve_public_audio_url(cont)
                    if drv_u:
                        vpayload["audio_url"] = drv_u
                try:
                    with sup_call_logger.call_context(project_id=sh.project_id, episode_id=sh.episode_id, shot_id=sh.id, action="safe_regen_video"):
                        vsub = vid_ad.submit(vpayload)
                except Exception as e:  # noqa: BLE001
                    emsg = str(e)
                    if "Arrearage" in emsg or "overdue" in emsg.lower():
                        raise HTTPException(status_code=402, detail="供应商账号余额/套餐额度不足（Arrearage）。安全提示词与新关键帧已保存，充值后即可提交视频。")
                    raise HTTPException(status_code=502, detail="防撞脸重提交视频失败：%s" % emsg)
                import time as _time
                cont["video_task_id"] = vsub.get("task_id")
                cont["video_status"] = "生成中"
                cont["video_model"] = vid_cfg.get("model") or ""
                cont["video_profile_id"] = sr_route.get("profile_id")
                cont["video_profile_name"] = sr_route.get("profile_name") or ""
                cont["routed_tier"] = sr_route.get("tier") or "standard"
                cont["routed_reason"] = sr_route.get("reason") or ""
                cont["video_duration_req"] = dur
                cont["video_submitted_at"] = _time.time()
                cont["audio_mode"] = sr_audio_mode
                cont["audio_driven"] = bool(vsub.get("audio_driven"))
                cont["use_native_audio"] = bool(vsub.get("native_audio"))
                cont["usage_logged"] = False
                cont.pop("video_error", None)
                cont.pop("video_url", None)
            else:
                cont["video_task_id"] = "mock:safe_%d" % sh.shot_no
                cont["video_status"] = "已完成"
                cont["video_url"] = "mock/shot_%d_safe.mp4" % sh.shot_no
                cont["video_model"] = "演示数据"
                cont.pop("video_error", None)
            sh.continuity = dict(cont)
            flag_modified(sh, "continuity")
            s.commit()

        return {
            "shot_id": sh.id,
            "shot_no": sh.shot_no,
            "style_key": preset["key"],
            "style_label": preset["label"],
            "ai_rewritten": ai_rewritten,
            "safe_prompt": sh.prompt,
            "image_key": sh.image_key,
            "video_status": (sh.continuity or {}).get("video_status") or "未生成",
            "video_task_id": (sh.continuity or {}).get("video_task_id"),
            "video_url": (sh.continuity or {}).get("video_url"),
            "real": real_img or real_vid,
        }


@router.post("/api/shots/{shot_id}/voice")
def gen_shot_voice(shot_id: int, body: dict = None):
    """导演单镜情感演戏配音（短读释连接 → 无锁外呼 TTS/变调 → 2ms 短锁合并落盘，真正支持多镜并发且零阻塞关键帧写库）。"""
    from film import acting as acting_mod, preflight_qc as _pqc
    from film.suppliers import adapter as sup_adapter
    body = body or {}

    # 1) 短读事务：取出镜头、台词、说话人与角色音色，立刻释放数据库连接
    with Session() as s:
        sh = s.get(jobs_db.Shot, shot_id)
        if sh is None:
            raise HTTPException(status_code=404, detail="镜头不存在")
        raw_text = (body.get("text") or sh.dialogue or "").strip()
        if not raw_text:
            raise HTTPException(status_code=422, detail="请先填写本镜台词再配音")
        sh_project_id = int(sh.project_id)
        sh_episode_id = sh.episode_id
        sh_shot_no = int(sh.shot_no or 0)
        sh_chars = list(sh.characters or [])
        cont_snap = dict(sh.continuity or {})
        voice = (body.get("voice") or "").strip()
        speaker_name = str(cont_snap.get("speaker") or "").strip()
        lookup_names = ([speaker_name] if speaker_name else []) + sh_chars
        char_persona = ""
        if lookup_names:
            all_chars = s.scalars(select(jobs_db.Character).where(
                jobs_db.Character.project_id == sh_project_id)).all()
            by_cname = {c.name: c for c in all_chars if c.name}
            ckeys = list(by_cname.keys())
            for cand_name in lookup_names:
                c_row = by_cname.get(cand_name)
                if c_row is None and cand_name:
                    m_nm = _pqc._match_char_name(cand_name, ckeys)
                    if m_nm:
                        c_row = by_cname.get(m_nm)
                if c_row is not None:
                    if not voice and c_row.voice_key and c_row.voice_key != "v1":
                        voice = c_row.voice_key
                    bib = ((c_row.source_meta or {}).get("bible") or {})
                    per = bib.get("persona") or {}
                    parts = [str(per.get("archetype") or bib.get("archetype") or "").strip(),
                             str(per.get("speech_style") or bib.get("speech_style") or "").strip()]
                    char_persona = "、".join([x for x in parts if x])[:36]
                    if voice:
                        break

    tts_text, sub_text, extra_cues = acting_mod.normalize_tts_text(raw_text)
    if not tts_text:
        raise HTTPException(status_code=422, detail="请先填写有效台词再配音")
    tts_cfg = resolve_hook("_project_model_config", _project_model_config)(sh_project_id).get("tts", {})
    tts_ad = sup_adapter.make_adapter("tts", tts_cfg)
    real_mode = not isinstance(tts_ad, sup_adapter.MockProvider)
    merged_delivery = "，".join(x for x in (
        str(body.get("vocal_delivery") or cont_snap.get("vocal_delivery") or "").strip(),
        extra_cues,
    ) if x)
    acting_spec = acting_mod.resolve_vocal_acting(
        emotion=str(body.get("emotion") or cont_snap.get("emotion") or ""),
        dialogue=tts_text,
        vocal_delivery=merged_delivery,
        char_persona=char_persona,
        voice_key=voice,
    )
    voice_patch = {}
    usage_pack = None

    # 2) 无事务、无写锁执行外部 TTS 与变调处理，3 路配音真正并发执行
    try:
        if real_mode:
            with sup_call_logger.call_context(project_id=sh_project_id, episode_id=sh_episode_id, shot_id=shot_id, action="shot_voice"):
                sub = tts_ad.submit({
                    "prompt": tts_text,
                    "voice": voice or "longanlufeng",
                    "instruction": acting_spec["instruction"],
                    "rate": acting_spec["rate"],
                })
            raw_voice_url = str(sub.get("url") or "").strip()
            audio_bytes = sub.get("audio_bytes")
            voice_patch["source_voice_url"] = raw_voice_url
            if audio_bytes:
                import tempfile as _tf_ab
                with _tf_ab.TemporaryDirectory(prefix="aado_ttsb_") as _td_ab:
                    raw_mp3 = os.path.join(_td_ab, "shot_%d_raw.mp3" % sh_shot_no)
                    with open(raw_mp3, "wb") as _fp_ab:
                        _fp_ab.write(audio_bytes)
                    persisted_voice_url = media_cache.persist_local_media(raw_mp3, kind="audio", default_ext=".mp3")
            else:
                persisted_voice_url = media_cache.persist_remote_media(
                    raw_voice_url, kind="audio", default_ext=".mp3", strict=True
                )
            pitch_ratio = acting_mod.get_voice_pitch_ratio(voice or "longanlufeng", tts_cfg.get("model", ""))
            pitch_applied = False
            local_v_in = media_cache.local_media_path(persisted_voice_url)
            if local_v_in:
                import tempfile as _tf_vp
                with _tf_vp.TemporaryDirectory(prefix="aado_vpitch_") as _td_vp:
                    shifted_mp3 = os.path.join(_td_vp, "shot_%d_proc.mp3" % sh_shot_no)
                    if acting_mod.apply_vocal_timbre_shift(local_v_in, shifted_mp3, pitch_ratio=pitch_ratio, trim_silence=True):
                        if os.path.exists(shifted_mp3) and os.path.getsize(shifted_mp3) > 256:
                            persisted_voice_url = media_cache.persist_local_media(
                                shifted_mp3, kind="audio", default_ext=".mp3")
                            pitch_applied = abs(pitch_ratio - 1.0) >= 0.025
            voice_patch.update({
                "voice_url": persisted_voice_url,
                "voice_status": "已完成",
                "voice_key": voice or "longanlufeng",
                "voice_actual_key": sub.get("actual_voice") or (voice or "longanlufeng"),
                "voice_pitch_ratio": round(pitch_ratio, 3),
                "voice_pitch_applied": pitch_applied,
                "acting_applied": bool(sub.get("acting_applied", True)),
                "tts_fallback_reason": sub.get("fallback_reason") or "",
                "acting_instruction": acting_spec["instruction"],
                "acting_rate": acting_spec["rate"],
            })
            usage_pack = (tts_cfg.get("model", ""), sub.get("usage"), sub.get("audio_chars") or len(tts_text), sub.get("elapsed_ms") or 0)
        else:
            pitch_ratio = acting_mod.get_voice_pitch_ratio(voice or "longanlufeng", tts_cfg.get("model", ""))
            voice_patch.update({
                "voice_url": "mock/shot_%d_voice.mp3" % sh_shot_no,
                "voice_status": "已完成",
                "voice_key": voice or "longanlufeng",
                "voice_actual_key": voice or "longanlufeng",
                "voice_pitch_ratio": round(pitch_ratio, 3),
                "voice_pitch_applied": False,
                "acting_applied": True,
                "tts_fallback_reason": "",
                "acting_instruction": acting_spec["instruction"],
                "acting_rate": acting_spec["rate"],
            })
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail="单镜配音失败：%s" % e)

    # 3) 2ms 短锁合并落盘：仅覆盖 voice/acting 相关键，绝不覆盖并发关键帧写入的字段
    with _SHOT_WRITE_LOCK:
        with Session() as s_w:
            sh_w = s_w.get(jobs_db.Shot, shot_id)
            if sh_w is None:
                raise HTTPException(status_code=404, detail="镜头不存在")
            sh_w.dialogue = sub_text or raw_text
            merged_c = dict(sh_w.continuity or {})
            merged_c.update(voice_patch)
            sh_w.continuity = merged_c
            flag_modified(sh_w, "continuity")
            if usage_pack is not None:
                _record_usage(s_w, "tts", "shot_voice", usage_pack[0],
                              project_id=sh_project_id, episode_id=sh_episode_id,
                              usage=usage_pack[1], audio_chars=usage_pack[2], elapsed_ms=usage_pack[3])
            s_w.commit()
    return {"shot_id": shot_id, "status": "已完成", "voice_url": voice_patch.get("voice_url"),
            "voice_key": voice_patch.get("voice_key"), "acting_instruction": voice_patch.get("acting_instruction") or "",
            "real": real_mode}


@router.post("/api/shots/{shot_id}/lipsync")
def surgical_shot_lipsync(shot_id: int, body: dict = None):
    """V4.0 Wave 2 聚焦单镜手术级口型修复（Opt-in Surgical Lip-Sync）：
    仅在导演针对某条特写对话镜主动触发时执行，严禁作为全集默认管线阶段，兼顾口型精度与成本可控。
    """
    from film.suppliers import adapter as sup_adapter
    body = body or {}
    with Session() as s:
        sh = s.get(jobs_db.Shot, shot_id)
        if sh is None:
            raise HTTPException(status_code=404, detail="镜头不存在")
        cont = dict(sh.continuity or {})
        vid_u = str(body.get("video_url") or cont.get("video_url") or "").strip()
        aud_u = str(body.get("audio_url") or cont.get("voice_url") or "").strip()
        if not vid_u:
            raise HTTPException(status_code=422, detail="请先生成本镜视频后再执行手术级口型修复")
        if not aud_u:
            raise HTTPException(status_code=422, detail="请先为本镜生成台词配音后再执行手术级口型修复")
        ls_cfg = resolve_hook("_project_model_config", _project_model_config)(sh.project_id).get("lipsync", {})
        ls_ad = sup_adapter.make_adapter("lipsync", ls_cfg)
        real_mode = not isinstance(ls_ad, sup_adapter.MockProvider)
        if real_mode:
            pub_vid = media_cache.resolve_for_provider(vid_u)
            pub_aud = _resolve_public_audio_url({"voice_url": aud_u}) or media_cache.resolve_for_provider(aud_u)
            try:
                with sup_call_logger.call_context(project_id=sh.project_id, episode_id=sh.episode_id, shot_id=sh.id, action="shot_surgical_lipsync"):
                    sub = ls_ad.submit({
                        "video_url": pub_vid,
                        "audio_url": pub_aud,
                        "prompt": str(sh.dialogue or sh.prompt or "")[:120],
                    })
                    raw_v = str((sub or {}).get("url") or "").strip()
                    if (not raw_v) and (sub or {}).get("task_id") and hasattr(ls_ad, "wait"):
                        q_res = ls_ad.wait(sub["task_id"])
                        raw_v = str((q_res or {}).get("url") or "").strip()
            except Exception as e:  # noqa: BLE001
                raise HTTPException(status_code=502, detail="单镜口型修复失败：%s" % e)
            if not raw_v:
                raise HTTPException(status_code=502, detail="口型修复供应商未返回有效视频 URL")
            new_v = media_cache.persist_remote_media(raw_v, kind="video", default_ext=".mp4", strict=True)
            _record_usage(s, "lipsync", "shot_surgical_lipsync", ls_cfg.get("model", ""),
                          project_id=sh.project_id, episode_id=sh.episode_id,
                          usage=sub.get("usage"), elapsed_ms=sub.get("elapsed_ms") or 0)
            cont.setdefault("pre_lipsync_video_url", vid_u)
            cont["video_url"] = new_v
            cont["lipsync_video_url"] = new_v
        else:
            new_v = "mock/lipsync_shot_%d.mp4" % sh.id
            cont.setdefault("pre_lipsync_video_url", vid_u)
            cont["lipsync_video_url"] = new_v
        cont["lipsync_applied"] = True
        cont["audio_driven"] = True
        cont["video_status"] = "已完成"
        sh.continuity = cont
        flag_modified(sh, "continuity")
        s.commit()
    return {
        "shot_id": shot_id,
        "video_url": cont.get("video_url") or new_v,
        "lipsync_video_url": new_v,
        "lipsync_applied": True,
        "real": real_mode,
    }


@router.post("/api/shots/{shot_id}/surgical-edit")
def surgical_shot_image_edit(shot_id: int, body: dict = None):
    """O2 外科手术式局部图编辑（Opt-in 单镜定点修补 & 同机位母帧表情/道具衍生）。

    遵循五角色选举硬约束：
    1) 深度上限 edit_depth <= 1（默认始终从干净母帧 pre_edit_image_key 派生，严禁链式递归编辑蜡像化）；
    2) 落盘不可变回滚栈 pre_edit_image_key + edit_history，支持 0 费用原子回滚；
    3) 强过 Tier-1 像素守恒门禁（尺寸零变化 + 非 mask MAE <= 2.0/255 PSNR >= 42dB + K1 色偏校验），不达标 Fail-Closed 不覆盖原图；
    4) 绑定变更类型（prop_state/costume_damage/expression）同步回写 Shot.continuity 与 Project Story State Graph，防图剧双轨分裂。
    """
    from film import memory as mem_mod
    from film.qc import clip_qc as _clip_se, release_gate as _rg_se
    from film.suppliers import adapter as sup_adapter
    body = body or {}
    instruction = str(body.get("instruction") or body.get("prompt") or "").strip()
    if not instruction:
        raise HTTPException(status_code=422, detail="请提供局部编辑指令（instruction）")
    edit_type = str(body.get("edit_type") or "local_fix").strip().lower()
    if edit_type not in ("local_fix", "expression", "prop_state", "costume_damage"):
        edit_type = "local_fix"
    mask_box = body.get("mask_box")
    if mask_box is not None:
        if not isinstance(mask_box, (list, tuple)) or len(mask_box) != 4:
            raise HTTPException(status_code=422, detail="mask_box 必须为 [x0, y0, x1, y1] 四元组")
        mask_box = tuple(int(v) for v in mask_box)
    base_from_master = bool(body.get("base_from_master", True))
    prop_updates = body.get("prop_updates") if isinstance(body.get("prop_updates"), dict) else None
    costume_updates = body.get("costume_updates") if isinstance(body.get("costume_updates"), dict) else None
    new_emotion = str(body.get("emotion") or "").strip()

    with Session() as s:
        sh = s.get(jobs_db.Shot, shot_id)
        if sh is None:
            raise HTTPException(status_code=404, detail="镜头不存在")
        p_row = s.get(jobs_db.Project, sh.project_id)
        cont = dict(sh.continuity or {})
        cur_img = str(sh.image_key or "").strip()
        if not cur_img:
            raise HTTPException(status_code=422, detail="请先生成本镜关键帧后再执行外科手术局部编辑")
        cur_depth = int(cont.get("edit_depth") or 0)
        master_img = str(cont.get("pre_edit_image_key") or cur_img).strip()
        if (not base_from_master) and cur_depth >= 1:
            raise HTTPException(status_code=422, detail="单镜编辑深度已达上限（edit_depth=%d >= 1），禁止链式递归编辑；请设置 base_from_master=true 从母帧重派生或先回滚" % cur_depth)
        base_img = master_img if base_from_master else cur_img
        if len(cont.get("edit_history") or []) >= 2:
            raise HTTPException(status_code=422, detail="单镜局部编辑已达上限（最多 2 次），若仍不满意说明构图/戏核不通，请回退改剧本或整图重抽")

        img_cfg, fb_img_cfg = resolve_hook("_resolve_project_image_cfg", _resolve_project_image_cfg)(sh.project_id)
        img_ad = sup_adapter.make_adapter("image", img_cfg)
        real_mode = not isinstance(img_ad, sup_adapter.MockProvider)
        vc = _project_visual_constitution(p_row) if p_row else {}
        style_lock = str(vc.get("style_key") or "").strip()
        aspec = _project_aspect_spec(p_row)

        edit_prompt = (
            "外科手术式局部微调：严格锁定图1现有构图、机位焦段、人物五官身份、环境布局与整体光影色温完全不变，"
            "仅执行以下局部修改：%s。纯净无文字无边框单帧画面。" % instruction[:220]
        )

        fidelity_qc = None
        if real_mode:
            _enforce_project_budget_guard(sh.project_id, est_add_cny=0.35)
            ref_url = media_cache.resolve_for_provider(base_img)
            try:
                with sup_call_logger.call_context(project_id=sh.project_id, episode_id=sh.episode_id, shot_id=sh.id, action="shot_surgical_edit"):
                    sub, used_cfg, _fb_r = resolve_hook("_submit_image_with_fallback", _submit_image_with_fallback)(img_ad, img_cfg, fb_img_cfg, {
                        "prompt": edit_prompt,
                        "negative_prompt": _DEFAULT_NEG_PROMPT,
                        "reference_images": [ref_url],
                        "n": 1,
                        "size": aspec["img_size"],
                        "style_lock": style_lock,
                        "user_override": False,
                    })
                raw_u = str(sub.get("url") or "").strip()
                if not raw_u:
                    raise RuntimeError("供应商返回空图片 URL")
                new_url = media_cache.persist_remote_media(raw_u, kind="image", default_ext=".png", strict=True)
                _record_usage(s, "image", "shot_surgical_edit", used_cfg.get("model", ""),
                              project_id=sh.project_id, episode_id=sh.episode_id,
                              usage=sub.get("usage"), image_count=sub.get("image_count") or 1,
                              elapsed_ms=sub.get("elapsed_ms") or 0)
            except Exception as e:  # noqa: BLE001
                raise HTTPException(status_code=502, detail="外科手术式局部编辑失败：%s" % e)
            orig_local = media_cache.local_media_path(base_img)
            edit_local = media_cache.local_media_path(new_url)
            if orig_local and edit_local:
                fidelity_qc = _clip_se.check_surgical_edit_fidelity(edit_local, orig_local, mask_box=mask_box)
                if not fidelity_qc.get("ok"):
                    s.commit()
                    raise HTTPException(status_code=422, detail="局部编辑未通过像素守恒门禁（原图已保护）：%s" % "；".join(fidelity_qc.get("reasons") or []))
                cd_se = _rg_se.check_frame_color_against_anchor(edit_local, orig_local)
                if cd_se.get("verdict") == "fail":
                    s.commit()
                    raise HTTPException(status_code=422, detail="局部编辑色温/亮度漂移过大（原图已保护）：%s" % "；".join(cd_se.get("reasons") or []))
        else:
            new_url = "mock/shot_%d_surgical_edit_%d.png" % (sh.shot_no, len(cont.get("edit_history") or []) + 1)
            fidelity_qc = {"ok": True, "verdict": "pass", "reasons": [], "metrics": {"mock": True}}

        if not cont.get("pre_edit_image_key"):
            cont["pre_edit_image_key"] = base_img
        hist = list(cont.get("edit_history") or [])
        hist.append({
            "edit_type": edit_type,
            "instruction": instruction[:160],
            "base_image_key": base_img,
            "result_image_key": new_url,
            "mask_box": list(mask_box) if mask_box is not None else None,
        })
        cont["edit_history"] = hist
        cont["edit_depth"] = 1
        cont["last_edit_type"] = edit_type
        cont["surgical_edit_qc"] = fidelity_qc

        if new_emotion:
            cont["emotion"] = new_emotion
        if prop_updates:
            ps_sh = dict(cont.get("props_state") or {}) if isinstance(cont.get("props_state"), dict) else {}
            ps_sh.update(prop_updates)
            cont["props_state"] = ps_sh
        if costume_updates:
            first_cos = next(iter(costume_updates.values()), "")
            if first_cos:
                cont["costume_state_id"] = str(first_cos)
        if p_row is not None and (prop_updates or costume_updates):
            pm = dict(p_row.source_meta or {})
            pm["rolling_memory"] = mem_mod.update_story_state_graph(
                pm.get("rolling_memory"),
                prop_states=prop_updates,
                costume_states=costume_updates,
                ep_no=sh.episode_id or 1,
            )
            p_row.source_meta = pm
            flag_modified(p_row, "source_meta")

        sh.image_key = new_url
        sh.status = "已出图"
        sh.continuity = cont
        flag_modified(sh, "continuity")
        s.commit()

    return {
        "shot_id": shot_id,
        "image_key": new_url,
        "pre_edit_image_key": cont["pre_edit_image_key"],
        "edit_depth": cont["edit_depth"],
        "edit_type": edit_type,
        "fidelity_qc": fidelity_qc,
        "real": real_mode,
    }


@router.post("/api/shots/{shot_id}/surgical-edit/rollback")
def rollback_surgical_shot_image_edit(shot_id: int):
    """O2 零费用原子回滚：精确还原 pre_edit_image_key 母帧，不产生任何外部 API 调用。"""
    with Session() as s:
        sh = s.get(jobs_db.Shot, shot_id)
        if sh is None:
            raise HTTPException(status_code=404, detail="镜头不存在")
        cont = dict(sh.continuity or {})
        pre_key = str(cont.get("pre_edit_image_key") or "").strip()
        if not pre_key:
            raise HTTPException(status_code=422, detail="当前镜头没有可回滚的母帧记录（pre_edit_image_key）")
        sh.image_key = pre_key
        cont["edit_depth"] = 0
        cont["rolled_back_from"] = str(cont.get("edit_history", [{}])[-1].get("result_image_key") or "")
        sh.continuity = cont
        flag_modified(sh, "continuity")
        s.commit()
    return {"shot_id": shot_id, "image_key": pre_key, "edit_depth": 0, "rolled_back": True}


@router.get("/api/shots/{shot_id}/candidates")
def list_candidates(shot_id: int):
    with Session() as s:
        rows = s.scalars(select(jobs_db.Candidate).where(
            jobs_db.Candidate.shot_id == shot_id).order_by(jobs_db.Candidate.idx)).all()
    return [{"id": r.id, "idx": r.idx, "image_key": r.image_key,
             "score": r.score, "selected": r.selected} for r in rows]


@router.post("/api/shots/{shot_id}/candidates")
def gen_candidates(shot_id: int):
    """为镜头生成候选（抽卡）：真实模式使用 Tier-1 图像质量评分择优（绝不伪造随机数），Mock 模式 score=None。"""
    from film.qc import clip_qc as _clip_qc
    from film.suppliers import adapter as sup_adapter
    with Session() as s:
        sh = s.get(jobs_db.Shot, shot_id)
        if sh is None:
            raise HTTPException(status_code=404, detail="镜头不存在")
        p_c = s.get(jobs_db.Project, sh.project_id)
        aspec_c = _project_aspect_spec(p_c)
        img_cfg = resolve_hook("_project_model_config", _project_model_config)(sh.project_id).get("image", {})
        img_ad = sup_adapter.make_adapter("image", img_cfg)
        real_mode = not isinstance(img_ad, sup_adapter.MockProvider)
        _, portraits = _project_character_maps(s, sh.project_id)
        s.query(jobs_db.Candidate).filter(jobs_db.Candidate.shot_id == shot_id).delete()
        urls = []
        if real_mode:
            refs = [media_cache.resolve_for_provider(portraits[cn])
                    for cn in (sh.characters or []) if portraits.get(cn)]
            try:
                with sup_call_logger.call_context(project_id=sh.project_id, episode_id=sh.episode_id, shot_id=sh.id, action="shot_candidates"):
                    sub = img_ad.submit({
                        "prompt": _apply_safety_prompt(sh.prompt or ("镜头 %d" % sh.shot_no)),
                        "negative_prompt": _DEFAULT_NEG_PROMPT,
                        "reference_images": refs,
                        "n": 2,
                        "size": aspec_c["img_size"],
                    })
                raw_urls = [u for u in (sub.get("urls") or ([sub.get("url")] if sub.get("url") else [])) if u]
                urls = [media_cache.persist_remote_media(u, kind="image", default_ext=".png", strict=True) for u in raw_urls]
                _record_usage(s, "image", "shot_candidates", img_cfg.get("model", ""),
                              project_id=sh.project_id, episode_id=sh.episode_id,
                              usage=sub.get("usage"), image_count=sub.get("image_count") or len(urls) or 1,
                              elapsed_ms=sub.get("elapsed_ms") or 0)
            except Exception as e:  # noqa: BLE001
                raise HTTPException(status_code=502, detail="镜头抽卡生图失败：%s" % e)
        if urls:
            scored = []
            for u in urls:
                lp = media_cache.local_media_path(u)
                sc_val = _clip_qc.score_keyframe_candidate(lp, expected_aspect=aspec_c["raw_aspect"]) if lp else None
                scored.append((u, sc_val))
            best_idx = 0
            best_val = -1
            for k, (_u, sc_val) in enumerate(scored):
                if sc_val is not None and sc_val > best_val:
                    best_val = sc_val
                    best_idx = k
            for i, (u, sc_val) in enumerate(scored, 1):
                s.add(jobs_db.Candidate(shot_id=shot_id, idx=i, image_key=u,
                      score=sc_val, selected=(i - 1 == best_idx)))
            sh.status = "已生成"
            sh.image_key = scored[best_idx][0]
            cnt = len(urls)
        else:
            for i in range(1, 5):
                s.add(jobs_db.Candidate(shot_id=shot_id, idx=i,
                      image_key="mock/shot%d_cand%d.png" % (sh.shot_no, i),
                      score=None, selected=False))
            cnt = 4
        s.commit()
    return {"count": cnt, "real": bool(urls)}


@router.post("/api/candidates/{cid}/select")
def select_candidate(cid: int):
    """选定候选（选择位唯一，其余取消，M5.1-F02）。"""
    with Session() as s:
        c = s.get(jobs_db.Candidate, cid)
        if c is None:
            raise HTTPException(status_code=404, detail="候选不存在")
        s.query(jobs_db.Candidate).filter(jobs_db.Candidate.shot_id == c.shot_id).update({"selected": False})
        c.selected = True
        sh = s.get(jobs_db.Shot, c.shot_id)
        if sh is not None:
            sh.status = "已选定"
            sh.image_key = c.image_key
        s.commit()
    return {"selected": cid}


@router.post("/api/dramas/{project_id}/episodes/{episode_no}/director-storyboard")
def generate_director_storyboard_ep(project_id: int, episode_no: int, body: dict = None):
    """M4 AI 导演连续分镜引擎：整场物理时间轴一次性生成连贯分镜，自动跑 Pre-Flight Q1–Q6 门禁校验。"""
    from film import director_storyboard as dir_sb, preflight_qc
    from film.suppliers import adapter as sup_adapter
    body = body or {}
    use_llm = bool(body.get("use_llm", True))
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        sc = s.scalars(select(jobs_db.Script).where(
            jobs_db.Script.project_id == project_id,
            jobs_db.Script.episode_id == int(episode_no),
        ).order_by(jobs_db.Script.id.desc())).first()
        if sc is None or not (sc.scenes or []):
            raise HTTPException(status_code=422, detail="第 %d 集暂无剧本，请先生成本集剧本。" % episode_no)
        vc = _project_visual_constitution(p)
        bibles, _ = _project_character_maps(s, project_id)
        char_rows = s.scalars(select(jobs_db.Character).where(
            jobs_db.Character.project_id == project_id)).all()
        char_names = [c.name for c in char_rows if c.name not in ("主角", "配角")]
        locs = (p.source_meta or {}).get("locations") or []
        proj_props = (p.source_meta or {}).get("props") or []
        proj_pacing = str(body.get("narrative_pacing") or (p.source_meta or {}).get("narrative_pacing") or "").strip()
        proj_cfg = resolve_hook("_project_model_config", _project_model_config)(project_id)
        text_ad = sup_adapter.make_adapter("text", proj_cfg.get("text", {})) if use_llm else None
        is_short = (p.episode_seconds or 1800) <= 300
        aspect = (p.delivery_spec or {}).get("master") or ("9:16" if is_short else "16:9")

        with sup_call_logger.call_context(project_id=project_id, episode_id=int(episode_no), action="director_storyboard"):
            new_shots, meta = dir_sb.generate_continuous_storyboard(
                sc.scenes, vc, char_names, bibles, locs,
                text_adapter=text_ad, aspect=aspect,
                narrative_pacing=proj_pacing, props=proj_props,
            )
        if meta.get("usage", {}).get("total_tokens"):
            _record_usage(s, "text", "director_storyboard", (proj_cfg.get("text") or {}).get("model", ""),
                          project_id=project_id, episode_id=int(episode_no),
                          usage=meta["usage"], elapsed_ms=meta.get("elapsed_ms") or 0)
        _delete_shots_cascade(s, project_id, episode_id=int(episode_no))
        for sh in new_shots:
            s.add(jobs_db.Shot(
                project_id=project_id, episode_id=int(episode_no),
                **{k: sh[k] for k in ("shot_no", "scene_no", "size", "angle", "move", "duration", "characters", "dialogue", "prompt", "status")},
                continuity=sh.get("continuity", {}),
            ))
        s.commit()

        char_dicts = [{
            "name": c.name, "voice_key": c.voice_key,
            "portrait_url": (c.source_meta or {}).get("portrait_url") or "",
            "bible": (c.source_meta or {}).get("bible") or {},
        } for c in char_rows]
        qc = preflight_qc.run_preflight_qc(
            p.source_meta or {}, char_dicts, sc.structure or {}, new_shots,
            real_mode=False, action="image",
        )
    return {"episode": int(episode_no), "shots": len(new_shots), "meta": meta, "qc": qc}

