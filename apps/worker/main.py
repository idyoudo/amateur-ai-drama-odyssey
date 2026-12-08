"""AADO worker（PG SKIP LOCKED 队列消费者；重计算在此，不 import API）。"""
import os

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from film.jobs import db as jobs_db
from film.jobs.worker import Worker


def build_queue():
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("缺少 DATABASE_URL（worker 需要真实 PG）")
    engine = create_engine(url, pool_pre_ping=True)
    jobs_db.configure_sqlite_pragmas(engine)
    jobs_db.ensure_schema_upgrades(engine)
    lease_sec = int(os.environ.get("WORKER_LEASE_SEC", "180"))
    return jobs_db.SqlQueue(sessionmaker(bind=engine, expire_on_commit=False), lease_sec=lease_sec)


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
    worker = Worker(queue)
    poll_ms = float(os.environ.get("WORKER_POLL_MS", "1500"))
    last_reclaim = 0
    print("worker started (poll %dms, lease %ds)" % (poll_ms, queue.lease_sec), flush=True)
    while True:
        now = int(time.time())
        if now - last_reclaim >= 30:
            reclaimed = queue.reclaim_stale(now)
            if reclaimed:
                print("reclaimed stale jobs=%s" % reclaimed, flush=True)
            last_reclaim = now
        handler = handlers.make_handler(load_config(queue.session_factory), queue=queue)
        job = worker.run_once(handler, now=now)
        if job is None:
            time.sleep(poll_ms / 1000.0)
        else:
            print("processed job_id=%s type=%s" % (job.id, job.type), flush=True)


if __name__ == "__main__":
    main()
