"""模型方言编译器与统一 Anti-Slop 清洗层（O5 / M17-T13）。

第一性原理：
1. 纯函数、字节级确定性、版本化（DIALECT_VERSION），严禁调用任何付费 LLM/网络服务；
2. 厂商方言收口在单一模块：消灭散落在 acting.py / adapters.py / shots.py 的硬编码标记，
   并在跨厂商降级时从无方言 IR 重新编译，彻底杜绝 Kling `@image_1` 泄漏进 Seedance
   或 Wan `Audio 1` 泄漏进 Kling 等串味事故；
3. 统一 Anti-Slop 词表：合并剧本/围读/演戏三处分散去 AI 腔词表，并补齐视觉与演技空话黑名单，
   同时把弱 CFG 模型（Gemini / Seedance）的正向提示词里的内部工程标签与“严禁…”负面句转译为正向摄影描述，
   防止“粉红大象”反噬；
4. 安全不变量守恒：编译与超长截断之后强制再次过 IP 脱敏（safety.scrub_ip_names）并守住画风锁与无字幕底线。
"""
import copy
import re
from typing import Any, Dict, List, Optional, Tuple

from film import safety as safety_mod

DIALECT_VERSION = "1.0.0"

# ---------- 统一 Anti-Slop 词表（单一事实来源 SSOT） ----------

# 1) 对白/剧本去 AI 播音腔与慢开场词表（供 retention.py / table_read.py / acting.py 共用）
DIALOGUE_AI_SLOP: Tuple[str, ...] = (
    "众所周知", "其实我一直", "总而言之", "作为一名", "你要明白",
    "不仅如此", "命运的齿轮", "综上所述", "由此可见",
)

SLOW_OPENING_SLOP: Tuple[str, ...] = (
    "很久以前", "从前有", "清晨的阳光洒在", "阳光洒在", "这一天风和日丽",
    "介绍一下", "平时总是", "安静的早晨", "宁静的午后",
)

# 2) 视觉/演技空话黑名单（零摄影信息量、挤压模型注意力的塑料套话）
VISUAL_ACTING_SLOP: Tuple[str, ...] = (
    "trending on artstation",
    "award-winning",
    "award winning",
    "masterpiece",
    "best quality",
    "ultra detailed",
    "ultra-detailed",
    "hyperrealistic",
    "hyper-realistic",
    "8k uhd",
    "4k uhd",
    "8k超清",
    "8K超清",
    "8k",
    "8K",
    "情绪饱满递进",
    "情绪饱满地",
    "情绪饱满",
    "压迫感拉满",
    "氛围感拉满",
    "张力拉满",
    "质感拉满",
    "电影感平滑运镜",
    "电影级史诗感",
    "极致大片感",
    "大师级光影",
    "史诗感",
    "眼神复杂",
)

# 3) 与全剧画风母锁冲突的越界词（按画风桶清洗，防 Q2 冲突）
_NON_PHOTOREAL_LOCKS = (
    "guoman_3d", "pixar_cute_3d", "guoman_handsome_3d",
    "anime_2d", "anime", "comic", "3d", "pixar", "cel", "stylized",
)
_PHOTOREAL_CONFLICT_SLOP: Tuple[str, ...] = (
    "photorealistic",
    "photo-realistic",
    "raw photo",
    "dslr photo",
    "real life photography",
    "真人实拍",
    "实拍照片",
)
_STYLIZED_CONFLICT_SLOP: Tuple[str, ...] = (
    "anime style",
    "2d cel shading",
    "cartoon style",
    "二次元动漫",
    "卡通手绘",
)

# 4) 跨厂商方言残留清理正则（编译目标厂商前先洗净上游方言脏标记）
_KLING_TAG_RE = re.compile(r"保持\s*@frame_1\s*首帧构图与(?:\s*@image_\d+)+\s*主体道具一致[，,、\s]*")
_KLING_TOKEN_RE = re.compile(r"@(?:frame_1|frame_end|image_\d+)\b")
_WAN_AUDIO_RE = re.compile(r"跟随音频1（Audio 1）|跟随音频1|（Audio 1）|\(Audio 1\)|Audio 1")
_WAN_FIG_LOCK_RE = re.compile(r"保持图1人物外貌服装与场景光影不变[，,、\s]*")
_INTERNAL_LOCK_BRACKET_RE = re.compile(
    r"【(?:多图参考强锁定|2\.5D\s*动态漫藏嘴构图锁|单图首帧锁|跨镜动作衔接|道具锁定|画风锁定)[^】]*】"
)

# 5) 弱 CFG 模型正向替代映射（避免“粉红大象”反噬：把正提示词中的“严禁X”转为正向摄影语法）
_PINK_ELEPHANT_POSITIVE_MAP: Tuple[Tuple[str, str], ...] = (
    ("严禁在画面中生成任何中英文字幕或水印", "纯净无文字无边框画面"),
    ("严禁画面中出现任何文字、字幕、水印、logo", "纯净无文字无边框画面"),
    ("严禁露出脚部地面", "肩上至胸口中近景构图"),
    ("严禁人物闭嘴发呆", "说话人唇部随台词自然张合且面部微表情鲜活"),
    ("绝不张嘴抢口型", "静默倾听、双唇自然轻闭"),
    ("全程严格闭嘴静听", "静默倾听、双唇自然轻闭"),
    ("严禁镜内切镜", "一镜到底连贯拍摄"),
    ("严禁切镜", "一镜到底连贯拍摄"),
)

# 6) 封闭运镜枚举 → 精准英文摄影动词表（纯表驱动，零 LLM 调用）
_MOVE_EN_MAP: Dict[str, str] = {
    "固定": "Locked-off static tripod shot, steady framing",
    "推": "Slow smooth dolly-in toward subject",
    "拉": "Controlled smooth dolly-out revealing space",
    "摇": "Steady horizontal pan following sightline",
    "移": "Smooth lateral tracking shot keeping subject sharp",
    "跟": "Measured follow-camera tracking actor movement",
    "升": "Controlled vertical crane-up",
    "降": "Controlled vertical crane-down",
    "环绕": "Subtle controlled arc camera movement",
}

_SIZE_EN_MAP: Dict[str, str] = {
    "ECU": "Extreme close-up",
    "CU": "Close-up",
    "MCU": "Medium close-up",
    "MS": "Medium shot",
    "MLS": "Medium long shot",
    "WS": "Wide establishing shot",
    "LS": "Long shot",
    "OTS": "Over-the-shoulder shot",
}


def detect_image_vendor(cfg_or_model: Any) -> str:
    """识别生图厂商方言族：gemini / seedream / wan_image / qwen_image / kling_image / generic。"""
    if isinstance(cfg_or_model, dict):
        u = str(cfg_or_model.get("api_url") or cfg_or_model.get("base_url") or "").lower()
        m = str(cfg_or_model.get("model") or "").lower()
    else:
        u = ""
        m = str(cfg_or_model or "").lower()
    if "generativelanguage.googleapis.com" in u or "gemini" in m or "imagen" in m:
        return "gemini"
    if "volces.com" in u or "volcengine" in u or "seedream" in m or "doubao-seedream" in m:
        return "seedream"
    if "kling" in u or "kling" in m:
        return "kling_image"
    if "qwen-image" in m:
        return "qwen_image"
    if "dashscope" in u or "wan" in m:
        return "wan_image"
    return "generic"


def normalize_video_vendor(vendor_or_cfg: Any) -> str:
    """将厂商名或配置字典归一化为方言族：wan3 / kling4 / kling3 / seedance / vidu / veo / generic。"""
    if isinstance(vendor_or_cfg, dict):
        u = str(vendor_or_cfg.get("api_url") or vendor_or_cfg.get("base_url") or "").lower()
        m = str(vendor_or_cfg.get("model") or "").lower()
        raw = ""
    else:
        raw = str(vendor_or_cfg or "").strip().lower()
        u = raw
        m = raw
    if raw in ("wan3", "wan", "dashscope"):
        return "wan3"
    if raw in ("kling4", "kling-4", "kling-4.0"):
        return "kling4"
    if raw in ("kling3", "kling-3", "kling-v3"):
        return "kling3"
    if raw == "kling":
        return "kling4"
    if raw in ("seedance", "seedance2", "seedance2.5", "doubao"):
        return "seedance"
    if raw in ("vidu", "viduq2"):
        return "vidu"
    if raw in ("veo", "veo3", "google"):
        return "veo"
    if "kling" in u or "kling" in m:
        return "kling4" if ("kling-4" in m or "kling-v4" in m or "kling-video-v4" in m) else "kling3"
    if "volces.com" in u or "volcengine" in u or "seedance" in m:
        return "seedance"
    if "vidu" in u or "shengshu" in u or "vidu" in m:
        return "vidu"
    if "generativelanguage.googleapis.com" in u or "veo" in m:
        return "veo"
    if "dashscope" in u or "wan" in m or "happyhorse" in m:
        return "wan3"
    return "generic"


def _cleanup_punctuation(text: str) -> str:
    s = re.sub(r"[，,、]{2,}", "，", str(text or ""))
    s = re.sub(r"[。]{2,}", "。", s)
    s = re.sub(r"\s{2,}", " ", s)
    s = re.sub(r"[，,、]\s*。", "。", s)
    s = re.sub(r"。\s*[，,、]", "。", s)
    return s.strip(" ，,、；;")


def strip_visual_slop(
    text: str,
    style_lock: str = "",
    preserve_user_override: bool = False,
) -> Tuple[str, List[str]]:
    """确定性剔除空洞 AI Slop 词与跨画风冲突词，返回 (清洗后文本, 被剥离词列表)。

    当 preserve_user_override=True 时，仅做跨画风硬冲突清洗，尊重创作者手动微调词汇。
    """
    s = str(text or "")
    stripped: List[str] = []

    if not preserve_user_override:
        for tok in VISUAL_ACTING_SLOP:
            # 英文词使用边界匹配，避免误伤单词内部子串
            if re.match(r"^[A-Za-z0-9\- ]+$", tok):
                pat = re.compile(r"(?<![A-Za-z0-9])" + re.escape(tok) + r"(?![A-Za-z0-9])", re.IGNORECASE)
            else:
                pat = re.compile(re.escape(tok))
            if pat.search(s):
                s = pat.sub("", s)
                stripped.append(tok)

    sl = str(style_lock or "").strip().lower()
    if sl:
        is_stylized = any(k in sl for k in _NON_PHOTOREAL_LOCKS)
        conflict_list = _PHOTOREAL_CONFLICT_SLOP if is_stylized else _STYLIZED_CONFLICT_SLOP
        for tok in conflict_list:
            if re.match(r"^[A-Za-z0-9\- ]+$", tok):
                pat = re.compile(r"(?<![A-Za-z0-9])" + re.escape(tok) + r"(?![A-Za-z0-9])", re.IGNORECASE)
            else:
                pat = re.compile(re.escape(tok))
            if pat.search(s):
                s = pat.sub("", s)
                stripped.append(tok)

    return _cleanup_punctuation(s), stripped


def _strip_cross_vendor_markers(text: str, keep_kling: bool = False, keep_wan_audio: bool = False) -> str:
    s = str(text or "")
    if not keep_kling:
        s = _KLING_TAG_RE.sub("", s)
        s = _KLING_TOKEN_RE.sub("", s)
    if not keep_wan_audio:
        s = _WAN_AUDIO_RE.sub("", s)
        s = _WAN_FIG_LOCK_RE.sub("", s)
    return _cleanup_punctuation(s)


def _rewrite_pink_elephants_positive(text: str) -> str:
    """将内部【...锁】工程标签与“严禁X”句式转为正向摄影描述，防弱 CFG 模型反向生成。"""
    s = _INTERNAL_LOCK_BRACKET_RE.sub("", str(text or ""))
    for neg_phrase, pos_phrase in _PINK_ELEPHANT_POSITIVE_MAP:
        if neg_phrase in s:
            s = s.replace(neg_phrase, pos_phrase)
    return _cleanup_punctuation(s)


def _truncate_preserving_guards(text: str, max_chars: int, guards: List[str]) -> str:
    """安全拼接与截断：无论长短均确保关键护栏在场，超长时优先裁正文、绝不裁丢安全护栏。"""
    s = _cleanup_punctuation(text)
    valid_guards = [g.strip("。 ，,") for g in guards if g and g.strip("。 ，,")]
    missing = [g for g in valid_guards if g not in s]
    if missing:
        s = _cleanup_punctuation((s + "。" + "。".join(missing)) if s else "。".join(missing))
    if max_chars <= 0 or len(s) <= max_chars:
        return s
    # 超长时先剥离末尾护栏再按预算裁正文，最后重新拼回全部护栏
    body = s
    for g in valid_guards:
        if g in body:
            body = body.replace(g, "")
    body = _cleanup_punctuation(body)
    tail = "。".join(valid_guards)
    if tail:
        budget = max(40, max_chars - len(tail) - 2)
        return _cleanup_punctuation(body[:budget].rstrip("，,、 ")) + "。" + tail + "。"
    return body[:max_chars].rstrip("，,、 ")


def compile_image_dialect(
    prompt: str,
    vendor: Any,
    *,
    style_lock: str = "",
    negative_prompt: str = "",
    ref_count: int = 0,
    is_animatic: bool = False,
    user_override: bool = False,
    max_chars: int = 680,
) -> Dict[str, Any]:
    """将生图提示词编译为指定生图厂商的最佳确定性方言。"""
    vnd = detect_image_vendor(vendor) if not isinstance(vendor, str) or vendor not in (
        "gemini", "seedream", "wan_image", "qwen_image", "kling_image", "generic"
    ) else vendor

    cleaned, stripped = strip_visual_slop(
        prompt, style_lock=style_lock, preserve_user_override=user_override
    )
    cleaned = _strip_cross_vendor_markers(cleaned, keep_kling=False, keep_wan_audio=False)

    neg = str(negative_prompt or "").strip()
    guards: List[str] = []

    if vnd == "gemini":
        # Gemini 弱 CFG：剥离内部工程标签，正提示词全面正向摄影化，避免粉红大象
        cleaned = _rewrite_pink_elephants_positive(cleaned)
        if is_animatic:
            guards.append("人物双唇自然轻闭、微表情克制清晰")
        guards.append("纯净无边框无文字电影单帧画面")
        neg_out = neg[:260]
    elif vnd == "seedream":
        cleaned = _rewrite_pink_elephants_positive(cleaned)
        guards.append("空间景深清晰、光色统一、纯净无文字单帧")
        neg_out = neg[:320]
    elif vnd in ("wan_image", "qwen_image"):
        guards.append("纯净无文字画面")
        neg_out = neg[:400]
    else:
        guards.append("纯净无文字画面")
        neg_out = neg[:360]

    # 编译后安全不变量：IP 脱敏 + 护栏守恒截断
    cleaned = safety_mod.scrub_ip_names(cleaned)
    if style_lock and str(style_lock).strip() not in cleaned and not user_override:
        # 不强塞英文 key 破坏画风文本，只确保已有画风描述不被截断
        pass
    final_prompt = _truncate_preserving_guards(cleaned, max_chars=max_chars, guards=guards)
    final_prompt = safety_mod.scrub_ip_names(final_prompt)

    return {
        "prompt": final_prompt,
        "negative_prompt": neg_out,
        "vendor": vnd,
        "dialect_version": DIALECT_VERSION,
        "stripped_slop_tokens": stripped,
        "ref_count": int(ref_count or 0),
    }


def compile_video_dialect(
    prompt: str,
    vendor: Any,
    *,
    negative_prompt: str = "",
    ref_count: int = 0,
    audio_mode: str = "",
    has_audio_url: bool = False,
    has_last_frame: bool = False,
    style_lock: str = "",
    move: str = "",
    size: str = "",
    duration: int = 0,
    user_override: bool = False,
    max_chars: int = 640,
) -> Dict[str, Any]:
    """将视频提示词编译为目标视频厂商（Wan3 / Kling4 / Kling3 / Seedance / Vidu / Veo）最佳确定性方言。"""
    vnd = normalize_video_vendor(vendor)
    keep_wan_audio = (vnd == "wan3" and str(audio_mode or "") == "tts_r2v" and bool(has_audio_url))
    keep_kling = (vnd == "kling4")

    cleaned, stripped = strip_visual_slop(
        prompt, style_lock=style_lock, preserve_user_override=user_override
    )
    cleaned = _strip_cross_vendor_markers(cleaned, keep_kling=keep_kling, keep_wan_audio=keep_wan_audio)
    cleaned = _INTERNAL_LOCK_BRACKET_RE.sub("", cleaned)

    neg = str(negative_prompt or "").strip()
    move_en = _MOVE_EN_MAP.get(str(move or "").strip(), "Steady cinematic camera motion")
    size_en = _SIZE_EN_MAP.get(str(size or "").strip().upper(), "")
    guards: List[str] = []
    extra_hints: Dict[str, Any] = {}

    if vnd == "wan3":
        # Wan 3.0：紧凑中文纯动作语法；仅在 tts_r2v + audio_url 时保留 Audio 1 强绑定
        if keep_wan_audio and "Audio 1" not in cleaned:
            cleaned = "保持图1人物外貌服装与场景光影不变，跟随音频1（Audio 1）精准对口型。" + cleaned
        guards.append("单镜头一镜到底，纯净无文字画面")
        neg_out = neg[:400]
    elif vnd == "kling4":
        # Kling 4.0：剥离 Wan 中文 Audio 1，Omni 模式统一前置一次 @frame_1/@image_N + 精准英文物理运镜
        cleaned = _rewrite_pink_elephants_positive(cleaned)
        if int(ref_count or 0) >= 2 and "@image_1" not in cleaned:
            ref_tags = " ".join("@image_%d" % i for i in range(1, min(8, int(ref_count))))
            cleaned = ("Maintain @frame_1 composition and %s subject consistency. " % ref_tags) + cleaned
        elif int(ref_count or 0) == 1 and "@frame_1" not in cleaned:
            cleaned = "Maintain @frame_1 visual continuity. " + cleaned
        cam_clause = ("%s, %s" % (size_en, move_en)) if size_en else move_en
        guards.append("%s, single continuous shot, clean frameless video without text" % cam_clause)
        neg_out = neg[:400]
    elif vnd == "kling3":
        cleaned = _rewrite_pink_elephants_positive(cleaned)
        cam_clause = ("%s, %s" % (size_en, move_en)) if size_en else move_en
        guards.append("%s, single continuous shot, no on-screen text" % cam_clause)
        neg_out = neg[:400]
    elif vnd == "seedance":
        # Seedance 2.5：剥离 Kling @frame/@image 与 Wan Audio 1，注入紧凑时间节拍 + 单图免 ratio 标记
        cleaned = _rewrite_pink_elephants_positive(cleaned)
        if int(duration or 0) >= 3 and "[0s-" not in cleaned:
            cleaned = ("[0s-%ds] " % int(duration)) + cleaned
        guards.append("单镜头一镜到底，纯净无文字画面")
        neg_out = neg[:320]
        extra_hints["omit_ratio_for_single_frame"] = (int(ref_count or 0) == 1)
    elif vnd in ("veo", "vidu"):
        cleaned = _rewrite_pink_elephants_positive(cleaned)
        cam_clause = ("%s, %s" % (size_en, move_en)) if size_en else move_en
        guards.append("%s, single continuous shot, clean frame without subtitles or watermarks" % cam_clause)
        neg_out = neg[:320]
    else:
        guards.append("单镜头一镜到底，纯净无文字画面")
        neg_out = neg[:360]

    # 编译后强制安全不变量：IP 脱敏 + 护栏保底截断 + 再次确认无跨厂商残留
    cleaned = safety_mod.scrub_ip_names(cleaned)
    final_prompt = _truncate_preserving_guards(cleaned, max_chars=max_chars, guards=guards)
    final_prompt = _strip_cross_vendor_markers(final_prompt, keep_kling=keep_kling, keep_wan_audio=keep_wan_audio)
    final_prompt = safety_mod.scrub_ip_names(final_prompt)

    out: Dict[str, Any] = {
        "prompt": final_prompt,
        "negative_prompt": neg_out,
        "vendor": vnd,
        "dialect_version": DIALECT_VERSION,
        "stripped_slop_tokens": stripped,
    }
    out.update(extra_hints)
    return out


def recompile_video_payload_for_vendor(
    base_payload: Dict[str, Any],
    target_vendor_or_cfg: Any,
    *,
    raw_prompt: Optional[str] = None,
    style_lock: str = "",
    move: str = "",
    size: str = "",
    user_override: bool = False,
) -> Dict[str, Any]:
    """跨厂商提交或降级时，从无方言 IR 重新编译完整视频 payload，彻底消除方言泄漏与参数冲突。"""
    p = copy.deepcopy(dict(base_payload or {}))
    vnd = normalize_video_vendor(target_vendor_or_cfg)
    refs = list(p.get("reference_images") or [])
    src_prompt = str(raw_prompt if raw_prompt is not None else (p.get("prompt") or ""))
    compiled = compile_video_dialect(
        src_prompt,
        vnd,
        negative_prompt=str(p.get("negative_prompt") or ""),
        ref_count=len(refs),
        audio_mode=str(p.get("audio_mode") or ""),
        has_audio_url=bool(p.get("audio_url")),
        has_last_frame=bool(p.get("last_frame_url")),
        style_lock=style_lock,
        move=move,
        size=size,
        duration=int(p.get("duration") or 0),
        user_override=user_override,
    )
    p["prompt"] = compiled["prompt"]
    p["negative_prompt"] = compiled["negative_prompt"]
    p["dialect_vendor"] = compiled["vendor"]
    p["dialect_version"] = compiled["dialect_version"]
    if compiled.get("stripped_slop_tokens"):
        p["stripped_slop_tokens"] = compiled["stripped_slop_tokens"]
    # Seedance 单图/首尾帧禁传 ratio（遵循真机实测约束）
    if vnd == "seedance" and len(refs) == 1:
        p.pop("ratio", None)
    return p
