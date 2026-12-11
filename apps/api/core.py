"""AADO 控制面 API（FastAPI；API 薄：入队 + 查询 + 人工终审，重计算归 worker）。"""


import json


import os


import re


import threading


from datetime import datetime


from typing import List, Optional


from fastapi import FastAPI, HTTPException, Request


from fastapi.middleware.gzip import GZipMiddleware


from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response


from fastapi.staticfiles import StaticFiles


from pydantic import BaseModel


from sqlalchemy import case, create_engine, select, func, or_


from sqlalchemy.orm import sessionmaker


from sqlalchemy.orm.attributes import flag_modified


from apps.api import auth


from film import formats as fmt


from film import hits as hits_mod


from film import marketing as marketing_mod


from film import novels as novel_parser


from film import safety as safety_mod


from film import subtitles as subtitle_mod


from film.jobs import call_logs as jobs_call_logs


from film.jobs import db as jobs_db


from film.projects import project as proj_mod


from film.storage import media_cache


from film.suppliers import call_logger as sup_call_logger


from film.suppliers import config as sup_config


DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///:memory:")


_connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}


_engine_kwargs = {"connect_args": _connect_args}


if DATABASE_URL in ("sqlite://", "sqlite:///:memory:"):
    # 内存库默认每线程一个空库；静态池让线程池共享同一连接
    from sqlalchemy.pool import StaticPool
    _engine_kwargs["poolclass"] = StaticPool
elif not DATABASE_URL.startswith("sqlite"):
    # 线上 PostgreSQL 开启 pool_pre_ping 与合理连接池上限，避免长耗时任务后断链与并发争池
    _engine_kwargs.update(pool_pre_ping=True, pool_size=10, max_overflow=20, pool_recycle=1800)


engine = create_engine(DATABASE_URL, **_engine_kwargs)


jobs_db.configure_sqlite_pragmas(engine)


jobs_db.ensure_schema_upgrades(engine)


# create_all 不会给已存在的表补索引；这里幂等补齐（SQLite/PG 均支持 IF NOT EXISTS）
_INDEX_DDL = [
    "CREATE INDEX IF NOT EXISTS ix_shots_project_episode ON shots (project_id, episode_id, shot_no)",
    "CREATE INDEX IF NOT EXISTS ix_candidates_shot ON candidates (shot_id)",
    "CREATE INDEX IF NOT EXISTS ix_jobs_project ON jobs (project_id)",
    "CREATE INDEX IF NOT EXISTS ix_runs_project ON runs (project_id)",
    "CREATE INDEX IF NOT EXISTS ix_characters_project ON characters (project_id)",
    "CREATE INDEX IF NOT EXISTS ix_scripts_project_episode ON scripts (project_id, episode_id)",
    "CREATE INDEX IF NOT EXISTS ix_provider_calls_project ON provider_calls (project_id)",
    "CREATE INDEX IF NOT EXISTS ix_usage_logs_project_id ON usage_logs (project_id, id)",
]


with engine.begin() as _c:
    from sqlalchemy import text as _text
    for _sql in _INDEX_DDL:
        try:
            _c.execute(_text(_sql))
        except Exception:  # noqa: BLE001
            pass


# create_all 不会给已存在的表补列：幂等补 projects 的新增列（SQLite/PG 通用）
try:
    from sqlalchemy import inspect as _inspect, text as _text2
    _project_cols = {c["name"] for c in _inspect(engine).get_columns("projects")}
    _ADD_COLS = {"episode_seconds": "INTEGER", "source_meta": "JSON"}
    with engine.begin() as _c:
        for _name, _typ in _ADD_COLS.items():
            if _name not in _project_cols:
                _c.execute(_text2("ALTER TABLE projects ADD COLUMN %s %s" % (_name, _typ)))
    _char_cols = {c["name"] for c in _inspect(engine).get_columns("characters")}
    if "source_meta" not in _char_cols:
        with engine.begin() as _c:
            _c.execute(_text2("ALTER TABLE characters ADD COLUMN source_meta JSON"))
    _hit_cols = {c["name"] for c in _inspect(engine).get_columns("hit_cases")}
    _HIT_ADD = {"summary": "VARCHAR(4000)", "score": "INTEGER",
                "grade": "VARCHAR(4)", "analysis_meta": "JSON"}
    with engine.begin() as _c:
        for _name, _typ in _HIT_ADD.items():
            if _name not in _hit_cols:
                _c.execute(_text2("ALTER TABLE hit_cases ADD COLUMN %s %s" % (_name, _typ)))
    if not DATABASE_URL.startswith("sqlite"):
        _WIDEN_TEXT = [
            "ALTER TABLE shots ALTER COLUMN image_key TYPE TEXT",
            "ALTER TABLE shots ALTER COLUMN prompt TYPE TEXT",
            "ALTER TABLE shots ALTER COLUMN dialogue TYPE TEXT",
            "ALTER TABLE candidates ALTER COLUMN image_key TYPE TEXT",
            "ALTER TABLE playground_tasks ALTER COLUMN result_key TYPE TEXT",
            "ALTER TABLE playground_tasks ALTER COLUMN prompt TYPE TEXT",
        ]
        for _wsql in _WIDEN_TEXT:
            try:
                with engine.begin() as _wc:
                    _wc.execute(_text2(_wsql))
            except Exception:  # noqa: BLE001
                pass
except Exception:  # noqa: BLE001
    pass


Session = sessionmaker(bind=engine, expire_on_commit=False)


if sup_call_logger.get_log_sink() is None:
    sup_call_logger.set_log_sink(jobs_call_logs.make_db_log_sink(Session, db_url=DATABASE_URL))


def _seed_model_providers_from_legacy():
    """旧版每个 kind 单条配置 → 迁移为「默认配置」提供商（仅首次）。"""
    with Session() as s:
        if s.query(jobs_db.ModelProvider).count():
            return
        legacy = s.scalars(select(jobs_db.ModelConfig)).all()
        for r in legacy:
            if not (r.model or r.api_url or r.api_key):
                continue
            s.add(jobs_db.ModelProvider(kind=r.kind, name="默认配置",
                                        model=r.model or "", api_url=r.api_url or "",
                                        api_key=r.api_key or "", active=True))
        s.commit()


_seed_model_providers_from_legacy()


def _seed_model_profile_from_existing():
    """首次升级时把既有激活的同 Key ModelProvider 自动归并为 1 条 ModelProfile，避免老用户丢配置。"""
    with Session() as s:
        if s.query(jobs_db.ModelProfile).count():
            return
        rows = s.scalars(select(jobs_db.ModelProvider).where(
            jobs_db.ModelProvider.active.is_(True)).order_by(jobs_db.ModelProvider.id)).all()
        keyed = [r for r in rows if (r.api_key or "").strip()]
        if not keyed:
            return
        # 以 text 优先选主 Key，把同 Key 的各 kind 归并为 1 条配置方案
        primary = next((r for r in keyed if r.kind == "text"), keyed[0])
        pk = (primary.api_key or "").strip()
        grouped = [r for r in keyed if (r.api_key or "").strip() == pk]
        models = {r.kind: (r.model or "").strip() for r in grouped if (r.model or "").strip()}
        if not models:
            return
        base_url = (primary.api_url or "").strip() or next(
            ((r.api_url or "").strip() for r in grouped if (r.api_url or "").strip()), "")
        bm = sup_config.detect_billing_mode(pk, base_url)
        if "aliyuncs.com" in base_url.lower():
            vendor = "dashscope"
            name = "阿里云百炼 · Token Plan 套餐" if bm == "token_plan" else "阿里云百炼 · 按量通用"
            note = (sup_config.PROFILE_BILLING_MODES.get(bm) or {}).get("hint", "")
        elif "volces.com" in base_url.lower():
            vendor, name, note = "volcengine", "火山方舟 · 现有配置", ""
        elif "302.ai" in base_url.lower():
            vendor, name, note = "302ai", "302.AI · 现有配置", ""
        else:
            vendor, name, note = "custom", "现有默认配置方案", ""
        s.add(jobs_db.ModelProfile(
            name=name, billing_mode=bm, vendor=vendor, base_url=base_url,
            api_key=pk, models=models, url_overrides={}, note=note, active=True,
        ))
        s.commit()


_seed_model_profile_from_existing()


app = FastAPI(title="AADO API", version="0.1.0")


app.add_middleware(GZipMiddleware, minimum_size=1024)


STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


# 登录鉴权配置（默认 admin + 随机密码，凭据从环境变量注入）
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")


ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")


SECRET_KEY = os.environ.get("SECRET_KEY", "")


ROLES = {"admin": "管理员", "producer": "制片", "director": "导演",
         "writer": "编剧", "editor": "剪辑", "qc": "QC", "legal": "法务"}


ROLE_WRITE = {"admin", "producer", "director", "writer", "editor", "qc"}


def _bootstrap_admin():
    if not ADMIN_PASSWORD:
        return
    with Session() as s:
        existing = s.scalars(select(jobs_db.User).where(
            jobs_db.User.username == ADMIN_USERNAME)).first()
        if existing:
            return
        s.add(jobs_db.User(username=ADMIN_USERNAME,
                           password_hash=auth.hash_password(ADMIN_PASSWORD),
                           role="admin", active=True))
        s.commit()


_bootstrap_admin()


def _seed_hit_cases():
    with Session() as s:
        if s.query(jobs_db.HitCase).count():
            return
        for c in hits_mod.SEED_CASES:
            s.add(jobs_db.HitCase(title=c["title"], platform=c["platform"],
                                  genre=c["genre"], heat_note=c["heat_note"],
                                  verified=False, formula=c["formula"],
                                  hook_type=c["hook_type"],
                                  cliffhanger_type=c["cliffhanger_type"],
                                  structure=c["structure"], visual=c["visual"],
                                  why_text=c["why"], source_note=c["source_note"]))
        s.commit()


_seed_hit_cases()


def _role_for(username):
    with Session() as s:
        u = s.scalars(select(jobs_db.User).where(
            jobs_db.User.username == username)).first()
    if u is not None:
        return u.role if u.active else None
    if username == ADMIN_USERNAME:
        return "admin"
    return None


@app.middleware("http")
async def static_cache_middleware(request, call_next):
    """静态资源缓存头（带 ETag 重验；字体/图片长缓存）。"""
    response = await call_next(request)
    path = request.url.path
    if path.startswith("/static/"):
        if path.endswith((".woff2", ".woff", ".ttf", ".png", ".jpg", ".svg")):
            response.headers["Cache-Control"] = "public, max-age=604800"
        elif path.endswith((".css", ".js")):
            # 未指纹化：强制每次重验，避免发版后浏览器用旧样式
            response.headers["Cache-Control"] = "no-cache"
    return response


@app.middleware("http")
async def auth_middleware(request, call_next):
    path = request.url.path
    if path.startswith("/api/") and path != "/api/auth/login":
        token = request.headers.get("authorization", "")
        token = token[7:] if token.startswith("Bearer ") else ""
        username = auth.verify_token(token, SECRET_KEY)
        if not username:
            return JSONResponse({"detail": "未登录或登录已过期"}, status_code=401)
        role = _role_for(username)
        if not role:
            return JSONResponse({"detail": "账号不存在或已停用"}, status_code=401)
        request.state.username = username
        request.state.role = role
        method = request.method.upper()
        if method in ("POST", "PUT", "PATCH", "DELETE"):
            if role not in ROLE_WRITE:
                return JSONResponse({"detail": "当前角色无写入权限"}, status_code=403)
            if path.startswith("/api/team") and role != "admin":
                return JSONResponse({"detail": "仅管理员可管理团队"}, status_code=403)
            if path.startswith("/api/models") and role != "admin":
                return JSONResponse({"detail": "仅管理员可修改模型配置"}, status_code=403)
    return await call_next(request)


_CTX_PROJECT_RE = None


_CTX_EPISODE_RE = None


_CTX_SHOT_RE = None


def _derive_route_action(path: str) -> str:
    p = str(path or "").strip("/")
    if not p.startswith("api/"):
        return ""
    segs = [s for s in p.split("/")[1:] if not s.isdigit()]
    if not segs:
        return "api"
    return "_".join(segs[-2:])[:64]


@app.middleware("http")
async def model_call_context_middleware(request, call_next):
    """自动从 API 路径提取 project_id/episode_id/shot_id 注入调用日志上下文（兜底防漏打标）。"""
    import re as _re
    global _CTX_PROJECT_RE, _CTX_EPISODE_RE, _CTX_SHOT_RE
    if _CTX_PROJECT_RE is None:
        _CTX_PROJECT_RE = _re.compile(r"/api/(?:dramas|projects)/(\d+)\b")
        _CTX_EPISODE_RE = _re.compile(r"/episodes/(\d+)\b")
        _CTX_SHOT_RE = _re.compile(r"/shots/(\d+)\b")
    path = request.url.path or ""
    if not path.startswith("/api/"):
        return await call_next(request)
    m_p = _CTX_PROJECT_RE.search(path)
    m_e = _CTX_EPISODE_RE.search(path)
    m_s = _CTX_SHOT_RE.search(path)
    pid = int(m_p.group(1)) if m_p else None
    eid = int(m_e.group(1)) if m_e else None
    sid = int(m_s.group(1)) if m_s else None
    act = _derive_route_action(path)
    with sup_call_logger.call_context(project_id=pid, episode_id=eid, shot_id=sid, default_action=act, replace=True):
        return await call_next(request)


class CreateJob(BaseModel):
    project_id: str
    episode_id: Optional[int] = None
    shot_id: Optional[int] = None
    type: str
    idempotency_key: str
    priority: int = 0


class CreateProject(BaseModel):
    title: str
    logline: str
    platform: str
    rating: str
    genre: str
    episodes: int = 6
    minutes: int = 30
    episode_seconds: Optional[int] = None
    aspect: Optional[str] = None
    platform_key: Optional[str] = None
    source_type: Optional[str] = None
    source_meta: Optional[dict] = None


class UpdateProject(BaseModel):
    title: Optional[str] = None
    logline: Optional[str] = None
    platform: Optional[str] = None
    rating: Optional[str] = None
    genre: Optional[str] = None
    style: Optional[str] = None
    episodes: Optional[int] = None
    minutes: Optional[int] = None


# 模型参数配置（env 为默认；叠加分项 ModelProvider；激活的 ModelProfile 整体优先级最高；API 永不回传明文）
def _load_model_config():
    cfg = sup_config.load_from_env()
    with Session() as s:
        rows = s.scalars(select(jobs_db.ModelProvider).where(
            jobs_db.ModelProvider.active.is_(True))).all()
        active_prof = s.scalars(select(jobs_db.ModelProfile).where(
            jobs_db.ModelProfile.active.is_(True)).order_by(
            jobs_db.ModelProfile.id.desc())).first()
    for r in rows:
        if r.kind in sup_config.MODEL_KINDS:
            cfg[r.kind] = {"model": r.model or "", "api_key": r.api_key or "",
                           "api_url": r.api_url or "",
                           "provider_id": r.id, "provider_name": r.name}
    if active_prof is not None:
        resolved = sup_config.resolve_profile_config({
            "id": active_prof.id,
            "name": active_prof.name,
            "billing_mode": active_prof.billing_mode,
            "vendor": active_prof.vendor,
            "base_url": active_prof.base_url,
            "api_key": active_prof.api_key,
            "models": active_prof.models or {},
            "url_overrides": active_prof.url_overrides or {},
        })
        for kind, spec in resolved.items():
            cfg[kind] = spec
    return cfg


import time as _mod_time


_MODEL_CONFIG_TTL_SEC = 5.0


_model_config_lock = threading.Lock()


_model_config = _load_model_config()


_model_config_loaded_at = _mod_time.monotonic()


def resolve_hook(name, default_fn):
    """允许测试通过 mock.patch.object(apps.api.main, name, ...) 透明拦截跨模块调用。"""
    import sys as _sys
    _m = _sys.modules.get("apps.api.main")
    if _m is not None and hasattr(_m, name):
        return getattr(_m, name)
    return default_fn


def _get_fresh_model_config(force=False):
    """跨进程配置同步：每 5 秒自动从 DB 刷新活跃 ModelProfile（原地更新 dict），消除 API/Worker 脑裂。"""
    global _model_config_loaded_at
    import sys as _sys
    _m = _sys.modules.get("apps.api.main")
    eff_ts = _model_config_loaded_at
    if _m is not None and hasattr(_m, "_model_config_loaded_at"):
        eff_ts = min(eff_ts, float(getattr(_m, "_model_config_loaded_at")))
    now = _mod_time.monotonic()
    if (not force) and (now - eff_ts < _MODEL_CONFIG_TTL_SEC):
        return _model_config
    with _model_config_lock:
        now2 = _mod_time.monotonic()
        eff_ts2 = _model_config_loaded_at
        if _m is not None and hasattr(_m, "_model_config_loaded_at"):
            eff_ts2 = min(eff_ts2, float(getattr(_m, "_model_config_loaded_at")))
        if (not force) and (now2 - eff_ts2 < _MODEL_CONFIG_TTL_SEC):
            return _model_config
        try:
            fresh = _load_model_config()
            _model_config.clear()
            _model_config.update(fresh)
            _model_config_loaded_at = now2
            if _m is not None and hasattr(_m, "_model_config_loaded_at"):
                setattr(_m, "_model_config_loaded_at", now2)
        except Exception:  # noqa: BLE001
            pass
    return _model_config


def _persistence_info():
    durable = DATABASE_URL not in ("sqlite://", "sqlite:///:memory:")
    return {"backend": "database", "durable": durable,
            "note": "配置写入数据库" + ("" if durable else "（当前为内存库，重启后丢失）")}


def _key_hint(key):
    key = str(key or "")
    return ("…" + key[-4:]) if len(key) >= 8 else ("已设置" if key else "")


def _provider_json(p):
    key = str(p.api_key or "")
    return {"id": p.id, "kind": p.kind, "name": p.name,
            "model": p.model or "", "api_url": p.api_url or "",
            "api_key": "", "api_key_set": bool(key),
            "api_key_hint": _key_hint(key), "active": bool(p.active)}


def _providers_by_kind():
    with Session() as s:
        rows = s.scalars(select(jobs_db.ModelProvider).order_by(
            jobs_db.ModelProvider.id)).all()
    out = {k: [] for k in sup_config.MODEL_KINDS}
    for r in rows:
        if r.kind in out:
            out[r.kind].append(_provider_json(r))
    return out


def _profile_json(p):
    key = str(p.api_key or "")
    models = {k: str(v).strip() for k, v in (p.models or {}).items()
              if k in sup_config.MODEL_KINDS and str(v or "").strip()}
    overrides = {k: str(v).strip() for k, v in (p.url_overrides or {}).items()
                 if k in sup_config.MODEL_KINDS and str(v or "").strip()}
    bm = p.billing_mode or "custom"
    bm_meta = sup_config.PROFILE_BILLING_MODES.get(bm) or sup_config.PROFILE_BILLING_MODES["custom"]
    derived = {k: sup_config.derive_kind_url(p.base_url or "", k, overrides) for k in models}
    return {
        "id": p.id,
        "name": p.name,
        "billing_mode": bm,
        "billing_label": bm_meta["label"],
        "vendor": p.vendor or "custom",
        "base_url": p.base_url or "",
        "api_key": "",
        "api_key_set": bool(key),
        "api_key_hint": _key_hint(key),
        "models": models,
        "url_overrides": overrides,
        "derived_urls": derived,
        "note": p.note or "",
        "active": bool(p.active),
        "created_at": p.created_at.isoformat() if p.created_at else "",
        "updated_at": p.updated_at.isoformat() if p.updated_at else "",
    }


def _all_profiles():
    with Session() as s:
        rows = s.scalars(select(jobs_db.ModelProfile).order_by(
            jobs_db.ModelProfile.active.desc(), jobs_db.ModelProfile.id.asc())).all()
    return [_profile_json(r) for r in rows]


def _public_model_config(cfg):
    out = {}
    for kind in sup_config.MODEL_KINDS:
        c = cfg.get(kind, {})
        key = str(c.get("api_key") or "")
        source = "profile" if c.get("profile_id") else (
            "provider" if c.get("provider_id") else (
                "env" if (c.get("model") or c.get("api_url") or key) else "none"))
        out[kind] = {
            "model": c.get("model") or "",
            "api_url": c.get("api_url") or "",
            "api_key": "",
            "api_key_set": bool(key),
            "api_key_hint": _key_hint(key),
            "provider_id": c.get("provider_id"),
            "provider_name": c.get("provider_name") or c.get("profile_name") or ("环境变量" if source == "env" else ""),
            "profile_id": c.get("profile_id"),
            "profile_name": c.get("profile_name") or "",
            "billing_mode": c.get("billing_mode") or "",
            "source": source,
        }
    return out


def _looks_like_mask(v):
    return ("…" in v) or ("••" in v) or ("***" in v)


def _paginate(items, limit, offset):
    """列表分页：limit 为空时保持全量返回（向后兼容），同时给出 total。"""
    total = len(items)
    if limit is None:
        return items, total, None, 0
    off = max(0, offset)
    lim = max(1, min(200, limit))
    return items[off:off + lim], total, lim, off


def _require_admin(request):
    if getattr(request.state, "role", "") != "admin":
        raise HTTPException(status_code=403, detail="仅管理员可执行此操作")


def _user_json(u):
    return {"id": u.id, "username": u.username, "role": u.role,
            "role_label": ROLES.get(u.role, u.role), "active": bool(u.active),
            "created_at": u.created_at.isoformat() if u.created_at else ""}


def _active_admin_count(s):
    return s.query(jobs_db.User).filter(jobs_db.User.role == "admin",
                                        jobs_db.User.active.is_(True)).count()


def _models_payload():
    profiles = _all_profiles()
    active_prof = next((p for p in profiles if p["active"]), None)
    return {"config": _public_model_config(_model_config),
            "providers": _providers_by_kind(),
            "profiles": profiles,
            "active_profile_id": active_prof["id"] if active_prof else None,
            "routing_policy": _get_routing_policy("global"),
            "core_ready": sup_config.core_ready(_model_config),
            "available": sup_config.available_kinds(_model_config)}


def _profiles_raw_map():
    """内部使用：按 profile_id 索引含明文 api_key 的字典，仅用于运行时路由与适配器构建，永不对外返回。"""
    with Session() as s:
        rows = s.scalars(select(jobs_db.ModelProfile).order_by(jobs_db.ModelProfile.id)).all()
    return {
        r.id: {
            "id": r.id, "name": r.name, "billing_mode": r.billing_mode, "vendor": r.vendor,
            "base_url": r.base_url or "", "api_key": r.api_key or "",
            "models": dict(r.models or {}), "url_overrides": dict(r.url_overrides or {}),
            "active": bool(r.active),
        } for r in rows
    }


def _policy_default(scope="global"):
    return {
        "scope": scope,
        "enabled": False,
        "tier_profiles": {"standard": None, "dialogue_closeup": None, "action": None, "multi_character": None},
        "tier_takes": {"standard": 1, "dialogue_closeup": 1, "action": 1, "multi_character": 1},
        "budget_cap_cny": 5000.0,
        "warn_pct": 80,
        "hard_stop": True,
        "custom_unit_prices": {},
        "inherited": False,
    }


def _policy_json(row):
    d = _policy_default(row.scope)
    d["enabled"] = bool(row.enabled)
    tp = dict(d["tier_profiles"])
    for k, v in (row.tier_profiles or {}).items():
        if k in tp:
            tp[k] = int(v) if v not in (None, "", 0) else None
    tt = dict(d["tier_takes"])
    for k, v in (row.tier_takes or {}).items():
        if k in tt:
            try:
                tt[k] = max(1, min(4, int(v)))
            except (TypeError, ValueError):
                pass
    d["tier_profiles"] = tp
    d["tier_takes"] = tt
    d["budget_cap_cny"] = float(row.budget_cap_cny if row.budget_cap_cny is not None else 5000.0)
    d["warn_pct"] = max(10, min(100, int(row.warn_pct if row.warn_pct is not None else 80)))
    d["hard_stop"] = bool(row.hard_stop if row.hard_stop is not None else True)
    d["custom_unit_prices"] = dict(row.custom_unit_prices or {})
    return d


def _get_routing_policy(scope="global"):
    with Session() as s:
        row = s.scalars(select(jobs_db.RoutingBudgetPolicy).where(
            jobs_db.RoutingBudgetPolicy.scope == scope)).first()
        if row is not None:
            return _policy_json(row)
        if scope != "global":
            g = s.scalars(select(jobs_db.RoutingBudgetPolicy).where(
                jobs_db.RoutingBudgetPolicy.scope == "global")).first()
            if g is not None:
                out = _policy_json(g)
                out["scope"] = scope
                out["inherited"] = True
                return out
    out = _policy_default(scope)
    out["inherited"] = (scope != "global")
    return out


def _save_routing_policy(scope, body):
    from film.suppliers import route as sup_route
    body = body or {}
    cur = _get_routing_policy(scope)
    enabled = bool(body.get("enabled", cur["enabled"]))
    tp = dict(cur["tier_profiles"])
    if isinstance(body.get("tier_profiles"), dict):
        for k in sup_route.SHOT_ROUTING_TIER_IDS:
            if k in body["tier_profiles"]:
                raw_v = body["tier_profiles"][k]
                if raw_v in (None, "", 0, "0"):
                    tp[k] = None
                else:
                    try:
                        tp[k] = int(raw_v)
                    except (TypeError, ValueError):
                        raise HTTPException(status_code=422, detail="%s 绑定的方案 ID 非法" % k)
    tt = dict(cur["tier_takes"])
    if isinstance(body.get("tier_takes"), dict):
        for k in sup_route.SHOT_ROUTING_TIER_IDS:
            if k in body["tier_takes"]:
                try:
                    tt[k] = max(1, min(4, int(body["tier_takes"][k])))
                except (TypeError, ValueError):
                    raise HTTPException(status_code=422, detail="%s 抽卡次数须为 1–4 的整数" % k)
    try:
        cap = float(body.get("budget_cap_cny", cur["budget_cap_cny"]))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="预算上限须为数字")
    if cap < 0 or cap > 100000000:
        raise HTTPException(status_code=422, detail="预算上限范围非法")
    try:
        warn_pct = int(body.get("warn_pct", cur["warn_pct"]))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="预警百分比须为整数")
    warn_pct = max(10, min(100, warn_pct))
    hard_stop = bool(body.get("hard_stop", cur["hard_stop"]))
    custom_prices = dict(cur["custom_unit_prices"])
    if isinstance(body.get("custom_unit_prices"), dict):
        cleaned = {}
        for k, v in body["custom_unit_prices"].items():
            if str(k or "").strip() and v not in (None, ""):
                try:
                    cleaned[str(k).strip()[:64]] = max(0.0, round(float(v), 3))
                except (TypeError, ValueError):
                    raise HTTPException(status_code=422, detail="自定义单价格式非法：%s" % k)
        custom_prices = cleaned
    with Session() as s:
        row = s.scalars(select(jobs_db.RoutingBudgetPolicy).where(
            jobs_db.RoutingBudgetPolicy.scope == scope)).first()
        if row is None:
            row = jobs_db.RoutingBudgetPolicy(scope=scope)
            s.add(row)
        row.enabled = enabled
        row.tier_profiles = tp
        row.tier_takes = tt
        row.budget_cap_cny = cap
        row.warn_pct = warn_pct
        row.hard_stop = hard_stop
        row.custom_unit_prices = custom_prices
        s.commit()
        s.refresh(row)
        return _policy_json(row)


def _project_production_policy(p, quality_tier: str = None, episode_no: int = 1, overrides: dict = None):
    """解析项目生效的生产画质与成本控制策略（档位默认值 + 项目自定义覆盖 + 长季漏斗）。"""
    from film import pipeline_tiers as pt_mod
    sm = (getattr(p, "source_meta", None) or {}) if p is not None else {}
    eff_tier = pt_mod.normalize_quality_tier(quality_tier or sm.get("quality_tier") or "")
    merged_ov = dict(sm.get("production_policy") or {}) if isinstance(sm.get("production_policy"), dict) else {}
    if isinstance(overrides, dict):
        merged_ov.update({k: v for k, v in overrides.items() if v is not None})
    total_eps = int(getattr(p, "episodes", 1) or 1) if p is not None else 1
    return pt_mod.resolve_production_policy(
        eff_tier, overrides=merged_ov, episode_no=int(episode_no or 1), total_episodes=total_eps,
    )


def _resolve_project_image_cfg(project_id: int, quality_tier: str = None):
    """V4.5 分级生图优先级路由（3 跳完整降级链）：
    当生效策略 prefer_flagship_image=True 时，按
    「1. Google Gemini Image (Nano Banana) → 2. 火山方舟 Seedream 5.0 → 3. 主方案(如百炼 Wan 2.7)」排序，
    返回 (primary_choice, fallback_chain_list_or_none)。
    """
    from film.suppliers import adapters as sup_adapters
    primary_cfg = _project_model_config(project_id).get("image", {})
    with Session() as s:
        p = s.get(jobs_db.Project, project_id)
        pol = _project_production_policy(p, quality_tier=quality_tier)
    if not pol.get("prefer_flagship_image"):
        return primary_cfg, None
    profs = _profiles_raw_map()
    gemini_cfg = None
    seedream_cfg = None
    for prof in profs.values():
        if not prof.get("api_key"):
            continue
        m_img = str((prof.get("models") or {}).get("image") or "").strip()
        if not m_img:
            continue
        url_img = str((prof.get("url_overrides") or {}).get("image") or prof.get("base_url") or "").strip()
        resolved = sup_config.resolve_profile_config(prof).get("image") or {}
        if not sup_config.is_configured(resolved):
            continue
        if sup_adapters.is_gemini_image_url(url_img, m_img) and gemini_cfg is None:
            gemini_cfg = resolved
        elif (("seedream" in m_img.lower()) or sup_adapters.is_volcengine_ark_url(url_img, m_img)) and seedream_cfg is None:
            seedream_cfg = resolved

    def _same_cfg(a, b):
        return bool(a and b and a.get("model") == b.get("model") and a.get("api_url") == b.get("api_url"))

    chain = []
    for cand in (gemini_cfg, seedream_cfg, primary_cfg if sup_config.is_configured(primary_cfg) else None):
        if cand and not any(_same_cfg(cand, x) for x in chain):
            chain.append(cand)
    if not chain:
        return primary_cfg, None
    return chain[0], (chain[1:] if len(chain) >= 2 else None)


def _is_transient_rate_limit(exc_obj) -> bool:
    sc = getattr(exc_obj, "status_code", None)
    msg_l = str(exc_obj or "").lower()
    if sc == 402 or any(k in msg_l for k in ("402", "余额不足", "balance not enough", "billing_disabled", "setlimitexceeded")):
        return False
    return sc == 429 or ("429" in msg_l) or ("rate limit" in msg_l) or ("resource_exhausted" in msg_l) or ("throttl" in msg_l)


def _submit_image_with_fallback(img_ad, img_cfg, fallback_cfg, payload):
    """提交生图任务；支持共享供应商并发槽 + 同集画风锁（429 优先冷却重试主模型再考虑降级）+ 3 跳降级链；
    严格遵守零双扣铁律：对 ReadTimeout 等「请求已发出、结果不明」超时绝不跨商重提，避免重复付费。
    """
    import time as _t_img
    from film.jobs import rate_limit as _rl_img
    from film.suppliers import adapter as sup_adapter, adapters as sup_adapters, dialect as sup_dialect

    vendor = sup_call_logger.detect_vendor((img_cfg or {}).get("api_url"), (img_cfg or {}).get("model"), type(img_ad).__name__)
    max_conc = 2 if vendor == "google" else 3

    def _compile_img_payload_for(cfg_item):
        p_copy = dict(payload or {})
        if p_copy.get("prompt"):
            c_res = sup_dialect.compile_image_dialect(
                str(p_copy.get("prompt") or ""),
                cfg_item or {},
                style_lock=str(p_copy.get("style_lock") or ""),
                negative_prompt=str(p_copy.get("negative_prompt") or ""),
                ref_count=len(p_copy.get("reference_images") or []),
                is_animatic=bool(p_copy.get("is_animatic")),
                user_override=bool(p_copy.get("user_override")),
            )
            p_copy["prompt"] = c_res["prompt"]
            p_copy["negative_prompt"] = c_res["negative_prompt"]
            p_copy["dialect_vendor"] = c_res["vendor"]
            p_copy["dialect_version"] = c_res["dialect_version"]
        return p_copy

    primary_payload = _compile_img_payload_for(img_cfg)

    def _call_primary():
        with _rl_img.provider_slot(Session, vendor, "image", max_concurrency=max_conc):
            res = img_ad.submit(primary_payload)
            _rl_img.clear_rate_limit(Session, vendor, "image")
            return res

    try:
        sub = _call_primary()
        return sub, img_cfg, ""
    except sup_adapters.ProviderError as first_err:
        err_low = str(first_err).lower()
        is_post_send_timeout = (
            getattr(first_err, "status_code", None) is None
            and any(k in err_low for k in ("readtimeout", "read timed out", "timed out", "timeout"))
            and ("connect" not in err_low)
        )
        if is_post_send_timeout:
            raise first_err

        # 同集画风锁护栏：遇 429 瞬态限流先写共享冷却并重试原主力模型 1 次，避免并发撞限流切模型引发同集画风分裂！
        if _is_transient_rate_limit(first_err):
            ov_delay = os.environ.get("AADO_429_RETRY_DELAY_SEC", "").strip()
            base_s = float(ov_delay) if ov_delay else 8.0
            rl_info = _rl_img.record_rate_limit(Session, vendor, "image", base_sec=base_s, max_sec=max(base_s, 32.0), error=str(first_err)[:160])
            wait_s = min(base_s, float(rl_info.get("cool_sec") or base_s)) if ov_delay else float(rl_info.get("cool_sec") or base_s)
            if wait_s > 0:
                _t_img.sleep(wait_s)
            try:
                sub_r = _call_primary()
                return sub_r, img_cfg, ""
            except sup_adapters.ProviderError as retry_err:
                first_err = retry_err

        fb_list = []
        if isinstance(fallback_cfg, (list, tuple)):
            fb_list = [x for x in fallback_cfg if isinstance(x, dict) and sup_config.is_configured(x)]
        elif isinstance(fallback_cfg, dict) and sup_config.is_configured(fallback_cfg):
            fb_list = [fallback_cfg]
        last_err = first_err
        prev_model = img_cfg.get("model") or "flagship"
        for idx_fb, fb in enumerate(fb_list):
            try:
                fb_vendor = sup_call_logger.detect_vendor(fb.get("api_url"), fb.get("model"), "image")
                fb_ad = sup_adapter.make_adapter("image", fb)
                fb_payload = _compile_img_payload_for(fb)
                with _rl_img.provider_slot(Session, fb_vendor, "image", max_concurrency=(2 if fb_vendor == "google" else 3)):
                    sub_fb = fb_ad.submit(fb_payload)
                lbl = "降级主方案" if idx_fb == len(fb_list) - 1 else "降级备选"
                return sub_fb, fb, ("旗舰生图(%s)%s(%s)：%s" % (prev_model, lbl, fb.get("model") or "fallback", str(last_err)[:110]))
            except sup_adapters.ProviderError as e_fb:
                e_fb_low = str(e_fb).lower()
                if getattr(e_fb, "status_code", None) is None and ("timeout" in e_fb_low or "timed out" in e_fb_low) and ("connect" not in e_fb_low):
                    raise e_fb
                last_err = e_fb
                prev_model = fb.get("model") or prev_model
                continue
        raise last_err


def _resolve_shot_video_cfg(sh, explicit_profile_id=None, force_primary=False):
    """为单条镜头解析视频配置：支持显式指定方案或标准省钱档强制主方案，否则按混编路由策略自动派发。"""
    from film.suppliers import route as sup_route
    default_vid = resolve_hook("_project_model_config", _project_model_config)(sh.project_id).get("video", {})
    if force_primary and explicit_profile_id in (None, "", 0):
        tier, _reason = sup_route.classify_shot_tier({
            "shot_no": sh.shot_no, "size": sh.size, "move": sh.move,
            "characters": sh.characters or [], "dialogue": sh.dialogue or "",
            "prompt": sh.prompt or "", "continuity": sh.continuity or {},
        })
        return {"tier": tier, "reason": "标准省钱流水线强制主方案（节省高价视频额度）", "takes": 1,
                "routed": False, "fallback": False,
                "profile_id": default_vid.get("profile_id"),
                "profile_name": default_vid.get("profile_name") or "主方案",
                "video_cfg": default_vid}
    profs = _profiles_raw_map()
    if explicit_profile_id not in (None, "", 0):
        try:
            pid = int(explicit_profile_id)
        except (TypeError, ValueError):
            pid = None
        prof = profs.get(pid) if pid else None
        if prof is not None:
            vid = sup_config.resolve_profile_config(prof).get("video")
            if vid and sup_config.is_configured(vid):
                tier, reason = sup_route.classify_shot_tier({
                    "shot_no": sh.shot_no, "size": sh.size, "move": sh.move,
                    "characters": sh.characters or [], "dialogue": sh.dialogue or "",
                    "prompt": sh.prompt or "", "continuity": sh.continuity or {},
                })
                return {"tier": tier, "reason": "导演手动指定方案", "takes": 1,
                        "routed": True, "fallback": False,
                        "profile_id": prof["id"], "profile_name": prof["name"], "video_cfg": vid}
    pol = _get_routing_policy("project:%d" % sh.project_id)
    eff_am = str((sh.continuity or {}).get("audio_mode") or "").strip().lower()
    if not eff_am:
        with Session() as _s_am:
            _p_am = _s_am.get(jobs_db.Project, sh.project_id)
            eff_am = str(((_p_am.source_meta or {}).get("audio_mode") or "tts_r2v") if _p_am else "tts_r2v").strip().lower()
    shot_dict = {
        "shot_no": sh.shot_no, "size": sh.size, "move": sh.move,
        "characters": sh.characters or [], "dialogue": sh.dialogue or "",
        "prompt": sh.prompt or "", "continuity": sh.continuity or {},
        "audio_mode": eff_am,
    }
    return sup_route.resolve_video_route(shot_dict, default_vid, pol, profs)


def _reload_models():
    _get_fresh_model_config(force=True)
    return _models_payload()


def _record_usage(s, kind, action, model="", project_id=None, episode_id=None,
                  usage=None, image_count=0, video_seconds=0.0, audio_chars=0,
                  elapsed_ms=0, status="成功"):
    """持久化一条真实供应商调用与 Token/媒体用量记录（直接源自百炼等响应 usage）。"""
    u = usage if isinstance(usage, dict) else {}
    pt = int(u.get("prompt_tokens") or u.get("input_tokens") or 0)
    ct = int(u.get("completion_tokens") or u.get("output_tokens") or 0)
    tt = int(u.get("total_tokens") or (pt + ct))
    p_det = u.get("prompt_tokens_details") if isinstance(u.get("prompt_tokens_details"), dict) else {}
    cached = int(p_det.get("cached_tokens") or u.get("cached_tokens") or 0)
    ic = int(image_count or u.get("image_count") or 0)
    vs = float(video_seconds or u.get("video_duration") or u.get("duration") or 0.0)
    ac = int(audio_chars or u.get("characters") or 0)
    s.add(jobs_db.UsageLog(
        project_id=project_id, episode_id=episode_id, kind=kind, action=action,
        model=str(model or "")[:128], prompt_tokens=pt, completion_tokens=ct,
        cached_tokens=cached, total_tokens=tt, image_count=ic,
        video_seconds=round(vs, 2), audio_chars=ac,
        elapsed_ms=int(elapsed_ms or 0), status=status,
    ))


def _usage_summary(s, project_id=None):
    """汇总真实 Token 与媒体消耗（纯 SQL 聚合，O(1) 内存，支持 25,000+ 行毫秒级响应）。"""
    agg_q = select(
        func.count(jobs_db.UsageLog.id),
        func.coalesce(func.sum(jobs_db.UsageLog.prompt_tokens), 0),
        func.coalesce(func.sum(jobs_db.UsageLog.completion_tokens), 0),
        func.coalesce(func.sum(jobs_db.UsageLog.cached_tokens), 0),
        func.coalesce(func.sum(jobs_db.UsageLog.total_tokens), 0),
        func.coalesce(func.sum(jobs_db.UsageLog.image_count), 0),
        func.coalesce(func.sum(jobs_db.UsageLog.video_seconds), 0.0),
        func.coalesce(func.sum(jobs_db.UsageLog.audio_chars), 0),
        func.coalesce(func.sum(jobs_db.UsageLog.elapsed_ms), 0),
    )
    grp_q = select(
        jobs_db.UsageLog.kind,
        jobs_db.UsageLog.model,
        func.count(jobs_db.UsageLog.id),
        func.coalesce(func.sum(jobs_db.UsageLog.prompt_tokens), 0),
        func.coalesce(func.sum(jobs_db.UsageLog.completion_tokens), 0),
        func.coalesce(func.sum(jobs_db.UsageLog.cached_tokens), 0),
        func.coalesce(func.sum(jobs_db.UsageLog.total_tokens), 0),
        func.coalesce(func.sum(jobs_db.UsageLog.image_count), 0),
        func.coalesce(func.sum(jobs_db.UsageLog.video_seconds), 0.0),
        func.coalesce(func.sum(jobs_db.UsageLog.audio_chars), 0),
    ).group_by(jobs_db.UsageLog.kind, jobs_db.UsageLog.model)
    rec_q = select(jobs_db.UsageLog).order_by(jobs_db.UsageLog.id.desc()).limit(20)

    if project_id is not None:
        agg_q = agg_q.where(jobs_db.UsageLog.project_id == project_id)
        grp_q = grp_q.where(jobs_db.UsageLog.project_id == project_id)
        rec_q = rec_q.where(jobs_db.UsageLog.project_id == project_id)

    calls, pt, ct, cached, tt, imgs, vsec, achars, ems = s.execute(agg_q).one()
    calls = int(calls or 0)
    pt, ct, cached, tt = int(pt or 0), int(ct or 0), int(cached or 0), int(tt or 0)
    imgs, achars, ems = int(imgs or 0), int(achars or 0), int(ems or 0)
    vsec = round(float(vsec or 0.0), 1)

    from film.cost import pricing as _pricing_mod
    text_pt = text_ct = text_cached = text_tt = 0
    total_actual_cny = 0.0
    by_model = []
    for row in s.execute(grp_q).all():
        mkind, mname, mcalls, mpt, mct, mcached, mtt, mimgs, mvsec, machars = row
        mpt, mct, mcached, mtt = int(mpt or 0), int(mct or 0), int(mcached or 0), int(mtt or 0)
        if mkind == "text":
            text_pt += mpt
            text_ct += mct
            text_cached += mcached
            text_tt += mtt
        row_cny = _pricing_mod.compute_usage_cny(
            kind=mkind, model=mname or "",
            prompt_tokens=mpt, completion_tokens=mct, cached_tokens=mcached, total_tokens=mtt,
            image_count=int(mimgs or 0), video_seconds=float(mvsec or 0.0),
            audio_chars=int(machars or 0), calls=int(mcalls or 0),
        )
        total_actual_cny += row_cny
        by_model.append({
            "kind": mkind, "model": mname or "未命名", "calls": int(mcalls or 0),
            "prompt_tokens": mpt, "completion_tokens": mct, "cached_tokens": mcached,
            "total_tokens": mtt, "image_count": int(mimgs or 0),
            "video_seconds": round(float(mvsec or 0.0), 1), "audio_chars": int(machars or 0),
            "actual_cny": round(row_cny, 2),
        })

    recent_rows = s.scalars(rec_q).all()
    recent = [{
        "id": r.id, "project_id": r.project_id, "episode_id": r.episode_id,
        "kind": r.kind, "action": r.action, "model": r.model,
        "prompt_tokens": r.prompt_tokens, "completion_tokens": r.completion_tokens,
        "cached_tokens": r.cached_tokens, "total_tokens": r.total_tokens,
        "image_count": r.image_count, "video_seconds": r.video_seconds,
        "audio_chars": r.audio_chars, "elapsed_ms": r.elapsed_ms,
        "actual_cny": round(_pricing_mod.compute_usage_cny(
            kind=r.kind, model=r.model or "",
            prompt_tokens=r.prompt_tokens, completion_tokens=r.completion_tokens,
            cached_tokens=r.cached_tokens, total_tokens=r.total_tokens,
            image_count=r.image_count, video_seconds=r.video_seconds,
            audio_chars=r.audio_chars, calls=1,
        ), 3),
        "status": r.status,
        "created_at": r.created_at.isoformat() if r.created_at else "",
    } for r in recent_rows]
    return {
        "calls": calls,
        "prompt_tokens": pt, "completion_tokens": ct, "cached_tokens": cached,
        "total_tokens": tt,
        "text_prompt_tokens": text_pt, "text_completion_tokens": text_ct,
        "text_cached_tokens": text_cached, "text_total_tokens": text_tt,
        "text_cache_hit_rate": round(text_cached / text_pt * 100, 1) if text_pt else 0.0,
        "cache_hit_rate": round(text_cached / text_pt * 100, 1) if text_pt else (round(cached / pt * 100, 1) if pt else 0.0),
        "image_count": imgs, "video_seconds": vsec, "audio_chars": achars,
        "total_elapsed_ms": ems,
        "actual_cny": round(total_actual_cny, 2),
        "pricing_version": _pricing_mod.PRICING_CATALOG_VERSION,
        "by_model": by_model,
        "recent": recent,
        "source": "供应商接口实测回传 + 统一现金账本（usage_logs）",
    }


def _enforce_project_budget_guard(project_id, est_add_cny=0.0):
    """Wave 1 事前预算硬熔断：真正接通 RoutingBudgetPolicy.budget_cap_cny + hard_stop，防失控烧钱。"""
    if not project_id:
        return
    with Session() as s:
        pol = s.scalars(select(jobs_db.RoutingBudgetPolicy).where(
            jobs_db.RoutingBudgetPolicy.scope == ("project:%d" % int(project_id))
        )).first()
        if pol is None:
            pol = s.scalars(select(jobs_db.RoutingBudgetPolicy).where(
                jobs_db.RoutingBudgetPolicy.scope == "global"
            )).first()
        if pol is None or (not bool(pol.hard_stop)) or float(pol.budget_cap_cny or 0.0) <= 0.0:
            return
        cap = float(pol.budget_cap_cny)
        spent = float(_usage_summary(s, project_id=int(project_id)).get("actual_cny") or 0.0)
    if spent + float(est_add_cny or 0.0) > cap:
        raise HTTPException(
            status_code=402,
            detail="已触发项目预算硬熔断（实耗 ¥%.2f + 预计 ¥%.2f > 上限 ¥%.2f）；请调高预算上限或关闭 hard_stop 后重试" % (
                spent, float(est_add_cny or 0.0), cap
            ),
        )


def _project_progress_stats(s, p, run=None, preloaded=None):
    """计算单个项目的 5 阶段真实制作进度条、时间戳、规模属性与 Token 统计（纯 SQL 聚合 + 批量预加载，支持 500 集/12500 镜毫秒响应）。"""
    if preloaded is not None:
        if run is None:
            run = preloaded.get("runs", {}).get(p.id)
        sc_agg = preloaded.get("scripts_agg", {}).get(p.id)
        ch_agg = preloaded.get("chars_agg", {}).get(p.id)
        sh_agg = preloaded.get("shots_agg", {}).get(p.id)
        usage = preloaded.get("usage", {}).get(p.id)
    else:
        pre = _batch_preload_project_stats(s, [p.id])
        if run is None:
            run = pre["runs"].get(p.id)
        sc_agg = pre["scripts_agg"].get(p.id)
        ch_agg = pre["chars_agg"].get(p.id)
        sh_agg = pre["shots_agg"].get(p.id)
        usage = pre["usage"].get(p.id)

    sc_agg = sc_agg or {"scripts": 0, "ai_scripts": 0, "scenes": 0}
    ch_agg = ch_agg or {"total": 0, "locked": 0}
    sh_agg = sh_agg or {"total": 0, "gen": 0, "sel": 0, "vid_done": 0, "vid_run": 0, "voice": 0, "need_voice": 0}

    total_eps = max(1, int(p.episodes or 6))
    scripts_n = sc_agg["scripts"]
    ai_scripts = sc_agg["ai_scripts"]
    scenes_total = sc_agg["scenes"]

    chars_total = ch_agg["total"]
    chars_locked = ch_agg["locked"]

    shots_total = sh_agg["total"]
    shots_gen = sh_agg["gen"]
    shots_sel = sh_agg["sel"]
    shots_vid_done = sh_agg["vid_done"]
    shots_vid_run = sh_agg["vid_run"]
    shots_voice = sh_agg["voice"]
    shots_need_voice = sh_agg.get("need_voice", 0)

    deliverable = bool(run and (run.result or {}).get("summary", {}).get("deliverable"))
    stages_passed = int(((run.result or {}).get("summary", {}).get("passed") if run else 0) or 0)
    sm_dict = p.source_meta if isinstance(p.source_meta, dict) else {}
    composed_eps = sm_dict.get("composed_episodes") or {}
    animatic_eps = sm_dict.get("animatic_episodes") or {}
    merged_eps = {}
    if isinstance(animatic_eps, dict):
        merged_eps.update(animatic_eps)
    if isinstance(composed_eps, dict):
        merged_eps.update(composed_eps)
    composed_count = len([
        k for k, v in merged_eps.items()
        if isinstance(v, dict) and (v.get("url") or v.get("video_url"))
    ])
    is_anim_only_proj = bool(
        str(sm_dict.get("quality_tier") or "") == "animatic_preview"
        or str((sm_dict.get("production_policy") or {}).get("video_coverage_mode") or "") == "none_animatic"
    )

    def _pct(done, total):
        if not total or not done:
            return 0
        v = min(100, round(done / total * 100))
        return 1 if v == 0 else v

    # 5 阶段加权真实进度（0-100%；配音按「实际有台词镜头数」计分；零视频费动态漫档以关键帧完成度视作动态漫运镜完成度）
    p_script = _pct(scripts_n, total_eps)
    p_cast = _pct(chars_locked, chars_total) if chars_total else (100 if scripts_n else 0)
    p_kf = _pct(shots_gen, shots_total)
    p_vid = p_kf if is_anim_only_proj else _pct(shots_vid_done, shots_total)
    if shots_need_voice > 0:
        voice_score = min(1.0, shots_voice / shots_need_voice) * 60.0
    elif shots_total > 0 and (shots_vid_done >= shots_total or (is_anim_only_proj and shots_gen >= shots_total)):
        voice_score = 60.0
    else:
        voice_score = 0.0
    deliv_score = 40.0 if (deliverable or composed_count >= total_eps) else (stages_passed / 19.0 * 40.0)
    p_audio_deliv = min(100, round(voice_score + deliv_score))
    progress_pct = min(100, round(p_script * 0.20 + p_cast * 0.20 + p_kf * 0.25 + p_vid * 0.20 + p_audio_deliv * 0.15))

    # 智能「下一步建议」
    if not scripts_n:
        next_step = "点击「运行流水线」生成第 1 集剧本与角色"
    elif chars_total and chars_locked < chars_total:
        next_step = "在 M3 选角为 %d 名角色生成真实定妆照" % (chars_total - chars_locked)
    elif shots_total and shots_gen < shots_total:
        next_step = "在 M4 分镜继续抽取关键帧（已完成 %d/%d 镜）" % (shots_gen, shots_total)
    elif (not is_anim_only_proj) and shots_total and shots_vid_done < shots_total:
        next_step = "为关键镜头生成动态视频（已完成 %d/%d 镜）" % (shots_vid_done, shots_total)
    elif composed_count >= total_eps:
        next_step = "全剧 %d 集均已合成成片，可审片下载或导出剪辑包" % total_eps
    else:
        next_step = "在视频台合成整集 MP4 或导出剪辑素材包"

    if usage is None:
        usage = _usage_summary(s, project_id=p.id)
    ep_sec = int(p.episode_seconds or (p.minutes or 30) * 60)
    formula = (hits_mod.formula_for_genre(p.genre or "") or {}).get("name", "")
    return {
        "progress_pct": progress_pct,
        "progress_stages": [
            {"key": "script", "label": "剧本", "pct": p_script, "detail": "%d/%d 集（AI精写 %d）" % (scripts_n, total_eps, ai_scripts)},
            {"key": "casting", "label": "定妆", "pct": p_cast, "detail": "%d/%d 角色锁定" % (chars_locked, chars_total)},
            {"key": "keyframes", "label": "关键帧", "pct": p_kf, "detail": "%d/%d 镜有图" % (shots_gen, shots_total)},
            {"key": "video", "label": "视频", "pct": p_vid, "detail": "%d/%d 镜成片%s" % (shots_vid_done, shots_total, (" · %d渲染中" % shots_vid_run) if shots_vid_run else "")},
            {"key": "voice_delivery", "label": "配音与门禁", "pct": p_audio_deliv, "detail": "%d/%d 台词镜配音 · %d/19 门禁" % (shots_voice, shots_need_voice or shots_total, stages_passed)},
        ],
        "next_step": next_step,
        "created_at": p.created_at.isoformat() if p.created_at else "",
        "updated_at": p.updated_at.isoformat() if p.updated_at else "",
        "last_run_at": run.created_at.isoformat() if (run and run.created_at) else "",
        "total_duration_sec": total_eps * ep_sec,
        "hit_formula": formula,
        "scripts_total": scripts_n,
        "ai_scripts": ai_scripts,
        "scenes_total": scenes_total,
        "characters_total": chars_total,
        "characters_locked": chars_locked,
        "shots_total": shots_total,
        "shots_generated": shots_gen,
        "shots_selected": shots_sel,
        "shots_video_done": shots_vid_done,
        "shots_video_running": shots_vid_run,
        "shots_voice_done": shots_voice,
        "usage": {
            "calls": usage["calls"],
            "prompt_tokens": usage["prompt_tokens"],
            "completion_tokens": usage["completion_tokens"],
            "cached_tokens": usage["cached_tokens"],
            "total_tokens": usage["total_tokens"],
            "text_prompt_tokens": usage.get("text_prompt_tokens", 0),
            "text_completion_tokens": usage.get("text_completion_tokens", 0),
            "text_cached_tokens": usage.get("text_cached_tokens", 0),
            "text_total_tokens": usage.get("text_total_tokens", 0),
            "text_cache_hit_rate": usage.get("text_cache_hit_rate", 0.0),
            "cache_hit_rate": usage["cache_hit_rate"],
            "image_count": usage["image_count"],
            "video_seconds": usage["video_seconds"],
            "audio_chars": usage["audio_chars"],
            "total_elapsed_ms": usage["total_elapsed_ms"],
        },
    }


def _batch_preload_project_stats(s, pids):
    """纯 SQL 聚合批量预加载全部项目统计（12,500 镜 / 25,000 用量行 < 50ms，杜绝 ORM 全表加载）。"""
    if not pids:
        return {"runs": {}, "scripts_agg": {}, "chars_agg": {}, "shots_agg": {}, "usage": {}}

    # 1. 每个项目仅取最新一条 Run（子查询 MAX(id)）
    max_runs = (
        select(func.max(jobs_db.Run.id).label("mid"))
        .where(jobs_db.Run.project_id.in_(pids))
        .group_by(jobs_db.Run.project_id)
        .subquery()
    )
    runs_by = {
        r.project_id: r
        for r in s.scalars(select(jobs_db.Run).where(jobs_db.Run.id.in_(select(max_runs.c.mid)))).all()
    }

    # 2. 剧本轻量统计（仅取 project_id/structure/scenes，不拉全表多余字段）
    scripts_agg = {}
    for pid, st, scs in s.execute(
        select(jobs_db.Script.project_id, jobs_db.Script.structure, jobs_db.Script.scenes)
        .where(jobs_db.Script.project_id.in_(pids))
    ).all():
        cur = scripts_agg.setdefault(pid, {"scripts": 0, "ai_scripts": 0, "scenes": 0})
        cur["scripts"] += 1
        if isinstance(st, dict) and st.get("real_llm"):
            cur["ai_scripts"] += 1
        if isinstance(scs, list):
            cur["scenes"] += len(scs)

    # 3. 角色定妆统计
    chars_agg = {}
    for pid, sm in s.execute(
        select(jobs_db.Character.project_id, jobs_db.Character.source_meta)
        .where(jobs_db.Character.project_id.in_(pids))
    ).all():
        cur = chars_agg.setdefault(pid, {"total": 0, "locked": 0})
        cur["total"] += 1
        if isinstance(sm, dict) and media_cache.is_media_url(sm.get("portrait_url")):
            cur["locked"] += 1

    # 4. 分镜纯 SQL 聚合计数 + 仅对含媒体状态的分镜检查 video/voice（零 ORM 实体开销）
    shots_agg = {}
    for pid, tot, gen, sel, need_v in s.execute(
        select(
            jobs_db.Shot.project_id,
            func.count(jobs_db.Shot.id),
            func.coalesce(func.sum(case(
                (or_(
                    jobs_db.Shot.status.in_(("已生成", "已选定")),
                    jobs_db.Shot.image_key.like("/media/%"),
                    jobs_db.Shot.image_key.like("http%"),
                ), 1),
                else_=0,
            )), 0),
            func.coalesce(func.sum(case((jobs_db.Shot.status == "已选定", 1), else_=0)), 0),
            func.coalesce(func.sum(case((func.trim(func.coalesce(jobs_db.Shot.dialogue, "")) != "", 1), else_=0)), 0),
        )
        .where(jobs_db.Shot.project_id.in_(pids))
        .group_by(jobs_db.Shot.project_id)
    ).all():
        shots_agg[pid] = {
            "total": int(tot or 0), "gen": int(gen or 0), "sel": int(sel or 0),
            "vid_done": 0, "vid_run": 0, "voice": 0, "need_voice": int(need_v or 0),
        }

    # 用单次 SQL 列投影统计 video_status / voice_url（只扫 status != '待生成' 或小表全扫）
    for pid, cont in s.execute(
        select(jobs_db.Shot.project_id, jobs_db.Shot.continuity)
        .where(jobs_db.Shot.project_id.in_(pids), jobs_db.Shot.status != "待生成")
    ).all():
        if not isinstance(cont, dict):
            continue
        cur = shots_agg.setdefault(pid, {"total": 0, "gen": 0, "sel": 0, "vid_done": 0, "vid_run": 0, "voice": 0})
        vs = cont.get("video_status")
        if vs == "已完成":
            cur["vid_done"] += 1
        elif vs == "生成中":
            cur["vid_run"] += 1
        if cont.get("voice_url"):
            cur["voice"] += 1

    # 5. UsageLog 纯 SQL GROUP BY (project_id, kind) 聚合（25,000 行 → 每项目 ≤4 行！）
    usage_by = {}
    for pid in pids:
        usage_by[pid] = {
            "calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "cached_tokens": 0, "total_tokens": 0,
            "text_prompt_tokens": 0, "text_completion_tokens": 0, "text_cached_tokens": 0, "text_total_tokens": 0,
            "text_cache_hit_rate": 0.0, "cache_hit_rate": 0.0,
            "image_count": 0, "video_seconds": 0.0, "audio_chars": 0, "total_elapsed_ms": 0,
        }
    for row in s.execute(
        select(
            jobs_db.UsageLog.project_id,
            jobs_db.UsageLog.kind,
            func.count(jobs_db.UsageLog.id),
            func.coalesce(func.sum(jobs_db.UsageLog.prompt_tokens), 0),
            func.coalesce(func.sum(jobs_db.UsageLog.completion_tokens), 0),
            func.coalesce(func.sum(jobs_db.UsageLog.cached_tokens), 0),
            func.coalesce(func.sum(jobs_db.UsageLog.total_tokens), 0),
            func.coalesce(func.sum(jobs_db.UsageLog.image_count), 0),
            func.coalesce(func.sum(jobs_db.UsageLog.video_seconds), 0.0),
            func.coalesce(func.sum(jobs_db.UsageLog.audio_chars), 0),
            func.coalesce(func.sum(jobs_db.UsageLog.elapsed_ms), 0),
        )
        .where(jobs_db.UsageLog.project_id.in_(pids))
        .group_by(jobs_db.UsageLog.project_id, jobs_db.UsageLog.kind)
    ).all():
        pid, kind, calls, pt, ct, cached, tt, imgs, vsec, achars, ems = row
        cur = usage_by.get(pid)
        if cur is None:
            continue
        cur["calls"] += int(calls or 0)
        cur["prompt_tokens"] += int(pt or 0)
        cur["completion_tokens"] += int(ct or 0)
        cur["cached_tokens"] += int(cached or 0)
        cur["total_tokens"] += int(tt or 0)
        cur["image_count"] += int(imgs or 0)
        cur["video_seconds"] = round(cur["video_seconds"] + float(vsec or 0.0), 1)
        cur["audio_chars"] += int(achars or 0)
        cur["total_elapsed_ms"] += int(ems or 0)
        if kind == "text":
            cur["text_prompt_tokens"] += int(pt or 0)
            cur["text_completion_tokens"] += int(ct or 0)
            cur["text_cached_tokens"] += int(cached or 0)
            cur["text_total_tokens"] += int(tt or 0)
    for cur in usage_by.values():
        tpt, tcached, pt, cached = cur["text_prompt_tokens"], cur["text_cached_tokens"], cur["prompt_tokens"], cur["cached_tokens"]
        cur["text_cache_hit_rate"] = round(tcached / tpt * 100, 1) if tpt else 0.0
        cur["cache_hit_rate"] = round(tcached / tpt * 100, 1) if tpt else (round(cached / pt * 100, 1) if pt else 0.0)

    return {"runs": runs_by, "scripts_agg": scripts_agg, "chars_agg": chars_agg, "shots_agg": shots_agg, "usage": usage_by}


def _novel_excerpt_for_episode(s, p, episode=1):
    """若项目源自小说导入，优先按 EpisodePlan 字节区间用 SQL SUBSTR 零全量加载精准切段（O(1) 内存，≤2200 字）。"""
    nid = (p.source_meta or {}).get("novel_id")
    if not nid:
        return ""
    plan = s.scalars(select(jobs_db.EpisodePlan).where(
        jobs_db.EpisodePlan.project_id == p.id,
        jobs_db.EpisodePlan.episode_no == int(episode),
    )).first()
    if plan and plan.char_end and plan.char_end > plan.char_start:
        span = min(2200, int(plan.char_end - plan.char_start))
        chunk = s.scalar(select(func.substr(jobs_db.Novel.text, int(plan.char_start) + 1, span)).where(
            jobs_db.Novel.id == int(nid))) or ""
        if chunk.strip():
            hdr = "【第 %d 集规划（第 %d 单元 · 节拍 %s · %s）】\n" % (
                int(episode), int(plan.arc_no or 1), plan.beat_role or "escalate", plan.chapter_range or "原著段落"
            )
            return hdr + chunk.strip()
    nov = s.get(jobs_db.Novel, int(nid))
    if nov is None or not nov.text:
        return ""
    return novel_parser.extract_chapter_slice(
        nov.text, episode=episode, total_episodes=max(1, int(p.episodes or 1)), max_chars=2200)


def _sync_extracted_characters(s, project_id, extracted_chars):
    """把大模型从原著提取的真实角色圣经同步落库（多音色差异化防撞音，仅替换无真实定妆图的占位「主角/配角」）。"""
    from film import acting as acting_mod, art_bible as art_bible_mod
    from film.casting import character as m3ch
    if not extracted_chars:
        return _project_character_maps(s, project_id)
    existing = s.scalars(select(jobs_db.Character).where(
        jobs_db.Character.project_id == project_id)).all()
    # 若只剩默认占位角色且尚未生成真实定妆图，清理占位角色改用原著真实角色
    for c in list(existing):
        meta = c.source_meta or {}
        if c.name in ("主角", "配角") and not media_cache.is_media_url(meta.get("portrait_url")):
            s.delete(c)
            existing.remove(c)
    s.flush()
    by_name = {c.name: c for c in existing}
    used_voices = [c.voice_key for c in existing if c.voice_key and c.voice_key != "v1"]
    _BAD_NAMES = {"主角", "配角", "旁白", "画外音", "路人", "群众"}
    # 读取项目梗概与原著正文前 2500 字作为角色年龄/性别/衣着自动推断上下文，防止 LLM 漏写 characters 时全员撞双胞胎模板
    p_ctx_row = s.get(jobs_db.Project, project_id)
    ctx_parts = [str(p_ctx_row.logline or "")] if p_ctx_row else []
    nid_ctx = ((p_ctx_row.source_meta or {}).get("novel_id")) if p_ctx_row else None
    if nid_ctx:
        nov_ctx = s.get(jobs_db.Novel, nid_ctx)
        if nov_ctx and nov_ctx.text:
            ctx_parts.append(str(nov_ctx.text)[:2500])
    proj_context_text = "\n".join(x for x in ctx_parts if x)
    _ab_sync = art_bible_mod.resolve_art_bible(
        style_key=str((((p_ctx_row.source_meta or {}).get("visual_constitution") or {}).get("style_key") if p_ctx_row else "") or (p_ctx_row.style if p_ctx_row else "")),
        genre=(p_ctx_row.genre if p_ctx_row else ""),
        title=(p_ctx_row.title if p_ctx_row else ""),
        logline=(p_ctx_row.logline if p_ctx_row else ""),
        explicit_aesthetic=str(((p_ctx_row.source_meta or {}).get("aesthetic_preset") if p_ctx_row else "") or ""),
    )

    for slot_i, ec in enumerate(extracted_chars):
        name = str(ec.get("name") or "").strip()[:64]
        if not name or name in _BAD_NAMES:
            continue
        cur = by_name.get(name)
        inferred = m3ch.infer_character_traits(name, context_text=proj_context_text, slot_index=slot_i)
        cur_meta = dict(cur.source_meta or {}) if cur else {}
        old_bib = cur_meta.get("bible") or {}
        old_vis = old_bib.get("visual") or {}
        old_per = old_bib.get("persona") or {}
        has_locked_portrait = bool(cur and media_cache.is_media_url(cur_meta.get("portrait_url")))
        app_raw = str(ec.get("appearance") or "").strip()
        cos_raw = str(ec.get("costume") or "").strip()
        prop_raw = str(ec.get("signature_prop") or "").strip()
        # 已有锁定定妆照的角色冻结视觉外貌/服装，防止第 2..N 集剧本漂移破坏第 1 集定妆一致性
        if has_locked_portrait and str(old_vis.get("appearance") or "").strip():
            app_raw = str(old_vis.get("appearance") or "").strip()
        elif not app_raw or "轮廓立体" in app_raw:
            app_raw = str(old_vis.get("appearance") or "").strip()
        if has_locked_portrait and str(old_vis.get("costume") or "").strip():
            cos_raw = str(old_vis.get("costume") or "").strip()
        elif not cos_raw or "固定主色调服装" in cos_raw:
            cos_raw = str(old_vis.get("costume") or "").strip()
        if not prop_raw or "标志性随身物件" in prop_raw:
            prop_raw = str(old_vis.get("signature_prop") or "").strip()
        arch_raw = str(ec.get("archetype") or old_per.get("archetype") or "").strip()
        if arch_raw in ("", "核心角色"):
            arch_raw = inferred["archetype"]
        bib = m3ch.build_character_bible(
            name,
            archetype=arch_raw,
            flaw_contrast=str(ec.get("flaw_contrast") or old_per.get("flaw_contrast") or "表面温和克制，实则执念清晰"),
            obsession=str(ec.get("obsession") or old_per.get("obsession") or "完成本集核心目标"),
            speech_style=str(ec.get("speech_style") or old_per.get("speech_style") or "自然口语短句、情绪鲜明"),
            appearance=app_raw or None,
            costume=cos_raw or None,
            signature_prop=prop_raw or None,
            context_text=proj_context_text,
            slot_index=slot_i,
        )
        # V4.0 写入期一次性永久净化角色丑化特征（缺门牙/旧疤/深皱纹/糙皮），根绝后续分镜复活
        bib = art_bible_mod.sanitize_character_bible_once(bib, preset_key=_ab_sync["aesthetic_key"])
        if cur and cur.voice_key and cur.voice_key not in ("", "v1"):
            voice = cur.voice_key
        else:
            ec_enriched = dict(ec)
            ec_enriched.setdefault("archetype", bib["persona"]["archetype"])
            ec_enriched.setdefault("appearance", bib["visual"]["appearance"])
            voice = acting_mod.pick_distinct_voice(ec_enriched, used_voices=used_voices)
            used_voices.append(voice)
        if cur is None:
            s.add(jobs_db.Character(
                project_id=project_id, name=name, voice_key=voice,
                anchors=["front", "side", "full_body"], status="待定妆",
                source_meta={"bible": bib}))
        else:
            cur_meta["bible"] = bib
            cur.source_meta = cur_meta
            flag_modified(cur, "source_meta")
            if not cur.voice_key or cur.voice_key == "v1":
                cur.voice_key = voice
    s.flush()
    return _project_character_maps(s, project_id)


def _sync_extracted_locations(p, extracted_locs, scenes=None):
    """合并剧本抽出的场景定景列表到 Project.source_meta['locations']（按场景名优先匹配；跨集 LOC_01 撞号自动分配全局新号并回写 scenes，绝不串图或覆盖旧场景）。"""
    if not extracted_locs:
        return (p.source_meta or {}).get("locations") or []
    sm = dict(p.source_meta or {})
    existing = [dict(x) for x in (sm.get("locations") or []) if isinstance(x, dict)]
    by_name = {}
    used_lids = set()
    for loc in existing:
        if loc.get("name"):
            by_name[str(loc["name"]).strip()] = loc
        if loc.get("location_id"):
            used_lids.add(str(loc["location_id"]).strip())

    def _next_global_lid():
        n = 1
        while True:
            cand = "LOC_%02d" % n if n < 100 else "LOC_%03d" % n
            if cand not in used_lids:
                used_lids.add(cand)
                return cand
            n += 1

    id_remap = {}
    for loc in extracted_locs:
        if not isinstance(loc, dict) or not loc.get("name"):
            continue
        raw_lid = str(loc.get("location_id") or "").strip()
        lname = str(loc.get("name") or "").strip()
        old = by_name.get(lname)
        if old is not None:
            canon_lid = str(old.get("location_id") or raw_lid or _next_global_lid()).strip()
            for k, v in loc.items():
                if k in ("location_id", "image_key"):
                    continue
                if v not in (None, "") and not (k == "visual_anchor" and old.get("image_key") and old.get("visual_anchor")):
                    old[k] = v
            old["location_id"] = canon_lid
            if raw_lid and raw_lid != canon_lid:
                id_remap[raw_lid] = canon_lid
        else:
            if not raw_lid or raw_lid in used_lids:
                new_lid = _next_global_lid()
            else:
                new_lid = raw_lid
                used_lids.add(new_lid)
            rec = dict(loc)
            rec["location_id"] = new_lid
            rec["name"] = lname
            rec.pop("image_key", None)
            existing.append(rec)
            by_name[lname] = rec
            if raw_lid and raw_lid != new_lid:
                id_remap[raw_lid] = new_lid

    if scenes and id_remap:
        for sc in scenes:
            if isinstance(sc, dict):
                slid = str(sc.get("location_id") or "").strip()
                if slid in id_remap:
                    sc["location_id"] = id_remap[slid]

    sm["locations"] = existing
    p.source_meta = sm
    if hasattr(p, "_sa_instance_state"):
        resolve_hook("flag_modified", flag_modified)(p, "source_meta")
    return existing


def _norm_loc_name(name):
    import re as _re
    return _re.sub(r"[\s·•\-—_（）()【】\[\]《》「」『』,，。、：:]+", "", str(name or "").strip()).lower()


def _project_location_meta(p, location_id="", location_name=""):
    """查找项目对应场景的元数据字典（Pass 1 精确 ID；Pass 2 名称归一化匹配，绝不跨无关 ID 串场）。"""
    locs = (p.source_meta or {}).get("locations") or [] if p else []
    lid = str(location_id or "").strip()
    lname = str(location_name or "").strip()
    if lid:
        for loc in locs:
            if isinstance(loc, dict) and str(loc.get("location_id") or "").strip() == lid:
                return loc
    if lname:
        norm_q = _norm_loc_name(lname)
        for loc in locs:
            if not isinstance(loc, dict):
                continue
            cand_lid = str(loc.get("location_id") or "").strip()
            if lid and cand_lid and cand_lid != lid:
                continue
            cname = str(loc.get("name") or "").strip()
            if cname == lname or (norm_q and _norm_loc_name(cname) == norm_q):
                return loc
    return None


def _project_location_image(p, location_id="", location_name="", screen_side=""):
    """查找项目对应场景的已生成定景基准图 URL（右机位反打优先取 reverse_image_key，无则回退主定景图）。"""
    loc = _project_location_meta(p, location_id=location_id, location_name=location_name)
    if loc:
        if str(screen_side or "").strip().lower() == "right":
            rev = loc.get("reverse_image_key") or ""
            if media_cache.is_media_url(rev):
                return rev
        img = loc.get("image_key") or ""
        if media_cache.is_media_url(img):
            return img
    return ""


_DEFAULT_NEG_PROMPT = "多余人物, 路人, 克隆分身, 重影, 字幕, 水印, 乱码文字, 拼贴分格, 畸形手指"


def _project_aspect_spec(p, quality_tier: str = None):
    """统一返回项目画幅/分辨率/响度/画质档位规格，消除生图/视频/合成三处口径分裂。"""
    from film import pipeline_tiers as pt_mod
    is_short = ((p.episode_seconds if p else 1800) or 1800) <= 300
    raw_aspect = str(((p.delivery_spec or {}).get("master") if p else "") or ("9:16" if is_short else "16:9"))
    eff_tier = pt_mod.normalize_quality_tier(quality_tier or (((getattr(p, "source_meta", None) or {}).get("quality_tier")) if p else ""))
    render_dim = pt_mod.resolve_render_dimensions(raw_aspect, eff_tier)
    is_vert = "9:16" in raw_aspect
    img_size = "1080*1920" if is_vert else "1920*1080"
    img_aspect = "9:16" if is_vert else "16:9"
    vid_ratio = "9:16" if is_vert else "16:9"
    target_w, target_h = render_dim["target_w"], render_dim["target_h"]
    target_lufs = -16.0 if is_short else -23.0
    return {
        "is_short": is_short,
        "raw_aspect": raw_aspect,
        "is_vert": is_vert,
        "img_size": img_size,
        "img_aspect": img_aspect,
        "vid_ratio": vid_ratio,
        "target_w": target_w,
        "target_h": target_h,
        "target_lufs": target_lufs,
        "quality_tier": eff_tier,
        "crf": render_dim["crf"],
        "preset": render_dim["preset"],
        "unsharp": render_dim["unsharp"],
    }


def _project_visual_constitution(p):
    """返回项目视觉宪法（含全剧唯一画风锁 style_key）。"""
    sm = p.source_meta or {}
    vc = dict(sm.get("visual_constitution") or {})
    if not vc.get("style_key") and p.style:
        for pr in safety_mod.SAFE_STYLE_PRESETS:
            if p.style == pr["key"] or p.style in pr["label"]:
                vc["style_key"] = pr["key"]
                break
    vc.setdefault("anti_celebrity", True)
    vc.setdefault("style_immutable", True)
    return vc


def _project_character_maps(s, project_id):
    """返回项目角色的 (bibles_by_name, portrait_urls_by_name)。"""
    rows = s.scalars(select(jobs_db.Character).where(
        jobs_db.Character.project_id == project_id)).all()
    bibles, portraits = {}, {}
    for c in rows:
        meta = c.source_meta or {}
        if isinstance(meta.get("bible"), dict):
            bibles[c.name] = meta["bible"]
        if meta.get("portrait_url"):
            portraits[c.name] = meta["portrait_url"]
    return bibles, portraits


def _project_character_anchor_packs(s, project_id):
    """返回项目各角色的多视角独立锚点包（支持 front_neutral/full_body/side_3q/back_ots 与按服装版本化 costumes）。"""
    rows = s.scalars(select(jobs_db.Character).where(
        jobs_db.Character.project_id == project_id)).all()
    packs = {}
    for c in rows:
        meta = c.source_meta or {}
        ap = dict(meta.get("anchor_pack") or {}) if isinstance(meta.get("anchor_pack"), dict) else {}
        if not ap.get("front_neutral") and meta.get("portrait_url"):
            ap["front_neutral"] = meta["portrait_url"]
        # 归并 costume_variants[] 中已上传/生成的服装专属参考图，供 O4 按 costume_state_id 版本化路由
        costumes = dict(ap.get("costumes") or {}) if isinstance(ap.get("costumes"), dict) else {}
        for cv in (meta.get("costume_variants") or []):
            if not isinstance(cv, dict):
                continue
            vid = str(cv.get("id") or cv.get("variant_id") or "").strip()
            vimg = str(cv.get("image_key") or cv.get("portrait_url") or "").strip()
            if vid and vimg:
                slot_d = dict(costumes.get(vid) or {})
                slot_d.setdefault("front_neutral", vimg)
                costumes[vid] = slot_d
        if costumes:
            ap["costumes"] = costumes
        if ap:
            packs[c.name] = ap
    return packs


def _select_character_anchor_url(
    char_name,
    shot_size,
    portraits,
    anchor_packs=None,
    *,
    angle="",
    is_ots_fg=False,
    costume_state_id="",
):
    """O4 多视角独立锚点动态路由（无切片单图 + 按景别/机位/过肩前景/服装槽位精准仅注 1 张净图）。"""
    from film.casting import anchors as _anchors_mod
    ap = (anchor_packs or {}).get(char_name) or {}
    fb = (portraits or {}).get(char_name) or ""
    url, _slot = _anchors_mod.select_character_anchor(
        ap,
        shot_size=shot_size,
        angle=angle,
        is_ots_fg=is_ots_fg,
        costume_state_id=costume_state_id,
        fallback_portrait=fb,
        url_validator=media_cache.is_media_url,
    )
    return url or fb


def _apply_safety_prompt(prompt, characters=None, character_bibles=None, compact_slots=None, aesthetic_preset_key="pixar_cute_3d"):
    """剥离内部工程参考槽位词与易撞脸知名 IP 人名，支持紧凑槽位绑定，统一追加原创虚构面孔防肖像风控词。"""
    p = safety_mod.scrub_ip_names(
        prompt,
        characters=characters,
        character_bibles=character_bibles,
        compact_slots=compact_slots,
        aesthetic_preset_key=aesthetic_preset_key,
    )
    guard = "原创虚构面孔，非真人明星或知名影视演员肖像"
    if guard in p:
        return p
    return (p + "，" + guard) if p else guard


def _delete_shots_cascade(s, project_id, episode_id=None):
    """删除镜头前用 SQL 子查询级联清理 candidates 表（支持 12,500+ 镜无 SQLite 999 变量上限崩溃）。"""
    subq = select(jobs_db.Shot.id).where(jobs_db.Shot.project_id == project_id)
    if episode_id is not None:
        subq = subq.where(jobs_db.Shot.episode_id == episode_id)
    cnt = int(s.scalar(select(func.count()).select_from(subq.subquery())) or 0)
    if cnt:
        s.execute(jobs_db.Candidate.__table__.delete().where(jobs_db.Candidate.shot_id.in_(subq)))
        del_shots = jobs_db.Shot.__table__.delete().where(jobs_db.Shot.project_id == project_id)
        if episode_id is not None:
            del_shots = del_shots.where(jobs_db.Shot.episode_id == episode_id)
        s.execute(del_shots)
    return cnt


def _shot_has_real_media(sh):
    cont = sh.continuity or {}
    return bool(
        media_cache.is_media_url(sh.image_key)
        or media_cache.is_media_url(cont.get("video_url"))
        or media_cache.is_media_url(cont.get("voice_url"))
    )


def _project_model_config(project_id):
    """全局模型配置（5s TTL 自动与 DB 同步，消弭跨容器脑裂）+ 项目级覆盖（model/api_url；Key 仍取全局）。"""
    fresh_cfg = _get_fresh_model_config()
    cfg = {k: dict(v) for k, v in fresh_cfg.items()}
    with Session() as s:
        rows = s.scalars(select(jobs_db.ProjectModelRoute).where(
            jobs_db.ProjectModelRoute.project_id == project_id)).all()
    for r in rows:
        if r.kind in cfg and r.enabled:
            if r.model:
                cfg[r.kind]["model"] = r.model
            if r.api_url:
                cfg[r.kind]["api_url"] = r.api_url
    return cfg

