#!/usr/bin/env python3
"""M17 供应商契约层 · 独立复测（能力矩阵/路由/降级/许可 + 变异样本）。"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from film.suppliers import license, matrix, route

_total = [0]
_failed = []


def check(name, cond):
    _total[0] += 1
    if not cond:
        _failed.append(name)


# ---------------- 能力矩阵 ----------------
m = matrix.make_model("m1", "video", {"reference_image": True, "first_last_frame": True,
                                       "multi_shot": False, "native_audio": False})
check("支持参考图", matrix.supports(m, "reference_image") is True)
check("不支持多镜头", matrix.supports(m, "multi_shot") is False)
check("能力校验通过", matrix.validate_task(m, ["reference_image", "first_last_frame"]) == [])
check("能力校验失败", matrix.validate_task(m, ["multi_shot"]) != [])
check("能力缺失不得默认支持", matrix.supports(m, "camera_control") is False)

# ---------------- 路由 ----------------
check("hero 用高质量", route.route_model("hero", "premium", "economy") == "premium")
check("对白正脸用高质量", route.route_model("dialogue_closeup", "premium", "economy") == "premium")
check("氛围镜用经济", route.route_model("ambient", "premium", "economy") == "economy")
check("过场镜用经济", route.route_model("transition", "premium", "economy") == "economy")

# ---------------- 降级链 ----------------
check("premium→standard", route.degrade_tier("premium") == "standard")
check("standard→economy", route.degrade_tier("standard") == "economy")
check("economy→None", route.degrade_tier("economy") is None)

# ---------------- 许可风险 ----------------
check("ComfyUI 不得内置", license.validate_bundle("ComfyUI") != [])
check("HunyuanVideo 不得内置", license.validate_bundle("HunyuanVideo") != [])
check("普通组件可内置", license.validate_bundle("Wan") == [])
check("InsightFace 商用违规", license.validate_insightface("InsightFace", True) != [])
check("InsightFace 非商用合规", license.validate_insightface("InsightFace", False) == [])
check("普通模型商用合规", license.validate_insightface("Wan", True) == [])

# ---------------- 模型配置 + 适配层 ----------------
from film.suppliers import adapter, config as sup_config

cfg = sup_config.load_from_env()
check("6 个模型 kind", set(cfg.keys()) == set(sup_config.MODEL_KINDS))
check("无凭据时无可用 kind", sup_config.available_kinds(cfg) == [])

full_cfg = {k: {"model": "%s_model" % k, "api_key": "key", "api_url": ""} for k in sup_config.MODEL_KINDS}
check("完整配置校验通过", sup_config.validate_config(full_cfg) == [])
check("完整配置 6 个可用", len(sup_config.available_kinds(full_cfg)) == 6)

partial = dict(full_cfg)
partial["video"] = {"model": "m", "api_key": "", "api_url": ""}
check("配置不完整违规", sup_config.validate_config(partial) != [])

p = adapter.make_adapter("video", {"model": "", "api_key": ""})
check("未配置走 Mock", isinstance(p, adapter.MockProvider))
sub = p.submit({"fingerprint": "fp", "prompt": "hello"})
check("Mock submit 返回 task_id", sub["task_id"].startswith("mock:"))
q = p.query(sub["task_id"])
check("Mock query done", q["status"] == "done")
d = p.download(q)
check("Mock download 标 EL-16", "MOCK" in d["source"])

# 供应商预设
check("预设含 6 类", set(sup_config.PRESETS.keys()) == set(sup_config.MODEL_KINDS))
check("文本预设含 dashscope", any("dashscope" in p["api_url"] for p in sup_config.PRESETS["text"]))
check("视频预设含可灵", any("kling" in p["api_url"] for p in sup_config.PRESETS["video"]))
check("每个预设含 vendor/model/api_url", all(
    all(k in p for k in ("vendor", "model", "api_url"))
    for ps in sup_config.PRESETS.values() for p in ps))

# 极简 3 模型分层 + 一键套餐
check("核心 3 类为 text/image/video", set(sup_config.CORE_KINDS) == {"text", "image", "video"})
check("进阶可选 3 类为 tts/music/lipsync", set(sup_config.OPTIONAL_KINDS) == {"tts", "music", "lipsync"})
check("核心 3 类齐备即 core_ready", sup_config.core_ready({
    k: {"model": "m_" + k, "api_key": "k"} for k in sup_config.CORE_KINDS}) is True)
check("缺 video 则 core_ready 为 False", sup_config.core_ready({
    "text": {"model": "m", "api_key": "k"}, "image": {"model": "m", "api_key": "k"}}) is False)
exp3 = sup_config.expand_starter_bundle("dashscope_onekey", "sk-demo", include_tts=False)
check("一键套餐默认展开核心 3 类", exp3 is not None and set(exp3.keys()) == {"text", "image", "video"})
exp4 = sup_config.expand_starter_bundle("dashscope_onekey", "sk-demo", include_tts=True)
check("一键套餐勾选 TTS 展开 4 类", exp4 is not None and set(exp4.keys()) == {"text", "image", "video", "tts"})
check("未知套餐返回 None", sup_config.expand_starter_bundle("unknown_bundle", "sk-demo") is None)

# 统一配置方案（ModelProfile）：单条 Base URL 双端点派生 + 计费识别 + 校验
check("TokenPlan 自动识别 billing_mode",
      sup_config.detect_billing_mode("sk-sp-demo", "https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1") == "token_plan")
check("按量业务空间自动识别 payg",
      sup_config.detect_billing_mode("sk-ws-demo", "https://llm-xxx.cn-beijing.maas.aliyuncs.com/compatible-mode/v1") == "payg")
check("百炼 TokenPlan 文本派生 compatible-mode",
      sup_config.derive_kind_url("https://token-plan.cn-beijing.maas.aliyuncs.com/apps/anthropic", "text")
      == "https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1")
check("百炼 TokenPlan 视频派生 /api/v1",
      sup_config.derive_kind_url("https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1", "video")
      == "https://token-plan.cn-beijing.maas.aliyuncs.com/api/v1")
check("百炼业务空间图像派生 /api/v1",
      sup_config.derive_kind_url("https://llm-demo.cn-beijing.maas.aliyuncs.com/compatible-mode/v1", "image")
      == "https://llm-demo.cn-beijing.maas.aliyuncs.com/api/v1")
_prof_res = sup_config.resolve_profile_config({
    "id": 1, "name": "百炼 TokenPlan", "billing_mode": "token_plan",
    "base_url": "https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
    "api_key": "sk-sp-xyz",
    "models": {"text": "qwen4-max", "image": "wan2.7-image-pro", "video": "wan3.0-video", "tts": "qwen-audio-3.0-tts-plus"},
})
check("Profile 展开 4 类且双端点正确",
      set(_prof_res.keys()) == {"text", "image", "video", "tts"}
      and _prof_res["text"]["api_url"].endswith("/compatible-mode/v1")
      and _prof_res["video"]["api_url"].endswith("/api/v1")
      and _prof_res["image"]["api_url"].endswith("/api/v1"))
check("Profile 校验：缺名报错", len(sup_config.validate_profile({"name": "", "models": {"text": "qwen4-max"}})) > 0)
check("Profile 校验：非法 URL 报错",
      len(sup_config.validate_profile({"name": "p1", "base_url": "ftp://bad", "models": {"text": "q"}})) > 0)
check("Profile 校验：全空模型报错",
      len(sup_config.validate_profile({"name": "p1", "base_url": "https://a.com", "models": {}})) > 0)
check("Profile 校验：合法配置通过",
      sup_config.validate_profile({"name": "p1", "base_url": "https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
                                   "models": {"text": "qwen4-max", "video": "wan3.0-video"}}) == [])

# 商业顶流视频模型适配器自动分发（Seedance / Kling / Vidu / Veo / DashScope）+ 混编路由
from film.suppliers import adapters as sup_adapters

check("火山方舟自动分发 VolcengineSeedanceProvider",
      isinstance(adapter.make_adapter("video", {
          "model": "doubao-seedance-2-0-pro", "api_key": "k",
          "api_url": "https://ark.cn-beijing.volces.com/api/v3"}), sup_adapters.VolcengineSeedanceProvider))
check("可灵自动分发 KlingVideoProvider",
      isinstance(adapter.make_adapter("video", {
          "model": "kling-v3", "api_key": "ak123:sk456",
          "api_url": "https://api-beijing.klingai.com/v1"}), sup_adapters.KlingVideoProvider))
check("可灵 AK:SK 自动签出三段式 JWT",
      len(sup_adapters._make_kling_jwt("ak123:sk456").split(".")) == 3)
check("生数 Vidu 自动分发 ViduVideoProvider",
      isinstance(adapter.make_adapter("video", {
          "model": "viduq2-pro", "api_key": "vidu-token",
          "api_url": "https://api.vidu.cn/ent/v2"}), sup_adapters.ViduVideoProvider))
check("Google Veo 自动分发 GoogleVeoProvider",
      isinstance(adapter.make_adapter("video", {
          "model": "veo-3.1-generate-001", "api_key": "AIza-demo",
          "api_url": "https://generativelanguage.googleapis.com/v1beta"}), sup_adapters.GoogleVeoProvider))
check("模板含可灵与 Vidu",
      {"volcengine", "kling_official", "vidu_official", "google_gemini"} <= {t["id"] for t in sup_config.PROFILE_TEMPLATES})

check("镜头分类：打斗动作 → action",
      route.classify_shot_tier({"shot_no": 5, "prompt": "两人在雨夜激烈打斗推搡", "characters": ["甲"]})[0] == "action")
check("镜头分类：多人同框 → multi_character",
      route.classify_shot_tier({"shot_no": 6, "prompt": "两人对峙", "characters": ["哈利", "赫敏"]})[0] == "multi_character")
check("镜头分类：开场第1镜 → dialogue_closeup",
      route.classify_shot_tier({"shot_no": 1, "size": "WS", "prompt": "城市俯拍", "characters": []})[0] == "dialogue_closeup")
check("镜头分类：近景台词 → dialogue_closeup",
      route.classify_shot_tier({"shot_no": 8, "size": "CU", "dialogue": "你骗了我！", "characters": ["甲"]})[0] == "dialogue_closeup")
check("镜头分类：常规空镜 → standard",
      route.classify_shot_tier({"shot_no": 9, "size": "WS", "prompt": "夕阳下的街道", "characters": []})[0] == "standard")

_profs_map = {
    10: {"id": 10, "name": "可灵 Kling 3.0", "base_url": "https://api-beijing.klingai.com/v1",
         "api_key": "ak:sk", "models": {"video": "kling-v3"}},
    11: {"id": 11, "name": "空 Key 方案", "base_url": "https://api.vidu.cn/ent/v2",
         "api_key": "", "models": {"video": "viduq2-pro"}},
}
_default_vid = {"model": "wan3.0-video", "api_key": "sk-ws-1", "api_url": "https://dashscope.aliyuncs.com/api/v1", "profile_name": "百炼"}
_pol_on = {"enabled": True, "tier_profiles": {"action": 10, "multi_character": 11}, "tier_takes": {"action": 2}}
_r_act = route.resolve_video_route({"shot_no": 4, "prompt": "激烈追逐打斗"}, _default_vid, _pol_on, _profs_map)
check("混编路由：动作镜命中可灵且抽卡2次",
      _r_act["routed"] is True and _r_act["video_cfg"]["model"] == "kling-v3" and _r_act["takes"] == 2)
_r_fb = route.resolve_video_route({"shot_no": 5, "characters": ["甲", "乙"]}, _default_vid, _pol_on, _profs_map)
check("混编路由：绑定方案缺 Key 自动降级主方案",
      _r_fb["routed"] is False and _r_fb["fallback"] is True and _r_fb["video_cfg"]["model"] == "wan3.0-video")

# ---------------- 汇总 ----------------
total = _total[0]
passed = total - len(_failed)
print(json.dumps({"module": "M17-suppliers-contract", "total": total, "pass": passed, "fail": len(_failed)}, ensure_ascii=False))
if _failed:
    for f in _failed:
        print("  - %s" % f, file=sys.stderr)
    sys.exit(1)
print("PASS", total)
sys.exit(0)
