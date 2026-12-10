"""AADO 单一事实来源定价账本（2026 公开单价标准，统一估算与实耗 CNY 核算）。

解决历史三套割裂定价（pipeline_tiers / cost.confirm / main._STAGE_UNIT_COST_CNY）问题，
为 UsageLog 实时回算 actual_cny 与 RoutingBudgetPolicy.hard_stop 事前硬熔断提供唯一口径。
"""
from typing import Any, Dict

PRICING_CATALOG_VERSION = "2026.12"

# 单位：人民币 CNY
TEXT_PRICE_PER_1M_TOKENS = {
    "gemini-3": (14.0, 42.0),
    "gemini-2.5": (3.0, 12.0),
    "qwen4-max": (12.0, 36.0),
    "qwen-max": (12.0, 36.0),
    "qwen-vl": (6.0, 18.0),
    "qwen-plus": (2.0, 6.0),
    "deepseek": (2.0, 8.0),
    "default": (4.0, 12.0),
}

IMAGE_PRICE_PER_IMAGE = {
    "gemini-3-pro-image": 0.42,
    "gemini-2.5-flash-image": 0.28,
    "seedream": 0.30,
    "wan2.7-image-pro": 0.24,
    "wan2.6": 0.20,
    "flux": 0.22,
    "default": 0.25,
}

VIDEO_PRICE_PER_SEC = {
    "kling-4": 1.35,
    "kling-v3": 1.15,
    "seedance-2-5": 1.40,
    "seedance": 1.20,
    "veo-3": 1.80,
    "wan3.0": 0.72,
    "wan2.6": 0.60,
    "default": 0.80,
}

TTS_PRICE_PER_10K_CHARS = 1.80
LIPSYNC_PRICE_PER_CALL = 1.50
MUSIC_PRICE_PER_CALL = 0.80


def _match_prefix(model: str, table: Dict[str, Any], default_key: str = "default") -> Any:
    m = str(model or "").strip().lower()
    for k, v in table.items():
        if k != default_key and k in m:
            return v
    return table[default_key]


def compute_usage_cny(
    kind: str,
    model: str = "",
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    cached_tokens: int = 0,
    total_tokens: int = 0,
    image_count: int = 0,
    video_seconds: float = 0.0,
    audio_chars: int = 0,
    calls: int = 0,
) -> float:
    """按统一单价表计算单条或聚合用量记录的真实人民币估算费用（actual_cny）。"""
    k = str(kind or "").strip().lower()
    if k == "text":
        in_p, out_p = _match_prefix(model, TEXT_PRICE_PER_1M_TOKENS)
        pt = max(0, int(prompt_tokens or 0))
        ct = max(0, int(completion_tokens or 0))
        cached = min(pt, max(0, int(cached_tokens or 0)))
        if pt == 0 and ct == 0 and int(total_tokens or 0) > 0:
            pt = int(total_tokens)
        bill_in = max(0, pt - cached) + cached * 0.25
        return round((bill_in / 1_000_000.0) * in_p + (ct / 1_000_000.0) * out_p, 4)
    if k == "image":
        unit = float(_match_prefix(model, IMAGE_PRICE_PER_IMAGE))
        n_img = max(0, int(image_count or 0))
        return round(n_img * unit, 4)
    if k == "video":
        unit_s = float(_match_prefix(model, VIDEO_PRICE_PER_SEC))
        sec = max(0.0, float(video_seconds or 0.0))
        return round(sec * unit_s, 4)
    if k == "tts":
        ch = max(0, int(audio_chars or 0))
        return round((ch / 10000.0) * TTS_PRICE_PER_10K_CHARS, 4)
    if k == "lipsync":
        return round(max(0, int(calls or 1)) * LIPSYNC_PRICE_PER_CALL, 4)
    if k == "music":
        return round(max(0, int(calls or 1)) * MUSIC_PRICE_PER_CALL, 4)
    return 0.0


def pricing_catalog() -> Dict[str, Any]:
    return {
        "version": PRICING_CATALOG_VERSION,
        "currency": "CNY",
        "text_per_1m_tokens": dict(TEXT_PRICE_PER_1M_TOKENS),
        "image_per_image": dict(IMAGE_PRICE_PER_IMAGE),
        "video_per_sec": dict(VIDEO_PRICE_PER_SEC),
        "tts_per_10k_chars": TTS_PRICE_PER_10K_CHARS,
        "lipsync_per_call": LIPSYNC_PRICE_PER_CALL,
    }
