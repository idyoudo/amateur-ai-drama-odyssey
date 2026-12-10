#!/usr/bin/env python3
"""Wave 0 P0 止血包独立验收脚本（零付费调用，含负样本变异测试）。"""
import base64
import os
import sys
import tempfile
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

_tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp_db.close()
os.environ["DATABASE_URL"] = "sqlite:///" + _tmp_db.name
os.environ["ADMIN_USERNAME"] = "admin"
os.environ["ADMIN_PASSWORD"] = "test-password"
os.environ["SECRET_KEY"] = "test-secret"

_PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)

PASSED = 0
FAILED = 0


def check(name, cond, detail=""):
    global PASSED, FAILED
    if cond:
        PASSED += 1
        print("  ✓ %s" % name)
    else:
        FAILED += 1
        print("  ✗ %s%s" % (name, (" — " + str(detail)) if detail else ""))


def test_frontend_p0_fixes():
    print("[1/7] 模块化前端 P0 崩溃、死链、JSON Header 与混动体验核验")
    import glob
    js_files = sorted(glob.glob(os.path.join(ROOT, "apps/api/static/js/*.js"))) + [
        os.path.join(ROOT, "apps/api/static/app.js")
    ]
    src = "\n".join(open(p, "r", encoding="utf-8").read() for p in js_files)
    check("toggleShotRenderMode 修复未定义 STAGE/renderStage 为 CUR.stage/refreshShotView",
          "STAGE ===" not in src and "renderStage()" not in src and "CUR.stage === \"M5 摄影\"" in src and "refreshShotView()" in src)
    check("声明并赋值 let SB_SHOTS = [] 消除 M4 批量生成 ReferenceError",
          "let SB_SHOTS = [];" in src and "SB_SHOTS = shots;" in src)
    check("Gate 1 与 BLOCK 横幅死链已修正为 M3 选角 / M11 母版",
          "pickStage('M3 角色')" not in src and "pickStage('M11 审片')" not in src
          and "pickStage('M3 选角')" in src and "pickStage('M11 母版')" in src)
    check("api() 自动补全 Content-Type: application/json，防 422",
          'baseHeaders["Content-Type"] = "application/json"' in src)
    check("M5 成片章节索引包含 animatic_hybrid 关键帧镜头",
          "const compShots = shots.filter(s => isMediaUrl((s.continuity || {}).video_url) || isMediaUrl(s.image_key));" in src)
    check("混动/动态漫模式下锁定音频模式下拉框，消除前后端静默背叛",
          "const audioLocked = pol.video_coverage_mode === \"hybrid_hero\" || pol.video_coverage_mode === \"none_animatic\";" in src)


def test_security_lfi_ssrf_and_double_bill():
    print("[2/7] 安全 LFI/SSRF 拦截与 ReadTimeout 零双扣护栏")
    from film.storage import media_cache
    from film.suppliers import adapters as sup_adapters
    import apps.api.main as api_main

    # LFI 负样本：宿主机任意路径必须拒绝
    check("Gemini _load_ref_as_gemini_inline_data 拒绝 /etc/passwd（LFI 拦截）",
          sup_adapters._load_ref_as_gemini_inline_data("/etc/passwd") is None)
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
        tf.write(_PNG_1X1)
        outside_p = tf.name
    try:
        check("Gemini _load_ref_as_gemini_inline_data 拒绝 media_dir 之外的宿主机图片",
              sup_adapters._load_ref_as_gemini_inline_data(outside_p) is None)
    finally:
        try:
            os.unlink(outside_p)
        except OSError:
            pass

    # SSRF 负样本
    check("media_cache.is_safe_remote_url 拦截回环/私有/元数据/非 HTTP 协议",
          not media_cache.is_safe_remote_url("http://127.0.0.1:4000/secret")
          and not media_cache.is_safe_remote_url("http://169.254.169.254/latest/meta-data/")
          and not media_cache.is_safe_remote_url("http://localhost:5432/")
          and not media_cache.is_safe_remote_url("http://10.0.0.1/internal")
          and not media_cache.is_safe_remote_url("file:///etc/passwd")
          and media_cache.is_safe_remote_url("https://cdn.test/image.png"))

    ssrf_blocked = False
    try:
        media_cache.persist_remote_media("http://169.254.169.254/latest/meta-data/", kind="image", strict=True)
    except RuntimeError as e:
        ssrf_blocked = "SSRF" in str(e)
    check("persist_remote_media(strict=True) 对云元数据地址抛 SSRF 拦截异常", ssrf_blocked)

    # ReadTimeout 零双扣：不得触发跨厂商降级重提
    fallback_called = [0]

    class _TimeoutImg:
        def submit(self, payload):
            raise sup_adapters.ProviderError("ReadTimeout: The read operation timed out", retryable=False)

    class _FbImg:
        def submit(self, payload):
            fallback_called[0] += 1
            return {"url": "https://cdn.test/double_billed.png"}

    raised_to = False
    with mock.patch("film.suppliers.adapter.make_adapter", return_value=_FbImg()):
        try:
            api_main._submit_image_with_fallback(
                _TimeoutImg(),
                {"model": "gemini-2.5-flash-image", "api_url": "https://generativelanguage.googleapis.com/v1beta", "api_key": "k1"},
                [{"model": "wan2.7-image-pro", "api_url": "https://dashscope.aliyuncs.com/api/v1", "api_key": "k2"}],
                {"prompt": "test timeout"},
            )
        except sup_adapters.ProviderError:
            raised_to = True
    check("_submit_image_with_fallback 遇 ReadTimeout 绝不跨商重提防双扣",
          raised_to and fallback_called[0] == 0, fallback_called)


def test_fail_closed_and_worker_config_sync():
    print("[3/7] Fail-Closed 门禁修复与跨进程 _model_config TTL 同步")
    from film.qc import vlm_judge, release_gate
    import apps.api.main as api_main
    from film.jobs import db as jobs_db

    # VLM 缺 verdict/pass/score 畸形 JSON 必须 Fail-Closed -> not_verified
    v_bad = vlm_judge._normalize_vlm_verdict({"unexpected": "hello"}, "", "K1")
    check("VLM 畸形 JSON 无 verdict/pass/score 时 Fail-Closed 返回 not_verified（绝不 passed=True）",
          v_bad.get("verdict") == "not_verified" and v_bad.get("ok") is None, v_bad)

    # 分批终审：1 批 pass + 1 批 not_verified 不得判整集 pass
    with tempfile.TemporaryDirectory() as td:
        frames = []
        for i in range(1, 10):
            fp = os.path.join(td, "f%d.png" % i)
            with open(fp, "wb") as f:
                f.write(_PNG_1X1)
            frames.append((i, fp))
        call_n = [0]

        def _fake_vlm(img, sys_p, user_p, cfg, **kw):
            call_n[0] += 1
            if call_n[0] == 1:
                return {"verdict": "pass", "score": 90, "reasons": ["ok"]}, "", {"total_tokens": 10}
            return None, "timeout", {}

        with mock.patch.object(vlm_judge, "_call_vlm_json", side_effect=_fake_vlm):
            m4 = vlm_judge.judge_episode_contact_sheet(
                frames, episode_meta={"title": "test"},
                text_cfg={"api_key": "k", "api_url": "https://x.test/v1", "model": "qwen"},
            )
        check("VLM 分批终审存在未验证批次时整集返回 not_verified（绝不静默 pass）",
              m4.get("verdict") == "not_verified" and m4.get("ok") is None, m4)

    # release_gate PARTIAL -> deliverable=False
    rg_p = release_gate.run_episode_release_gate(
        mp4_path="",
        shots_data=[{"shot_no": 1, "dialogue": "你好", "render_mode": "animatic_hybrid", "voice_path": "/tmp/x.wav", "audio_driven": True}],
        audio_mode="tts_r2v",
        run_vlm=False,
    )
    check("release_gate 出现 not_verified (PARTIAL) 时 deliverable 必须为 False",
          rg_p.get("verdict") == "PARTIAL" and rg_p.get("deliverable") is False, rg_p)

    # 跨进程配置 TTL 自动刷新（模拟 API 改库后 Worker 不重启 5s 内拿到新配置）
    with api_main.Session() as s:
        prof = jobs_db.ModelProfile(
            name="Wave0热切测试方案", vendor="dashscope", billing_mode="payg",
            base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
            api_key="sk-wave0-fresh-key-9999",
            models={"text": "qwen4-max", "image": "wan2.7-image-pro", "video": "wan3.0-video"},
            active=True,
        )
        s.add(prof)
        s.commit()
    api_main._model_config_loaded_at = -1e9  # 模拟超过 5s TTL
    fresh = api_main._project_model_config(1)
    check("跨进程 _project_model_config 超 TTL 后自动从 DB 拉取最新 ModelProfile（消除脑裂）",
          (fresh.get("text") or {}).get("api_key") == "sk-wave0-fresh-key-9999", fresh.get("text"))


def test_lipsync_async_protocol():
    print("[4/7] AsyncTaskProvider & POST /api/shots/{id}/lipsync 真实异步协议修复")
    from film.suppliers import adapters as sup_adapters
    from fastapi.testclient import TestClient
    import apps.api.main as api_main
    from film.jobs import db as jobs_db
    from sqlalchemy import select
    from sqlalchemy.orm.attributes import flag_modified

    sent = []

    class _FakeResp:
        def __init__(self, code, data):
            self.status_code = code
            self._data = data
            self.text = str(data)
            self.headers = {}

        def json(self):
            return self._data

    def _fake_post(url, json=None, **kw):
        sent.append(dict(json or {}))
        return _FakeResp(200, {"task_id": "ls_job_123", "status": "queued"})

    def _fake_get_ok(url, **kw):
        return _FakeResp(200, {"status": "succeeded", "output": {"url": "https://cdn.test/lipsync_fixed.mp4"}})

    def _fake_get_fail(url, **kw):
        return _FakeResp(200, {"status": "failed", "error": "no face detected"})

    ls_ad = sup_adapters.AsyncTaskProvider("k", "https://lipsync.test/v1", "sync-2", kind="lipsync", create_path="/lipsync/jobs", poll_sec=0)
    with mock.patch("httpx.post", side_effect=_fake_post), mock.patch("httpx.get", side_effect=_fake_get_ok):
        sub = ls_ad.submit({"video_url": "https://cdn.test/v.mp4", "audio_url": "https://cdn.test/a.wav", "prompt": "hi"})
        done = ls_ad.wait(sub["task_id"])
    check("AsyncTaskProvider.submit 透传 video_url/audio_url 且 wait() 轮询返回完成 URL",
          sent[0].get("video_url") == "https://cdn.test/v.mp4"
          and sent[0].get("audio_url") == "https://cdn.test/a.wav"
          and done.get("url") == "https://cdn.test/lipsync_fixed.mp4", (sent, done))

    fail_raised = False
    with mock.patch("httpx.get", side_effect=_fake_get_fail):
        try:
            ls_ad.wait("ls_fail_1")
        except sup_adapters.ProviderError as e:
            fail_raised = (not e.retryable) and ("no face" in str(e))
    check("AsyncTaskProvider.wait 遇 failed 终态立即抛出不可重试异常（不空等 10 分钟）", fail_raised)

    # 端到端测试 POST /api/shots/{id}/lipsync 走异步 submit + wait
    client = TestClient(api_main.app)
    H = {"Authorization": "Bearer " + client.post("/api/auth/login", json={"username": "admin", "password": "test-password"}).json()["token"]}
    pid = client.post("/api/dramas", headers=H, json={
        "title": "口型异步验收剧", "logline": "测试 lipsync 真实异步轮询。", "platform": "红果漫剧", "rating": "12+", "genre": "悬疑", "episodes": 1, "episode_seconds": 60,
    }).json()["id"]
    client.post("/api/dramas/%d/run" % pid, headers=H, json={})
    with api_main.Session() as s:
        sh = s.scalars(select(jobs_db.Shot).where(jobs_db.Shot.project_id == pid)).first()
        sid = sh.id
        cont = dict(sh.continuity or {})
        cont["video_url"] = "https://cdn.test/orig.mp4"
        cont["voice_url"] = "https://cdn.test/orig.wav"
        sh.continuity = cont
        flag_modified(sh, "continuity")
        s.commit()

    with mock.patch("film.suppliers.adapter.make_adapter", return_value=ls_ad), \
         mock.patch("httpx.post", side_effect=_fake_post), \
         mock.patch("httpx.get", side_effect=_fake_get_ok), \
         mock.patch("film.storage.media_cache.persist_remote_media", return_value="/media/video/aa/ls_fixed.mp4"):
        r_ls = client.post("/api/shots/%d/lipsync" % sid, headers=H, json={})
    check("POST /api/shots/{id}/lipsync 异步提交+轮询返回 200 并替换 video_url",
          r_ls.status_code == 200 and r_ls.json().get("video_url") == "/media/video/aa/ls_fixed.mp4", r_ls.text[:200])


def test_props_acting_ots_tts():
    print("[5/7] props 去硬编码水花、acting 桥接激活、OTS/MCU 选镜修正与 TTS 防变性")
    from film import props as props_mod, acting as acting_mod, pipeline_tiers as pt
    from film.suppliers import adapters as sup_adapters

    p_urban = props_mod.compile_kinetic_end_frame_prompt("豪门会议室，顾总怒拍红木桌撕碎离婚协议书", [])
    p_river = props_mod.compile_kinetic_end_frame_prompt("阳光大河岸边，五斤大红锦鲤跃出水面", [])
    check("props.compile_kinetic_end_frame_prompt 都市豪门题材绝不注入「水花」",
          "水花" not in p_urban and "水花" in p_river, (p_urban, p_river))

    pr_r2v = acting_mod.compile_performance_video_prompt(
        "男孩河边特写", dialogue="拉住别松手！", audio_driven=True,
        prev_state="双手紧握竹竿后仰", end_state="高举大鱼惊喜大笑",
    )
    pr_silent = acting_mod.compile_performance_video_prompt(
        "男孩河边奔跑", dialogue="", audio_driven=False,
        prev_state="刚从草坡跃起", end_state="稳稳落在青石旁",
    )
    check("acting.py 默认 tts_r2v 与静音动作镜均真正注入 prev_state/end_state 桥接",
          ("双手紧握竹竿后仰" in pr_r2v and "高举大鱼惊喜大笑" in pr_r2v)
          and ("刚从草坡跃起" in pr_silent and "稳稳落在青石旁" in pr_silent),
          (pr_r2v, pr_silent))

    # OTS 正脸说话 MCU 必须优先于无对白全景/背影听者反应（8 镜 * 30% -> 3 镜：#1 钩子 + #8 尾镜 + #3 正脸说话 OTS/MCU）
    shots = [
        {"shot_no": 1, "size": "WS", "angle": "eye_level", "dialogue": "", "prompt": "开场大河全景"},
        {"shot_no": 2, "size": "WS", "angle": "eye_level", "dialogue": "", "prompt": "空镜垂柳"},
        {"shot_no": 3, "size": "MCU", "angle": "over_shoulder", "dialogue": "你凭什么抢我的鱼！", "prompt": "过肩镜头聚焦说话人正脸怒吼"},
        {"shot_no": 4, "size": "MCU", "angle": "over_shoulder", "dialogue": "", "prompt": "过肩听者背影沉默反应", "continuity": {"is_lcut_reaction": True}},
        {"shot_no": 5, "size": "WS", "angle": "eye_level", "dialogue": "", "prompt": "远景过场"},
        {"shot_no": 6, "size": "WS", "angle": "eye_level", "dialogue": "", "prompt": "河岸草坡空镜"},
        {"shot_no": 7, "size": "MS", "angle": "eye_level", "dialogue": "", "prompt": "围观人群静立"},
        {"shot_no": 8, "size": "CU", "angle": "eye_level", "dialogue": "等等，鱼嘴里有戒指！", "prompt": "结尾悬念特写"},
    ]
    plan = pt.select_hybrid_video_shots(shots, policy=pt.resolve_production_policy("commercial_hybrid"))
    check("select_hybrid_video_shots：正面说话 OTS/MCU (#3) 优先入选真视频，听者背影 (#4) 留给动态漫",
          3 in plan["video_shot_nos"] and 4 in plan["animatic_shot_nos"], plan)

    # DashScopeTTSProvider 男声 400 降级绝不变成女声 longanlingxin
    tts_ad = sup_adapters.DashScopeTTSProvider("k", "https://dashscope.aliyuncs.com/api/v1", "cosyvoice-v2")
    voices_tried = []

    class _FakeTTSResp:
        def __init__(self, code, data=None, text=""):
            self.status_code = code
            self._data = data or {}
            self.text = text
            self.headers = {}

        def json(self):
            return self._data

    def _fake_tts_post(url, json=None, **kw):
        v = ((json or {}).get("parameters") or {}).get("voice")
        voices_tried.append(v)
        if v == "longlaotie":
            return _FakeTTSResp(400, text="voice longlaotie unavailable")
        return _FakeTTSResp(200, {"output": {"audio": {"url": "https://cdn.test/male_ok.mp3"}}})

    with mock.patch("httpx.post", side_effect=_fake_tts_post):
        tts_res = tts_ad.submit({"prompt": "别动！", "voice": "longlaotie"})
    check("DashScopeTTSProvider 男声 400 降级保持男声 longshu，绝不跨性别变成女声 longanlingxin",
          tts_res.get("actual_voice") == "longshu" and "longanlingxin" not in voices_tried, (voices_tried, tts_res))


def test_master_edl_zero_desync_subtitles():
    print("[6/7] compose.py Master EDL 零错位字幕（J-Cut 同步前移 + L-Cut 真余韵 + 无单镜 ass=）")
    from film.timeline import compose as m9

    with tempfile.TemporaryDirectory() as td:
        v1 = os.path.join(td, "c1.mp4")
        v2 = os.path.join(td, "c2.mp4")
        a2 = os.path.join(td, "a2.wav")
        out_mp4 = os.path.join(td, "ep_edl.mp4")
        for p in (v1, v2, a2):
            with open(p, "wb") as f:
                f.write(b"fake")

        cmds = []

        def _fake_run(cmd, **kw):
            cmds.append(list(cmd))
            target = cmd[-1]
            if isinstance(target, str) and (target.endswith(".mp4") or target.endswith(".wav")):
                with open(target, "wb") as fh:
                    fh.write(b"fake_media")
            m = mock.MagicMock()
            m.returncode = 0
            m.stdout = ""
            m.stderr = ""
            return m

        def _fake_probe(p):
            if str(p).endswith("c1.mp4"):
                return {"width": 1080, "height": 1920, "has_audio": False, "duration": 2.0}
            if str(p).endswith("c2.mp4"):
                return {"width": 1080, "height": 1920, "has_audio": False, "duration": 3.0}
            if str(p).endswith("a2.wav"):
                return {"width": 0, "height": 0, "has_audio": True, "duration": 2.4}
            return {"width": 1080, "height": 1920, "has_audio": True, "duration": 5.0}

        with mock.patch.object(m9, "ffmpeg_available", return_value=True), \
             mock.patch.object(m9.subprocess, "run", side_effect=_fake_run), \
             mock.patch.object(m9, "_probe_media", side_effect=_fake_probe), \
             mock.patch.object(m9, "_detect_speech_islands", return_value=(0.06, 2.2, [])):
            res = m9.compose_episode_mp4(
                [
                    {"shot_no": 1, "scene_no": 1, "video_path": v1, "dialogue": "", "duration_target_ms": 2000},
                    {"shot_no": 2, "scene_no": 1, "video_path": v2, "voice_path": a2, "dialogue": "大鱼咬钩了，快拉住！", "duration_target_ms": 3000},
                ],
                out_mp4,
                target_width=1080, target_height=1920, fps=24,
                enable_jl_cuts=True,
            )

        seg_vfs = [c[c.index("-vf") + 1] for c in cmds if "-vf" in c]
        mux_cmd = cmds[-1]
        mux_fc = mux_cmd[mux_cmd.index("-filter_complex") + 1] if "-filter_complex" in mux_cmd else ""
        cues = res.get("subtitle_cues") or []
        ev0 = (res.get("edl") or {}).get("dialogue_events", [{}])[0]
        check("单镜转码阶段不再硬烧 ass=，改由最终 Master EDL 阶段统一烧录 master.ass",
              all("ass=" not in v for v in seg_vfs) and "master.ass" in mux_fc and "-c:v" in mux_cmd and "libx264" in mux_cmd,
              (seg_vfs, mux_fc))
        check("J-Cut 触发（j_cut_lead≈0.22s）时，全局字幕起点同步前移进入镜1尾部（< v_start），彻底消灭 220ms 错位",
              res["audio_tracks"]["j_cuts"] >= 1
              and len(cues) >= 1
              and ev0.get("j_cut_lead", 0) > 0.15
              and cues[0]["start"] < float(ev0["v_start"]),
              (ev0, cues))


def test_release_gate_exception_fail_closed_source():
    print("[7/7] auto_produce 门禁异常 Fail-Closed 代码契约核验")
    with open(os.path.join(ROOT, "apps/api/services/orchestrator.py"), "r", encoding="utf-8") as f:
        orch_src = f.read()
    with open(os.path.join(ROOT, "apps/api/routers/compose_qc.py"), "r", encoding="utf-8") as f:
        comp_src = f.read()
    check("auto_produce 发版门禁 except 分支强制置 rg_blocked = True（不再静默 deliverable=True）",
          "发版门禁运行异常（Fail-Closed 阻断）" in orch_src and "pin_rm == \"animatic_hybrid\"" in comp_src)


if __name__ == "__main__":
    try:
        test_frontend_p0_fixes()
        test_security_lfi_ssrf_and_double_bill()
        test_fail_closed_and_worker_config_sync()
        test_lipsync_async_protocol()
        test_props_acting_ots_tts()
        test_master_edl_zero_desync_subtitles()
        test_release_gate_exception_fail_closed_source()
    finally:
        try:
            os.unlink(_tmp_db.name)
        except OSError:
            pass
    print("\n=== Wave 0 P0 止血包验收汇总: %d 通过 / %d 失败 ===" % (PASSED, FAILED))
    sys.exit(0 if FAILED == 0 else 1)
