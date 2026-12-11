"""大模型接口调用日志异步持久化、查询、多维分析与 CSV 导出（M14 / M17）。

写入架构（防连接池死锁与 SQLite 写锁自死锁）：
- 主业务线程仅执行 O(1) `queue.Queue.put_nowait()`，绝不阻塞已完成的模型调用，也不在持有外层事务时同步争抢主连接池。
- 后台守护写库线程使用独立隔离连接池（PG 开启 `pool_pre_ping=True`）按小批次落库，遇到 SQLite 瞬时锁表自动短退避重试，异常或队列满时限频输出至 stderr 告警。
"""
import atexit
import csv
import datetime as _dt
import io
import json
import queue
import sys
import threading
import time
from typing import Any, Dict, List, Optional

from sqlalchemy import case, create_engine, func, select
from sqlalchemy.orm import sessionmaker

from . import db as jobs_db


_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _csv_safe_cell(val: Any) -> Any:
    """防 Excel 公式注入：对以 =/+/-/@ 等开头的文本单元前缀单引号。"""
    if isinstance(val, str) and val and val[0] in _CSV_FORMULA_PREFIXES:
        return "'" + val
    return val


class AsyncDbLogSink:
    """非阻塞后台写库 Sink（有界队列 + 守护批写线程 + 独立连接池 + flush/atexit）。"""

    def __init__(self, session_factory, *, db_url: Optional[str] = None, maxsize: int = 2000):
        self._own_engine = None
        self._session_factory = session_factory
        self._is_sqlite = False
        url_str = str(db_url or "").strip()
        if url_str and url_str not in ("sqlite://", "sqlite:///:memory:") and ":memory:" not in url_str:
            try:
                if url_str.startswith("sqlite"):
                    eng = create_engine(url_str, connect_args={"check_same_thread": False})
                    jobs_db.configure_sqlite_pragmas(eng)
                    self._is_sqlite = True
                else:
                    eng = create_engine(
                        url_str,
                        pool_pre_ping=True,
                        pool_size=2,
                        max_overflow=2,
                        pool_recycle=1800,
                    )
                self._own_engine = eng
                self._session_factory = sessionmaker(bind=eng, expire_on_commit=False)
            except Exception as exc:  # noqa: BLE001
                self._warn("独立日志连接池初始化失败，回退共享 Session：%s" % str(exc)[:160])
        elif url_str.startswith("sqlite"):
            self._is_sqlite = True

        self._q: "queue.Queue[Optional[Dict[str, Any]]]" = queue.Queue(maxsize=max(64, int(maxsize)))
        self._closed = False
        self._last_warn_ts = 0.0
        self._dropped_count = 0
        self._thread = threading.Thread(target=self._run_loop, name="aado-model-log-writer", daemon=True)
        self._thread.start()
        atexit.register(self.flush, 2.0)

    def _warn(self, msg: str) -> None:
        now = time.monotonic()
        if now - self._last_warn_ts >= 15.0:
            self._last_warn_ts = now
            try:
                sys.stderr.write("[aado.model_call_logs] %s\n" % msg)
            except Exception:  # noqa: BLE001
                pass

    def __call__(self, rec: Dict[str, Any]) -> None:
        if self._closed or not isinstance(rec, dict):
            return
        try:
            self._q.put_nowait(dict(rec))
        except queue.Full:
            self._dropped_count += 1
            self._warn("调用日志队列已满（累计丢弃 %d 条），请检查数据库写入延迟" % self._dropped_count)

    @staticmethod
    def _to_row(rec: Dict[str, Any]) -> jobs_db.ModelCallLog:
        return jobs_db.ModelCallLog(
            project_id=rec.get("project_id"),
            episode_id=rec.get("episode_id"),
            shot_id=rec.get("shot_id"),
            run_id=rec.get("run_id"),
            stage_key=(str(rec.get("stage_key"))[:32] if rec.get("stage_key") else None),
            item_id=rec.get("item_id"),
            call_date=str(rec.get("call_date") or _dt.datetime.utcnow().strftime("%Y-%m-%d"))[:10],
            started_at=rec.get("started_at") or _dt.datetime.utcnow(),
            ended_at=rec.get("ended_at") or _dt.datetime.utcnow(),
            duration_ms=max(0, int(rec.get("duration_ms") or 0)),
            kind=str(rec.get("kind") or "text")[:24],
            operation=str(rec.get("operation") or "submit")[:24],
            action=(str(rec.get("action"))[:64] if rec.get("action") else None),
            vendor=(str(rec.get("vendor"))[:48] if rec.get("vendor") else None),
            model=(str(rec.get("model"))[:128] if rec.get("model") else None),
            endpoint=(str(rec.get("endpoint"))[:256] if rec.get("endpoint") else None),
            status=str(rec.get("status") or "success")[:24],
            http_status=(int(rec["http_status"]) if rec.get("http_status") is not None else None),
            provider_task_id=(str(rec.get("provider_task_id"))[:128] if rec.get("provider_task_id") else None),
            prompt_tokens=int(rec.get("prompt_tokens") or 0),
            completion_tokens=int(rec.get("completion_tokens") or 0),
            cached_tokens=int(rec.get("cached_tokens") or 0),
            total_tokens=int(rec.get("total_tokens") or 0),
            image_count=int(rec.get("image_count") or 0),
            video_seconds=round(float(rec.get("video_seconds") or 0.0), 2),
            audio_chars=int(rec.get("audio_chars") or 0),
            error_code=(str(rec.get("error_code"))[:64] if rec.get("error_code") else None),
            error_message=(str(rec.get("error_message"))[:512] if rec.get("error_message") else None),
            request_summary=(rec.get("request_summary") if isinstance(rec.get("request_summary"), dict) else {}),
            result_summary=(rec.get("result_summary") if isinstance(rec.get("result_summary"), dict) else {}),
        )

    def _write_batch(self, batch: List[Dict[str, Any]]) -> None:
        if not batch:
            return
        max_attempts = 4 if self._is_sqlite else 2
        for att in range(max_attempts):
            try:
                with self._session_factory() as s:
                    for rec in batch:
                        s.add(self._to_row(rec))
                    s.commit()
                return
            except Exception as exc:  # noqa: BLE001
                err_l = str(exc).lower()
                transient = ("locked" in err_l or "busy" in err_l or "closed" in err_l or "connection" in err_l)
                if transient and att + 1 < max_attempts:
                    time.sleep(0.12 * (2 ** att))
                    continue
                # 若批量中混入单条坏数据，逐条兜底写入避免整批丢失
                if len(batch) > 1:
                    for rec in batch:
                        try:
                            with self._session_factory() as s2:
                                s2.add(self._to_row(rec))
                                s2.commit()
                        except Exception as exc2:  # noqa: BLE001
                            self._warn("单条调用日志落库失败：%s" % str(exc2)[:180])
                    return
                self._warn("调用日志落库失败（%d 条）：%s" % (len(batch), str(exc)[:180]))
                return

    def _run_loop(self) -> None:
        while True:
            item = self._q.get()
            if item is None:
                self._q.task_done()
                break
            batch = [item]
            stop_after = False
            while len(batch) < 32:
                try:
                    nxt = self._q.get_nowait()
                except queue.Empty:
                    break
                if nxt is None:
                    self._q.task_done()
                    stop_after = True
                    break
                batch.append(nxt)
            try:
                self._write_batch(batch)
            finally:
                for _ in batch:
                    self._q.task_done()
            if stop_after:
                break

    def flush(self, timeout: float = 5.0) -> bool:
        """等待当前队列中的日志全部落库（供测试与优雅停机使用）。"""
        deadline = time.monotonic() + max(0.05, float(timeout))
        while self._q.unfinished_tasks > 0 and time.monotonic() < deadline:
            time.sleep(0.01)
        return self._q.unfinished_tasks == 0

    def close(self, timeout: float = 3.0) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self._q.put(None, timeout=1.0)
        except Exception:  # noqa: BLE001
            pass
        self._thread.join(timeout=timeout)
        if self._own_engine is not None:
            try:
                self._own_engine.dispose()
            except Exception:  # noqa: BLE001
                pass


def make_db_log_sink(session_factory, db_url: Optional[str] = None) -> AsyncDbLogSink:
    """构造非阻塞独立连接池写库 sink（兼容调用方直接作为 callable 传入 set_log_sink）。"""
    resolved_url = db_url
    if resolved_url is None:
        try:
            bind = getattr(session_factory, "kw", {}).get("bind")
            if bind is not None and getattr(bind, "url", None) is not None:
                resolved_url = bind.url.render_as_string(hide_password=False)
        except Exception:  # noqa: BLE001
            resolved_url = None
    return AsyncDbLogSink(session_factory, db_url=resolved_url)


def _apply_filters(stmt, *, project_id=None, episode_id=None, shot_id=None,
                   run_id=None, stage_key=None, item_id=None,
                   kind=None, vendor=None, model=None, action=None,
                   status=None, operation=None, date_from=None, date_to=None):
    M = jobs_db.ModelCallLog
    if project_id is not None:
        stmt = stmt.where(M.project_id == int(project_id))
    if episode_id is not None:
        stmt = stmt.where(M.episode_id == int(episode_id))
    if shot_id is not None:
        stmt = stmt.where(M.shot_id == int(shot_id))
    if run_id is not None:
        stmt = stmt.where(M.run_id == int(run_id))
    if stage_key:
        stmt = stmt.where(M.stage_key == str(stage_key).strip()[:32])
    if item_id is not None:
        stmt = stmt.where(M.item_id == int(item_id))
    if kind:
        stmt = stmt.where(M.kind == str(kind).strip())
    if vendor:
        stmt = stmt.where(M.vendor == str(vendor).strip())
    if model:
        stmt = stmt.where(M.model.ilike("%" + str(model).strip() + "%"))
    if action:
        stmt = stmt.where(M.action.ilike("%" + str(action).strip() + "%"))
    if status:
        stmt = stmt.where(M.status == str(status).strip())
    if operation:
        stmt = stmt.where(M.operation == str(operation).strip())
    if date_from:
        stmt = stmt.where(M.call_date >= str(date_from).strip()[:10])
    if date_to:
        stmt = stmt.where(M.call_date <= str(date_to).strip()[:10])
    return stmt


def _project_titles_map(s, project_ids: List[Optional[int]]) -> Dict[int, str]:
    pids = sorted({int(pid) for pid in project_ids if pid is not None})
    if not pids:
        return {}
    rows = s.execute(
        select(jobs_db.Project.id, jobs_db.Project.title).where(jobs_db.Project.id.in_(pids))
    ).all()
    return {int(pid): str(title or "") for pid, title in rows}


def _iso(dt_val: Optional[_dt.datetime]) -> str:
    return dt_val.isoformat() if dt_val else ""


def _serialize_row(r: jobs_db.ModelCallLog, title_map: Dict[int, str]) -> Dict[str, Any]:
    return {
        "id": r.id,
        "project_id": r.project_id,
        "project_title": title_map.get(r.project_id, "") if r.project_id is not None else "",
        "episode_id": r.episode_id,
        "shot_id": r.shot_id,
        "run_id": r.run_id,
        "stage_key": r.stage_key or "",
        "item_id": r.item_id,
        "call_date": r.call_date,
        "started_at": _iso(r.started_at),
        "ended_at": _iso(r.ended_at),
        "duration_ms": int(r.duration_ms or 0),
        "kind": r.kind,
        "operation": r.operation,
        "action": r.action or "",
        "vendor": r.vendor or "",
        "model": r.model or "",
        "endpoint": r.endpoint or "",
        "status": r.status,
        "http_status": r.http_status,
        "provider_task_id": r.provider_task_id,
        "prompt_tokens": int(r.prompt_tokens or 0),
        "completion_tokens": int(r.completion_tokens or 0),
        "cached_tokens": int(r.cached_tokens or 0),
        "total_tokens": int(r.total_tokens or 0),
        "image_count": int(r.image_count or 0),
        "video_seconds": round(float(r.video_seconds or 0.0), 2),
        "audio_chars": int(r.audio_chars or 0),
        "error_code": r.error_code,
        "error_message": r.error_message,
        "request_summary": r.request_summary or {},
        "result_summary": r.result_summary or {},
    }


def query_model_call_logs(
    s,
    *,
    project_id: Optional[int] = None,
    episode_id: Optional[int] = None,
    shot_id: Optional[int] = None,
    run_id: Optional[int] = None,
    stage_key: Optional[str] = None,
    item_id: Optional[int] = None,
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
) -> Dict[str, Any]:
    """分页查询模型调用日志明细（支持按项目/分集/镜头/运行ID/阶段/日期/类型/模型/动作/状态过滤）。"""
    M = jobs_db.ModelCallLog
    lim = max(1, min(200, int(limit or 50)))
    off = max(0, int(offset or 0))
    filt = dict(
        project_id=project_id, episode_id=episode_id, shot_id=shot_id,
        run_id=run_id, stage_key=stage_key, item_id=item_id,
        kind=kind, vendor=vendor, model=model, action=action,
        status=status, operation=operation, date_from=date_from, date_to=date_to,
    )
    total = int(s.execute(_apply_filters(select(func.count(M.id)), **filt)).scalar() or 0)
    rows = s.scalars(
        _apply_filters(select(M), **filt).order_by(M.id.desc()).offset(off).limit(lim)
    ).all()
    title_map = _project_titles_map(s, [r.project_id for r in rows])
    return {
        "total": total,
        "limit": lim,
        "offset": off,
        "items": [_serialize_row(r, title_map) for r in rows],
    }


def _percentile(sorted_vals: List[int], pct: float) -> int:
    if not sorted_vals:
        return 0
    idx = int(round((len(sorted_vals) - 1) * pct))
    idx = max(0, min(len(sorted_vals) - 1, idx))
    return int(sorted_vals[idx])


def analyze_model_call_logs(
    s,
    *,
    project_id: Optional[int] = None,
    episode_id: Optional[int] = None,
    shot_id: Optional[int] = None,
    run_id: Optional[int] = None,
    stage_key: Optional[str] = None,
    item_id: Optional[int] = None,
    kind: Optional[str] = None,
    vendor: Optional[str] = None,
    model: Optional[str] = None,
    action: Optional[str] = None,
    status: Optional[str] = None,
    operation: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
) -> Dict[str, Any]:
    """多维分析大模型调用日志：总览 / 按日期 / 按模型 / 按业务环节 / 按项目 / 最近异常。"""
    M = jobs_db.ModelCallLog
    filt = dict(
        project_id=project_id, episode_id=episode_id, shot_id=shot_id,
        run_id=run_id, stage_key=stage_key, item_id=item_id,
        kind=kind, vendor=vendor, model=model, action=action,
        status=status, operation=operation, date_from=date_from, date_to=date_to,
    )

    is_ok = case((M.status.in_(("success", "submitted")), 1), else_=0)
    is_suc = case((M.status == "success", 1), else_=0)
    is_sub = case((M.status == "submitted", 1), else_=0)
    is_fail = case((M.status == "failed", 1), else_=0)
    is_to = case((M.status == "timeout", 1), else_=0)
    is_err = case((M.status.in_(("failed", "timeout")), 1), else_=0)

    ov_row = s.execute(_apply_filters(select(
        func.count(M.id),
        func.coalesce(func.sum(is_suc), 0),
        func.coalesce(func.sum(is_sub), 0),
        func.coalesce(func.sum(is_fail), 0),
        func.coalesce(func.sum(is_to), 0),
        func.coalesce(func.sum(M.duration_ms), 0),
        func.coalesce(func.avg(M.duration_ms), 0.0),
        func.coalesce(func.max(M.duration_ms), 0),
        func.coalesce(func.sum(M.prompt_tokens), 0),
        func.coalesce(func.sum(M.completion_tokens), 0),
        func.coalesce(func.sum(M.cached_tokens), 0),
        func.coalesce(func.sum(M.total_tokens), 0),
        func.coalesce(func.sum(M.image_count), 0),
        func.coalesce(func.sum(M.video_seconds), 0.0),
        func.coalesce(func.sum(M.audio_chars), 0),
        func.min(M.started_at),
        func.max(M.ended_at),
    ), **filt)).one()

    (total_calls, suc_c, sub_c, fail_c, to_c, sum_ms, avg_ms, max_ms,
     pt, ct, cached, tt, imgs, vsec, achars, first_at, last_at) = ov_row
    total_calls = int(total_calls or 0)
    suc_c, sub_c, fail_c, to_c = int(suc_c or 0), int(sub_c or 0), int(fail_c or 0), int(to_c or 0)
    pt, ct, cached, tt = int(pt or 0), int(ct or 0), int(cached or 0), int(tt or 0)

    dur_rows = s.scalars(
        _apply_filters(select(M.duration_ms), **filt).order_by(M.id.desc()).limit(2000)
    ).all()
    dur_sorted = sorted(int(x or 0) for x in dur_rows)
    p95_ms = _percentile(dur_sorted, 0.95)

    ok_total = suc_c + sub_c
    success_rate = round(ok_total / total_calls * 100.0, 1) if total_calls else 0.0
    cache_rate = round(cached / pt * 100.0, 1) if pt else 0.0

    overview = {
        "total_calls": total_calls,
        "success_calls": suc_c,
        "submitted_calls": sub_c,
        "failed_calls": fail_c,
        "timeout_calls": to_c,
        "error_calls": fail_c + to_c,
        "success_rate_pct": success_rate,
        "avg_duration_ms": int(round(float(avg_ms or 0.0))),
        "p95_duration_ms": p95_ms,
        "max_duration_ms": int(max_ms or 0),
        "total_duration_ms": int(sum_ms or 0),
        "prompt_tokens": pt,
        "completion_tokens": ct,
        "cached_tokens": cached,
        "total_tokens": tt,
        "cache_hit_rate_pct": cache_rate,
        "image_count": int(imgs or 0),
        "video_seconds": round(float(vsec or 0.0), 1),
        "audio_chars": int(achars or 0),
        "first_call_at": _iso(first_at),
        "last_call_at": _iso(last_at),
    }

    date_rows = s.execute(_apply_filters(select(
        M.call_date,
        func.count(M.id),
        func.coalesce(func.sum(is_ok), 0),
        func.coalesce(func.sum(is_err), 0),
        func.coalesce(func.avg(M.duration_ms), 0.0),
        func.coalesce(func.sum(M.total_tokens), 0),
        func.coalesce(func.sum(M.image_count), 0),
        func.coalesce(func.sum(M.video_seconds), 0.0),
        func.coalesce(func.sum(M.audio_chars), 0),
    ), **filt).group_by(M.call_date).order_by(M.call_date.desc()).limit(60)).all()
    by_date = [{
        "call_date": d,
        "calls": int(c or 0),
        "ok_calls": int(okc or 0),
        "error_calls": int(errc or 0),
        "success_rate_pct": round(int(okc or 0) / int(c) * 100.0, 1) if c else 0.0,
        "avg_duration_ms": int(round(float(ams or 0.0))),
        "total_tokens": int(t_tok or 0),
        "image_count": int(ic or 0),
        "video_seconds": round(float(vs or 0.0), 1),
        "audio_chars": int(ac or 0),
    } for d, c, okc, errc, ams, t_tok, ic, vs, ac in date_rows]

    model_rows = s.execute(_apply_filters(select(
        M.kind,
        M.vendor,
        M.model,
        func.count(M.id),
        func.coalesce(func.sum(is_ok), 0),
        func.coalesce(func.sum(is_err), 0),
        func.coalesce(func.avg(M.duration_ms), 0.0),
        func.coalesce(func.max(M.duration_ms), 0),
        func.coalesce(func.sum(M.prompt_tokens), 0),
        func.coalesce(func.sum(M.completion_tokens), 0),
        func.coalesce(func.sum(M.cached_tokens), 0),
        func.coalesce(func.sum(M.total_tokens), 0),
        func.coalesce(func.sum(M.image_count), 0),
        func.coalesce(func.sum(M.video_seconds), 0.0),
        func.coalesce(func.sum(M.audio_chars), 0),
    ), **filt).group_by(M.kind, M.vendor, M.model).order_by(func.count(M.id).desc())).all()
    by_model = [{
        "kind": mk,
        "vendor": mv or "unknown",
        "model": mm or "未命名",
        "calls": int(c or 0),
        "ok_calls": int(okc or 0),
        "error_calls": int(errc or 0),
        "success_rate_pct": round(int(okc or 0) / int(c) * 100.0, 1) if c else 0.0,
        "avg_duration_ms": int(round(float(ams or 0.0))),
        "max_duration_ms": int(mms or 0),
        "prompt_tokens": int(mpt or 0),
        "completion_tokens": int(mct or 0),
        "cached_tokens": int(mcached or 0),
        "total_tokens": int(mtt or 0),
        "image_count": int(ic or 0),
        "video_seconds": round(float(vs or 0.0), 1),
        "audio_chars": int(ac or 0),
    } for mk, mv, mm, c, okc, errc, ams, mms, mpt, mct, mcached, mtt, ic, vs, ac in model_rows]

    action_rows = s.execute(_apply_filters(select(
        M.action,
        M.kind,
        func.count(M.id),
        func.coalesce(func.sum(is_err), 0),
        func.coalesce(func.avg(M.duration_ms), 0.0),
        func.coalesce(func.max(M.duration_ms), 0),
        func.coalesce(func.sum(M.total_tokens), 0),
        func.coalesce(func.sum(M.image_count), 0),
        func.coalesce(func.sum(M.video_seconds), 0.0),
    ), **filt).group_by(M.action, M.kind).order_by(func.count(M.id).desc()).limit(50)).all()
    by_action = [{
        "action": act or "未分类",
        "kind": ak,
        "calls": int(c or 0),
        "error_calls": int(errc or 0),
        "avg_duration_ms": int(round(float(ams or 0.0))),
        "max_duration_ms": int(mms or 0),
        "total_tokens": int(att or 0),
        "image_count": int(ic or 0),
        "video_seconds": round(float(vs or 0.0), 1),
    } for act, ak, c, errc, ams, mms, att, ic, vs in action_rows]

    proj_rows = s.execute(_apply_filters(select(
        M.project_id,
        func.count(M.id),
        func.coalesce(func.sum(is_ok), 0),
        func.coalesce(func.sum(is_err), 0),
        func.coalesce(func.sum(M.duration_ms), 0),
        func.coalesce(func.sum(M.total_tokens), 0),
        func.coalesce(func.sum(M.image_count), 0),
        func.coalesce(func.sum(M.video_seconds), 0.0),
        func.coalesce(func.sum(M.audio_chars), 0),
        func.max(M.ended_at),
    ), **filt).group_by(M.project_id).order_by(func.count(M.id).desc()).limit(100)).all()
    proj_titles = _project_titles_map(s, [r[0] for r in proj_rows])
    by_project = [{
        "project_id": pid,
        "project_title": proj_titles.get(pid, "未关联项目/工作台") if pid is not None else "全局 / Playground",
        "calls": int(c or 0),
        "ok_calls": int(okc or 0),
        "error_calls": int(errc or 0),
        "success_rate_pct": round(int(okc or 0) / int(c) * 100.0, 1) if c else 0.0,
        "total_duration_ms": int(dms or 0),
        "total_tokens": int(ptt or 0),
        "image_count": int(ic or 0),
        "video_seconds": round(float(vs or 0.0), 1),
        "audio_chars": int(ac or 0),
        "last_call_at": _iso(lat),
    } for pid, c, okc, errc, dms, ptt, ic, vs, ac, lat in proj_rows]

    err_rows = s.scalars(
        _apply_filters(select(M).where(M.status.in_(("failed", "timeout"))), **filt)
        .order_by(M.id.desc())
        .limit(20)
    ).all()
    err_titles = _project_titles_map(s, [r.project_id for r in err_rows])
    recent_errors = [_serialize_row(r, err_titles) for r in err_rows]

    return {
        "overview": overview,
        "by_date": by_date,
        "by_model": by_model,
        "by_action": by_action,
        "by_project": by_project,
        "recent_errors": recent_errors,
    }


def export_model_call_logs_csv(
    s,
    *,
    project_id: Optional[int] = None,
    episode_id: Optional[int] = None,
    shot_id: Optional[int] = None,
    run_id: Optional[int] = None,
    stage_key: Optional[str] = None,
    item_id: Optional[int] = None,
    kind: Optional[str] = None,
    vendor: Optional[str] = None,
    model: Optional[str] = None,
    action: Optional[str] = None,
    status: Optional[str] = None,
    operation: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    max_rows: int = 5000,
) -> str:
    """导出 UTF-8 BOM CSV（Excel 直接打开无乱码，内置防公式注入转义）。"""
    M = jobs_db.ModelCallLog
    filt = dict(
        project_id=project_id, episode_id=episode_id, shot_id=shot_id,
        run_id=run_id, stage_key=stage_key, item_id=item_id,
        kind=kind, vendor=vendor, model=model, action=action,
        status=status, operation=operation, date_from=date_from, date_to=date_to,
    )
    rows = s.scalars(
        _apply_filters(select(M), **filt).order_by(M.id.desc()).limit(max(1, min(10000, int(max_rows))))
    ).all()
    title_map = _project_titles_map(s, [r.project_id for r in rows])
    buf = io.StringIO()
    buf.write("\ufeff")
    w = csv.writer(buf)
    w.writerow([
        "id", "call_date", "started_at", "ended_at", "duration_ms",
        "project_id", "project_title", "episode_id", "shot_id",
        "kind", "operation", "action", "vendor", "model",
        "status", "http_status", "provider_task_id",
        "prompt_tokens", "completion_tokens", "cached_tokens", "total_tokens",
        "image_count", "video_seconds", "audio_chars",
        "error_code", "error_message", "request_summary", "result_summary",
    ])
    for r in rows:
        w.writerow([
            r.id, r.call_date, _iso(r.started_at), _iso(r.ended_at), int(r.duration_ms or 0),
            r.project_id if r.project_id is not None else "",
            _csv_safe_cell(title_map.get(r.project_id, "") if r.project_id is not None else ""),
            r.episode_id if r.episode_id is not None else "",
            r.shot_id if r.shot_id is not None else "",
            r.kind, r.operation, _csv_safe_cell(r.action or ""), _csv_safe_cell(r.vendor or ""),
            _csv_safe_cell(r.model or ""),
            r.status, r.http_status if r.http_status is not None else "",
            _csv_safe_cell(r.provider_task_id or ""),
            int(r.prompt_tokens or 0), int(r.completion_tokens or 0),
            int(r.cached_tokens or 0), int(r.total_tokens or 0),
            int(r.image_count or 0), round(float(r.video_seconds or 0.0), 2),
            int(r.audio_chars or 0),
            _csv_safe_cell(r.error_code or ""),
            _csv_safe_cell(r.error_message or ""),
            _csv_safe_cell(json.dumps(r.request_summary or {}, ensure_ascii=False, separators=(",", ":"))),
            _csv_safe_cell(json.dumps(r.result_summary or {}, ensure_ascii=False, separators=(",", ":"))),
        ])
    return buf.getvalue()
