#!/usr/bin/env python3
"""Wave 1 + 前后端架构拆分独立验证套件（0 付费调用，全临时库）。

覆盖 6 大板块：
1. 后端/前端模块化拆分边界、路由完整度、Worker 解耦、DESIGN.md Token 纯净度；
2. 零版权商业音色母带库（22 WAV）、动态冲击拟音定位、二遍线性 loudnorm 与快释 sidechain；
3. 繁体→简体归一与 Needleman-Wunsch DP 字级强制对齐（解决长尾拉长漂移）；
4. 2026 单源价目表、真实 actual_cny 现金账本、硬预算阻断（HTTP 402）；
5. VLM 2× 面部特写放大拼图（ZOOM:FACE + max_side=800）与 VLM 双重调用去重（verified_hash + cached_r3/r5）；
6. Gate 1 四资产包 API（PROP_01 列表、单景重绘、本地精修参考图上传）与短事务合成。
"""
import base64
import hashlib
import os
import re
import subprocess
import sys
import tempfile
import wave
from unittest import mock

import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  [PASS]", name)
    else:
        FAIL += 1
        print("  [FAIL]", name, ("— " + str(detail)) if detail else "")


def test_modular_split_and_tokens():
    print("1) Modular Architecture Split & DESIGN.md Token Purity")
    main_py = os.path.join(ROOT, "apps/api/main.py")
    with open(main_py, "r", encoding="utf-8") as f:
        main_lines = f.readlines()
    check("apps/api/main.py is thin facade (< 160 lines)", len(main_lines) < 160, "lines=%d" % len(main_lines))

    expected_py = [
        "apps/api/core.py",
        "apps/api/routers/models.py",
        "apps/api/routers/projects.py",
        "apps/api/routers/casting_assets.py",
        "apps/api/routers/shots.py",
        "apps/api/routers/compose_qc.py",
        "apps/api/routers/season.py",
        "apps/api/routers/operations.py",
        "apps/api/services/orchestrator.py",
    ]
    for rel in expected_py:
        check("backend module exists: %s" % rel, os.path.isfile(os.path.join(ROOT, rel)))

    worker_py = os.path.join(ROOT, "apps/worker/handlers.py")
    with open(worker_py, "r", encoding="utf-8") as f:
        wsrc = f.read()
    check("apps/worker/handlers.py imports orchestrator directly", "from apps.api.services import orchestrator" in wsrc)
    check("apps/worker/handlers.py has zero import of apps.api.main",
          not re.search(r"^\s*(?:from|import)\s+apps\.api\.main\b", wsrc, flags=re.M))

    expected_js = [
        "apps/api/static/js/core.js",
        "apps/api/static/js/dashboard.js",
        "apps/api/static/js/workspace.js",
        "apps/api/static/js/media_storyboard.js",
        "apps/api/static/js/casting_stages.js",
        "apps/api/static/js/library_ops.js",
        "apps/api/static/js/marketing_queue.js",
        "apps/api/static/js/models_settings.js",
        "apps/api/static/app.js",
    ]
    with open(os.path.join(ROOT, "apps/api/static/index.html"), "r", encoding="utf-8") as f:
        idx_html = f.read()
    forbidden_vars = ["--r-sm", "--radius-sm", "--surf-2", "--bg-subtle", "--font-mono"]
    bad_hits = []
    for rel in expected_js:
        p = os.path.join(ROOT, rel)
        check("frontend module exists: %s" % rel, os.path.isfile(p))
        if rel.startswith("apps/api/static/js/"):
            script_ref = "/static/" + rel[len("apps/api/static/"):]
            check("index.html loads %s" % script_ref, script_ref in idx_html)
        rc = subprocess.run(["node", "--check", p], capture_output=True, text=True)
        check("node --check passes: %s" % os.path.basename(p), rc.returncode == 0, rc.stderr)
        with open(p, "r", encoding="utf-8") as f:
            js_txt = f.read()
        for fv in forbidden_vars:
            if fv in js_txt:
                bad_hits.append((rel, fv))
    check("ZERO undefined CSS tokens across all 9 JS files", len(bad_hits) == 0, str(bad_hits))

    with open(os.path.join(ROOT, "apps/api/static/js/casting_stages.js"), "r", encoding="utf-8") as f:
        cs_js = f.read()
    check("M3 UI renders PROP_01 panel & actions", "genPropAnchors" in cs_js and "PROP_01" in cs_js)
    check("M3 UI renders single-location redraw & ref upload", "redrawSingleLocation" in cs_js and "pickUploadAssetRef" in cs_js)
    check("M3 UI uses front_neutral portrait view (not sheet)", 'view: "front_neutral"' in cs_js and 'view: "sheet"' not in cs_js)

    with open(os.path.join(ROOT, "apps/api/static/js/models_settings.js"), "r", encoding="utf-8") as f:
        ms_js = f.read()
    check("Models UI surfaces actual_cny cash ledger", "actual_cny" in ms_js)
    check("Models UI has 1-click Google Gemini button", "openProfileWithTemplate('google_gemini')" in ms_js)


def test_audio_bank_and_loudnorm():
    print("2) Commercial Audio Stem Bank, Dynamic SFX Timing & Two-Pass Loudnorm")
    from film.audio import sound_engine

    bank_dir = sound_engine.resolve_audio_bank_dir()
    check("resolve_audio_bank_dir finds assets/audio", bool(bank_dir) and os.path.isdir(bank_dir), str(bank_dir))
    wavs = []
    for sub in ("bgm", "ambience", "sfx"):
        sd = os.path.join(bank_dir, sub)
        if os.path.isdir(sd):
            wavs.extend([os.path.join(sd, x) for x in os.listdir(sd) if x.endswith(".wav")])
    check("assets/audio contains 22 deterministic WAV stems", len(wavs) == 22, "count=%d" % len(wavs))

    with open(os.path.join(ROOT, "docker/Dockerfile"), "r", encoding="utf-8") as f:
        df = f.read()
    check("Dockerfile bundles COPY assets/ ./assets/", "COPY assets/ ./assets/" in df)

    with tempfile.TemporaryDirectory() as td:
        sfx_wav = os.path.join(td, "sfx.wav")
        hits = sound_engine.synthesize_cinematic_sfx(
            [{"out_dur": 2.0, "scene_no": 1, "sfx_cue": "slap_hit"}],
            sfx_wav,
            sr=48000,
        )
        check("synthesize_cinematic_sfx hits slap_hit", hits == 1 and os.path.isfile(sfx_wav))
        with wave.open(sfx_wav, "rb") as wf:
            raw = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32)
            mono = raw.reshape(-1, 2).mean(axis=1)
        # First 0.45s should be silent (impact lands at ~28% of 2.0s = 0.56s, NOT 0.04s!)
        early_peak = float(np.max(np.abs(mono[:int(0.45 * 48000)])))
        impact_peak = float(np.max(np.abs(mono[int(0.50 * 48000):int(0.85 * 48000)])))
        check("slap_hit lands on action beat (~0.56s, not 0.04s)", early_peak < 1.0 and impact_peak > 500.0,
              "early=%.1f impact=%.1f" % (early_peak, impact_peak))

    with open(os.path.join(ROOT, "film/timeline/compose.py"), "r", encoding="utf-8") as f:
        csrc = f.read()
    check("compose.py implements 2-pass linear EBU R128 loudnorm", "linear=true:" in csrc and "measured_I=%s" in csrc)
    check("compose.py uses responsive sidechain release=320", "ratio=2.8:attack=15:release=320" in csrc)


def test_asr_t2s_and_dp_alignment():
    print("3) ASR Traditional->Simplified & Needleman-Wunsch DP Forced Alignment")
    from film import audio_align

    norm = audio_align.normalize_zh_text("這條大魚真厲害，聽說龍鯉會飛！")
    check("normalize_zh_text converts Traditional to Simplified", norm == "这条大鱼真厉害听说龙鲤会飞", norm)

    # Clause 1 drawn out across 0.10-2.45s, Clause 2 spoken quickly at 2.55-2.95s
    words = [
        {"word": "这", "start": 0.10, "end": 0.45},
        {"word": "条", "start": 0.46, "end": 0.90},
        {"word": "大", "start": 0.95, "end": 1.65},
        {"word": "鱼", "start": 1.70, "end": 2.45},
        {"word": "跑", "start": 2.55, "end": 2.75},
        {"word": "了", "start": 2.76, "end": 2.95},
    ]
    mapped = audio_align.map_clauses_to_asr_words(["這條大魚", "跑了"], words, fallback_start=0.1, fallback_end=3.0, max_end=3.0)
    check("DP forced alignment returns 2 clauses", len(mapped) == 2, str(mapped))
    if len(mapped) == 2:
        check("DP snaps Clause 2 start to >= 2.45s (beats proportional 2.0s)", mapped[1][0] >= 2.45, str(mapped))


def test_vlm_face_zoom_and_dedup():
    print("4) VLM 2x Face-Zoom Strip & VLM Dedup (verified_hash + cached_r3/r5)")
    from film.qc import release_gate, vlm_judge

    with tempfile.TemporaryDirectory() as td:
        p1 = os.path.join(td, "f1.png")
        p2 = os.path.join(td, "f2.png")
        Image.new("RGB", (360, 640), (90, 120, 160)).save(p1)
        Image.new("RGB", (360, 640), (92, 122, 162)).save(p2)

        captured = {}

        def _fake_vlm(*args, **kwargs):
            captured["max_side"] = kwargs.get("max_side", 640)
            captured["prompt"] = kwargs.get("prompt") or (args[1] if len(args) > 1 else "")
            img_obj = args[0] if args else None
            captured["strip_ok"] = hasattr(img_obj, "size") and img_obj.size[0] >= 600
            return (
                {"verdict": "pass", "scores": {"character_consistency": 92}, "reasons": [], "rewrite_hint": ""},
                "",
                {"prompt_tokens": 100, "completion_tokens": 20},
            )

        with mock.patch.object(vlm_judge, "_call_vlm_json", side_effect=_fake_vlm):
            res = vlm_judge.judge_keyframe_continuity(
                p1, p2, text_cfg={"api_key": "k", "base_url": "http://mock", "model": "qwen-vl"},
            )
        check("judge_keyframe_continuity succeeds with mocked VLM", res.get("verdict") == "pass", str(res))
        check("judge_keyframe_continuity uses max_side=800 + ZOOM:FACE prompt",
              captured.get("max_side") == 800 and "ZOOM:FACE" in (captured.get("prompt") or ""),
              str(captured.get("max_side")))

        # Test verified_hash skip + cached_r3/r5 reuse in run_episode_release_gate
        loc_img = os.path.join(td, "loc1.png")
        Image.new("RGB", (360, 640), (70, 130, 180)).save(loc_img)
        with open(loc_img, "rb") as f:
            h_loc = hashlib.sha256(f.read()).hexdigest()[:16]

        with mock.patch.object(vlm_judge, "judge_location_anchor") as m_loc, \
             mock.patch.object(release_gate, "audit_raw_video_clips") as m_r3, \
             mock.patch.object(release_gate, "check_asr_speech_fidelity") as m_r5:
            gate = release_gate.run_episode_release_gate(
                mp4_path="",
                shots_data=[{"shot_no": 1, "scene_no": 1, "dialogue": "你好", "duration": 2.0, "image_path": loc_img}],
                locations_data=[{"location_id": "LOC_01", "name": "大河", "image_path": loc_img, "verified_hash": h_loc,
                                 "qc": {"verdict": "pass"}}],
                expected_aspect="9:16",
                text_cfg={"api_key": "k", "base_url": "http://mock", "model": "qwen-vl"},
                run_vlm=True,
                cached_r3={"verdict": "pass", "reasons": [], "shot_issues": []},
                cached_r5={"verdict": "pass", "reasons": [], "shot_issues": []},
            )
        check("verified_hash skips redundant location VLM call", m_loc.call_count == 0, "calls=%d" % m_loc.call_count)
        check("cached_r3 skips redundant R3 VLM call", m_r3.call_count == 0, "calls=%d" % m_r3.call_count)
        check("cached_r5 skips redundant R5 Whisper call", m_r5.call_count == 0, "calls=%d" % m_r5.call_count)
        check("S1_S3_location_anchors reports cached pass + R3/R5 reused_from_step6",
              gate["gates"]["S1_S3_location_anchors"]["verdict"] == "pass"
              and gate["gates"]["R3_raw_video_clip_vlm"].get("reused_from_step6") is True
              and gate["gates"]["R5_asr_speech_fidelity"].get("reused_from_step6") is True,
              str(gate["gates"].get("S1_S3_location_anchors")))


def test_pricing_budget_and_gate1_api():
    print("5) Single-Source Pricing, Real actual_cny, Budget Hard-Stop (402) & Gate 1 APIs")
    from film.cost import pricing

    cat = pricing.pricing_catalog()
    check("pricing_catalog exposes image/video/text/tts tables",
          all(k in cat for k in ("text_per_1m_tokens", "image_per_image", "video_per_sec", "tts_per_10k_chars")),
          str(list(cat.keys())))
    cny_vid = pricing.compute_usage_cny("video", "kling-v2-1-master", video_seconds=10)
    cny_img = pricing.compute_usage_cny("image", "gemini-2.5-flash-image", image_count=2)
    check("compute_usage_cny computes positive realistic CNY", cny_vid > 1.0 and cny_img > 0.1,
          "vid=%.2f img=%.2f" % (cny_vid, cny_img))

    with tempfile.TemporaryDirectory() as td:
        db_url = "sqlite:///" + os.path.join(td, "wave1.db")
        os.environ["DATABASE_URL"] = db_url
        os.environ["AADO_MEDIA_DIR"] = os.path.join(td, "media")
        os.environ["ADMIN_USERNAME"] = "admin"
        os.environ["ADMIN_PASSWORD"] = "test-password"
        os.environ["SECRET_KEY"] = "test-secret-wave1"

        from fastapi.testclient import TestClient
        from apps.api import core as api_core, main as api_main
        from film.jobs import db as jobs_db

        routes = [r.path for r in api_main.app.routes if hasattr(r, "path")]
        check("FastAPI app mounts >= 165 routes after split", len(routes) >= 165, "count=%d" % len(routes))

        client = TestClient(api_main.app)
        login_r = client.post("/api/auth/login", json={"username": "admin", "password": "test-password"})
        H = {"Authorization": "Bearer " + str((login_r.json() or {}).get("token") or "")}
        # Create a drama project + character + location + prop
        with api_core.Session() as s:
            p = jobs_db.Project(
                title="Wave1 验收测试剧",
                genre="都市悬疑",
                logline="大河畔少年智斗巨鲤",
                source_meta={
                    "locations": [{"location_id": "LOC_01", "name": "柳树大河", "visual_anchor": "宽阔大河"}],
                    "props": [{"prop_id": "PROP_01", "name": "金鳞大鲤鱼", "visual_anchor": "鲜活锦鲤"}],
                },
            )
            s.add(p)
            s.flush()
            ch = jobs_db.Character(project_id=p.id, name="林小天", voice_key="longanlufeng", status="待定妆", source_meta={})
            s.add(ch)
            # Record real usage and tight hard-stop budget policy
            s.add(jobs_db.UsageLog(
                project_id=p.id, kind="video", action="gen_shot_video",
                model="kling-v2-1-master", video_seconds=10,
            ))
            s.add(jobs_db.RoutingBudgetPolicy(
                scope="project:%d" % p.id, budget_cap_cny=1.0, warn_pct=80, hard_stop=True,
            ))
            s.commit()
            pid, cid = p.id, ch.id

        # Check /api/usage/summary returns real actual_cny
        r_us = client.get("/api/usage/summary", params={"project_id": pid}, headers=H)
        check("GET /api/usage/summary returns 200 with actual_cny > 1.0",
              r_us.status_code == 200 and float(r_us.json().get("actual_cny", 0)) > 1.0,
              str(r_us.json()))

        # Check _enforce_project_budget_guard raises HTTP 402
        got_402 = False
        try:
            api_core._enforce_project_budget_guard(pid, est_add_cny=0.5)
        except api_core.HTTPException as exc:
            got_402 = (exc.status_code == 402)
        check("_enforce_project_budget_guard blocks overspend with HTTP 402", got_402)

        # Gate 1: GET /props
        r_pr = client.get("/api/dramas/%d/props" % pid, headers=H)
        check("GET /api/dramas/{id}/props returns PROP_01",
              r_pr.status_code == 200 and len(r_pr.json().get("props", [])) == 1, str(r_pr.text))

        # Gate 1: POST /locations/LOC_01/redraw (mock image adapter -> zero cost)
        r_rd = client.post("/api/dramas/%d/locations/LOC_01/redraw" % pid, headers=H, json={"description": "更开阔的夏日大河"})
        check("POST /api/dramas/{id}/locations/{loc_id}/redraw returns 200",
              r_rd.status_code == 200 and r_rd.json().get("generated", 0) >= 1, str(r_rd.text))

        # Gate 1: POST /assets/upload-ref for character, location, and prop
        buf_path = os.path.join(td, "tiny.png")
        Image.new("RGB", (16, 16), (220, 80, 40)).save(buf_path)
        with open(buf_path, "rb") as f:
            b64_uri = "data:image/png;base64," + base64.b64encode(f.read()).decode("ascii")

        for atype, aid in [("character", str(cid)), ("location", "LOC_01"), ("prop", "PROP_01")]:
            r_up = client.post("/api/dramas/%d/assets/upload-ref" % pid, headers=H, json={
                "asset_type": atype, "asset_id": aid, "data_uri": b64_uri,
            })
            check("POST /assets/upload-ref (%s) returns 200 & /media/ URL" % atype,
                  r_up.status_code == 200 and str(r_up.json().get("url", "")).startswith("/media/"),
                  str(r_up.text))

        # Verify character portrait_url persisted cleanly inside source_meta
        r_ch = client.get("/api/dramas/%d/characters" % pid, headers=H)
        ch_list = r_ch.json()
        check("Uploaded character ref persisted to portrait_url & 已定妆",
              isinstance(ch_list, list) and bool(ch_list) and str(ch_list[0].get("portrait_url", "")).startswith("/media/") and ch_list[0].get("status") == "已定妆",
              str(ch_list))


def main():
    test_modular_split_and_tokens()
    test_audio_bank_and_loudnorm()
    test_asr_t2s_and_dp_alignment()
    test_vlm_face_zoom_and_dedup()
    test_pricing_budget_and_gate1_api()
    print("\n=== Wave 1 & Modular Architecture Verify: %d PASS, %d FAIL ===" % (PASS, FAIL))
    sys.exit(0 if FAIL == 0 else 1)


if __name__ == "__main__":
    main()
