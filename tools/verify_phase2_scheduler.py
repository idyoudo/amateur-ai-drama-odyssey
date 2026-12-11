#!/usr/bin/env python3
"""M13-T07 Phase 2 专项验证：共享供应商限流槽、视频异步对账器、跨场并发 contextvars 透传、多集批量入队与单 Item 精准重试。"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

_total = [0]
_failed = []


def check(name, cond, detail=""):
    _total[0] += 1
    if not cond:
        _failed.append("%s (%s)" % (name, detail))
        print("  ✗ %s — %s" % (name, detail), file=sys.stderr)
    else:
        print("  ✓ %s" % name)


def test_shared_provider_rate_limit():
    print("[1/5] 跨任务共享供应商限流槽（provider_quotas 指数退避 + 取消打断）")
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from film.jobs import db as jobs_db, rate_limit as rl_mod

    tmp = tempfile.mkdtemp(prefix="aado_rl_")
    eng = create_engine("sqlite:///" + os.path.join(tmp, "rl.db"), connect_args={"check_same_thread": False})
    jobs_db.ensure_schema_upgrades(eng)
    sf = sessionmaker(bind=eng, expire_on_commit=False)

    now0 = 1700000000.0
    r1 = rl_mod.record_rate_limit(sf, "dashscope", "video", base_sec=10.0, max_sec=60.0, now_ts=now0)
    r2 = rl_mod.record_rate_limit(sf, "dashscope", "video", base_sec=10.0, max_sec=60.0, now_ts=now0 + 1.0)
    check("指数退避按 10s → 20s 递增并持久化至 provider_quotas",
          r1["cool_sec"] == 10.0 and r2["cool_sec"] == 20.0 and r2["streak"] == 2.0, (r1, r2))

    rem = rl_mod.get_cooldown_remaining(sf, "dashscope", "video", now_ts=now0 + 5.0)
    check("跨任务独立查询可见同一共享冷却剩余秒数", 15.0 <= rem <= 17.0, rem)

    # 取消信号能立即打断冷却等待
    class _Abort(Exception):
        pass

    rl_mod.record_rate_limit(sf, "dashscope", "image", base_sec=30.0, max_sec=60.0)
    aborted = False
    t0 = time.monotonic()
    try:
        rl_mod.wait_for_cooldown(sf, "dashscope", "image", cancel_check=lambda: (_ for _ in ()).throw(_Abort()), max_wait_sec=10.0)
    except _Abort:
        aborted = True
    check("冷却等待即时响应 cancel_check（耗时 <0.5s）", aborted and (time.monotonic() - t0) < 0.5, (aborted, time.monotonic() - t0))

    rl_mod.clear_rate_limit(sf, "dashscope", "video")
    rem_after = rl_mod.get_cooldown_remaining(sf, "dashscope", "video", now_ts=now0 + 100.0)
    check("clear_rate_limit 成功复位状态", rem_after == 0.0, rem_after)


def test_async_video_reconciler():
    print("[2/5] 云端异步视频票据独立对账器（reconciler.py）")
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from film.jobs import db as jobs_db, reconciler as rec_mod

    tmp = tempfile.mkdtemp(prefix="aado_rec_")
    eng = create_engine("sqlite:///" + os.path.join(tmp, "rec.db"), connect_args={"check_same_thread": False})
    jobs_db.ensure_schema_upgrades(eng)
    sf = sessionmaker(bind=eng, expire_on_commit=False)

    with sf() as s:
        s.add_all([
            jobs_db.Shot(project_id=1, episode_id=1, shot_no=1, continuity={"video_status": "生成中", "video_task_id": "tk_1", "video_submitted_at": time.time() - 30}),
            jobs_db.Shot(project_id=1, episode_id=1, shot_no=2, continuity={"video_status": "生成中", "video_task_id": "tk_2", "video_submitted_at": time.time() - 30}),
            jobs_db.Shot(project_id=1, episode_id=1, shot_no=3, continuity={"video_status": "已完成", "video_task_id": "tk_3"}),
        ])
        s.commit()

    with sf() as s:
        tks = rec_mod.find_inflight_video_shots(s, limit=10)
    check("仅扫描状态为「生成中」且带 task_id 的在途视频票据（2/3）",
          len(tks) == 2 and {t["task_id"] for t in tks} == {"tk_1", "tk_2"}, tks)

    calls = []

    def _fake_refresh(sid):
        calls.append(sid)
        if len(calls) == 1:
            return {"status": "已完成"}
        return {"status": "生成中"}

    res = rec_mod.reconcile_inflight_videos(sf, _fake_refresh, limit=10)
    check("reconcile_inflight_videos 精准汇总完成/运行中计数",
          res["scanned"] == 2 and res["completed"] == 1 and res["still_running"] == 1 and res["errors"] == 0, res)


def test_cross_scene_concurrency_contextvars_and_voice_safety():
    print("[3/5] 跨场并发 contextvars 透传与 Shot.continuity 并发写保护")
    tmp = tempfile.mkdtemp(prefix="aado_p2_api_")
    os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(tmp, "api.db")
    os.environ["MEDIA_DIR"] = os.path.join(tmp, "media")
    os.environ["AADO_USE_WORKER_QUEUE"] = "1"
    os.environ["ADMIN_USERNAME"] = "admin"
    os.environ["ADMIN_PASSWORD"] = "test-password"

    from fastapi.testclient import TestClient
    from apps.api import core as api_core, main as api_main
    from apps.api.routers import shots as sh_r
    from film.jobs import db as jobs_db
    from film.suppliers import call_logger as sup_call_logger

    client = TestClient(api_main.app)
    tok = client.post("/api/auth/login", json={"username": "admin", "password": "test-password"}).json()["token"]
    H = {"Authorization": "Bearer " + tok}
    pid = client.post("/api/dramas", headers=H, json={
        "title": "并发安全测试", "logline": "两场并发测试",
        "platform": "红果漫剧", "rating": "全龄", "genre": "治愈",
        "episodes": 2, "episode_seconds": 60,
    }).json()["id"]

    with api_core.Session() as s:
        shs = [
            jobs_db.Shot(project_id=pid, episode_id=1, shot_no=1, scene_no=1, prompt="场1镜1", continuity={"voice_url": "/media/audio/keep_me.mp3"}),
            jobs_db.Shot(project_id=pid, episode_id=1, shot_no=2, scene_no=1, prompt="场1镜2"),
            jobs_db.Shot(project_id=pid, episode_id=1, shot_no=3, scene_no=2, prompt="场2镜3"),
            jobs_db.Shot(project_id=pid, episode_id=1, shot_no=4, scene_no=2, prompt="场2镜4"),
        ]
        s.add_all(shs)
        s.commit()
        sids = [x.id for x in shs]

    seen_ctx = []
    seen_threads = set()
    ctx_lock = threading.Lock()

    # 构造 540x960 带纹理噪声的纯本地 PNG data URI（满足 Tier-1 QC 尺寸/方差/文件大小门禁，零网络请求）
    import base64
    import io
    import numpy as _np
    from PIL import Image as _PilImg
    _rng = _np.random.default_rng(42)
    _arr = _rng.integers(30, 225, size=(960, 540, 3), dtype=_np.uint8)
    _im = _PilImg.fromarray(_arr, mode="RGB")
    _buf = io.BytesIO()
    _im.save(_buf, format="PNG")
    _png_data_uri = "data:image/png;base64," + base64.b64encode(_buf.getvalue()).decode("ascii")

    orig_resolve = api_main._resolve_project_image_cfg
    orig_submit = api_main._submit_image_with_fallback

    def _fake_resolve(p_id, quality_tier=None):
        return ({"model": "fake-img-pro", "api_key": "test-key", "api_url": "https://dashscope.aliyuncs.com/fake"}, [])

    def _fake_submit(ad, cfg, fb, payload):
        time.sleep(0.05)
        return ({"url": _png_data_uri, "image_count": 1, "elapsed_ms": 50}, cfg, "")

    def _on_prog(ev):
        if ev.get("phase") == "shot_done":
            c = sup_call_logger.get_call_context()
            with ctx_lock:
                seen_ctx.append((ev.get("shot_no"), c.get("run_id"), c.get("stage_key")))
                seen_threads.add(threading.get_ident())

    api_main._resolve_project_image_cfg = _fake_resolve
    api_main._submit_image_with_fallback = _fake_submit
    try:
        with sup_call_logger.call_context(project_id=pid, episode_id=1, run_id=777, stage_key="keyframes", replace=True):
            res = sh_r.batch_shots(pid, {"shot_ids": sids, "max_workers": 2, "enable_vlm_gate": False, "_on_progress": _on_prog})
    finally:
        api_main._resolve_project_image_cfg = orig_resolve
        api_main._submit_image_with_fallback = orig_submit

    check("两场 4 镜启用 2 路真实跨场并发全部成功",
          res["generated"] == 4 and res.get("concurrency") == 2 and not res["failed"] and len(seen_threads) >= 2,
          (res, len(seen_threads)))
    check("跨场工作线程 100% 透传 contextvars(run_id=777, stage_key='keyframes')",
          len(seen_ctx) == 4 and all(r == 777 and sk == "keyframes" for _, r, sk in seen_ctx), seen_ctx)

    with api_core.Session() as s:
        s1_after = s.get(jobs_db.Shot, sids[0])
        check("并发关键帧写入不覆盖既有 voice_url 键",
              (s1_after.continuity or {}).get("voice_url") == "/media/audio/keep_me.mp3", s1_after.continuity)


def test_season_batch_worker_queue_and_retry_failed():
    print("[4/5] 多集批量统一入 Worker 队列 + 单 Item 精准重试（0 重复付费）")
    from fastapi.testclient import TestClient
    from apps.api import core as api_core, main as api_main
    from apps.worker import handlers as w_handlers
    from film.jobs import db as jobs_db, workflow as wf_mod

    client = TestClient(api_main.app)
    tok = client.post("/api/auth/login", json={"username": "admin", "password": "test-password"}).json()["token"]
    H = {"Authorization": "Bearer " + tok}
    pid = client.post("/api/dramas", headers=H, json={
        "title": "批量与精准重试测试", "logline": "验证入队与单镜重试",
        "platform": "红果漫剧", "rating": "全龄", "genre": "悬疑",
        "episodes": 2, "episode_seconds": 60,
    }).json()["id"]

    # 1) 外部 Worker 模式下 season/batch-run 立即返回 queued 并写入 jobs(type="season_batch")
    r_bat = client.post("/api/dramas/%d/season/batch-run" % pid, headers=H, json={
        "ep_start": 1, "ep_end": 2, "stages": ["script", "storyboard"], "budget_cap_cny": 1.0,
    })
    bj = r_bat.json()
    check("AADO_USE_WORKER_QUEUE=1 时 batch-run 异步入队不阻塞 API",
          r_bat.status_code == 200 and bj.get("queued") is True and bj.get("job_id") is not None and bj.get("status") == "queued", bj)

    with api_core.Session() as s:
        job_row = s.get(jobs_db.Job, bj["job_id"])
    check("jobs 表存在对应 type='season_batch' 持久化记录",
          job_row is not None and job_row.type == "season_batch" and job_row.batch_id == bj["id"], job_row)

    # Worker handler 消费该任务
    h_fn = w_handlers.make_handler({})
    w_res = h_fn({"id": job_row.id, "type": job_row.type, "project_id": job_row.project_id, "batch_id": job_row.batch_id, "payload": job_row.payload})
    check("Worker handler 成功消费 season_batch 完成 2 集生产",
          w_res.get("status") == "completed" and w_res.get("completed_eps") == 2, w_res)

    # 2) 单 Item 失败精准重试（仅重跑 shot_2，绝不重复动已完成的 shot_1）
    with api_core.Session() as s:
        s1 = jobs_db.Shot(project_id=pid, episode_id=1, shot_no=91, scene_no=1, prompt="镜91", image_key="mock/keep_91.png", status="已生成")
        s2 = jobs_db.Shot(project_id=pid, episode_id=1, shot_no=92, scene_no=1, prompt="镜92", image_key="", status="待生成")
        s.add_all([s1, s2])
        s.commit()
        s1_id, s2_id = s1.id, s2.id

    tracker = wf_mod.WorkflowTracker(api_core.Session, project_id=pid, episode_id=1, quality_tier="animatic_preview", cov_mode="none_animatic")
    tracker.upsert_item("keyframes", "shot_91", item_type="keyframe", label="镜 91", status="completed", artifact_url="mock/keep_91.png")
    tracker.upsert_item("keyframes", "shot_92", item_type="keyframe", label="镜 92", status="failed", error_message="上游超时")
    tracker.finish_run("failed", message="镜 92 失败")

    r_retry = client.post("/api/runs/%d/retry-failed" % tracker.run_id, headers=H, json={"resume_pipeline": False})
    rj = r_retry.json()
    check("POST /api/runs/{id}/retry-failed 仅重跑失败的 1 镜并成功",
          r_retry.status_code == 200 and rj.get("retried") == 1 and rj.get("succeeded") == 1 and rj.get("failed") == 0, rj)

    with api_core.Session() as s:
        s1_chk = s.get(jobs_db.Shot, s1_id)
        s2_chk = s.get(jobs_db.Shot, s2_id)
        check("已完成镜 91 未被重跑（image_key 保持原值）且失败镜 92 已补齐",
              s1_chk.image_key == "mock/keep_91.png" and bool(s2_chk.image_key), (s1_chk.image_key, s2_chk.image_key))

    r_runs = client.get("/api/dramas/%d/episodes/1/runs" % pid, headers=H)
    check("GET /api/dramas/{id}/episodes/1/runs 返回分集运行历史列表",
          r_runs.status_code == 200 and any(x["run_id"] == tracker.run_id for x in (r_runs.json().get("items") or [])), r_runs.status_code)


def test_frontend_retry_hook():
    print("[5/5] 前端失败项精准重试入口与语法校验")
    ws_path = os.path.join(ROOT, "apps/api/static/js/workspace.js")
    cp = subprocess.run(["node", "--check", ws_path], capture_output=True, text=True)
    check("node --check workspace.js 语法通过", cp.returncode == 0, cp.stderr[:160])
    ws_src = open(ws_path, "r", encoding="utf-8").read()
    check("workspace.js 包含 retryWorkflowFailedItems 与 /retry-failed 调用",
          "async function retryWorkflowFailedItems(" in ws_src and "/retry-failed" in ws_src)


def test_quality_guardrails():
    print("[6/6] 并发质量护栏（429 优先冷却重试主模型保画风 + 重试对齐 best_of_n + 配音无锁外呼）")
    from apps.api import core as api_core
    from apps.api.routers import shots as sh_r
    from film.jobs import db as jobs_db, rate_limit as rl_mod
    from film.suppliers import adapters as sup_adapters

    # 1) 同集画风锁：主力模型偶发 429 时先冷却重试原主力模型，不因短暂 429 立刻切模型造成画风分裂
    attempts = []

    class _Flaky429Primary:
        def submit(self, payload):
            attempts.append("gemini")
            if len(attempts) == 1:
                raise sup_adapters.ProviderError("429 RESOURCE_EXHAUSTED", status_code=429, retryable=True)
            return {"url": "https://cdn.test/gemini_recovered.png"}

    os.environ["AADO_429_RETRY_DELAY_SEC"] = "0.05"
    try:
        p_cfg = {"model": "gemini-2.5-flash-image", "api_url": "https://generativelanguage.googleapis.com/v1beta", "api_key": "k1"}
        fb_cfg = [{"model": "wan2.7-image-pro", "api_url": "https://dashscope.aliyuncs.com/api/v1", "api_key": "k2"}]
        sub_r, used_r, fb_note = api_core._submit_image_with_fallback(_Flaky429Primary(), p_cfg, fb_cfg, {"prompt": "style lock"})
        check("遇 429 优先冷却重试原主力模型保同集画风统一（未误降级切换模型）",
              attempts == ["gemini", "gemini"] and used_r["model"] == "gemini-2.5-flash-image" and fb_note == ""
              and sub_r.get("url") == "https://cdn.test/gemini_recovered.png", (attempts, used_r, fb_note))
    finally:
        os.environ.pop("AADO_429_RETRY_DELAY_SEC", None)
        rl_mod.clear_rate_limit(api_core.Session, "google", "image")

    # 2) gen_shot_voice 短锁合并：不覆盖既有关键帧 continuity 键（如 keyframe_qc）
    with api_core.Session() as s:
        sh = jobs_db.Shot(project_id=1, episode_id=1, shot_no=99, scene_no=1, dialogue="测试并发配音短锁", continuity={"keyframe_qc": {"verdict": "pass"}})
        s.add(sh)
        s.commit()
        sh_id = sh.id
    res_v = sh_r.gen_shot_voice(sh_id, {})
    with api_core.Session() as s:
        sh_after = s.get(jobs_db.Shot, sh_id)
    check("gen_shot_voice 短锁合并落盘：写入 voice_url 且完整保留既有 keyframe_qc",
          res_v.get("status") == "已完成"
          and bool((sh_after.continuity or {}).get("voice_url"))
          and ((sh_after.continuity or {}).get("keyframe_qc") or {}).get("verdict") == "pass",
          sh_after.continuity)


if __name__ == "__main__":
    test_shared_provider_rate_limit()
    test_async_video_reconciler()
    test_cross_scene_concurrency_contextvars_and_voice_safety()
    test_season_batch_worker_queue_and_retry_failed()
    test_frontend_retry_hook()
    test_quality_guardrails()
    passed = _total[0] - len(_failed)
    print(json.dumps({"module": "phase2-scheduler", "total": _total[0], "pass": passed, "fail": len(_failed)}, ensure_ascii=False))
    if _failed:
        sys.exit(1)
    print("PASS", _total[0])
    sys.exit(0)
