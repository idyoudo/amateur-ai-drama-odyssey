#!/usr/bin/env python3
"""V4.5 Gemini 原生多图生图 + 可配置 4 档商业混动流水线独立验证脚本（零付费调用，离线全通过）。"""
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


def test_gemini_image_provider():
    print("[1/7] GeminiImageProvider 原生协议、多图参考、400/402/429 容错与 data URI 落盘")
    from film.suppliers import adapter as sup_adapter, adapters as sup_adapters, config as sup_cfg
    from film.storage import media_cache

    url = "https://generativelanguage.googleapis.com/v1beta"
    check("is_gemini_image_url 识别 Google AI Studio 原生端点",
          sup_adapters.is_gemini_image_url(url) and not sup_adapters.is_gemini_image_url("https://ark.cn-beijing.volces.com/api/v3"))
    check("derive_kind_url 对 Google image/video 保留 /v1beta 原生根地址",
          sup_cfg.derive_kind_url(url, "image") == url and sup_cfg.derive_kind_url(url, "video") == url)
    tpl = next((t for t in sup_cfg.PROFILE_TEMPLATES if t["id"] == "google_gemini"), None)
    check("PROFILE_TEMPLATES['google_gemini'] 默认图像模型为 gemini-2.5-flash-image",
          tpl is not None and (tpl.get("models") or {}).get("image") == "gemini-2.5-flash-image", tpl)

    ad = sup_adapter.make_adapter("image", {
        "api_key": "AIza-fake-test-key",
        "api_url": url,
        "model": "gemini-2.5-flash-image",
    })
    check("make_adapter('image', google) 自动路由至 GeminiImageProvider",
          isinstance(ad, sup_adapters.GeminiImageProvider))
    check("宽高比归一化正确",
          sup_adapters._normalize_gemini_aspect_ratio("1080*1920") == "9:16"
          and sup_adapters._normalize_gemini_aspect_ratio("1920*1080") == "16:9"
          and sup_adapters._normalize_gemini_aspect_ratio("1024*1024") == "1:1")

    class _FakeResp:
        def __init__(self, code, data=None, text="", headers=None, content=b""):
            self.status_code = code
            self._data = data or {}
            self.text = text
            self.headers = headers or {}
            self.content = content

        def json(self):
            return self._data

    # 1) 多图参考 inlineData（接受 media_dir 内的合法 PNG，自动过滤非图像 MIME）+ data URI 返回
    with tempfile.TemporaryDirectory() as td:
        orig_env = os.environ.get("MEDIA_DIR")
        os.environ["MEDIA_DIR"] = os.path.join(td, "media_cache")
        try:
            png_src = os.path.join(td, "anchor_koi.png")
            with open(png_src, "wb") as f:
                f.write(_PNG_1X1)
            staged_ref = media_cache.persist_local_media(png_src, kind="image", default_ext=".png")
            b64_out = base64.b64encode(_PNG_1X1).decode("ascii")
            captured = []

            def _fake_get(ref_url, **kwargs):
                return _FakeResp(200, headers={"content-type": "text/html"}, content=b"<html>404</html>")

            def _fake_post(req_url, json=None, timeout=None, headers=None):
                captured.append((req_url, dict(json or {})))
                return _FakeResp(200, {
                    "candidates": [{
                        "content": {
                            "parts": [
                                {"inlineData": {"mimeType": "image/png", "data": b64_out}}
                            ]
                        }
                    }]
                })

            with mock.patch("httpx.get", side_effect=_fake_get), \
                 mock.patch("httpx.post", side_effect=_fake_post):
                res = ad.submit({
                    "prompt": "阳光河岸五斤大红锦鲤",
                    "size": "1080*1920",
                    "n": 1,
                    "reference_images": [staged_ref, "https://bad.example/not-an-image.html"],
                })

            req_parts = captured[0][1]["contents"][0]["parts"]
            inline_parts = [p for p in req_parts if "inlineData" in p]
            check("Gemini :generateContent 端点与 imageConfig.aspectRatio 正确，且仅注入合法 image/* 参考图",
                  captured[0][0].endswith("/models/gemini-2.5-flash-image:generateContent")
                  and captured[0][1].get("generationConfig", {}).get("imageConfig", {}).get("aspectRatio") == "9:16"
                  and len(inline_parts) == 1 and inline_parts[0]["inlineData"]["mimeType"] == "image/png",
                  captured[0])
            check("Gemini 返回标准 data:image/png;base64 URI",
                  str(res.get("url") or "").startswith("data:image/png;base64,"))

            # 原子落盘 data URI 至 media_cache（不泄漏 base64 到 DB）
            local_url = media_cache.persist_remote_media(res["url"], kind="image")
            disk_file = media_cache.local_media_path(local_url)
            check("media_cache.persist_remote_media 将 Gemini data URI 原子落盘为 /media/image/...",
                  local_url.startswith("/media/image/") and disk_file is not None and os.path.isfile(disk_file),
                  local_url)
        finally:
            if orig_env is None:
                os.environ.pop("MEDIA_DIR", None)
            else:
                os.environ["MEDIA_DIR"] = orig_env

    # 2) n=2 第 2 张遇 429 保留第 1 张（不浪费已成功费用）
    calls_n2 = [0]

    def _fake_post_n2(req_url, json=None, timeout=None, headers=None):
        calls_n2[0] += 1
        if calls_n2[0] == 1:
            return _FakeResp(200, {"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "image/png", "data": base64.b64encode(_PNG_1X1).decode("ascii")}}]}}]})
        return _FakeResp(429, text='{"error":{"status":"RESOURCE_EXHAUSTED","message":"quota"}}')

    with mock.patch("httpx.post", side_effect=_fake_post_n2), mock.patch("time.sleep"):
        res_n2 = ad.submit({"prompt": "take2 fail", "size": "1080*1920", "n": 2})
    check("Gemini n=2 第 2 张失败时保留第 1 张有效结果",
          len(res_n2.get("urls") or []) == 1 and res_n2.get("image_count") == 1, res_n2)

    # 3) 400 参数拒绝时自动剥离 imageConfig 重试成功
    calls_400 = []

    def _fake_post_400(req_url, json=None, timeout=None, headers=None):
        calls_400.append(dict(json or {}))
        if len(calls_400) == 1:
            return _FakeResp(400, text="Invalid argument: imageConfig not supported")
        return _FakeResp(200, {"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "image/png", "data": base64.b64encode(_PNG_1X1).decode("ascii")}}]}}]})

    with mock.patch("httpx.post", side_effect=_fake_post_400):
        res_400 = ad.submit({"prompt": "fb400", "size": "1080*1920", "n": 1})
    check("Gemini 400 拒绝 imageConfig 时自动剥离重试成功",
          str(res_400.get("url") or "").startswith("data:image/png;base64,")
          and "imageConfig" in (calls_400[0].get("generationConfig") or {})
          and "imageConfig" not in (calls_400[1].get("generationConfig") or {}))

    # 4) 429 RESOURCE_EXHAUSTED 可重试 vs 403 BILLING_DISABLED 不可重试 402
    with mock.patch("httpx.post", return_value=_FakeResp(429, text='{"error":{"status":"RESOURCE_EXHAUSTED"}}')), mock.patch("time.sleep"):
        err_429 = None
        try:
            ad.submit({"prompt": "rl", "n": 1})
        except sup_adapters.ProviderError as e:
            err_429 = e
    check("Gemini 429 RESOURCE_EXHAUSTED 保留 status_code=429 且 retryable=True",
          err_429 is not None and err_429.status_code == 429 and err_429.retryable)

    with mock.patch("httpx.post", return_value=_FakeResp(403, text='{"error":{"status":"PERMISSION_DENIED","message":"BILLING_DISABLED"}}')):
        err_402 = None
        try:
            ad.submit({"prompt": "bill", "n": 1})
        except sup_adapters.ProviderError as e:
            err_402 = e
    check("Gemini 403 BILLING_DISABLED 转为 status_code=402 且 retryable=False 以秒级降级",
          err_402 is not None and err_402.status_code == 402 and not err_402.retryable)


def test_hybrid_selector_and_cost():
    print("[2/7] select_hybrid_video_shots 嘴型可见优先/手动置顶/连镜防乒乓 与 500 集成本模型")
    from film import pipeline_tiers as pt

    shots = [
        {"shot_no": 1, "size": "特写", "angle": "平视", "move": "推", "dialogue": "大鱼上钩了！快帮我拉住！", "prompt": "男孩正面特写张嘴喊叫，大锦鲤跃出水面"},
        {"shot_no": 2, "size": "全景", "angle": "俯拍", "move": "左摇", "dialogue": "", "prompt": "空镜：大河与垂柳远景"},
        {"shot_no": 3, "size": "中景", "angle": "过肩", "move": "固定", "dialogue": "（画外音）这鱼少说五斤重。", "prompt": "过肩镜头背影，看不见嘴"},
        {"shot_no": 4, "size": "近景", "angle": "平视", "move": "固定", "dialogue": "别松手！", "prompt": "正面近景焦急大喊"},
        {"shot_no": 5, "size": "近景", "angle": "平视", "move": "推", "dialogue": "抓稳了！", "prompt": "正面近景咬牙拉竿"},
        {"shot_no": 6, "size": "中景", "angle": "平视", "move": "固定", "dialogue": "", "prompt": "河岸草地静物过渡"},
        {"shot_no": 7, "size": "全景", "angle": "平视", "move": "固定", "dialogue": "", "prompt": "远景围观人群"},
        {"shot_no": 8, "size": "中景", "angle": "平视", "move": "固定", "dialogue": "", "prompt": "人物走路转场"},
        {"shot_no": 9, "size": "特写", "angle": "仰拍", "move": "拉", "dialogue": "天哪，竟然是金色锦鲤！", "prompt": "结尾悬念正面特写惊喜", "continuity": {}},
        {"shot_no": 10, "size": "全景", "angle": "平视", "move": "固定", "dialogue": "", "prompt": "手动强制升真视频的空镜", "continuity": {"pin_render_mode": "i2v"}},
    ]
    pol = pt.resolve_production_policy("commercial_hybrid")
    plan = pt.select_hybrid_video_shots(shots, policy=pol)
    vset = plan["video_shot_nos"]
    check("商业混动 30% 选出 3–4 镜且包含首镜钩子(#1)与手动置顶(#10)",
          1 in vset and 10 in vset and 3 <= len(vset) <= 5, plan)
    check("正面说话近景(#4/#5)优先于背影过肩画外音(#3)与空镜(#2)",
          3 not in vset and 2 not in vset and (4 in vset or 5 in vset or 9 in vset), plan)

    # 手动钉死 animatic_hybrid 即使首镜也可降级
    shots_pin_off = [dict(s) for s in shots]
    shots_pin_off[0] = dict(shots[0], continuity={"pin_render_mode": "animatic_hybrid"})
    plan_pin = pt.select_hybrid_video_shots(shots_pin_off, policy=pol)
    check("导演手动 pin_render_mode='animatic_hybrid' 可强制覆写自动选镜",
          1 not in plan_pin["video_shot_nos"], plan_pin)

    # 500 集长季成本模型 + hook_first_3 漏斗
    ep1_funnel = pt.estimate_episode_cost(
        20, tier_id="commercial_hybrid",
        overrides={"season_funnel_mode": "hook_first_3"},
        episode_no=1, total_episodes=500,
    )
    ep10_funnel = pt.estimate_episode_cost(
        20, tier_id="commercial_hybrid",
        overrides={"season_funnel_mode": "hook_first_3"},
        episode_no=10, total_episodes=500,
    )
    sea_500 = pt.estimate_season_cost(500, shots_per_episode=20, tier_id="commercial_hybrid")
    sea_500_hd = pt.estimate_season_cost(500, shots_per_episode=20, tier_id="hd_flagship")
    check("hook_first_3 仅在前 3 集生效（第1集 50% > 第10集 30%）",
          ep1_funnel["funnel_boost_applied"] is True and ep10_funnel["funnel_boost_applied"] is False
          and ep1_funnel["video_shots"] > ep10_funnel["video_shots"], (ep1_funnel, ep10_funnel))
    check("500 集商业混动总成本远低于全高清档（省 >70%）且考虑母图零费复用",
          sea_500["season_total_cny"] < sea_500_hd["season_total_cny"] * 0.30
          and sea_500["steady_ep_cny"] < sea_500["ep1_cny"],
          (sea_500, sea_500_hd))


def test_release_gate_and_optical_compose():
    print("[3/7] R2 放行门禁兼容 animatic_hybrid + 混动光学一致性 & 9:16 黄金眼线")
    from film.qc import release_gate as rg
    from film.timeline import compose as m9, edl as m9_edl

    # 1) R2 check_audio_motion_coupling：animatic_hybrid 配有效 TTS 放行，盲 I2V 仍拦
    r_anim = rg.check_audio_motion_coupling([
        {"shot_no": 1, "dialogue": "看，鱼咬钩了！", "render_mode": "animatic_hybrid", "voice_path": "/tmp/v1.wav", "audio_driven": True},
        {"shot_no": 2, "dialogue": "拉住别放！", "render_mode": "i2v", "audio_driven": True, "use_native_audio": False},
    ])
    check("R2 门禁：animatic_hybrid + 有效配音通过检查（修复商业混动自锁 BLOCK）",
          r_anim["ok"] is True and (r_anim.get("metrics") or {}).get("decoupled_shots") == [], r_anim)

    r_blind = rg.check_audio_motion_coupling([
        {"shot_no": 1, "dialogue": "盲生对白", "render_mode": "i2v", "audio_driven": False, "use_native_audio": False},
    ])
    check("R2 门禁负样本：盲 I2V（无音频驱动）仍被精准拦截",
          r_blind["ok"] is False and 1 in ((r_blind.get("metrics") or {}).get("decoupled_shots") or []), r_blind)

    # 2) 9:16 竖屏眼线聚焦上三分之一 (0.35)
    zp_vert = m9_edl.build_eased_animatic_motion_filter("推", 1080, 1920, 72, fps=24)
    zp_horz = m9_edl.build_eased_animatic_motion_filter("推", 1920, 1080, 72, fps=24)
    check("9:16 竖屏 zoompan Y 轴锚定上三分之一黄金眼线(0.35)，横屏居中(0.5)",
          "0.35" in zp_vert and "0.5" in zp_horz, (zp_vert, zp_horz))

    # 3) compose_episode_mp4 混编 1 镜 I2V + 1 镜 animatic_hybrid 光学匹配与防二次抖动
    with tempfile.TemporaryDirectory() as td:
        vid1 = os.path.join(td, "s1.mp4")
        kf2 = os.path.join(td, "s2.png")
        out_mp4 = os.path.join(td, "ep_hybrid.mp4")
        with open(vid1, "wb") as f:
            f.write(b"fake_i2v")
        with open(kf2, "wb") as f:
            f.write(_PNG_1X1)

        cmds = []

        def _fake_run(cmd, **kwargs):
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

        def _fake_probe(path):
            if str(path).endswith("s1.mp4"):
                return {"width": 720, "height": 1280, "has_audio": False, "duration": 3.0}
            return {"width": 1080, "height": 1920, "has_audio": False, "duration": 3.0}

        with mock.patch.object(m9, "ffmpeg_available", return_value=True), \
             mock.patch.object(m9.subprocess, "run", side_effect=_fake_run), \
             mock.patch.object(m9, "_probe_media", side_effect=_fake_probe):
            cres = m9.compose_episode_mp4(
                [
                    {"shot_no": 1, "scene_no": 1, "video_path": vid1, "render_mode": "i2v", "move": "推", "dialogue": "大鱼上钩了！", "duration_target_ms": 3000},
                    {"shot_no": 2, "scene_no": 1, "image_path": kf2, "render_mode": "animatic_hybrid", "move": "拉", "dialogue": "快拉住！", "duration_target_ms": 3000},
                ],
                out_mp4,
                target_width=1080,
                target_height=1920,
                fps=24,
            )

        vf_args = []
        fc_args = []
        for c in cmds:
            if "-vf" in c:
                vf_args.append(c[c.index("-vf") + 1])
            if "-filter_complex" in c:
                fc_args.append(c[c.index("-filter_complex") + 1])
        has_i2v_unsharp = any("unsharp=5:5:0.55" in v for v in vf_args)
        no_anim_gblur = all("gblur=" not in v for v in vf_args)
        has_zoompan = any("zoompan=" in v for v in vf_args)
        has_master_ass = any("master.ass" in fc for fc in fc_args)
        check("混动合成自动预渲染 animatic_hybrid 关键帧并与 I2V 拼接成同一条 1080P MP4",
              cres.get("ok") is True and cres.get("hybrid_i2v_clips") == 1
              and cres.get("hybrid_animatic_clips") == 1 and has_zoompan, cres)
        check("光学质感向上对齐：720P→1080P I2V 轻锐化(unsharp=5:5:0.55)，1080P 动态漫保持原锐无 gblur，且字幕走全局 master.ass",
              has_i2v_unsharp and no_anim_gblur and has_master_ass, (vf_args, fc_args))


def test_api_3hop_fallback_and_endpoints():
    print("[4/7] 3 跳生图降级链 (Gemini → Seedream → Primary) 与 V4.5 API 端到端校验")
    from fastapi.testclient import TestClient
    import apps.api.main as api_main
    from film.suppliers import adapters as sup_adapters

    client = TestClient(api_main.app)
    r_login = client.post("/api/auth/login", json={"username": "admin", "password": "test-password"})
    H = {"Authorization": "Bearer " + r_login.json()["token"]}

    # 1) 创建长季项目（10 集），默认 commercial_hybrid
    rp = client.post("/api/dramas", headers=H, json={
        "title": "V4.5商业混动与Gemini验证剧",
        "logline": "验证 Gemini 原生生图三跳降级、混动策略微调、单镜锁定与动态漫完工进度。",
        "platform": "红果漫剧",
        "rating": "12+",
        "genre": "悬疑",
        "episodes": 10,
        "episode_seconds": 60,
    })
    pid = rp.json()["id"]
    check("新项目默认 commercial_hybrid 且 10 集参数落库",
          rp.status_code == 200 and rp.json()["quality_tier"] == "commercial_hybrid")

    # 2) PUT /quality-tier 策略微调 + 422 校验
    r_bad_pol = client.put("/api/dramas/%d/quality-tier" % pid, headers=H, json={
        "quality_tier": "commercial_hybrid",
        "production_policy": {"video_gen_resolution": "8K_FAKE"},
        "reset_policy": False,
    })
    check("PUT /quality-tier 拒绝非法 video_gen_resolution 返回 422", r_bad_pol.status_code == 422)

    r_ok_pol = client.put("/api/dramas/%d/quality-tier" % pid, headers=H, json={
        "quality_tier": "commercial_hybrid",
        "production_policy": {
            "video_coverage_mode": "hybrid_hero",
            "hybrid_video_ratio": 0.2,
            "video_gen_resolution": "720P",
            "season_funnel_mode": "hook_first_3",
        },
        "reset_policy": False,
    })
    check("PUT /quality-tier 持久化自定义混动策略并返回实时单集/全季成本（前3集漏斗生效）",
          r_ok_pol.status_code == 200
          and (r_ok_pol.json().get("production_policy") or {}).get("season_funnel_mode") == "hook_first_3"
          and (r_ok_pol.json().get("production_policy") or {}).get("funnel_boost_applied") is True
          and (r_ok_pol.json().get("season_cost") or {}).get("episodes") == 10,
          r_ok_pol.text[:240])

    # 3) 初始化分镜并验证 GET /shots 返回 planned_render_mode + PUT /shots/{id}/render-mode 单镜锁定
    rr = client.post("/api/dramas/%d/run" % pid, headers=H, json={})
    check("POST /run 初始化分镜成功", rr.status_code == 200)
    r_shots = client.get("/api/dramas/%d/shots?episode=1" % pid, headers=H)
    shots = r_shots.json()
    check("GET /shots 返回每镜 planned_render_mode 与 planned_reason（含混合 i2v 与 animatic_hybrid）",
          len(shots) >= 4
          and all(s.get("planned_render_mode") in ("i2v", "animatic_hybrid") for s in shots)
          and any(s.get("planned_render_mode") == "i2v" for s in shots)
          and any(s.get("planned_render_mode") == "animatic_hybrid" for s in shots),
          [(s["shot_no"], s.get("planned_render_mode")) for s in shots[:8]])

    anim_shot = next(s for s in shots if s.get("planned_render_mode") == "animatic_hybrid")
    r_pin = client.put("/api/shots/%d/render-mode" % anim_shot["id"], headers=H, json={"pin_render_mode": "i2v"})
    check("PUT /api/shots/{id}/render-mode 锁定为 i2v 成功",
          r_pin.status_code == 200 and r_pin.json().get("pin_render_mode") == "i2v")
    r_pin_bad = client.put("/api/shots/%d/render-mode" % anim_shot["id"], headers=H, json={"pin_render_mode": "invalid"})
    check("PUT /api/shots/{id}/render-mode 拒绝非法值返回 422", r_pin_bad.status_code == 422)

    shots_after = client.get("/api/dramas/%d/shots?episode=1" % pid, headers=H).json()
    pinned_after = next(s for s in shots_after if s["id"] == anim_shot["id"])
    check("单镜锁定后 GET /shots 即时反映 planned_render_mode == 'i2v'",
          pinned_after.get("planned_render_mode") == "i2v", pinned_after)

    # 4) 验证 3 跳生图降级链：Gemini (402) → Seedream (402) → Primary Wan 2.7 (200)
    print("[5/7] _submit_image_with_fallback 三跳容错降级实测")
    tried_models = []

    class _FakeImgAdapter:
        def __init__(self, model_name):
            self.model_name = model_name

        def submit(self, payload):
            tried_models.append(self.model_name)
            if self.model_name in ("gemini-2.5-flash-image", "doubao-seedream-5-0-260128"):
                raise sup_adapters.ProviderError("quota exceeded", status_code=402, retryable=False)
            return {"url": "https://cdn.test/wan_fallback_ok.png", "urls": ["https://cdn.test/wan_fallback_ok.png"]}

    with mock.patch("film.suppliers.adapter.make_adapter", side_effect=lambda k, cfg: _FakeImgAdapter(cfg["model"])):
        primary_cfg = {"model": "gemini-2.5-flash-image", "api_url": "https://generativelanguage.googleapis.com/v1beta", "api_key": "k1"}
        out_res, used_cfg, fb_note = api_main._submit_image_with_fallback(
            _FakeImgAdapter(primary_cfg["model"]),
            primary_cfg,
            [
                {"model": "doubao-seedream-5-0-260128", "api_url": "https://ark.cn-beijing.volces.com/api/v3", "api_key": "k2"},
                {"model": "wan2.7-image-pro", "api_url": "https://dashscope.aliyuncs.com/api/v1", "api_key": "k3"},
            ],
            {"prompt": "test 3-hop"},
        )
    check("三跳降级链依次尝试 Gemini → Seedream → Wan2.7 并成功返回",
          tried_models == ["gemini-2.5-flash-image", "doubao-seedream-5-0-260128", "wan2.7-image-pro"]
          and used_cfg["model"] == "wan2.7-image-pro"
          and out_res["url"] == "https://cdn.test/wan_fallback_ok.png"
          and "wan2.7-image-pro" in fb_note,
          (tried_models, fb_note))

    # 5) 验证 get_episode_progress 在 animatic_preview 下可 100% 完工 + active_image / has_policy_overrides
    print("[6/7] get_episode_progress 动态漫 100% 完工口径与 comp_stale 准确性")
    r_prog = client.get("/api/dramas/%d/episodes/1/progress" % pid, headers=H)
    pj = r_prog.json()
    check("GET /progress 暴露 active_image、has_policy_overrides、episode_cost、season_cost",
          r_prog.status_code == 200
          and isinstance(pj.get("active_image"), dict)
          and pj.get("has_policy_overrides") is True
          and (pj.get("episode_cost") or {}).get("funnel_boost_applied") is True,
          pj.get("active_image"))

    # 切换为 animatic_preview，把所有分镜标记为有关键帧并写入 composed 记录，验证 100% 完工
    client.put("/api/dramas/%d/quality-tier" % pid, headers=H, json={"quality_tier": "animatic_preview"})
    from film.jobs import db as jobs_db
    from sqlalchemy import select
    from sqlalchemy.orm.attributes import flag_modified
    with api_main.Session() as s:
        p_row = s.get(jobs_db.Project, pid)
        ep_shots = s.scalars(select(jobs_db.Shot).where(jobs_db.Shot.project_id == pid, jobs_db.Shot.episode_id == 1)).all()
        for sh in ep_shots:
            sh.image_key = "/media/image/aa/fake_kf_%d.png" % sh.shot_no
            sh.status = "已生成"
            cont = dict(sh.continuity or {})
            cont["render_mode"] = "animatic_hybrid"
            if (sh.dialogue or "").strip():
                cont["voice_url"] = "/media/audio/aa/fake_v_%d.wav" % sh.shot_no
            sh.continuity = cont
            flag_modified(sh, "continuity")
        chars = s.scalars(select(jobs_db.Character).where(jobs_db.Character.project_id == pid)).all()
        for ch in chars:
            ch.portrait_key = "/media/image/aa/fake_char_%d.png" % ch.id
        sc_row = s.scalars(select(jobs_db.Script).where(jobs_db.Script.project_id == pid, jobs_db.Script.episode_id == 1)).first()
        if sc_row is not None:
            st_d = dict(sc_row.structure or {})
            st_d["real_llm"] = True
            sc_row.structure = st_d
            flag_modified(sc_row, "structure")
        sm = dict(p_row.source_meta or {})
        sm["composed_episodes"] = {
            "1": {
                "url": "/media/video/aa/ep1_anim.mp4",
                "clips": len(ep_shots),
                "total_shots": len(ep_shots),
                "hybrid_i2v_clips": 0,
                "hybrid_animatic_clips": len(ep_shots),
                "voice_clips": sum(1 for sh in ep_shots if (sh.dialogue or "").strip()),
                "duration_sec": 30.0,
                "composed_at": "2026-12-10T22:00:00Z",
            }
        }
        p_row.source_meta = sm
        flag_modified(p_row, "source_meta")
        s.commit()

    r_prog_anim = client.get("/api/dramas/%d/episodes/1/progress" % pid, headers=H).json()
    check("animatic_preview 在关键帧+配音+成片齐备时达到 100% 且 is_complete=True（无死循环待办）",
          r_prog_anim.get("is_complete") is True and r_prog_anim.get("overall_pct") == 100,
          (r_prog_anim.get("overall_pct"), r_prog_anim.get("pending_todos")))

    # 若后续把其中 1 镜升级成了真视频，comp_stale 必须立刻标 True
    with api_main.Session() as s:
        sh0 = s.scalars(select(jobs_db.Shot).where(jobs_db.Shot.project_id == pid, jobs_db.Shot.episode_id == 1)).first()
        cont0 = dict(sh0.continuity or {})
        cont0["video_url"] = "/media/video/aa/upgraded_s1.mp4"
        cont0["video_status"] = "已完成"
        cont0["render_mode"] = "i2v"
        sh0.continuity = cont0
        flag_modified(sh0, "continuity")
        s.commit()
    r_prog_stale = client.get("/api/dramas/%d/episodes/1/progress" % pid, headers=H).json()
    comp_step = next(st for st in r_prog_stale["steps"] if st["key"] == "compose")
    check("单镜升级为真视频后 comp_stale 精准识别成片过期（hybrid_i2v_clips 0 → 1）",
          comp_step.get("stale") is True, comp_step)


def test_app_js_design_and_syntax():
    print("[7/7] 模块化前端 js/*.js + app.js 4 档策略 UI 渲染与 DESIGN.md 约束")
    import glob
    js_files = sorted(glob.glob(os.path.join(ROOT, "apps", "api", "static", "js", "*.js"))) + [
        os.path.join(ROOT, "apps", "api", "static", "app.js")
    ]
    src = "\n".join(open(p, "r", encoding="utf-8").read() for p in js_files)
    check("模块化前端包含 toggleShotRenderMode 与 /render-mode 路由调用",
          "function toggleShotRenderMode(" in src and "/render-mode" in src)
    check("模块化前端包含生图路由徽章与长季漏斗加码提示",
          "active_image" in src and "has_policy_overrides" in src and "funnel_boost_applied" in src)
    check("模块化前端更新 Google Gemini 原生 /models/{model}:generateContent 端点说明",
          ":generateContent" in src and "gemini-2.5-flash-image" in src)


if __name__ == "__main__":
    try:
        test_gemini_image_provider()
        test_hybrid_selector_and_cost()
        test_release_gate_and_optical_compose()
        test_api_3hop_fallback_and_endpoints()
        test_app_js_design_and_syntax()
    finally:
        try:
            os.unlink(_tmp_db.name)
        except OSError:
            pass
    print("\n=== V4.5 验证汇总: %d 通过 / %d 失败 ===" % (PASSED, FAILED))
    sys.exit(0 if FAILED == 0 else 1)
