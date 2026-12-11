#!/usr/bin/env python3
"""M13-T06 / M14-T07 专项验证：四层工作流模型、短事务逐项落盘、防重复提取、活跃调用监听、动态权重/Soft-SLA 与 API/UI 契约。"""
import datetime as _dt
import json
import os
import subprocess
import sys
import tempfile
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


def test_dynamic_weights_and_soft_sla():
    print("[1/5] 动态权重分配与 Soft-SLA 健康度判定")
    from film.jobs import workflow as wf_mod

    w_anim = wf_mod.compute_dynamic_stage_weights("none_animatic")
    w_all = wf_mod.compute_dynamic_stage_weights("all_shots")
    check("none_animatic 7 阶段权重归一化=1.0", abs(sum(w_anim.values()) - 1.0) < 0.01, w_anim)
    check("none_animatic 降低 video 假权重（<0.08）且突出 keyframes（>0.35）",
          w_anim["video"] < 0.08 and w_anim["keyframes"] > 0.35, w_anim)
    check("all_shots 视频权重显著高于动态漫档", w_all["video"] > w_anim["video"] * 4, (w_all["video"], w_anim["video"]))

    now_f = time.time()
    h_act = wf_mod.evaluate_health_state("running", [{"kind": "image", "model": "wan2.7", "started_at": now_f - 4}], _dt.datetime.utcnow(), now_ts=now_f)
    check("正常短耗时调用判定为 active", h_act["health_state"] == "active" and h_act["stall_warning"] is None, h_act)

    h_wait = wf_mod.evaluate_health_state("running", [{"kind": "image", "model": "wan2.7", "started_at": now_f - 20}], _dt.datetime.utcnow(), now_ts=now_f)
    check("12s–47s 上游等待判定为 waiting_upstream", h_wait["health_state"] == "waiting_upstream", h_wait)

    h_stall = wf_mod.evaluate_health_state("running", [{"kind": "image", "model": "wan2.7-image-pro", "action": "prop_anchor", "started_at": now_f - 62}], _dt.datetime.utcnow(), now_ts=now_f)
    check("超 Soft-SLA(48s) 触发 stall_warning 且携带模型名与耗时",
          h_stall["health_state"] == "stall_warning"
          and h_stall["stall_warning"] is not None
          and "wan2.7-image-pro" in h_stall["stall_warning"]["message"]
          and h_stall["stall_warning"]["elapsed_sec"] >= 60, h_stall)

    h_rl = wf_mod.evaluate_health_state("running", [], _dt.datetime.utcnow(), rate_limit_until=now_f + 18, now_ts=now_f)
    check("限流冷却期优先判定为 rate_limited 并输出剩余秒数",
          h_rl["health_state"] == "rate_limited" and 15 <= h_rl["rate_limit_sec_left"] <= 20, h_rl)


def test_tracker_inflight_and_call_logs():
    print("[2/5] WorkflowTracker + call_logger 活跃调用监听与 run_id/stage_key 落库关联")
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from film.jobs import call_logs as jobs_call_logs, db as jobs_db, workflow as wf_mod
    from film.suppliers import adapter as sup_adapter, call_logger as sup_call_logger

    tmp = tempfile.mkdtemp(prefix="aado_wf_obs_")
    db_path = os.path.join(tmp, "wf.db")
    url = "sqlite:///" + db_path
    eng = create_engine(url, connect_args={"check_same_thread": False})
    jobs_db.ensure_schema_upgrades(eng)
    sf = sessionmaker(bind=eng, expire_on_commit=False)

    sink = jobs_call_logs.make_db_log_sink(sf, db_url=url)
    prev_sink = sup_call_logger.get_log_sink()
    sup_call_logger.set_log_sink(sink)
    try:
        tracker = wf_mod.WorkflowTracker(
            sf, project_id=1, episode_id=1, job_id=99,
            quality_tier="animatic_preview", cov_mode="none_animatic", estimated_cny=11.8,
        )
        tracker.start_stage("assets", total_items=2, detail="锁定 2 项资产")

        # 构造一个受插桩的自定义适配器，在 submit 执行中途验证 in_flight 已即时写入 DB
        seen_inflight_mid = []

        class _SlowMockAdapter:
            kind = "image"
            model = "wan2.7-image-pro"
            api_url = "https://dashscope.aliyuncs.com/api/v1/test"

            def submit(self, payload):
                with sf() as s_mid:
                    snap_mid = wf_mod.get_latest_episode_run_snapshot(s_mid, 1, 1)
                    seen_inflight_mid.append(list((snap_mid or {}).get("in_flight") or []))
                return {"status": "succeeded", "url": "https://example.com/a.png", "image_count": 1}

        sup_call_logger.instrument_adapter_class(_SlowMockAdapter, "image")
        ad = _SlowMockAdapter()

        with sup_call_logger.call_context(
            project_id=1, episode_id=1, run_id=tracker.run_id, stage_key="assets",
            action="prop_anchor", label="道具「金红大鲤鱼」", inflight_hook=tracker.inflight_hook, replace=True,
        ):
            ad.submit({"prompt": "test"})

        check("外部模型调用进行中实时捕获 in_flight（含 model 与 label）",
              bool(seen_inflight_mid) and len(seen_inflight_mid[0]) == 1
              and seen_inflight_mid[0][0]["model"] == "wan2.7-image-pro"
              and "金红大鲤鱼" in seen_inflight_mid[0][0]["label"], seen_inflight_mid)

        sink.flush(3.0)
        with sf() as s_chk:
            snap_after = wf_mod.get_latest_episode_run_snapshot(s_chk, 1, 1)
            check("模型调用结束后自动清空 in_flight", len(snap_after["in_flight"]) == 0, snap_after["in_flight"])
            logs_q = jobs_call_logs.query_model_call_logs(s_chk, run_id=tracker.run_id, stage_key="assets")
            check("model_call_logs 成功关联 run_id 与 stage_key 且可精准过滤",
                  logs_q["total"] == 1
                  and logs_q["items"][0]["run_id"] == tracker.run_id
                  and logs_q["items"][0]["stage_key"] == "assets", logs_q)
    finally:
        sup_call_logger.set_log_sink(prev_sink)
        sink.close()


def test_short_tx_and_no_duplicate_prop_extract():
    print("[3/5] 短事务逐项落盘（防长事务冻结）+ 跳过重复 prop_extract + 原子间隙取消")
    tmp = tempfile.mkdtemp(prefix="aado_wf_api_")
    os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(tmp, "api.db")
    os.environ["MEDIA_DIR"] = os.path.join(tmp, "media")
    os.environ["AADO_USE_WORKER_QUEUE"] = "1"
    os.environ["ADMIN_USERNAME"] = "admin"
    os.environ["ADMIN_PASSWORD"] = "test-password"
    from fastapi.testclient import TestClient
    from apps.api import core as api_core, main as api_main
    from apps.api.routers import casting_assets as ca_r, shots as sh_r
    from film import props as props_mod
    from film.jobs import db as jobs_db
    from sqlalchemy.orm.attributes import flag_modified

    client = TestClient(api_main.app)
    tok = client.post("/api/auth/login", json={"username": "admin", "password": "test-password"}).json()["token"]
    H = {"Authorization": "Bearer " + tok}
    r_p = client.post("/api/dramas", headers=H, json={
        "title": "短事务测试剧", "logline": "小孩钓起七八斤金红大鲤鱼",
        "platform": "红果漫剧", "rating": "全龄", "genre": "治愈",
        "episodes": 1, "episode_seconds": 60,
    })
    pid = r_p.json()["id"]

    # 预先写入 2 个待画图的 props（模拟剧本阶段已完成提取）
    with api_core.Session() as s:
        p = s.get(jobs_db.Project, pid)
        sm = dict(p.source_meta or {})
        sm["props"] = [
            {"prop_id": "PROP_01", "name": "七八斤金红大鲤鱼", "category": "living_creature", "aliases": ["大鱼"], "scale_anchor": "55cm", "visual_anchor": "金红", "kinetic_cue": "甩尾", "image_key": ""},
            {"prop_id": "PROP_02", "name": "旧竹鱼竿", "category": "hero_prop", "aliases": ["鱼竿"], "scale_anchor": "2m", "visual_anchor": "竹竿", "kinetic_cue": "弯成满弓", "image_key": ""},
        ]
        p.source_meta = sm
        flag_modified(p, "source_meta")
        s.commit()

    extract_called = [0]
    orig_extract = props_mod.extract_hero_props_with_llm

    def _spy_extract(*args, **kwargs):
        extract_called[0] += 1
        return orig_extract(*args, **kwargs)

    props_mod.extract_hero_props_with_llm = _spy_extract
    committed_after_first = [False]
    saw_extract_skipped = [False]

    def _on_prop_prog(ev):
        if ev.get("phase") == "extract_skipped":
            saw_extract_skipped[0] = True
        elif ev.get("phase") == "prop_done" and ev.get("idx") == 1:
            # 用全新独立 Session 读取 DB，验证第 1 项画完瞬间即已 commit，未等第 2 项！
            with api_core.Session() as s_ind:
                p_ind = s_ind.get(jobs_db.Project, pid)
                prs = (p_ind.source_meta or {}).get("props") or []
                if prs and str(prs[0].get("image_key") or "").startswith("mock/prop_"):
                    committed_after_first[0] = True

    try:
        res_pa = ca_r.generate_prop_anchors(pid, {"_on_progress": _on_prop_prog})
        check("剧本已提取 props 时跳过重复 prop_extract LLM 调用（调用次数=0）",
              extract_called[0] == 0 and saw_extract_skipped[0], (extract_called[0], saw_extract_skipped[0]))
        check("第 1 项道具完成即独立短事务落盘（未等第 2 项结束）",
              committed_after_first[0] and res_pa.get("generated") == 2, (committed_after_first[0], res_pa.get("generated")))
    finally:
        props_mod.extract_hero_props_with_llm = orig_extract

    # 验证 batch_shots 在第 1 镜完成后响应 _cancel_check 立即停止，不执行第 2 镜
    with api_core.Session() as s:
        s1 = jobs_db.Shot(project_id=pid, episode_id=1, shot_no=1, scene_no=1, prompt="镜1")
        s2 = jobs_db.Shot(project_id=pid, episode_id=1, shot_no=2, scene_no=1, prompt="镜2")
        s.add_all([s1, s2])
        s.commit()
        sids = [s1.id, s2.id]

    class _CancelNow(Exception):
        pass

    done_shots = []

    def _cancel_after_one():
        if len(done_shots) >= 1:
            raise _CancelNow("stop")

    cancelled_ok = False
    try:
        sh_r.batch_shots(pid, {
            "shot_ids": sids,
            "_on_progress": lambda ev: done_shots.append(ev["shot_no"]) if ev.get("phase") == "shot_done" else None,
            "_cancel_check": _cancel_after_one,
        })
    except _CancelNow:
        cancelled_ok = True
    check("batch_shots 支持逐镜细粒度取消（镜 1 完成后即停，镜 2 未执行）",
          cancelled_ok and done_shots == [1], (cancelled_ok, done_shots))


def test_progress_and_runs_api():
    print("[4/5] 进度接口显式 7 阶段、props 映射 assets 及 /api/runs/{id} 监控端点")
    from fastapi.testclient import TestClient
    from apps.api import core as api_core, main as api_main
    from film.jobs import db as jobs_db, workflow as wf_mod

    client = TestClient(api_main.app)
    tok = client.post("/api/auth/login", json={"username": "admin", "password": "test-password"}).json()["token"]
    H = {"Authorization": "Bearer " + tok}
    r_p = client.post("/api/dramas", headers=H, json={
        "title": "监控API验证", "logline": "测试7阶段监控",
        "platform": "红果漫剧", "rating": "全龄", "genre": "治愈",
        "episodes": 1, "episode_seconds": 60,
    })
    pid = r_p.json()["id"]

    # 创建一条运行中的 auto_produce job(step=props) + WorkflowRun
    with api_core.Session() as s:
        j = jobs_db.Job(
            project_id=str(pid), episode_id=1, type="auto_produce", status="running",
            idempotency_key="wf_test_%d_%d" % (pid, int(time.time() * 1000)),
            payload={"project_id": pid, "episode_no": 1, "quality_tier": "animatic_preview"},
            checkpoint={"step": "props", "message": "正在绘制核心道具 1/2「金红大鲤鱼」…"},
        )
        s.add(j)
        s.commit()
        jid = j.id

    tracker = wf_mod.WorkflowTracker(
        api_core.Session, project_id=pid, episode_id=1, job_id=jid,
        quality_tier="animatic_preview", cov_mode="none_animatic", estimated_cny=11.8,
    )
    tracker.start_stage("assets", total_items=2, detail="正在绘制道具 1/2")
    tracker.upsert_item("assets", "prop_01", item_type="prop_anchor", label="道具「金红大鲤鱼」", status="running", active_model="wan2.7-image-pro")
    tracker.emit_event("asset_reused", "复用剧本阶段提取的 2 项道具", stage_key="assets", severity="ok")

    r_prog = client.get("/api/dramas/%d/episodes/1/progress" % pid, headers=H)
    pj = r_prog.json()
    keys = [st["key"] for st in (pj.get("steps") or [])]
    check("GET /progress 输出显式 7 阶段（含 assets 独立阶段）",
          keys == ["script", "storyboard", "assets", "keyframes", "voice", "video", "compose"], keys)
    assets_st = next(st for st in pj["steps"] if st["key"] == "assets")
    sb_st = next(st for st in pj["steps"] if st["key"] == "storyboard")
    check("step=props 精准激活 assets 阶段而非误标在 storyboard 上",
          assets_st.get("active") is True and not sb_st.get("active"), (assets_st, sb_st))
    wf_j = pj.get("workflow") or {}
    check("GET /progress 携带完整 workflow 快照（run_id/health_state/eta_sec/recent_events）",
          wf_j.get("run_id") == tracker.run_id
          and wf_j.get("health_state") in ("active", "waiting_upstream", "stall_warning")
          and len(wf_j.get("stages") or []) == 7
          and len(wf_j.get("recent_events") or []) >= 2, wf_j)

    r_run = client.get("/api/runs/%d" % tracker.run_id, headers=H)
    rj = r_run.json()
    check("GET /api/runs/{id} 返回四层快照含 items",
          r_run.status_code == 200 and len(rj.get("items") or []) == 1 and rj["items"][0]["item_key"] == "prop_01", rj)

    r_ev1 = client.get("/api/runs/%d/events?after_id=0" % tracker.run_id, headers=H).json()
    last_id = r_ev1.get("last_id") or 0
    tracker.emit_event("item_done", "道具 1/2 完成", stage_key="assets", severity="ok")
    r_ev2 = client.get("/api/runs/%d/events?after_id=%d" % (tracker.run_id, last_id), headers=H).json()
    check("GET /api/runs/{id}/events 游标增量拉取仅返回新增事件",
          len(r_ev2.get("items") or []) == 1 and "完成" in r_ev2["items"][0]["message"], r_ev2)

    r_ml = client.get("/api/model-logs?run_id=%d&stage_key=assets" % tracker.run_id, headers=H)
    check("GET /api/model-logs 支持 run_id + stage_key 参数过滤", r_ml.status_code == 200 and "items" in r_ml.json(), r_ml.status_code)


def test_frontend_syntax_and_design_tokens():
    print("[5/5] 前端 JS 语法检查与 DESIGN.md 零硬编码色值自检")
    for rel in ("apps/api/static/js/workspace.js", "apps/api/static/js/casting_stages.js"):
        p = os.path.join(ROOT, rel)
        cp = subprocess.run(["node", "--check", p], capture_output=True, text=True)
        check("node --check %s 语法通过" % rel, cp.returncode == 0, cp.stderr[:160])
    ws_src = open(os.path.join(ROOT, "apps/api/static/js/workspace.js"), "r", encoding="utf-8").read()
    check("workspace.js 包含 L1/L2/L3 监控组件与 1s 秒表计时器",
          "wf-pulse-bar" in ws_src and "wf-drawer" in ws_src and "data-wf-start" in ws_src and "openStandaloneModelLogs" in ws_src)
    css_src = open(os.path.join(ROOT, "apps/api/static/app.css"), "r", encoding="utf-8").read()
    wf_idx = css_src.find(".wf-pulse-bar")
    wf_css = css_src[wf_idx:wf_idx + 1400] if wf_idx >= 0 else ""
    check("新增工作流监控 CSS 全部使用 DESIGN.md 语义变量（零硬编码 #hex）",
          bool(wf_css) and ("#" not in wf_css), wf_css[:120])


if __name__ == "__main__":
    test_dynamic_weights_and_soft_sla()
    test_tracker_inflight_and_call_logs()
    test_short_tx_and_no_duplicate_prop_extract()
    test_progress_and_runs_api()
    test_frontend_syntax_and_design_tokens()
    passed = _total[0] - len(_failed)
    print(json.dumps({"module": "workflow-observability", "total": _total[0], "pass": passed, "fail": len(_failed)}, ensure_ascii=False))
    if _failed:
        sys.exit(1)
    print("PASS", _total[0])
    sys.exit(0)
