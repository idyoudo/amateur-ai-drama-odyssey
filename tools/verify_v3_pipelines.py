#!/usr/bin/env python3
"""V3.0 分级画质流水线与前置确定性门禁独立验证脚本（零付费调用，离线全通过）。"""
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


def test_pipeline_tiers():
    print("[1/5] film/pipeline_tiers.py 四档画质规格与成本估算（默认商业混动）")
    from film import pipeline_tiers as pt

    check("默认画质流水线为 commercial_hybrid", pt.DEFAULT_QUALITY_TIER == "commercial_hybrid")
    check("空值/非法值归一化回默认商业混动档", pt.normalize_quality_tier("") == "commercial_hybrid"
          and pt.normalize_quality_tier("invalid_x") == "commercial_hybrid")
    check("支持 commercial_hybrid / hd_flagship / standard_draft / animatic_preview",
          pt.normalize_quality_tier("commercial_hybrid") == "commercial_hybrid"
          and pt.normalize_quality_tier("hd_flagship") == "hd_flagship"
          and pt.normalize_quality_tier("standard_draft") == "standard_draft"
          and pt.normalize_quality_tier("animatic_preview") == "animatic_preview")

    d_hd = pt.resolve_render_dimensions("9:16", "hd_flagship")
    d_std = pt.resolve_render_dimensions("9:16", "standard_draft")
    d_anim = pt.resolve_render_dimensions("9:16", "animatic_preview")
    check("hd_flagship 9:16 为 1080×1920 crf17 锐化开",
          (d_hd["target_w"], d_hd["target_h"], d_hd["crf"], d_hd["unsharp"]) == (1080, 1920, 17, True), d_hd)
    check("standard_draft 9:16 为 720×1280 crf20 极速编码",
          (d_std["target_w"], d_std["target_h"], d_std["crf"], d_std["preset"], d_std["unsharp"]) == (720, 1280, 20, "veryfast", False), d_std)
    check("animatic_preview 9:16 为 1080×1920 crf18 锐化开",
          (d_anim["target_w"], d_anim["target_h"], d_anim["crf"], d_anim["unsharp"]) == (1080, 1920, 18, True), d_anim)

    d_scope_hd = pt.resolve_render_dimensions("2.39:1", "hd_flagship")
    d_scope_std = pt.resolve_render_dimensions("2.39:1", "standard_draft")
    check("宽银幕 2.39:1 高清/标准分辨率区分正确",
          (d_scope_hd["target_w"], d_scope_hd["target_h"]) == (1920, 804)
          and (d_scope_std["target_w"], d_scope_std["target_h"]) == (1280, 536))

    c_anim = pt.estimate_episode_cost(18, "animatic_preview")["estimated_cny"]
    c_hyb = pt.estimate_episode_cost(18, "commercial_hybrid")["estimated_cny"]
    c_std = pt.estimate_episode_cost(18, "standard_draft")["estimated_cny"]
    c_hd = pt.estimate_episode_cost(18, "hd_flagship")["estimated_cny"]
    check("单集成本严格递增：animatic < commercial_hybrid < standard < hd_flagship",
          c_anim < c_hyb < c_std < c_hd, (c_anim, c_hyb, c_std, c_hd))

    pub = pt.public_quality_tiers()
    check("public_quality_tiers 暴露 4 档且仅 commercial_hybrid 默认",
          len(pub) == 4 and [t["id"] for t in pub if t["is_default"]] == ["commercial_hybrid"])


def test_seedream_image_adapter():
    print("[2/5] VolcengineSeedreamImageProvider 协议与降级行为")
    from film.suppliers import adapter as sup_adapter, adapters as sup_adapters

    ad = sup_adapter.make_adapter("image", {
        "api_key": "ark-test-key",
        "api_url": "https://ark.cn-beijing.volces.com/api/v3",
        "model": "doubao-seedream-5-0-260128",
    })
    check("火山 Ark 生图配置自动路由至 VolcengineSeedreamImageProvider",
          isinstance(ad, sup_adapters.VolcengineSeedreamImageProvider))
    check("尺寸归一化保持纵横比且满足 2K 像素要求",
          sup_adapters._normalize_seedream_size("1080*1920") == "1440x2560"
          and sup_adapters._normalize_seedream_size("1920*1080") == "2560x1440"
          and sup_adapters._normalize_seedream_size("1024*1024") == "2048x2048")

    # 1) Best-of-2 多图参考请求 + watermark=False
    captured = []

    class _FakeResp:
        def __init__(self, code, data=None, text=""):
            self.status_code = code
            self._data = data or {}
            self.text = text
            self.headers = {}

        def json(self):
            return self._data

    def _fake_post(url, json=None, timeout=None, headers=None):
        captured.append((url, dict(json or {})))
        idx = len(captured)
        return _FakeResp(200, {"id": "req-%d" % idx, "data": [{"url": "https://cdn.test/sd_%d.png" % idx}]})

    with mock.patch("httpx.post", side_effect=_fake_post):
        res = ad.submit({
            "prompt": "阳光河岸萌童钓鱼",
            "size": "1080*1920",
            "n": 2,
            "reference_images": ["https://cdn.test/ref1.png", "https://cdn.test/ref2.png"],
        })
    check("Seedream n=2 返回 2 张独立候选 URL", len(res["urls"]) == 2 and res["image_count"] == 2, res)
    check("Seedream 端点为 /images/generations 且关闭水印",
          captured[0][0].endswith("/images/generations")
          and captured[0][1].get("watermark") is False
          and captured[0][1].get("size") == "1440x2560"
          and captured[0][1].get("image") == ["https://cdn.test/ref1.png", "https://cdn.test/ref2.png"],
          captured[0])

    # 2) SetLimitExceeded 403/429 转确定性 402（供上层零重试秒降级百炼 Wan 2.7）
    with mock.patch("httpx.post", return_value=_FakeResp(403, text='{"error":{"code":"SetLimitExceeded"}}')):
        err_402 = None
        try:
            ad.submit({"prompt": "test", "n": 1})
        except sup_adapters.ProviderError as e:
            err_402 = e
    check("SetLimitExceeded 转为不可重试 402 以秒级降级",
          err_402 is not None and err_402.status_code == 402 and not err_402.retryable)

    # 3) 400 协议参数拒绝时自动剥离 watermark 降级重试成功
    calls_fb = []

    def _fake_post_fb(url, json=None, timeout=None, headers=None):
        calls_fb.append(dict(json or {}))
        if len(calls_fb) == 1:
            return _FakeResp(400, text="InvalidParameter: watermark not supported")
        return _FakeResp(200, {"id": "req-fb", "data": [{"url": "https://cdn.test/sd_fb.png"}]})

    with mock.patch("httpx.post", side_effect=_fake_post_fb):
        res_fb = ad.submit({"prompt": "fallback test", "n": 1})
    check("400 拒绝 watermark 时自动剥离重试成功",
          res_fb.get("url") == "https://cdn.test/sd_fb.png"
          and "watermark" in calls_fb[0] and "watermark" not in calls_fb[1])


def test_animatic_composer():
    print("[3/5] film/timeline/compose.py 动态漫运镜滤镜与离线合成链路")
    from film.timeline import compose as m9

    f_push = m9.build_animatic_motion_filter("推", 1080, 1920, 72, fps=24)
    f_pull = m9.build_animatic_motion_filter("拉", 1080, 1920, 72, fps=24)
    f_pan = m9.build_animatic_motion_filter("右摇", 1080, 1920, 72, fps=24)
    f_fix = m9.build_animatic_motion_filter("固定", 1080, 1920, 72, fps=24)
    check("1.25x 超采样底图防止 Ken Burns 1px 抖动且避免 2x 过慢", "scale=1350:2400:" in f_push and "crop=1350:2400:" in f_push)
    check("推/拉/摇/固定生成各自不同的 zoompan 运镜表达式",
          len({f_push, f_pull, f_pan, f_fix}) == 4 and "zoompan=" in f_push and "1080x1920:fps=24" in f_push)

    # Mock ffmpeg 验证 compose_animatic_mp4 完整控制流（无本地 ffmpeg 亦可 100% 实测）
    with tempfile.TemporaryDirectory() as td:
        img1 = os.path.join(td, "kf1.png")
        img2 = os.path.join(td, "kf2.png")
        out_mp4 = os.path.join(td, "anim.mp4")
        with open(img1, "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\nfake1")
        with open(img2, "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\nfake2")

        ffmpeg_cmds = []

        def _fake_subproc_run(cmd, **kwargs):
            ffmpeg_cmds.append(list(cmd))
            # 创建目标临时 mp4 文件让下游存在性检查通过
            target_out = cmd[-1]
            with open(target_out, "wb") as f:
                f.write(b"fake_mp4")
            m = mock.MagicMock()
            m.returncode = 0
            m.stderr = ""
            m.stdout = ""
            return m

        captured_ep_clips = []

        def _fake_compose_ep(clips, out_p, **kwargs):
            captured_ep_clips.extend(clips)
            with open(out_p, "wb") as f:
                f.write(b"fake_ep")
            return {
                "ok": True, "path": out_p, "clips": len(clips), "voice_clips": 0,
                "subtitle_clips": 1, "width": kwargs.get("target_width"),
                "height": kwargs.get("target_height"), "fps": kwargs.get("fps"),
                "duration_sec": 5.5, "size_bytes": 7,
            }

        with mock.patch.object(m9, "ffmpeg_available", return_value=True), \
             mock.patch.object(m9.subprocess, "run", side_effect=_fake_subproc_run), \
             mock.patch.object(m9, "compose_episode_mp4", side_effect=_fake_compose_ep):
            ares = m9.compose_animatic_mp4(
                [
                    {"shot_no": 1, "scene_no": 1, "image_path": img1, "move": "推", "dialogue": "看，鱼咬钩了！", "duration_target_ms": 2800},
                    {"shot_no": 2, "scene_no": 1, "image_path": img2, "move": "左摇", "dialogue": "", "duration_target_ms": 2400},
                ],
                out_mp4,
                target_width=1080,
                target_height=1920,
            )
    check("compose_animatic_mp4 单图直入 zoompan（无冗余 -loop 1）且消耗 0 视频模型 Token",
          len(ffmpeg_cmds) == 2 and ("-loop" not in ffmpeg_cmds[0]) and ares["video_tokens_used"] == 0 and ares["mode"] == "animatic_preview")
    check("compose_animatic_mp4 以 audio_driven=True 透传避免二次掐头去尾",
          len(captured_ep_clips) == 2 and all(c.get("audio_driven") is True and c.get("use_native_audio") is False for c in captured_ep_clips))


def test_api_v3_endpoints():
    print("[4/5] FastAPI V3.0 接口端到端校验（立项/档位切换/Gate1试音/Gate2动态漫/auto-produce）")
    from fastapi.testclient import TestClient
    import apps.api.main as api_main
    from film.suppliers import adapters as sup_adapters

    client = TestClient(api_main.app)
    r_login = client.post("/api/auth/login", json={"username": "admin", "password": "test-password"})
    H = {"Authorization": "Bearer " + r_login.json()["token"]}

    # 1) /api/formats 暴露 quality_tiers
    rf = client.get("/api/formats", headers=H)
    check("GET /api/formats 返回 200 并包含 4 档 quality_tiers（默认 commercial_hybrid）",
          rf.status_code == 200 and len(rf.json().get("quality_tiers") or []) == 4
          and rf.json().get("default_quality_tier") == "commercial_hybrid")

    # 2) 新建项目默认落库 commercial_hybrid
    rp = client.post("/api/dramas", headers=H, json={
        "title": "V3分层流水线测试剧",
        "logline": "检验默认商业混动、3秒试音与零视频费动态漫预演全链路。",
        "platform": "红果漫剧",
        "rating": "12+",
        "genre": "治愈",
        "episodes": 1,
        "episode_seconds": 90,
    })
    check("POST /api/dramas 默认画质流水线为 commercial_hybrid",
          rp.status_code == 200 and rp.json().get("quality_tier") == "commercial_hybrid"
          and (rp.json().get("source_meta") or {}).get("quality_tier") == "commercial_hybrid", rp.text[:200])
    pid = rp.json()["id"]

    # 3) PUT /quality-tier 切换与非法拦截
    r_sw = client.put("/api/dramas/%d/quality-tier" % pid, headers=H, json={"quality_tier": "standard_draft"})
    check("PUT /quality-tier 切换为 standard_draft 成功",
          r_sw.status_code == 200 and r_sw.json().get("quality_tier") == "standard_draft")
    r_bad = client.put("/api/dramas/%d/quality-tier" % pid, headers=H, json={"quality_tier": "ultra_8k_fake"})
    check("PUT /quality-tier 拒绝非法档位返回 422", r_bad.status_code == 422)
    client.put("/api/dramas/%d/quality-tier" % pid, headers=H, json={"quality_tier": "hd_flagship"})

    # 4) 初始化剧集结构与角色/分镜
    rr = client.post("/api/dramas/%d/run" % pid, headers=H, json={})
    check("POST /run 生成角色与分镜成功", rr.status_code == 200)

    # 5) Gate 1 角色 3 秒试音卡
    chars = client.get("/api/dramas/%d/characters" % pid, headers=H).json()
    check("获取角色列表非空", len(chars) >= 1)
    cid = chars[0]["id"]
    rvs = client.post("/api/dramas/%d/characters/%d/voice-sample" % (pid, cid), headers=H, json={"voice_key": "longtong"})
    check("POST /characters/{cid}/voice-sample 生成 3s 试音样本成功",
          rvs.status_code == 200 and rvs.json().get("voice_key") == "longtong"
          and bool(rvs.json().get("voice_sample_url")), rvs.text[:200])
    chars2 = client.get("/api/dramas/%d/characters" % pid, headers=H).json()
    c0_after = next((c for c in chars2 if c["id"] == cid), {})
    check("GET /characters 持久化返回 voice_sample_url 与 voice_sample_text",
          bool(c0_after.get("voice_sample_url")) and bool(c0_after.get("voice_sample_text")))

    # 6) Gate 2 零视频费 Animatic dry_run 计划（0 视频模型调用）
    ranim = client.post("/api/dramas/%d/episodes/1/animatic" % pid, headers=H, json={"dry_run": True, "ensure_voices": False})
    check("POST /episodes/1/animatic (dry_run) 返回零视频费动态漫规划",
          ranim.status_code == 200 and ranim.json().get("video_tokens_used") == 0
          and (ranim.json().get("clips") or 0) >= 1
          and len(ranim.json().get("plan_clips") or []) >= 1, ranim.text[:200])

    # 7) 进度接口暴露 quality_tier 与 quality_tier_info
    rprog = client.get("/api/dramas/%d/episodes/1/progress" % pid, headers=H)
    check("GET /episodes/1/progress 返回 quality_tier=hd_flagship",
          rprog.status_code == 200 and rprog.json().get("quality_tier") == "hd_flagship")

    # 8) _submit_image_with_fallback 在旗舰 Seedream 402 时秒降级主方案
    class _FailFlagship:
        def submit(self, payload):
            raise sup_adapters.ProviderError("Seedream 402", retryable=False, status_code=402)

    class _OkPrimary:
        def submit(self, payload):
            return {"url": "https://dashscope.test/wan27_ok.png", "urls": ["https://dashscope.test/wan27_ok.png"]}

    with mock.patch("film.suppliers.adapter.make_adapter", return_value=_OkPrimary()):
        sub_ok, used_cfg, fb_msg = api_main._submit_image_with_fallback(
            _FailFlagship(),
            {"model": "doubao-seedream-5-0", "api_key": "k1", "api_url": "https://ark.cn-beijing.volces.com/api/v3"},
            {"model": "wan2.7-image-pro", "api_key": "k2", "api_url": "https://dashscope.aliyuncs.com/api/v1"},
            {"prompt": "test"},
        )
    check("旗舰生图 402 时自动降级至主方案 wan2.7-image-pro",
          sub_ok.get("url") == "https://dashscope.test/wan27_ok.png"
          and used_cfg.get("model") == "wan2.7-image-pro" and "降级主方案" in fb_msg)

    # 9) auto-produce 持久化透传 quality_tier 与 pause_after_animatic（mock 外部队列防后台线程跑真实网络）
    with mock.patch.object(api_main, "_use_external_worker_queue", return_value=True):
        rap = client.post("/api/dramas/%d/episodes/1/auto-produce" % pid, headers=H, json={
            "quality_tier": "animatic_preview",
            "pause_after_animatic": True,
        })
    check("POST /auto-produce 透传 quality_tier 与 pause_after_animatic",
          rap.status_code == 200 and (rap.json().get("state") or {}).get("quality_tier") == "animatic_preview"
          and (rap.json().get("state") or {}).get("pause_after_animatic") is True, rap.text[:200])
    # 取消测试入队任务保持库干净
    client.post("/api/dramas/%d/episodes/1/auto-produce/cancel" % pid, headers=H)


def test_force_primary_routing():
    print("[5/5] standard_draft 强制单主视频路由隔离校验")
    import apps.api.main as api_main
    from types import SimpleNamespace

    fake_sh = SimpleNamespace(
        project_id=999999, shot_no=3, size="MS", move="推",
        characters=["林小天"], dialogue="", prompt="大鲤鱼猛然跃出水面炸开水花",
        continuity={"is_kinetic": True},
    )
    fake_default = {"model": "wan3.0-video", "api_key": "k", "api_url": "https://dashscope.aliyuncs.com/api/v1", "profile_id": 2, "profile_name": "百炼主方案"}
    with mock.patch.object(api_main, "_project_model_config", return_value={"video": fake_default}):
        r_force = api_main._resolve_shot_video_cfg(fake_sh, force_primary=True)
    check("force_primary=True 在强动势镜强制走主方案不消耗高价专精额度",
          r_force.get("routed") is False and r_force.get("video_cfg", {}).get("model") == "wan3.0-video", r_force)


def main():
    test_pipeline_tiers()
    test_seedream_image_adapter()
    test_animatic_composer()
    test_api_v3_endpoints()
    test_force_primary_routing()
    finally_rm = _tmp_db.name
    try:
        os.unlink(finally_rm)
    except OSError:
        pass
    print("\nV3 Pipelines Verification: %d passed, %d failed" % (PASSED, FAILED))
    sys.exit(0 if FAILED == 0 else 1)


if __name__ == "__main__":
    main()
