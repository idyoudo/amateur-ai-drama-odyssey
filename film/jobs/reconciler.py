"""云端异步视频票据轻量对账器（M13 Phase 2：Submit / Reconcile 解耦）。

解决痛点：
- 即使单集自动制片任务暂停、重启或交由独立异步提交，云端已付费的 video_task_id 票据仍由独立轻量 Reconciler 持续巡检并落盘成品，
  既不占用重型 Worker 线程空等，又杜绝已付费云端渲染成果丢失。
"""
import time
from typing import Any, Callable, Dict, List, Optional

from sqlalchemy import select

from . import db as jobs_db


def find_inflight_video_shots(session, *, limit: int = 16, project_id: Optional[int] = None) -> List[Dict[str, Any]]:
    """扫描所有处于云端生成中且持有有效 provider task_id 的镜头。"""
    q = select(jobs_db.Shot).order_by(jobs_db.Shot.id.asc())
    if project_id is not None:
        q = q.where(jobs_db.Shot.project_id == int(project_id))
    rows = session.scalars(q).all()
    found: List[Dict[str, Any]] = []
    for sh in rows:
        cont = sh.continuity if isinstance(sh.continuity, dict) else {}
        if str(cont.get("video_status") or "") == "生成中" and str(cont.get("video_task_id") or "").strip():
            found.append({
                "shot_id": int(sh.id),
                "project_id": int(sh.project_id),
                "episode_id": int(sh.episode_id or 1),
                "shot_no": int(sh.shot_no or 0),
                "task_id": str(cont.get("video_task_id") or "").strip(),
                "submitted_at": float(cont.get("video_submitted_at") or 0.0),
            })
            if len(found) >= max(1, int(limit)):
                break
    return found


def reconcile_inflight_videos(
    session_factory,
    refresh_fn: Callable[[int], Dict[str, Any]],
    *,
    limit: int = 12,
    project_id: Optional[int] = None,
    stale_timeout_sec: float = 20 * 60.0,
) -> Dict[str, Any]:
    """执行一轮轻量云端视频票据对账（每次最多扫 limit 个，全异常隔离）。"""
    with session_factory() as s:
        tickets = find_inflight_video_shots(s, limit=limit, project_id=project_id)

    summary: Dict[str, Any] = {
        "scanned": len(tickets),
        "completed": 0,
        "failed": 0,
        "still_running": 0,
        "errors": 0,
        "timed_out": 0,
    }
    now_f = time.time()
    for tk in tickets:
        sid = tk["shot_id"]
        sub_at = float(tk.get("submitted_at") or 0.0)
        if sub_at > 0 and (now_f - sub_at) > float(stale_timeout_sec):
            summary["timed_out"] += 1
        try:
            res = refresh_fn(sid) or {}
            st = str(res.get("status") or "")
            if st == "已完成":
                summary["completed"] += 1
            elif st == "失败":
                summary["failed"] += 1
            else:
                summary["still_running"] += 1
        except Exception:  # noqa: BLE001
            summary["errors"] += 1
    return summary
