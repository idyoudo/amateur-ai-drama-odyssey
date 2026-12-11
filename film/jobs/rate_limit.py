"""跨任务共享供应商限流与有界并发门控（M13 Phase 2）。

设计目标：
1. 跨进程/跨任务共享 429 退避冷却窗（落盘 provider_quotas 表）：任务 A 触发某供应商限流，任务 B 立即感知并平滑退避，避免雪崩 429。
2. 进程内按 (vendor, kind) 维护有界信号量，防止并发资产/关键帧/配音压垮单一供应商配额。
3. 冷却等待支持 cancel_check 回调，取消信号秒级打断，绝不死等。
"""
import contextlib
import threading
import time
from typing import Callable, Dict, Optional, Tuple

from sqlalchemy import select

from . import db as jobs_db


DEFAULT_CONCURRENCY: Dict[str, int] = {
    "text": 3,
    "image": 3,
    "vlm": 4,
    "tts": 4,
    "video": 4,
}

_SEM_LOCK = threading.Lock()
_SEMAPHORES: Dict[Tuple[str, str], threading.BoundedSemaphore] = {}


def _norm_key(vendor: str, kind: str) -> Tuple[str, str]:
    v = (str(vendor or "default").strip().lower() or "default")[:48]
    k = (str(kind or "image").strip().lower() or "image")[:24]
    return v, k


def get_semaphore(vendor: str, kind: str, max_concurrency: Optional[int] = None) -> threading.BoundedSemaphore:
    """获取进程内按 (vendor, kind) 隔离的有界并发信号量。"""
    key = _norm_key(vendor, kind)
    with _SEM_LOCK:
        sem = _SEMAPHORES.get(key)
        if sem is None:
            lim = int(max_concurrency or DEFAULT_CONCURRENCY.get(key[1], 3))
            sem = threading.BoundedSemaphore(max(1, min(16, lim)))
            _SEMAPHORES[key] = sem
        return sem


def get_cooldown_remaining(session_factory, vendor: str, kind: str, *, now_ts: Optional[float] = None) -> float:
    """查询跨任务共享冷却剩余秒数（0.0 表示当前可派发）。"""
    v, k = _norm_key(vendor, kind)
    now_f = float(now_ts if now_ts is not None else time.time())
    try:
        with session_factory() as s:
            row = s.scalars(select(jobs_db.ProviderQuota).where(
                jobs_db.ProviderQuota.vendor == v,
                jobs_db.ProviderQuota.kind == k,
            )).first()
            if row is None:
                return 0.0
            rem = float(row.cooldown_until or 0.0) - now_f
            return round(max(0.0, rem), 2)
    except Exception:  # noqa: BLE001
        return 0.0


def record_rate_limit(
    session_factory,
    vendor: str,
    kind: str,
    *,
    base_sec: float = 10.0,
    max_sec: float = 60.0,
    error: str = "",
    now_ts: Optional[float] = None,
) -> Dict[str, float]:
    """登记一次 429 限流并指数退避更新全局共享 cooldown_until。"""
    v, k = _norm_key(vendor, kind)
    now_f = float(now_ts if now_ts is not None else time.time())
    try:
        with session_factory() as s:
            row = s.scalars(select(jobs_db.ProviderQuota).where(
                jobs_db.ProviderQuota.vendor == v,
                jobs_db.ProviderQuota.kind == k,
            )).first()
            if row is None:
                row = jobs_db.ProviderQuota(
                    vendor=v,
                    kind=k,
                    max_concurrency=DEFAULT_CONCURRENCY.get(k, 3),
                    cooldown_until=0.0,
                    consecutive_429=0,
                    last_error="",
                )
                s.add(row)
            streak = min(5, int(row.consecutive_429 or 0) + 1)
            cool_sec = min(float(max_sec), float(base_sec) * (2 ** (streak - 1)))
            until_ts = max(float(row.cooldown_until or 0.0), now_f + cool_sec)
            row.consecutive_429 = streak
            row.cooldown_until = round(until_ts, 2)
            row.last_error = str(error or "429 rate limited")[:256]
            s.commit()
            return {"cooldown_until": round(until_ts, 2), "cool_sec": round(cool_sec, 1), "streak": float(streak)}
    except Exception:  # noqa: BLE001
        until_f = round(now_f + float(base_sec), 2)
        return {"cooldown_until": until_f, "cool_sec": float(base_sec), "streak": 1.0}


def clear_rate_limit(session_factory, vendor: str, kind: str) -> None:
    """调用成功后复位连续 429 计数（若已过冷却窗则归零）。"""
    v, k = _norm_key(vendor, kind)
    try:
        with session_factory() as s:
            row = s.scalars(select(jobs_db.ProviderQuota).where(
                jobs_db.ProviderQuota.vendor == v,
                jobs_db.ProviderQuota.kind == k,
            )).first()
            if row is not None and (int(row.consecutive_429 or 0) > 0 or float(row.cooldown_until or 0.0) > 0.0):
                row.consecutive_429 = 0
                if float(row.cooldown_until or 0.0) <= time.time():
                    row.cooldown_until = 0.0
                s.commit()
    except Exception:  # noqa: BLE001
        pass


def wait_for_cooldown(
    session_factory,
    vendor: str,
    kind: str,
    *,
    cancel_check: Optional[Callable[[], None]] = None,
    max_wait_sec: float = 65.0,
) -> float:
    """若该供应商处于共享冷却期，按 1s 步长分段等待（随时响应 cancel_check）。返回实际等待秒数。"""
    waited = 0.0
    while waited < max_wait_sec:
        if cancel_check is not None:
            cancel_check()
        rem = get_cooldown_remaining(session_factory, vendor, kind)
        if rem <= 0.0:
            break
        step = min(1.0, rem, max_wait_sec - waited)
        time.sleep(step)
        waited += step
    return round(waited, 2)


@contextlib.contextmanager
def provider_slot(
    session_factory,
    vendor: str,
    kind: str,
    *,
    max_concurrency: Optional[int] = None,
    cancel_check: Optional[Callable[[], None]] = None,
):
    """获取受限流冷却 + 有界并发双重保护的供应商执行槽。"""
    wait_for_cooldown(session_factory, vendor, kind, cancel_check=cancel_check)
    sem = get_semaphore(vendor, kind, max_concurrency=max_concurrency)
    sem.acquire()
    try:
        if cancel_check is not None:
            cancel_check()
        yield
    finally:
        sem.release()
