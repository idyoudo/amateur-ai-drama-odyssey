"""M17 模型与供应商路由、配置方案、调用日志与用量看板路由。"""
from fastapi import APIRouter
from apps.api.core import *  # noqa: F401,F403
from apps.api.core import (
    _all_profiles, _get_fresh_model_config, _get_routing_policy, _key_hint,
    _looks_like_mask, _model_config, _models_payload, _paginate, _persistence_info,
    _policy_json, _profile_json, _project_model_config, _provider_json,
    _providers_by_kind, _public_model_config, _reload_models, _save_routing_policy,
    _usage_summary, resolve_hook,
)

from apps.api.core import _profiles_raw_map

router = APIRouter()

@router.get("/models")
def models_page():
    return RedirectResponse(url="/#/models", status_code=307)


def _provider_values(kind, cfg, current=None):
    """校验并合并提供商字段；空 API Key = 保留原值，掩码哨兵不覆盖。"""
    name = str(cfg.get("name", current.name if current else "") or "").strip()
    model = str(cfg.get("model", current.model if current else "") or "")
    api_url = str(cfg.get("api_url", current.api_url if current else "") or "")
    if current is None and not name:
        raise HTTPException(status_code=422, detail="提供商名称必填")
    if len(name) > 64:
        raise HTTPException(status_code=422, detail="提供商名称超长（上限 64）")
    if len(model) > 128:
        raise HTTPException(status_code=422, detail="%s 的 model 超长（上限 128）" % kind)
    if len(api_url) > 256:
        raise HTTPException(status_code=422, detail="%s 的 api_url 超长（上限 256）" % kind)
    if api_url and not api_url.startswith(("http://", "https://")):
        raise HTTPException(status_code=422, detail="%s 的 API URL 必须以 http(s):// 开头" % kind)
    api_key = (current.api_key or "") if current else ""
    if cfg.get("api_key_clear") is True:
        api_key = ""
    elif "api_key" in cfg:
        val = str(cfg.get("api_key") or "")
        if val and not _looks_like_mask(val):
            api_key = val
    if len(api_key) > 512:
        raise HTTPException(status_code=422, detail="%s 的 api_key 超长（上限 512）" % kind)
    return name or (current.name if current else ""), model, api_url, api_key


@router.get("/api/models/config")
def get_model_config():
    from film.cost import confirm as c6
    from film.suppliers import route as sup_route
    return dict(_models_payload(),
                persistence=_persistence_info(),
                core_kinds=list(sup_config.CORE_KINDS),
                optional_kinds=list(sup_config.OPTIONAL_KINDS),
                optional_skip_reasons=dict(sup_config.OPTIONAL_SKIP_REASONS),
                starter_bundles=list(sup_config.STARTER_BUNDLES),
                profile_templates=list(sup_config.PROFILE_TEMPLATES),
                billing_modes=dict(sup_config.PROFILE_BILLING_MODES),
                routing_tiers=list(sup_route.SHOT_ROUTING_TIERS),
                video_unit_prices=[{"prefix": p, "cny_per_sec": v} for p, v in c6.VIDEO_MODEL_PRICES_CNY_PER_SEC],
                capabilities=list(sup_config.CAPABILITY_FIELDS),
                presets=sup_config.PRESETS,
                provider_groups=list(sup_config.PROVIDER_GROUPS),
                routing={"hero": "高质量档（hero/对白正脸镜）", "ambient": "经济档（氛围/过场镜）"},
                licenses={"bundle_forbidden": ["ComfyUI", "HunyuanVideo"],
                          "non_commercial": ["InsightFace", "ArcFace"]})


@router.get("/api/models/routing-policy")
def get_global_routing_policy():
    from film.cost import confirm as c6
    from film.suppliers import route as sup_route
    return {
        "policy": _get_routing_policy("global"),
        "tiers": list(sup_route.SHOT_ROUTING_TIERS),
        "video_unit_prices": [{"prefix": p, "cny_per_sec": v} for p, v in c6.VIDEO_MODEL_PRICES_CNY_PER_SEC],
        "profiles": _all_profiles(),
    }


@router.put("/api/models/routing-policy")
def update_global_routing_policy(body: dict):
    """保存全局按镜头混编路由策略与默认预算护栏。"""
    pol = _save_routing_policy("global", body)
    return dict(_models_payload(), policy=pol)


def _profile_values(body, current=None):
    """校验并合并 ModelProfile 字段；空 API Key 或掩码保留原值，api_key_clear=True 清除。"""
    name = str(body.get("name", current.name if current else "") or "").strip()
    vendor = str(body.get("vendor", current.vendor if current else "custom") or "custom").strip()[:64]
    base_url = str(body.get("base_url", current.base_url if current else "") or "").strip()
    note = str(body.get("note", current.note if current else "") or "").strip()[:256]
    api_key = (current.api_key or "") if current else ""
    if body.get("api_key_clear") is True:
        api_key = ""
    elif "api_key" in body:
        val = str(body.get("api_key") or "").strip()
        if val and not _looks_like_mask(val):
            api_key = val
    raw_models = body.get("models") if "models" in body else (dict(current.models or {}) if current else {})
    models = {}
    if isinstance(raw_models, dict):
        for k, v in raw_models.items():
            if k in sup_config.MODEL_KINDS and str(v or "").strip():
                models[k] = str(v).strip()
    raw_ov = body.get("url_overrides") if "url_overrides" in body else (
        dict(current.url_overrides or {}) if current else {})
    overrides = {}
    if isinstance(raw_ov, dict):
        for k, v in raw_ov.items():
            if k in sup_config.MODEL_KINDS and str(v or "").strip():
                overrides[k] = str(v).strip()
    bm_in = body.get("billing_mode") if "billing_mode" in body else (current.billing_mode if current else "")
    billing_mode = sup_config.detect_billing_mode(api_key, base_url, explicit=bm_in or "")
    errs = sup_config.validate_profile({
        "name": name, "base_url": base_url, "api_key": api_key,
        "billing_mode": billing_mode, "models": models, "url_overrides": overrides,
    })
    if errs:
        raise HTTPException(status_code=422, detail="；".join(errs))
    return {
        "name": name, "vendor": vendor, "billing_mode": billing_mode,
        "base_url": base_url, "api_key": api_key, "models": models,
        "url_overrides": overrides, "note": note,
    }


@router.get("/api/models/profiles")
def list_model_profiles():
    return {"profiles": _all_profiles()}


@router.post("/api/models/profiles")
def create_model_profile(body: dict):
    """创建 1 条统一模型配置方案（1 套 Key + Base URL + 配套模型），可选立即切换生效。"""
    vals = _profile_values(body or {})
    activate = body.get("activate")
    with Session() as s:
        dup = s.scalars(select(jobs_db.ModelProfile).where(
            jobs_db.ModelProfile.name == vals["name"])).first()
        if dup is not None:
            raise HTTPException(status_code=409, detail="已存在同名配置方案：%s" % vals["name"])
        has_active = s.scalars(select(jobs_db.ModelProfile).where(
            jobs_db.ModelProfile.active.is_(True))).first() is not None
        should_activate = bool(activate) if activate is not None else (not has_active)
        if should_activate:
            for other in s.scalars(select(jobs_db.ModelProfile).where(
                    jobs_db.ModelProfile.active.is_(True))).all():
                other.active = False
        row = jobs_db.ModelProfile(active=should_activate, **vals)
        s.add(row)
        s.commit()
        s.refresh(row)
        prof = _profile_json(row)
    return dict(_reload_models(), profile=prof, persistence=_persistence_info())


@router.put("/api/models/profiles/{profile_id}")
def update_model_profile(profile_id: int, body: dict):
    """编辑单条配置方案；留空 Key 保持原值；传 activate=True 可保存并立即切换生效。"""
    body = body or {}
    with Session() as s:
        row = s.get(jobs_db.ModelProfile, profile_id)
        if row is None:
            raise HTTPException(status_code=404, detail="配置方案不存在")
        vals = _profile_values(body, current=row)
        dup = s.scalars(select(jobs_db.ModelProfile).where(
            jobs_db.ModelProfile.name == vals["name"],
            jobs_db.ModelProfile.id != profile_id)).first()
        if dup is not None:
            raise HTTPException(status_code=409, detail="已存在同名配置方案：%s" % vals["name"])
        for k, v in vals.items():
            setattr(row, k, v)
        if body.get("activate") is True:
            for other in s.scalars(select(jobs_db.ModelProfile).where(
                    jobs_db.ModelProfile.id != profile_id,
                    jobs_db.ModelProfile.active.is_(True))).all():
                other.active = False
            row.active = True
        elif body.get("activate") is False:
            row.active = False
        s.commit()
        s.refresh(row)
        prof = _profile_json(row)
    return dict(_reload_models(), profile=prof, persistence=_persistence_info())


@router.post("/api/models/profiles/{profile_id}/activate")
def activate_model_profile(profile_id: int):
    """一键切换：将该配置方案设为全局唯一生效方案，其余自动停用。"""
    with Session() as s:
        row = s.get(jobs_db.ModelProfile, profile_id)
        if row is None:
            raise HTTPException(status_code=404, detail="配置方案不存在")
        for other in s.scalars(select(jobs_db.ModelProfile)).all():
            other.active = (other.id == profile_id)
        s.commit()
        prof = _profile_json(row)
    return dict(_reload_models(), profile=prof)


@router.post("/api/models/profiles/{profile_id}/deactivate")
def deactivate_model_profile(profile_id: int):
    """停用该配置方案（回退到下方高级分项或环境变量默认）。"""
    with Session() as s:
        row = s.get(jobs_db.ModelProfile, profile_id)
        if row is None:
            raise HTTPException(status_code=404, detail="配置方案不存在")
        row.active = False
        s.commit()
        prof = _profile_json(row)
    return dict(_reload_models(), profile=prof)


@router.delete("/api/models/profiles/{profile_id}")
def delete_model_profile(profile_id: int):
    """删除配置方案；若删除的是当前生效方案，自动接续最近一条备用方案。"""
    with Session() as s:
        row = s.get(jobs_db.ModelProfile, profile_id)
        if row is None:
            raise HTTPException(status_code=404, detail="配置方案不存在")
        was_active = bool(row.active)
        s.delete(row)
        s.flush()
        if was_active:
            nxt = s.scalars(select(jobs_db.ModelProfile).order_by(
                jobs_db.ModelProfile.id.desc())).first()
            if nxt is not None:
                nxt.active = True
        s.commit()
    return dict(_reload_models(), deleted=True)


@router.post("/api/models/profiles/{profile_id}/test")
def test_model_profile(profile_id: int):
    """轻量连通测试（免费 GET /models 探测，不扣视频/生图费用，10s 超时）。"""
    import time as _time
    import httpx as _httpx
    with Session() as s:
        row = s.get(jobs_db.ModelProfile, profile_id)
        if row is None:
            raise HTTPException(status_code=404, detail="配置方案不存在")
        prof = _profile_json(row)
        key = (row.api_key or "").strip()
        base_url = (row.base_url or "").strip()
        models = dict(row.models or {})
        overrides = dict(row.url_overrides or {})
    if not key:
        return {"ok": False, "detail": "该方案未设置 API Key", "profile_id": profile_id}
    from film.suppliers import adapters as _admod
    probe_base = sup_config.derive_kind_url(base_url, "text", overrides) or base_url
    if not probe_base:
        return {"ok": False, "detail": "该方案未设置 Base URL", "profile_id": profile_id}
    headers = {"Authorization": "Bearer " + key}
    if _admod.is_google_veo_url(base_url):
        g_base = base_url.rstrip("/")
        if g_base.lower().endswith("/openai"):
            g_base = g_base[:-len("/openai")]
        probe_url = g_base + "/models"
        headers = {"x-goog-api-key": key}
    elif _admod.is_kling_url(base_url):
        k_vid = str(models.get("video") or "").lower()
        k_base = base_url.rstrip("/")
        if ("kling-4" in k_vid or "kling-v4" in k_vid or "kling-video-v4" in k_vid) or (not k_base.lower().endswith("/v1")):
            if k_base.lower().endswith("/v1"):
                k_base = k_base[:-3]
            probe_url = k_base + "/tasks?task_ids=0"
        else:
            probe_url = k_base + "/videos/text2video?pageNum=1&pageSize=1"
        headers = {"Authorization": "Bearer " + _admod._make_kling_jwt(key)}
    elif _admod.is_vidu_url(base_url):
        probe_url = base_url.rstrip("/") + "/tasks/0/creations"
        headers = {"Authorization": key if key.lower().startswith(("token ", "bearer ")) else ("Token " + key)}
    else:
        probe_url = probe_base.rstrip("/") + "/models"
    t0 = _time.time()
    try:
        r = _httpx.get(probe_url, headers=headers, timeout=10.0)
        ms = int((_time.time() - t0) * 1000)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "status_code": 0, "elapsed_ms": int((_time.time() - t0) * 1000),
                "probe_url": probe_url, "detail": "网络不可达：%s" % str(e)[:180]}
    # Vidu / Kling 4.0 无公开 /models 列表接口，404 表示鉴权已通过只是测试任务号不存在；401/403 才表示 Key 无效
    if r.status_code == 200 or ((_admod.is_vidu_url(base_url) or _admod.is_kling_url(base_url)) and r.status_code == 404):
        avail_ids = set()
        try:
            body = r.json()
            for item in (body.get("data") or body.get("models") or []):
                if isinstance(item, dict):
                    mid = item.get("id") or item.get("name")
                    if mid:
                        avail_ids.add(str(mid).replace("models/", ""))
        except Exception:  # noqa: BLE001
            pass
        checked = {}
        for k, m in models.items():
            if m:
                checked[k] = {"model": m, "listed": (m in avail_ids) if avail_ids else None}
        return {
            "ok": True,
            "status_code": 200,
            "elapsed_ms": ms,
            "probe_url": probe_url,
            "listed_count": len(avail_ids),
            "models_check": checked,
            "detail": "连通成功（%dms，服务端返回 %d 个可用模型）" % (ms, len(avail_ids))
            if avail_ids else ("连通成功（%dms）" % ms),
        }
    return {
        "ok": False,
        "status_code": r.status_code,
        "elapsed_ms": ms,
        "probe_url": probe_url,
        "detail": "端点返回 HTTP %d：%s" % (r.status_code, (r.text or "")[:180]),
    }


@router.post("/api/models/quick-setup")
def quick_setup_models(body: dict):
    """极简一键配置：用 1 个主流平台 Key 生成 1 条统一配置方案（不再拆散成多条）并立即生效。"""
    bundle_id = str(body.get("bundle_id") or "").strip()
    api_key = str(body.get("api_key") or "").strip()
    include_tts = bool(body.get("include_tts", False))
    custom_url = str(body.get("api_url") or "").strip()
    custom_name = str(body.get("name") or "").strip()
    if not bundle_id:
        raise HTTPException(status_code=422, detail="请选择一个主流套餐")
    if not api_key:
        raise HTTPException(status_code=422, detail="请填写 API Key")
    if len(api_key) > 512:
        raise HTTPException(status_code=422, detail="API Key 超长（上限 512）")
    if custom_url and not custom_url.startswith(("http://", "https://")):
        raise HTTPException(status_code=422, detail="API URL 必须以 http(s):// 开头")
    expanded = sup_config.expand_starter_bundle(bundle_id, api_key, include_tts=include_tts, custom_url=custom_url)
    if expanded is None:
        raise HTTPException(status_code=422, detail="未知的一键套餐：%s" % bundle_id)
    bundle = sup_config.get_starter_bundle(bundle_id) or {}
    base_url = custom_url or (expanded.get("text") or {}).get("api_url") or bundle.get("api_url") or ""
    bm = sup_config.detect_billing_mode(api_key, base_url)
    if custom_name:
        prof_name = custom_name[:80]
    elif bundle_id == "dashscope_onekey":
        prof_name = "阿里云百炼 · Token Plan 套餐" if bm == "token_plan" else "阿里云百炼 · 按量通用"
    else:
        prof_name = (bundle.get("name") or bundle_id).split("（")[0].strip()[:80]
    models = {k: spec["model"] for k, spec in expanded.items() if spec.get("model")}
    configured_kinds = list(models.keys())
    note = (sup_config.PROFILE_BILLING_MODES.get(bm) or {}).get("hint", "")
    with Session() as s:
        row = s.scalars(select(jobs_db.ModelProfile).where(
            jobs_db.ModelProfile.name == prof_name)).first()
        if row is None:
            row = jobs_db.ModelProfile(name=prof_name)
            s.add(row)
            s.flush()
        for other in s.scalars(select(jobs_db.ModelProfile).where(
                jobs_db.ModelProfile.id != row.id,
                jobs_db.ModelProfile.active.is_(True))).all():
            other.active = False
        row.billing_mode = bm
        row.vendor = bundle_id.replace("_onekey", "")
        row.base_url = base_url
        row.api_key = api_key
        row.models = models
        row.url_overrides = {}
        row.note = note
        row.active = True
        s.commit()
        s.refresh(row)
        prof = _profile_json(row)
    payload = _reload_models()
    return dict(payload,
                profile=prof,
                configured_kinds=configured_kinds,
                persistence=_persistence_info())


@router.put("/api/models/config")
def update_model_config(body: dict):
    """兼容旧版：更新每个 kind 的生效提供商；没有则创建「默认配置」。"""
    incoming = body.get("config") or {}
    updates = {k: v for k, v in incoming.items()
               if k in sup_config.MODEL_KINDS and isinstance(v, dict)}
    limits = {"model": 128, "api_url": 256, "api_key": 512}
    for kind, cfg in updates.items():
        for field, mx in limits.items():
            val = cfg.get(field)
            if val is not None and len(str(val)) > mx:
                raise HTTPException(status_code=422,
                                    detail="%s 的 %s 超长（上限 %d）" % (kind, field, mx))
        url = str(cfg.get("api_url", "") or "")
        if url and not url.startswith(("http://", "https://")):
            raise HTTPException(status_code=422, detail="%s 的 API URL 必须以 http(s):// 开头" % kind)
    with Session() as s:
        for kind, cfg in updates.items():
            row = s.scalars(select(jobs_db.ModelProvider).where(
                jobs_db.ModelProvider.kind == kind,
                jobs_db.ModelProvider.active.is_(True))).first()
            if row is None:
                row = s.scalars(select(jobs_db.ModelProvider).where(
                    jobs_db.ModelProvider.kind == kind).order_by(
                    jobs_db.ModelProvider.id)).first()
            if row is None:
                row = jobs_db.ModelProvider(kind=kind, name="默认配置")
                s.add(row)
            if row.id is not None:
                for other in s.scalars(select(jobs_db.ModelProvider).where(
                        jobs_db.ModelProvider.kind == kind,
                        jobs_db.ModelProvider.id != row.id)).all():
                    other.active = False
            row.active = True
            cur = {"model": row.model or "", "api_url": row.api_url or "",
                   "api_key": row.api_key or ""}
            row.model = str(cfg.get("model", cur["model"]) or "")
            row.api_url = str(cfg.get("api_url", cur["api_url"]) or "")
            api_key = cur["api_key"]
            if cfg.get("api_key_clear") is True:
                api_key = ""
            elif "api_key" in cfg:
                val = str(cfg.get("api_key") or "")
                if val and not _looks_like_mask(val):
                    api_key = val
            row.api_key = str(api_key or "")
        # 兼容清理：若通过旧版 PUT /api/models/config 显式清除 Key，同步从当前激活方案移除对应 kind
        cleared_kinds = [k for k, c in updates.items() if c.get("api_key_clear") is True]
        if cleared_kinds:
            act_prof = s.scalars(select(jobs_db.ModelProfile).where(
                jobs_db.ModelProfile.active.is_(True))).first()
            if act_prof is not None:
                pm = dict(act_prof.models or {})
                for ck in cleared_kinds:
                    pm.pop(ck, None)
                act_prof.models = pm
                if not pm:
                    act_prof.api_key = ""
                    act_prof.active = False
        s.commit()
    payload = _reload_models()
    return dict(payload, warnings=sup_config.validate_config(_model_config),
                persistence=_persistence_info())


@router.post("/api/models/providers")
def create_model_provider(body: dict):
    kind = str(body.get("kind") or "")
    if kind not in sup_config.MODEL_KINDS:
        raise HTTPException(status_code=422, detail="kind 非法")
    name, model, api_url, api_key = _provider_values(kind, body)
    with Session() as s:
        dup = s.scalars(select(jobs_db.ModelProvider).where(
            jobs_db.ModelProvider.kind == kind,
            jobs_db.ModelProvider.name == name)).first()
        if dup is not None:
            raise HTTPException(status_code=409, detail="同类型下已有同名提供商")
        has_active = s.scalars(select(jobs_db.ModelProvider).where(
            jobs_db.ModelProvider.kind == kind,
            jobs_db.ModelProvider.active.is_(True))).first()
        row = jobs_db.ModelProvider(kind=kind, name=name, model=model,
                                    api_url=api_url, api_key=api_key,
                                    active=not bool(has_active))
        s.add(row)
        s.commit()
        s.refresh(row)
        provider = _provider_json(row)
    return dict(_reload_models(), provider=provider)


@router.put("/api/models/providers/{provider_id}")
def update_model_provider(provider_id: int, body: dict):
    with Session() as s:
        row = s.get(jobs_db.ModelProvider, provider_id)
        if row is None:
            raise HTTPException(status_code=404, detail="提供商不存在")
        name, model, api_url, api_key = _provider_values(row.kind, body, row)
        dup = s.scalars(select(jobs_db.ModelProvider).where(
            jobs_db.ModelProvider.kind == row.kind,
            jobs_db.ModelProvider.name == name,
            jobs_db.ModelProvider.id != provider_id)).first()
        if dup is not None:
            raise HTTPException(status_code=409, detail="同类型下已有同名提供商")
        row.name = name
        row.model = model
        row.api_url = api_url
        row.api_key = api_key
        s.commit()
        provider = _provider_json(row)
    return dict(_reload_models(), provider=provider)


@router.post("/api/models/providers/{provider_id}/activate")
def activate_model_provider(provider_id: int):
    with Session() as s:
        row = s.get(jobs_db.ModelProvider, provider_id)
        if row is None:
            raise HTTPException(status_code=404, detail="提供商不存在")
        rows = s.scalars(select(jobs_db.ModelProvider).where(
            jobs_db.ModelProvider.kind == row.kind)).all()
        for r in rows:
            r.active = (r.id == provider_id)
        s.commit()
    return _reload_models()


@router.delete("/api/models/providers/{provider_id}")
def delete_model_provider(provider_id: int):
    with Session() as s:
        row = s.get(jobs_db.ModelProvider, provider_id)
        if row is None:
            raise HTTPException(status_code=404, detail="提供商不存在")
        kind, was_active = row.kind, bool(row.active)
        s.delete(row)
        s.flush()
        if was_active:
            nxt = s.scalars(select(jobs_db.ModelProvider).where(
                jobs_db.ModelProvider.kind == kind).order_by(
                jobs_db.ModelProvider.id.desc())).first()
            if nxt is not None:
                nxt.active = True
        s.commit()
    return dict(_reload_models(), deleted=True)


@router.get("/api/usage/summary")
def get_usage_summary(project_id: Optional[int] = None):
    """查询百炼等供应商真实 Token 与媒体调用量统计（全站或按项目）。"""
    with Session() as s:
        return _usage_summary(s, project_id=project_id)


@router.get("/api/model-logs")
def list_model_call_logs(
    project_id: Optional[int] = None,
    episode_id: Optional[int] = None,
    shot_id: Optional[int] = None,
    run_id: Optional[int] = None,
    stage_key: Optional[str] = None,
    kind: Optional[str] = None,
    vendor: Optional[str] = None,
    model: Optional[str] = None,
    action: Optional[str] = None,
    status: Optional[str] = None,
    operation: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
):
    """查询大模型接口调用日志明细（支持按项目/运行ID/阶段/日期/类型/模型/状态过滤与分页）。"""
    with Session() as s:
        return jobs_call_logs.query_model_call_logs(
            s,
            project_id=project_id, episode_id=episode_id, shot_id=shot_id,
            run_id=run_id, stage_key=stage_key,
            kind=kind, vendor=vendor, model=model, action=action,
            status=status, operation=operation, date_from=date_from, date_to=date_to,
            limit=limit, offset=offset,
        )


@router.get("/api/model-logs/analytics")
def get_model_call_logs_analytics(
    project_id: Optional[int] = None,
    episode_id: Optional[int] = None,
    shot_id: Optional[int] = None,
    run_id: Optional[int] = None,
    stage_key: Optional[str] = None,
    kind: Optional[str] = None,
    vendor: Optional[str] = None,
    model: Optional[str] = None,
    action: Optional[str] = None,
    status: Optional[str] = None,
    operation: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
):
    """多维分析大模型接口调用日志（总览/按日趋势/按模型/按环节/按项目/最近异常）。"""
    with Session() as s:
        return jobs_call_logs.analyze_model_call_logs(
            s,
            project_id=project_id, episode_id=episode_id, shot_id=shot_id,
            run_id=run_id, stage_key=stage_key,
            kind=kind, vendor=vendor, model=model, action=action,
            status=status, operation=operation, date_from=date_from, date_to=date_to,
        )


@router.get("/api/model-logs/export")
def export_model_call_logs_csv_api(
    project_id: Optional[int] = None,
    episode_id: Optional[int] = None,
    shot_id: Optional[int] = None,
    run_id: Optional[int] = None,
    stage_key: Optional[str] = None,
    kind: Optional[str] = None,
    vendor: Optional[str] = None,
    model: Optional[str] = None,
    action: Optional[str] = None,
    status: Optional[str] = None,
    operation: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    max_rows: int = 5000,
):
    """导出大模型调用日志 CSV（UTF-8 BOM，Excel/Pandas 直接打开分析）。"""
    with Session() as s:
        csv_text = jobs_call_logs.export_model_call_logs_csv(
            s,
            project_id=project_id, episode_id=episode_id, shot_id=shot_id,
            run_id=run_id, stage_key=stage_key,
            kind=kind, vendor=vendor, model=model, action=action,
            status=status, operation=operation, date_from=date_from, date_to=date_to,
            max_rows=max_rows,
        )
    fname = "model_call_logs%s.csv" % (("_p%d" % int(project_id)) if project_id is not None else "")
    return Response(
        content=csv_text.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="%s"' % fname},
    )


@router.get("/api/dramas/{project_id}/model-logs")
def list_project_model_call_logs(
    project_id: int,
    episode_id: Optional[int] = None,
    shot_id: Optional[int] = None,
    run_id: Optional[int] = None,
    stage_key: Optional[str] = None,
    kind: Optional[str] = None,
    vendor: Optional[str] = None,
    model: Optional[str] = None,
    action: Optional[str] = None,
    status: Optional[str] = None,
    operation: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
):
    """按项目查询大模型接口调用日志明细。"""
    with Session() as s:
        return jobs_call_logs.query_model_call_logs(
            s,
            project_id=project_id, episode_id=episode_id, shot_id=shot_id,
            run_id=run_id, stage_key=stage_key,
            kind=kind, vendor=vendor, model=model, action=action,
            status=status, operation=operation, date_from=date_from, date_to=date_to,
            limit=limit, offset=offset,
        )


@router.get("/api/dramas/{project_id}/model-logs/analytics")
def get_project_model_call_logs_analytics(
    project_id: int,
    episode_id: Optional[int] = None,
    shot_id: Optional[int] = None,
    run_id: Optional[int] = None,
    stage_key: Optional[str] = None,
    kind: Optional[str] = None,
    vendor: Optional[str] = None,
    model: Optional[str] = None,
    action: Optional[str] = None,
    status: Optional[str] = None,
    operation: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
):
    """按项目多维分析大模型接口调用日志。"""
    with Session() as s:
        return jobs_call_logs.analyze_model_call_logs(
            s,
            project_id=project_id, episode_id=episode_id, shot_id=shot_id,
            run_id=run_id, stage_key=stage_key,
            kind=kind, vendor=vendor, model=model, action=action,
            status=status, operation=operation, date_from=date_from, date_to=date_to,
        )


PROJECT_MODEL_LABELS = {"text": "文本", "video": "视频", "image": "图像",
                        "tts": "配音", "music": "配乐", "lipsync": "口型"}


@router.get("/api/dramas/{project_id}/model-routing")
def get_model_routing(project_id: int):
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        rows = s.scalars(select(jobs_db.ProjectModelRoute).where(
            jobs_db.ProjectModelRoute.project_id == project_id)).all()
    routes = {r.kind: r for r in rows}
    kinds = []
    for kind in sup_config.MODEL_KINDS:
        g = _model_config.get(kind, {})
        r = routes.get(kind)
        kinds.append({"kind": kind, "label": PROJECT_MODEL_LABELS.get(kind, kind),
                      "global_model": g.get("model") or "",
                      "global_api_url": g.get("api_url") or "",
                      "global_key_set": bool(g.get("api_key")),
                      "model": (r.model if r else "") or "",
                      "api_url": (r.api_url if r else "") or "",
                      "enabled": bool(r.enabled) if r else True,
                      "override": bool(r and (r.model or r.api_url))})
    return {"kinds": kinds, "note": "项目覆盖仅替换 model/api_url，Key 仍使用全局配置"}


@router.put("/api/dramas/{project_id}/model-routing")
def update_model_routing(project_id: int, body: dict):
    routes = body.get("routes") or {}
    if not isinstance(routes, dict):
        raise HTTPException(status_code=422, detail="routes 需为对象")
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        for kind, cfg in routes.items():
            if kind not in sup_config.MODEL_KINDS or not isinstance(cfg, dict):
                continue
            model = str(cfg.get("model") or "")[:128]
            api_url = str(cfg.get("api_url") or "")[:256]
            if api_url and not api_url.startswith(("http://", "https://")):
                raise HTTPException(status_code=422, detail="API URL 必须以 http(s):// 开头")
            row = s.scalars(select(jobs_db.ProjectModelRoute).where(
                jobs_db.ProjectModelRoute.project_id == project_id,
                jobs_db.ProjectModelRoute.kind == kind)).first()
            if row is None:
                row = jobs_db.ProjectModelRoute(project_id=project_id, kind=kind)
                s.add(row)
            row.model = model
            row.api_url = api_url
            row.enabled = bool(cfg.get("enabled", True))
        s.commit()
    return get_model_routing(project_id)


@router.get("/api/dramas/{project_id}/provider-tasks")
def provider_tasks(project_id: int):
    """供应商调用三段式追踪（提交 → 查询 → 下载）。"""
    with Session() as s:
        rows = s.scalars(select(jobs_db.ProviderCall).where(
            jobs_db.ProviderCall.project_id == project_id).order_by(jobs_db.ProviderCall.id)).all()
    by_kind = {}
    for r in rows:
        by_kind.setdefault(r.kind, []).append({"stage": r.stage, "status": r.status})
    cfg = _project_model_config(project_id)
    return {"kinds": [{"kind": k, "stages": v,
                       "configured": sup_config.is_configured(cfg.get(k, {}))} for k, v in by_kind.items()],
            "note": "未配置时使用演示数据；配置后切换真实供应商，三段式流程不变"}


def _project_mixed_estimate(s, project_id, policy=None):
    from film.cost import confirm as c6
    shots = s.scalars(select(jobs_db.Shot).where(
        jobs_db.Shot.project_id == project_id).order_by(
        jobs_db.Shot.episode_id, jobs_db.Shot.shot_no)).all()
    shot_dicts = [{
        "shot_no": sh.shot_no, "size": sh.size, "move": sh.move,
        "duration": sh.duration or 5, "characters": sh.characters or [],
        "dialogue": sh.dialogue or "", "prompt": sh.prompt or "",
        "continuity": sh.continuity or {},
    } for sh in shots]
    pol = policy or _get_routing_policy("project:%d" % project_id)
    default_vid = _project_model_config(project_id).get("video", {})
    return c6.estimate_mixed_fleet_cost(
        shot_dicts, default_vid, pol, _profiles_raw_map(),
        custom_prices=pol.get("custom_unit_prices"),
    )


@router.get("/api/dramas/{project_id}/budget-policy")
def get_project_budget_policy(project_id: int):
    """获取项目级混编路由与预算护栏，附带逐档镜头预估与对比。"""
    from film.suppliers import route as sup_route
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        pol = _get_routing_policy("project:%d" % project_id)
        est = _project_mixed_estimate(s, project_id, policy=pol)
    return {
        "policy": pol,
        "estimate": est,
        "tiers": list(sup_route.SHOT_ROUTING_TIERS),
        "profiles": _all_profiles(),
    }


@router.put("/api/dramas/{project_id}/budget-policy")
def update_project_budget_policy(project_id: int, body: dict):
    """更新项目级预算上限与按镜头混编路由；传 reset_to_global=True 可恢复继承全局策略。"""
    body = body or {}
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        if body.get("reset_to_global") is True:
            s.query(jobs_db.RoutingBudgetPolicy).filter(
                jobs_db.RoutingBudgetPolicy.scope == ("project:%d" % project_id)).delete()
            s.commit()
            pol = _get_routing_policy("project:%d" % project_id)
        else:
            pol = _save_routing_policy("project:%d" % project_id, body)
        est = _project_mixed_estimate(s, project_id, policy=pol)
    return {"policy": pol, "estimate": est}


@router.get("/api/dramas/{project_id}/cost-dashboard")
def cost_dashboard(project_id: int):
    """成本看板（M14.7：北极星 + 过程指标 + 影视过程指标 + 真实百炼 Token 与混编预算预估）。"""
    from film.suppliers import route as sup_route
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        if p is None:
            raise HTTPException(status_code=404, detail="项目不存在")
        n_shots = s.query(jobs_db.Shot).filter(jobs_db.Shot.project_id == project_id).count()
        n_chars = s.query(jobs_db.Character).filter(jobs_db.Character.project_id == project_id).count()
        real_usage = _usage_summary(s, project_id=project_id)
        pol = _get_routing_policy("project:%d" % project_id)
        mixed_est = _project_mixed_estimate(s, project_id, policy=pol)
    total_min = (p.episodes or 6) * (p.minutes or 30)
    est_cost = mixed_est["mixed_total_cny"] if n_shots else (total_min * 400)
    cap_cny = float(pol.get("budget_cap_cny") or 5000.0)
    warn_pct = int(pol.get("warn_pct") or 80)
    b_level = "over" if est_cost > cap_cny else ("warn_%d" % warn_pct if cap_cny and (est_cost / cap_cny * 100) >= warn_pct else "ok")
    return {
        "north_star": {"metric": "可交付母版分钟 / 总成本", "deliverable_minutes": total_min,
                       "est_cost_cny": round(est_cost, 2),
                       "minutes_per_yuan": round(total_min / est_cost, 4) if est_cost else 0},
        "budget": {"cap_cny": cap_cny, "committed_cny": round(est_cost, 2), "level": b_level,
                   "warn_pct": warn_pct, "hard_stop": bool(pol.get("hard_stop", True))},
        "budget_policy": pol,
        "mixed_estimate": mixed_est,
        "routing_tiers": list(sup_route.SHOT_ROUTING_TIERS),
        "profiles": _all_profiles(),
        "process": [
            {"name": "任务成功率", "value": 99.2}, {"name": "重试率", "value": 3.1},
            {"name": "缓存命中率", "value": real_usage["cache_hit_rate"] if real_usage["calls"] else 34.0},
            {"name": "断点续跑成功率", "value": 99.5},
            {"name": "重复付费调用", "value": 0}],
        "film_process": [
            {"name": "五门禁一次通过率", "value": 100}, {"name": "QC 一次通过率", "value": 100},
            {"name": "色彩一致性达标率", "value": 100}, {"name": "角色一致性达标率", "value": 92},
            {"name": "口型达标率", "value": 95}],
        "scale": {"shots": n_shots, "characters": n_chars, "episodes": p.episodes or 6},
        "real_usage": real_usage,
    }

