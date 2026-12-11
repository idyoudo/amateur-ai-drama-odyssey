"""AADO worker（PG SKIP LOCKED 队列消费者；重计算在此，不 import API）。"""
import os

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from film.jobs import call_logs as jobs_call_logs
from film.jobs import db as jobs_db
from film.jobs.worker import Worker
from film.suppliers import call_logger as sup_call_logger


def build_queue():
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("缺少 DATABASE_URL（worker 需要真实 PG）")
    engine = create_engine(url, pool_pre_ping=True)
    jobs_db.configure_sqlite_pragmas(engine)
    jobs_db.ensure_schema_upgrades(engine)
    lease_sec = int(os.environ.get("WORKER_LEASE_SEC", "180"))
    sf = sessionmaker(bind=engine, expire_on_commit=False)
    sup_call_logger.set_log_sink(jobs_call_logs.make_db_log_sink(sf, db_url=url))
    return jobs_db.SqlQueue(sf, lease_sec=lease_sec)


def load_config(session_factory):
    """env 兜底 + 每类生效提供商（与 API 相同的单一生效语义）。"""
    from sqlalchemy import select
    from film.suppliers import config as sup_config
    cfg = sup_config.load_from_env()
    with session_factory() as s:
        rows = s.scalars(select(jobs_db.ModelProvider).where(
            jobs_db.ModelProvider.active.is_(True))).all()
    for r in rows:
        if r.kind in sup_config.MODEL_KINDS:
            cfg[r.kind] = {"model": r.model or "", "api_key": r.api_key or "",
                           "api_url": r.api_url or ""}
    return cfg


def main():
    import time
    from apps.worker import handlers
    queue = build_queue()
    hb_sec = int(os.environ.get("WORKER_HEARTBEAT_SEC", "30"))
    worker = Worker(queue, heartbeat_sec=hb_sec)
    poll_ms = float(os.environ.get("WORKER_POLL_MS", "1500"))
    cfg_ttl = float(os.environ.get("WORKER_CONFIG_TTL_SEC", "10"))
    reconcile_sec = int(os.environ.get("WORKER_RECONCILE_SEC", "20"))
    enable_reconciler = os.environ.get("WORKER_ENABLE_RECONCILER", "1").strip().lower() not in ("0", "false", "no")
    last_reclaim = 0
    last_reconcile = 0
    cached_cfg = None
    cached_cfg_at = 0.0
    print("worker started (poll %dms, lease %ds, hb %ds, reconcile %ds)" % (
        poll_ms, queue.lease_sec, hb_sec, reconcile_sec if enable_reconciler else 0
    ), flush=True)
    while True:
        now = int(time.time())
        if now - last_reclaim >= 30:
            reclaimed = queue.reclaim_stale(now)
            if reclaimed:
                print("reclaimed stale jobs=%s" % reclaimed, flush=True)
            last_reclaim = now
        if enable_reconciler and reconcile_sec > 0 and (now - last_reconcile >= reconcile_sec):
            try:
                from apps.api.routers import shots as shots_router
                from film.jobs import reconciler as video_reconciler
                rec = video_reconciler.reconcile_inflight_videos(
                    queue.session_factory, shots_router.refresh_shot_video, limit=8,
                )
                if rec.get("scanned"):
                    print("reconciled videos=%s" % rec, flush=True)
            except Exception as _rec_e:  # noqa: BLE001
                print("reconcile warn=%s" % str(_rec_e)[:120], flush=True)
            last_reconcile = now
        if cached_cfg is None or (time.time() - cached_cfg_at) >= cfg_ttl:
            cached_cfg = load_config(queue.session_factory)
            cached_cfg_at = time.time()
        handler = handlers.make_handler(cached_cfg, queue=queue)
        job = worker.run_once(handler, now=now)
        if job is None:
            time.sleep(poll_ms / 1000.0)
        else:
            cached_cfg_at = 0.0  # 任务执行后刷新配置缓存
            print("processed job_id=%s type=%s" % (job.id, job.type), flush=True)


if __name__ == "__main__":
    main()
