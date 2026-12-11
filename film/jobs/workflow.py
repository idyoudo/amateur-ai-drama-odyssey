"""M13 四层工作流控制面核心引擎（Run → Stage → Item → Event + 动态权重/ETA + Soft-SLA 监控）。

设计原则（见 docs/designs/任务调度与全链路进度监控设计.md）：
1. Plan = Execute = UI：7 阶段显式建模，彻底消除隐藏步骤；
2. 短事务隔离：每次状态/事件落库均使用独立短 Session，绝不与外部模型 HTTP 调用共享事务；
3. 存活性与推进性分离：维护 last_progress_at + in_flight 活跃调用列表 + Soft-SLA 看门狗判定；
4. 动态权重与实时 ETA：按画质档位与待执行项数动态分配权重，结合历史 P50 耗时估算剩余时间。
"""
import datetime as _dt
import threading
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm.attributes import flag_modified

from . import db as jobs_db


# 显式 7 阶段标准定义（与前端进度条 1:1 绑定）
EPISODE_STAGE_CATALOG: Tuple[Dict[str, Any], ...] = (
    {"stage_key": "script", "label": "1. 剧本", "order_no": 1, "depends_on": [], "stage_nav": "M2 剧本"},
    {"stage_key": "storyboard", "label": "2. 连续分镜", "order_no": 2, "depends_on": ["script"], "stage_nav": "M4 分镜"},
    {"stage_key": "assets", "label": "3. 资产锚定", "order_no": 3, "depends_on": ["storyboard"], "stage_nav": "M3 选角"},
    {"stage_key": "keyframes", "label": "4. 关键帧", "order_no": 4, "depends_on": ["assets"], "stage_nav": "M4 分镜"},
    {"stage_key": "voice", "label": "5. 台词配音", "order_no": 5, "depends_on": ["storyboard"], "stage_nav": "M5 摄影"},
    {"stage_key": "video", "label": "6. 动态视频", "order_no": 6, "depends_on": ["keyframes", "voice"], "stage_nav": "M5 摄影"},
    {"stage_key": "compose", "label": "7. 整集成片", "order_no": 7, "depends_on": ["video", "voice"], "stage_nav": "M5 摄影"},
)

# 冷启动各类模型单次调用基线耗时（秒）
DEFAULT_UNIT_SEC: Dict[str, float] = {
    "text": 18.0,
    "image": 24.0,
    "vlm": 3.0,
    "tts": 1.8,
    "video": 90.0,
    "compose": 14.0,
    "animatic": 16.0,
}

# Soft-SLA 软超时阈值（秒）：超过即发 stall_warning，提示上游偏慢但不盲目强杀
SOFT_SLA_SEC: Dict[str, int] = {
    "text": 45,
    "image": 48,
    "vlm": 25,
    "tts": 15,
    "video": 240,
    "compose": 90,
    "default": 50,
}

# 各阶段默认基线权重（当尚未有执行计划/项数时，按 video_coverage_mode 动态切换）
STAGE_WEIGHT_PROFILES: Dict[str, Dict[str, float]] = {
    "none_animatic": {
        "script": 0.12,
        "storyboard": 0.08,
        "assets": 0.18,
        "keyframes": 0.42,
        "voice": 0.08,
        "video": 0.04,
        "compose": 0.08,
    },
    "hybrid_hero": {
        "script": 0.10,
        "storyboard": 0.07,
        "assets": 0.15,
        "keyframes": 0.25,
        "voice": 0.08,
        "video": 0.27,
        "compose": 0.08,
    },
    "all_shots": {
        "script": 0.08,
        "storyboard": 0.06,
        "assets": 0.12,
        "keyframes": 0.20,
        "voice": 0.08,
        "video": 0.38,
        "compose": 0.08,
    },
}


def compute_dynamic_stage_weights(
    cov_mode: str = "hybrid_hero",
    pending_counts: Optional[Dict[str, int]] = None,
    unit_secs: Optional[Dict[str, float]] = None,
) -> Dict[str, float]:
    """按画质档位与待执行项数动态计算 7 阶段权重（归一化总和 = 1.0）。"""
    mode = str(cov_mode or "hybrid_hero")
    base = dict(STAGE_WEIGHT_PROFILES.get(mode, STAGE_WEIGHT_PROFILES["hybrid_hero"]))
    if not pending_counts:
        return base
    u = dict(DEFAULT_UNIT_SEC)
    if unit_secs:
        for k, v in unit_secs.items():
            if v and float(v) > 0:
                u[k] = float(v)

    est_sec: Dict[str, float] = {}
    est_sec["script"] = max(1, int(pending_counts.get("script", 1))) * u["text"] * 1.5
    est_sec["storyboard"] = max(1, int(pending_counts.get("storyboard", 1))) * u["text"]
    est_sec["assets"] = max(1, int(pending_counts.get("assets", 0))) * (u["image"] + u["vlm"]) if int(pending_counts.get("assets", 0)) > 0 else 4.0
    est_sec["keyframes"] = max(1, int(pending_counts.get("keyframes", 0))) * (u["image"] + u["vlm"]) if int(pending_counts.get("keyframes", 0)) > 0 else 4.0
    est_sec["voice"] = max(1, int(pending_counts.get("voice", 0))) * u["tts"] if int(pending_counts.get("voice", 0)) > 0 else 2.0
    if mode == "none_animatic":
        est_sec["video"] = u["animatic"]
    else:
        vcnt = int(pending_counts.get("video", 0))
        est_sec["video"] = max(1, vcnt) * (u["video"] / 3.0) if vcnt > 0 else 4.0
    est_sec["compose"] = u["compose"]

    total = sum(est_sec.values())
    if total <= 0:
        return base
    # 与静态先验做 70/30 平滑融合，避免极端项数把单阶段压到 0%
    blended = {}
    for k in base:
        blended[k] = 0.70 * (est_sec.get(k, 1.0) / total) + 0.30 * base[k]
    bsum = sum(blended.values()) or 1.0
    return {k: round(v / bsum, 4) for k, v in blended.items()}


def query_historical_unit_secs(session) -> Dict[str, float]:
    """从最近 7 天成功的 model_call_logs 计算各类模型 P50 耗时（秒），无样本回退冷启动基线。"""
    out = dict(DEFAULT_UNIT_SEC)
    try:
        cutoff = _dt.datetime.utcnow() - _dt.timedelta(days=7)
        M = jobs_db.ModelCallLog
        rows = session.execute(
            select(M.kind, M.duration_ms)
            .where(M.status == "success", M.started_at >= cutoff, M.duration_ms > 0)
            .order_by(M.id.desc())
            .limit(400)
        ).all()
        by_kind: Dict[str, List[int]] = {}
        for kind, dms in rows:
            k = str(kind or "").strip().lower()
            if k in out:
                by_kind.setdefault(k, []).append(int(dms or 0))
        for k, vals in by_kind.items():
            if len(vals) >= 3:
                vals.sort()
                p50_ms = vals[len(vals) // 2]
                out[k] = max(0.8, min(300.0, round(p50_ms / 1000.0, 2)))
    except Exception:  # noqa: BLE001
        pass
    return out


def evaluate_health_state(
    status: str,
    in_flight: Sequence[Dict[str, Any]],
    last_progress_at: Optional[_dt.datetime],
    rate_limit_until: float = 0.0,
    now_ts: Optional[float] = None,
) -> Dict[str, Any]:
    """区分存活性与推进性：判定 active / waiting_upstream / rate_limited / stall_warning。"""
    now_f = float(now_ts if now_ts is not None else time.time())
    if status != "running":
        return {
            "health_state": status or "idle",
            "last_progress_sec_ago": 0,
            "rate_limit_sec_left": 0,
            "stall_warning": None,
        }

    rl_left = max(0, int(round(float(rate_limit_until or 0.0) - now_f)))
    last_prog_ts = (
        last_progress_at.replace(tzinfo=_dt.timezone.utc).timestamp()
        if isinstance(last_progress_at, _dt.datetime)
        else now_f
    )
    since_prog = max(0, int(round(now_f - last_prog_ts)))

    if rl_left > 0:
        return {
            "health_state": "rate_limited",
            "last_progress_sec_ago": since_prog,
            "rate_limit_sec_left": rl_left,
            "stall_warning": None,
        }

    # 检查活跃外部调用是否超过 Soft-SLA
    slowest = None
    slowest_elapsed = 0
    slowest_sla = SOFT_SLA_SEC["default"]
    for c in (in_flight or []):
        if not isinstance(c, dict):
            continue
        cs = float(c.get("started_at") or now_f)
        el = max(0, int(round(now_f - cs)))
        sla = int(SOFT_SLA_SEC.get(str(c.get("kind") or "").lower(), SOFT_SLA_SEC["default"]))
        if el > slowest_elapsed:
            slowest_elapsed = el
            slowest = c
            slowest_sla = sla

    if slowest is not None and slowest_elapsed >= slowest_sla:
        return {
            "health_state": "stall_warning",
            "last_progress_sec_ago": since_prog,
            "rate_limit_sec_left": 0,
            "stall_warning": {
                "kind": slowest.get("kind") or "",
                "model": slowest.get("model") or "",
                "action": slowest.get("action") or "",
                "label": slowest.get("label") or "",
                "elapsed_sec": slowest_elapsed,
                "soft_sla_sec": slowest_sla,
                "message": "上游 %s 响应偏慢（已等待 %ds，软阈值 %ds），仍在等待返回…" % (
                    slowest.get("model") or slowest.get("kind") or "模型",
                    slowest_elapsed,
                    slowest_sla,
                ),
            },
        }

    if slowest is not None and slowest_elapsed >= 12:
        return {
            "health_state": "waiting_upstream",
            "last_progress_sec_ago": since_prog,
            "rate_limit_sec_left": 0,
            "stall_warning": None,
        }

    if since_prog >= SOFT_SLA_SEC["default"] * 2 and not in_flight:
        return {
            "health_state": "stall_warning",
            "last_progress_sec_ago": since_prog,
            "rate_limit_sec_left": 0,
            "stall_warning": {
                "kind": "worker",
                "model": "",
                "action": "",
                "label": "",
                "elapsed_sec": since_prog,
                "soft_sla_sec": SOFT_SLA_SEC["default"] * 2,
                "message": "已超过 %ds 未收到新推进事件，建议查看实时执行流或调用日志确认状态" % since_prog,
            },
        }

    return {
        "health_state": "active",
        "last_progress_sec_ago": since_prog,
        "rate_limit_sec_left": 0,
        "stall_warning": None,
    }


def _iso_utc(dt_val: Optional[_dt.datetime]) -> str:
    if not dt_val:
        return ""
    return dt_val.replace(tzinfo=_dt.timezone.utc).isoformat().replace("+00:00", "Z")


def _ts_utc(dt_val: Optional[_dt.datetime]) -> float:
    if not dt_val:
        return 0.0
    return round(dt_val.replace(tzinfo=_dt.timezone.utc).timestamp(), 2)


class WorkflowTracker:
    """短事务工作流实时追踪器（供编排器与路由回调使用，全异常隔离不中断主业务）。"""

    def __init__(
        self,
        session_factory,
        *,
        project_id: int,
        episode_id: int,
        job_id: Optional[int] = None,
        quality_tier: str = "commercial_hybrid",
        cov_mode: str = "hybrid_hero",
        run_kind: str = "episode_produce",
        policy_snapshot: Optional[Dict[str, Any]] = None,
        estimated_cny: float = 0.0,
    ):
        self._sf = session_factory
        self.project_id = int(project_id)
        self.episode_id = int(episode_id)
        self.job_id = int(job_id) if job_id else None
        self.quality_tier = str(quality_tier or "commercial_hybrid")
        self.cov_mode = str(cov_mode or "hybrid_hero")
        self.run_kind = str(run_kind or "episode_produce")
        self._lock = threading.Lock()
        self._in_flight: Dict[str, Dict[str, Any]] = {}
        self._rate_limit_until: float = 0.0
        self._unit_secs: Dict[str, float] = dict(DEFAULT_UNIT_SEC)
        self._current_stage: str = "script"
        self.run_id: int = 0
        self._stage_ids: Dict[str, int] = {}
        self._init_run(policy_snapshot or {}, estimated_cny=estimated_cny)

    def _init_run(self, policy_snapshot: Dict[str, Any], estimated_cny: float = 0.0) -> None:
        now = _dt.datetime.utcnow()
        with self._sf() as s:
            self._unit_secs = query_historical_unit_secs(s)
            weights = compute_dynamic_stage_weights(self.cov_mode, unit_secs=self._unit_secs)
            run = jobs_db.WorkflowRun(
                job_id=self.job_id,
                project_id=self.project_id,
                episode_id=self.episode_id,
                run_kind=self.run_kind,
                quality_tier=self.quality_tier,
                status="running",
                policy_snapshot=dict(policy_snapshot),
                progress_pct=0.0,
                eta_sec=None,
                estimated_cny=round(float(estimated_cny or 0.0), 2),
                actual_cny=0.0,
                active_summary={
                    "stage_key": "script",
                    "message": "正在初始化制片执行计划…",
                    "in_flight": [],
                    "rate_limit_until": 0.0,
                    "updated_at": round(time.time(), 1),
                },
                started_at=now,
                last_progress_at=now,
            )
            s.add(run)
            s.flush()
            self.run_id = int(run.id)
            for spec in EPISODE_STAGE_CATALOG:
                skey = spec["stage_key"]
                lbl = spec["label"]
                if skey == "video" and self.cov_mode == "none_animatic":
                    lbl = "6. 动态漫运镜（¥0）"
                elif skey == "video" and self.cov_mode == "hybrid_hero":
                    lbl = "6. 混动视频渲染"
                st = jobs_db.WorkflowStage(
                    run_id=self.run_id,
                    stage_key=skey,
                    label=lbl,
                    order_no=spec["order_no"],
                    depends_on=list(spec["depends_on"]),
                    status="pending",
                    weight=float(weights.get(skey, 0.1)),
                    total_items=0,
                    done_items=0,
                    skipped_items=0,
                    failed_items=0,
                    detail="",
                    meta={"stage_nav": spec["stage_nav"]},
                )
                s.add(st)
                s.flush()
                self._stage_ids[skey] = int(st.id)
            s.add(jobs_db.WorkflowEvent(
                run_id=self.run_id,
                stage_key="script",
                event_type="run_started",
                severity="info",
                message="启动第 %d 集全自动制片（档位：%s）" % (self.episode_id, self.quality_tier),
                meta={"job_id": self.job_id, "quality_tier": self.quality_tier, "cov_mode": self.cov_mode},
            ))
            s.commit()

    def _recompute_run_metrics_in_tx(self, s, run: jobs_db.WorkflowRun) -> None:
        stages = s.scalars(
            select(jobs_db.WorkflowStage)
            .where(jobs_db.WorkflowStage.run_id == self.run_id)
            .order_by(jobs_db.WorkflowStage.order_no)
        ).all()
        total_w = 0.0
        done_w = 0.0
        eta_rem = 0.0
        for st in stages:
            w = float(st.weight or 0.0)
            if w <= 0:
                continue
            total_w += w
            if st.status in ("completed", "skipped"):
                done_w += w
            elif st.status == "running":
                tot = max(1, int(st.total_items or 0))
                dn = min(tot, int(st.done_items or 0) + int(st.skipped_items or 0))
                ratio = max(0.05, min(0.98, dn / float(tot))) if st.total_items else 0.25
                done_w += w * ratio
                rem_items = max(0, tot - dn)
                unit_s = self._stage_unit_sec(st.stage_key)
                eta_rem += rem_items * unit_s
            elif st.status == "pending":
                est_cnt = int(st.total_items or 0) or self._default_stage_items(st.stage_key)
                eta_rem += est_cnt * self._stage_unit_sec(st.stage_key)
        pct = round((done_w / total_w) * 100.0, 1) if total_w > 0 else 0.0
        if run.status == "completed":
            pct = 100.0
            eta_rem = 0.0
        run.progress_pct = min(100.0, max(0.0, pct))
        run.eta_sec = max(0, int(round(eta_rem))) if run.status == "running" else 0

    def _stage_unit_sec(self, stage_key: str) -> float:
        if stage_key in ("script", "storyboard"):
            return float(self._unit_secs.get("text", 18.0))
        if stage_key in ("assets", "keyframes"):
            return float(self._unit_secs.get("image", 24.0)) + float(self._unit_secs.get("vlm", 3.0))
        if stage_key == "voice":
            return float(self._unit_secs.get("tts", 1.8))
        if stage_key == "video":
            if self.cov_mode == "none_animatic":
                return float(self._unit_secs.get("animatic", 16.0))
            return float(self._unit_secs.get("video", 90.0)) / 3.0
        return float(self._unit_secs.get("compose", 14.0))

    def _default_stage_items(self, stage_key: str) -> int:
        if stage_key in ("script", "storyboard", "compose"):
            return 1
        if stage_key == "assets":
            return 5
        if stage_key == "keyframes":
            return 18
        if stage_key == "voice":
            return 12
        if stage_key == "video":
            return 1 if self.cov_mode == "none_animatic" else 6
        return 1

    def update_plan_counts(self, pending_counts: Dict[str, int]) -> None:
        """动态修正各阶段预计待办项数与权重（例如剧本拆完后已知精确镜头数与台词数）。"""
        try:
            weights = compute_dynamic_stage_weights(
                self.cov_mode, pending_counts=pending_counts, unit_secs=self._unit_secs,
            )
            with self._sf() as s:
                stages = s.scalars(
                    select(jobs_db.WorkflowStage).where(jobs_db.WorkflowStage.run_id == self.run_id)
                ).all()
                for st in stages:
                    if st.stage_key in weights:
                        st.weight = float(weights[st.stage_key])
                    if st.stage_key in pending_counts and st.status == "pending":
                        st.total_items = max(0, int(pending_counts[st.stage_key]))
                run = s.get(jobs_db.WorkflowRun, self.run_id)
                if run is not None:
                    self._recompute_run_metrics_in_tx(s, run)
                s.commit()
        except Exception:  # noqa: BLE001
            pass

    def start_stage(
        self,
        stage_key: str,
        *,
        total_items: int = 1,
        skipped_items: int = 0,
        detail: str = "",
    ) -> None:
        self._current_stage = stage_key
        now = _dt.datetime.utcnow()
        try:
            with self._sf() as s:
                st = s.scalars(select(jobs_db.WorkflowStage).where(
                    jobs_db.WorkflowStage.run_id == self.run_id,
                    jobs_db.WorkflowStage.stage_key == stage_key,
                )).first()
                if st is not None:
                    st.status = "running"
                    st.total_items = max(0, int(total_items))
                    st.skipped_items = max(0, int(skipped_items))
                    st.done_items = max(0, int(st.done_items or 0))
                    if detail:
                        st.detail = str(detail)[:256]
                    if st.started_at is None:
                        st.started_at = now
                run = s.get(jobs_db.WorkflowRun, self.run_id)
                if run is not None:
                    run.last_progress_at = now
                    act = dict(run.active_summary or {})
                    act["stage_key"] = stage_key
                    if detail:
                        act["message"] = str(detail)[:240]
                    act["updated_at"] = round(time.time(), 1)
                    run.active_summary = act
                    flag_modified(run, "active_summary")
                    self._recompute_run_metrics_in_tx(s, run)
                s.add(jobs_db.WorkflowEvent(
                    run_id=self.run_id,
                    stage_key=stage_key,
                    event_type="stage_started",
                    severity="info",
                    message=(detail or ("开始阶段：%s" % stage_key))[:512],
                    meta={"total_items": total_items, "skipped_items": skipped_items},
                ))
                s.commit()
        except Exception:  # noqa: BLE001
            pass

    def advance_stage_progress(
        self,
        stage_key: str,
        *,
        done_items: Optional[int] = None,
        total_items: Optional[int] = None,
        skipped_items: Optional[int] = None,
        failed_items: Optional[int] = None,
        detail: str = "",
        event_message: str = "",
        event_type: str = "item_progress",
        severity: str = "info",
        meta: Optional[Dict[str, Any]] = None,
    ) -> None:
        now = _dt.datetime.utcnow()
        try:
            with self._sf() as s:
                st = s.scalars(select(jobs_db.WorkflowStage).where(
                    jobs_db.WorkflowStage.run_id == self.run_id,
                    jobs_db.WorkflowStage.stage_key == stage_key,
                )).first()
                if st is not None:
                    if st.status == "pending":
                        st.status = "running"
                        st.started_at = now
                    if total_items is not None:
                        st.total_items = max(0, int(total_items))
                    if done_items is not None:
                        st.done_items = max(0, int(done_items))
                    if skipped_items is not None:
                        st.skipped_items = max(0, int(skipped_items))
                    if failed_items is not None:
                        st.failed_items = max(0, int(failed_items))
                    if detail:
                        st.detail = str(detail)[:256]
                run = s.get(jobs_db.WorkflowRun, self.run_id)
                if run is not None:
                    run.last_progress_at = now
                    act = dict(run.active_summary or {})
                    act["stage_key"] = stage_key
                    if detail:
                        act["message"] = str(detail)[:240]
                    act["updated_at"] = round(time.time(), 1)
                    run.active_summary = act
                    flag_modified(run, "active_summary")
                    self._recompute_run_metrics_in_tx(s, run)
                if event_message:
                    s.add(jobs_db.WorkflowEvent(
                        run_id=self.run_id,
                        stage_key=stage_key,
                        event_type=event_type[:48],
                        severity=severity[:16],
                        message=str(event_message)[:512],
                        meta=dict(meta or {}),
                    ))
                s.commit()
        except Exception:  # noqa: BLE001
            pass

    def complete_stage(
        self,
        stage_key: str,
        *,
        status: str = "completed",
        done_items: Optional[int] = None,
        total_items: Optional[int] = None,
        skipped_items: Optional[int] = None,
        failed_items: Optional[int] = None,
        detail: str = "",
    ) -> None:
        now = _dt.datetime.utcnow()
        try:
            with self._sf() as s:
                st = s.scalars(select(jobs_db.WorkflowStage).where(
                    jobs_db.WorkflowStage.run_id == self.run_id,
                    jobs_db.WorkflowStage.stage_key == stage_key,
                )).first()
                dur_ms = 0
                if st is not None:
                    st.status = status
                    if total_items is not None:
                        st.total_items = max(0, int(total_items))
                    if done_items is not None:
                        st.done_items = max(0, int(done_items))
                    if skipped_items is not None:
                        st.skipped_items = max(0, int(skipped_items))
                    if failed_items is not None:
                        st.failed_items = max(0, int(failed_items))
                    if detail:
                        st.detail = str(detail)[:256]
                    if st.started_at is None:
                        st.started_at = now
                    st.ended_at = now
                    dur_ms = max(0, int((now - st.started_at).total_seconds() * 1000))
                    st.duration_ms = dur_ms
                run = s.get(jobs_db.WorkflowRun, self.run_id)
                if run is not None:
                    run.last_progress_at = now
                    self._recompute_run_metrics_in_tx(s, run)
                sev = "ok" if status in ("completed", "skipped") else ("error" if status == "failed" else "warn")
                s.add(jobs_db.WorkflowEvent(
                    run_id=self.run_id,
                    stage_key=stage_key,
                    event_type="stage_%s" % status,
                    severity=sev,
                    message=(detail or ("阶段 %s 状态：%s" % (stage_key, status)))[:512],
                    meta={"duration_ms": dur_ms},
                ))
                s.commit()
        except Exception:  # noqa: BLE001
            pass

    def upsert_item(
        self,
        stage_key: str,
        item_key: str,
        *,
        item_type: str = "generic",
        label: str = "",
        status: str = "running",
        active_model: str = "",
        artifact_url: str = "",
        error_class: str = "",
        error_message: str = "",
        duration_ms: Optional[int] = None,
        cost_cny: Optional[float] = None,
    ) -> Optional[int]:
        now = _dt.datetime.utcnow()
        try:
            with self._sf() as s:
                row = s.scalars(select(jobs_db.WorkflowItem).where(
                    jobs_db.WorkflowItem.run_id == self.run_id,
                    jobs_db.WorkflowItem.stage_key == stage_key,
                    jobs_db.WorkflowItem.item_key == item_key[:96],
                )).first()
                if row is None:
                    row = jobs_db.WorkflowItem(
                        run_id=self.run_id,
                        stage_id=self._stage_ids.get(stage_key),
                        stage_key=stage_key[:32],
                        item_key=item_key[:96],
                        item_type=item_type[:32],
                        label=(label or item_key)[:128],
                        status=status[:24],
                        started_at=(now if status == "running" else None),
                    )
                    s.add(row)
                row.status = status[:24]
                if label:
                    row.label = label[:128]
                if active_model:
                    row.active_model = active_model[:128]
                if status == "running":
                    row.attempt = int(row.attempt or 0) + 1
                    row.call_started_at = now
                    if row.started_at is None:
                        row.started_at = now
                elif status in ("completed", "failed", "skipped", "cancelled"):
                    row.ended_at = now
                    row.call_started_at = None
                    if duration_ms is not None:
                        row.duration_ms = max(0, int(duration_ms))
                    elif row.started_at is not None:
                        row.duration_ms = max(0, int((now - row.started_at).total_seconds() * 1000))
                if artifact_url:
                    row.artifact_url = artifact_url
                if error_class:
                    row.error_class = error_class[:32]
                if error_message:
                    row.error_message = error_message[:512]
                if cost_cny is not None:
                    row.cost_cny = round(float(cost_cny), 4)
                s.commit()
                return int(row.id)
        except Exception:  # noqa: BLE001
            return None

    def emit_event(
        self,
        event_type: str,
        message: str,
        *,
        stage_key: Optional[str] = None,
        item_id: Optional[int] = None,
        severity: str = "info",
        meta: Optional[Dict[str, Any]] = None,
    ) -> None:
        try:
            now = _dt.datetime.utcnow()
            with self._sf() as s:
                s.add(jobs_db.WorkflowEvent(
                    run_id=self.run_id,
                    stage_key=(stage_key or self._current_stage)[:32],
                    item_id=item_id,
                    event_type=str(event_type)[:48],
                    severity=str(severity or "info")[:16],
                    message=str(message or "")[:512],
                    meta=dict(meta or {}),
                ))
                run = s.get(jobs_db.WorkflowRun, self.run_id)
                if run is not None:
                    run.last_progress_at = now
                s.commit()
        except Exception:  # noqa: BLE001
            pass

    def set_rate_limit(self, cooldown_until: float, message: str = "") -> None:
        with self._lock:
            self._rate_limit_until = float(cooldown_until or 0.0)
        self._flush_active_summary(message=message)
        if message:
            self.emit_event("provider_rate_limited", message, severity="warn", meta={"cooldown_until": cooldown_until})

    def inflight_hook(self, phase: str, info: Dict[str, Any]) -> None:
        """接入 call_logger.call_context(inflight_hook=...) 的实时外部调用监听器。"""
        cid = str(info.get("call_id") or "")
        if not cid:
            return
        now_f = round(time.time(), 2)
        if phase == "start":
            entry = {
                "call_id": cid,
                "kind": str(info.get("kind") or "")[:24],
                "action": str(info.get("action") or "")[:64],
                "vendor": str(info.get("vendor") or "")[:32],
                "model": str(info.get("model") or "")[:96],
                "stage_key": str(info.get("stage_key") or self._current_stage)[:32],
                "label": str(info.get("label") or "")[:96],
                "started_at": float(info.get("started_at") or now_f),
            }
            with self._lock:
                self._in_flight[cid] = entry
            self._flush_active_summary()
        elif phase == "end":
            with self._lock:
                prev = self._in_flight.pop(cid, None)
            dur_ms = int(info.get("duration_ms") or 0)
            st = str(info.get("status") or "success")
            self._flush_active_summary()
            if st in ("failed", "timeout"):
                mdl = str(info.get("model") or (prev or {}).get("model") or "")
                act = str(info.get("action") or (prev or {}).get("action") or "")
                err_m = str(info.get("error_message") or info.get("error_code") or "调用失败")[:160]
                self.emit_event(
                    "model_call_error",
                    "模型调用异常（%s · %s · %.1fs）：%s" % (mdl or act, act, dur_ms / 1000.0, err_m),
                    stage_key=str(info.get("stage_key") or self._current_stage),
                    severity="warn",
                    meta={"model": mdl, "action": act, "duration_ms": dur_ms, "status": st},
                )

    def _flush_active_summary(self, message: str = "") -> None:
        try:
            now = _dt.datetime.utcnow()
            with self._lock:
                in_flight_list = list(self._in_flight.values())[:6]
                rl_until = self._rate_limit_until
            with self._sf() as s:
                run = s.get(jobs_db.WorkflowRun, self.run_id)
                if run is None:
                    return
                act = dict(run.active_summary or {})
                act["stage_key"] = self._current_stage
                if message:
                    act["message"] = str(message)[:240]
                act["in_flight"] = in_flight_list
                act["rate_limit_until"] = rl_until
                act["updated_at"] = round(time.time(), 1)
                run.active_summary = act
                run.last_progress_at = now
                flag_modified(run, "active_summary")
                s.commit()
        except Exception:  # noqa: BLE001
            pass

    def finish_run(self, status: str, message: str = "", error: str = "") -> None:
        now = _dt.datetime.utcnow()
        with self._lock:
            self._in_flight.clear()
            self._rate_limit_until = 0.0
        try:
            with self._sf() as s:
                run = s.get(jobs_db.WorkflowRun, self.run_id)
                if run is None:
                    return
                run.status = str(status)[:32]
                if status in ("completed", "failed", "cancelled", "blocked"):
                    run.ended_at = now
                run.last_progress_at = now
                if error:
                    run.error_message = str(error)[:512]
                act = dict(run.active_summary or {})
                act["in_flight"] = []
                act["rate_limit_until"] = 0.0
                if message:
                    act["message"] = str(message)[:240]
                act["updated_at"] = round(time.time(), 1)
                run.active_summary = act
                flag_modified(run, "active_summary")
                self._recompute_run_metrics_in_tx(s, run)
                sev = "ok" if status == "completed" else ("warn" if status in ("waiting_human", "cancelled", "blocked") else "error")
                s.add(jobs_db.WorkflowEvent(
                    run_id=self.run_id,
                    stage_key=self._current_stage,
                    event_type="run_%s" % status,
                    severity=sev,
                    message=(message or error or ("任务结束：%s" % status))[:512],
                    meta={"status": status},
                ))
                s.commit()
        except Exception:  # noqa: BLE001
            pass


def _estimate_run_actual_cny(session, run_id: int) -> float:
    """根据 model_call_logs(run_id=...) 结合单源价目表计算本次运行实耗费用（CNY）。"""
    try:
        from film.cost import pricing as cost_pricing
        M = jobs_db.ModelCallLog
        rows = session.execute(
            select(
                M.kind, M.model,
                func.coalesce(func.sum(M.prompt_tokens), 0),
                func.coalesce(func.sum(M.completion_tokens), 0),
                func.coalesce(func.sum(M.cached_tokens), 0),
                func.coalesce(func.sum(M.image_count), 0),
                func.coalesce(func.sum(M.video_seconds), 0.0),
                func.coalesce(func.sum(M.audio_chars), 0),
            )
            .where(M.run_id == int(run_id))
            .group_by(M.kind, M.model)
        ).all()
        total = 0.0
        for kind, model, pt, ct, cached, imgs, vsec, achars in rows:
            k = "text" if kind == "vlm" else str(kind or "text")
            total += float(cost_pricing.compute_usage_cny(
                kind=k,
                model=model or "",
                prompt_tokens=int(pt or 0),
                completion_tokens=int(ct or 0),
                cached_tokens=int(cached or 0),
                image_count=int(imgs or 0),
                video_seconds=float(vsec or 0.0),
                audio_chars=int(achars or 0),
            ) or 0.0)
        return round(total, 2)
    except Exception:  # noqa: BLE001
        return 0.0


def serialize_run_snapshot(
    session,
    run: Optional[jobs_db.WorkflowRun],
    *,
    event_limit: int = 20,
    include_items: bool = False,
) -> Optional[Dict[str, Any]]:
    """O(1) 索引查询序列化完整工作流监控快照（含实时健康态、ETA、活跃调用与近期事件流）。"""
    if run is None:
        return None
    now_f = time.time()
    stages = session.scalars(
        select(jobs_db.WorkflowStage)
        .where(jobs_db.WorkflowStage.run_id == run.id)
        .order_by(jobs_db.WorkflowStage.order_no)
    ).all()
    events = session.scalars(
        select(jobs_db.WorkflowEvent)
        .where(jobs_db.WorkflowEvent.run_id == run.id)
        .order_by(jobs_db.WorkflowEvent.id.desc())
        .limit(max(1, min(100, int(event_limit))))
    ).all()

    act = dict(run.active_summary or {})
    in_flight = list(act.get("in_flight") or [])
    rl_until = float(act.get("rate_limit_until") or 0.0)
    health = evaluate_health_state(
        run.status,
        in_flight=in_flight,
        last_progress_at=run.last_progress_at or run.updated_at,
        rate_limit_until=rl_until,
        now_ts=now_f,
    )
    started_ts = _ts_utc(run.started_at or run.created_at)
    ended_ts = _ts_utc(run.ended_at) if run.ended_at else now_f
    elapsed_sec = max(0, int(round(ended_ts - started_ts))) if started_ts else 0
    actual_cny = _estimate_run_actual_cny(session, run.id)
    if actual_cny <= 0 and run.actual_cny:
        actual_cny = round(float(run.actual_cny), 2)

    in_flight_out = []
    for c in in_flight:
        if not isinstance(c, dict):
            continue
        cs = float(c.get("started_at") or now_f)
        in_flight_out.append({
            "call_id": c.get("call_id") or "",
            "kind": c.get("kind") or "",
            "action": c.get("action") or "",
            "vendor": c.get("vendor") or "",
            "model": c.get("model") or "",
            "stage_key": c.get("stage_key") or "",
            "label": c.get("label") or "",
            "started_at": cs,
            "elapsed_sec": max(0, int(round(now_f - cs))),
            "soft_sla_sec": int(SOFT_SLA_SEC.get(str(c.get("kind") or "").lower(), SOFT_SLA_SEC["default"])),
        })

    stages_out = []
    for st in stages:
        st_dur_ms = int(st.duration_ms or 0)
        if st.status == "running" and st.started_at is not None:
            st_dur_ms = max(0, int((now_f - _ts_utc(st.started_at)) * 1000))
        stages_out.append({
            "stage_key": st.stage_key,
            "label": st.label,
            "order_no": st.order_no,
            "status": st.status,
            "weight": round(float(st.weight or 0.0), 4),
            "total_items": int(st.total_items or 0),
            "done_items": int(st.done_items or 0),
            "skipped_items": int(st.skipped_items or 0),
            "failed_items": int(st.failed_items or 0),
            "duration_ms": st_dur_ms,
            "detail": st.detail or "",
            "started_at": _iso_utc(st.started_at),
            "ended_at": _iso_utc(st.ended_at),
        })

    failed_items_count = int(session.scalar(
        select(func.count(jobs_db.WorkflowItem.id)).where(
            jobs_db.WorkflowItem.run_id == run.id,
            jobs_db.WorkflowItem.status == "failed",
        )
    ) or 0)
    out: Dict[str, Any] = {
        "run_id": run.id,
        "job_id": run.job_id,
        "project_id": run.project_id,
        "episode_id": run.episode_id,
        "run_kind": run.run_kind,
        "quality_tier": run.quality_tier,
        "status": run.status,
        "health_state": health["health_state"],
        "progress_pct": round(float(run.progress_pct or 0.0), 1),
        "elapsed_sec": elapsed_sec,
        "eta_sec": run.eta_sec,
        "last_progress_sec_ago": health["last_progress_sec_ago"],
        "rate_limit_sec_left": health["rate_limit_sec_left"],
        "stall_warning": health["stall_warning"],
        "failed_items_count": failed_items_count,
        "estimated_cny": round(float(run.estimated_cny or 0.0), 2),
        "actual_cny": actual_cny,
        "active_stage": str(act.get("stage_key") or ""),
        "active_message": str(act.get("message") or ""),
        "in_flight": in_flight_out,
        "started_at": _iso_utc(run.started_at or run.created_at),
        "ended_at": _iso_utc(run.ended_at),
        "error_message": run.error_message or "",
        "stages": stages_out,
        "recent_events": [
            {
                "id": ev.id,
                "stage_key": ev.stage_key or "",
                "item_id": ev.item_id,
                "event_type": ev.event_type,
                "severity": ev.severity,
                "message": ev.message,
                "meta": ev.meta or {},
                "created_at": _iso_utc(ev.created_at),
            }
            for ev in events
        ],
    }

    if include_items:
        items = session.scalars(
            select(jobs_db.WorkflowItem)
            .where(jobs_db.WorkflowItem.run_id == run.id)
            .order_by(jobs_db.WorkflowItem.id.asc())
        ).all()
        out["items"] = [
            {
                "id": it.id,
                "stage_key": it.stage_key,
                "item_key": it.item_key,
                "item_type": it.item_type,
                "label": it.label,
                "status": it.status,
                "attempt": int(it.attempt or 0),
                "active_model": it.active_model or "",
                "artifact_url": it.artifact_url or "",
                "error_class": it.error_class or "",
                "error_message": it.error_message or "",
                "duration_ms": int(it.duration_ms or 0),
                "cost_cny": round(float(it.cost_cny or 0.0), 4),
                "started_at": _iso_utc(it.started_at),
                "ended_at": _iso_utc(it.ended_at),
            }
            for it in items
        ]

    return out


def get_latest_episode_run_snapshot(
    session,
    project_id: int,
    episode_id: int,
    *,
    event_limit: int = 20,
) -> Optional[Dict[str, Any]]:
    row = session.scalars(
        select(jobs_db.WorkflowRun)
        .where(
            jobs_db.WorkflowRun.project_id == int(project_id),
            jobs_db.WorkflowRun.episode_id == int(episode_id),
        )
        .order_by(jobs_db.WorkflowRun.id.desc())
        .limit(1)
    ).first()
    return serialize_run_snapshot(session, row, event_limit=event_limit)
