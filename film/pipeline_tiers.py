"""V3.0 分级画质流水线规格（Quality-Tier Pipelines）与成本估算器。

核心理念：
- 不同预算与制作阶段匹配不同的模型编队、抽卡数、分辨率与门禁深度；
- 默认启用 `hd_flagship`（高清顶流流水线）：1080P 全高清母版 + 旗舰生图优先（Seedream 5.0，缺额自动降级百炼）
  + 关键帧 2 抽 1 VLM 审美择优 + 黄金三模型视频混编（Seedance 2.5 / Kling 4.0 / Wan 3.0）+ 全量 10 项门禁与 R3/R5 自愈；
- 提供 `standard_draft`（标准省钱流水线，720P + 百炼单主方案，省 60–70% 额度）与
  `animatic_preview`（零视频费动态漫预演，1080P 精修关键帧 + 真实配音 + 电影微动推拉 + 字级字幕，省 95% 额度）。
"""
from typing import Any, Dict, List, Optional

DEFAULT_QUALITY_TIER = "hd_flagship"

QUALITY_TIERS: List[Dict[str, Any]] = [
    {
        "id": "hd_flagship",
        "label": "高清顶流流水线（默认）",
        "badge": "默认 · 顶流画质",
        "tagline": "1080P 全高清 + Seedream 5.0/2抽1选美 + 三模型混编 + 全量自愈门禁",
        "cost_range_zh": "约 ¥150–350 / 集（高 Token 消耗）",
        "cost_level": "high",
        "description": (
            "对标番茄/红果 S 级商业漫剧：1080P Lanczos 锐化 crf 17 母版，优先调用火山 Seedream 5.0 旗舰生图"
            "（缺额自动降级百炼 Wan 2.7）并启用关键帧 2 抽 1 VLM 择优，视频阶段启用 Kling 4.0 + Seedance 2.5 + Wan 3.0 黄金三模型混编与 R3/R5 闭环自愈。"
        ),
        "spec": {
            "prefer_flagship_image": True,
            "keyframe_best_of_n": 2,
            "use_multi_model_video": True,
            "skip_video_generation": False,
            "resolution_tier": "1080p",
            "crf": 17,
            "preset": "medium",
            "unsharp": True,
            "run_vlm_qc": True,
            "enable_r3_r5_heal": True,
            "default_gates": ["gate1_assets", "gate2_animatic"],
            "est_cny_per_shot": 10.5,
        },
    },
    {
        "id": "standard_draft",
        "label": "标准省钱流水线",
        "badge": "省 65% 额度",
        "tagline": "720P 极速成片 + 百炼 Wan 3.0 单主方案 + 0 费用核心技术门禁",
        "cost_range_zh": "约 ¥50–100 / 集（经济试跑）",
        "cost_level": "medium",
        "description": (
            "适合低成本快速验证题材、节奏与剧情转化：关键帧 1 抽 1 直出，视频全部走百炼 Wan 3.0 单主方案"
            "（不消耗火山/可灵高价额度），保留 R1/R2/R4/R5 与 M1/M3 零费用核心门禁，大幅降低 Token 开销。"
        ),
        "spec": {
            "prefer_flagship_image": False,
            "keyframe_best_of_n": 1,
            "use_multi_model_video": False,
            "skip_video_generation": False,
            "resolution_tier": "720p",
            "crf": 20,
            "preset": "veryfast",
            "unsharp": False,
            "run_vlm_qc": False,
            "enable_r3_r5_heal": False,
            "default_gates": ["gate1_assets"],
            "est_cny_per_shot": 3.8,
        },
    },
    {
        "id": "animatic_preview",
        "label": "零视频费动态漫预演",
        "badge": "0 视频 Token · ¥10/集",
        "tagline": "1080P 精修关键帧 + 真实情感配音 + 电影推拉微动 + 字级字幕",
        "cost_range_zh": "约 ¥5–12 / 集（省 95% 额度）",
        "cost_level": "low",
        "description": (
            "皮克斯 Story Reel / 番茄轻漫剧同款：不调用任何昂贵视频大模型，直接用 1080P 精修关键帧 + 平滑推拉运镜"
            "（Ken Burns）+ 真实角色 TTS 情感配音 + 字级 ASR 同步字幕 + 4 轨混音，2 分钟输出可完整播放的有声动态漫成片。"
        ),
        "spec": {
            "prefer_flagship_image": True,
            "keyframe_best_of_n": 1,
            "use_multi_model_video": False,
            "skip_video_generation": True,
            "resolution_tier": "1080p",
            "crf": 18,
            "preset": "medium",
            "unsharp": True,
            "run_vlm_qc": False,
            "enable_r3_r5_heal": False,
            "default_gates": ["gate1_assets"],
            "est_cny_per_shot": 0.45,
        },
    },
]

_TIER_BY_ID = {t["id"]: t for t in QUALITY_TIERS}


def normalize_quality_tier(tier_id: Optional[str] = "") -> str:
    """归一化画质流水线 ID，非法或空值默认返回 hd_flagship（高清顶流流水线）。"""
    tid = str(tier_id or "").strip().lower()
    return tid if tid in _TIER_BY_ID else DEFAULT_QUALITY_TIER


def get_quality_tier(tier_id: Optional[str] = "") -> Dict[str, Any]:
    """返回完整的画质流水线配置字典（含 spec）。"""
    return dict(_TIER_BY_ID[normalize_quality_tier(tier_id)])


def resolve_render_dimensions(raw_aspect: str, tier_id: Optional[str] = "") -> Dict[str, Any]:
    """按画幅与画质流水线档位返回最终合成宽高、CRF、preset 与锐化开关。"""
    tier = get_quality_tier(tier_id)
    spec = tier["spec"]
    a = str(raw_aspect or "9:16")
    is_vert = "9:16" in a
    is_scope = ("2.39" in a) or ("21:9" in a)
    is_720 = spec.get("resolution_tier") == "720p"
    if is_vert:
        w, h = (720, 1280) if is_720 else (1080, 1920)
    elif is_scope:
        w, h = (1280, 536) if is_720 else (1920, 804)
    else:
        w, h = (1280, 720) if is_720 else (1920, 1080)
    return {
        "tier_id": tier["id"],
        "target_w": w,
        "target_h": h,
        "crf": int(spec.get("crf") or 17),
        "preset": str(spec.get("preset") or "medium"),
        "unsharp": bool(spec.get("unsharp", True)),
    }


def estimate_episode_cost(shot_count: int, tier_id: Optional[str] = "") -> Dict[str, Any]:
    """基于镜头数与画质流水线档位估算单集成本与模型分工摘要。"""
    tier = get_quality_tier(tier_id)
    n = max(1, int(shot_count or 18))
    unit = float(tier["spec"].get("est_cny_per_shot") or 10.5)
    est = round(n * unit, 1)
    return {
        "tier_id": tier["id"],
        "label": tier["label"],
        "shots": n,
        "estimated_cny": est,
        "cost_range_zh": tier["cost_range_zh"],
        "cost_level": tier["cost_level"],
    }


def public_quality_tiers() -> List[Dict[str, Any]]:
    """供 /api/formats 与前端展示的完整三档画质流水线元数据。"""
    return [
        {
            "id": t["id"],
            "label": t["label"],
            "badge": t["badge"],
            "tagline": t["tagline"],
            "cost_range_zh": t["cost_range_zh"],
            "cost_level": t["cost_level"],
            "description": t["description"],
            "is_default": (t["id"] == DEFAULT_QUALITY_TIER),
            "spec": dict(t["spec"]),
        }
        for t in QUALITY_TIERS
    ]
