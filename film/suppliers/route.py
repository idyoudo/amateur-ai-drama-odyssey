"""按镜头重要性与场景特征混合编队路由与降级（M17.3-F01/F02）。"""
from . import enums

# 商业短剧 4 档混编路由：常规跑量用经济主方案，最关键的 20% 镜头路由给对应专项顶流模型
SHOT_ROUTING_TIERS = (
    {
        "id": "standard",
        "label": "常规跑量镜头（~70–80%）",
        "recommend": "阿里云百炼 Wan 3.0（性价比主力）",
        "desc": "过场镜、空镜、常规叙事中远景；默认走当前生效主方案，控成本。",
    },
    {
        "id": "dialogue_closeup",
        "label": "黄金 3 秒钩子 / 近景情绪对白",
        "recommend": "火山方舟 Seedance 2.5（次选百炼 Wan 3.0）",
        "desc": "第 1–2 镜开场钩子、近景/特写台词飙戏；高讨喜微表情与眼神戏，锁音色模式下无缝衔接 TTS 口型。",
    },
    {
        "id": "action",
        "label": "大动作物理 / 活体爆发",
        "recommend": "可灵 Kling 4.0（向下兼容 3.0）",
        "desc": "跃水甩尾、推搡、追逐、打斗、撞击、跟拍/环绕大运动镜头；需要强物理受力不穿模。",
    },
    {
        "id": "multi_character",
        "label": "多人同框 / 道具强锁",
        "recommend": "火山方舟 Seedance 2.5（支持 10 图多主体锚定）",
        "desc": "2–3 人同框对峙、或角色与核心活体/道具同框；多参考图强锁不换脸、道具比例不飘。",
    },
)

SHOT_ROUTING_TIER_IDS = tuple(t["id"] for t in SHOT_ROUTING_TIERS)

_ACTION_KEYWORDS = (
    "打斗", "奔跑", "追逐", "推搡", "撞击", "爆破", "摔", "冲刺", "逃跑",
    "挥拳", "踢", "格斗", "搏斗", "拔剑", "飞跃", "坠落", "砸", "翻滚",
    "跃出", "破水", "甩尾", "挣扎", "扭动", "水花", "扑腾", "弯成", "猛拉", "活蹦乱跳", "扑向", "冲向",
    "fight", "run", "chase", "push", "crash", "explode", "jump", "punch", "splash", "thrash",
)
_ACTION_MOVES = ("跟", "环绕", "急推", "甩", "跟踪", "追踪")

# 2026 黄金三模型编队（Kling 3.0 + Seedance 2.5 + Wan 3.0）按镜头原型的智能偏好顺序
_TIER_VENDOR_PRIORITY = {
    "action": ("kling", "seedance", "wan3"),
    "multi_character": ("seedance", "kling", "wan3"),
    "dialogue_closeup": ("seedance", "wan3", "kling"),
    "standard": ("wan3", "seedance", "kling"),
}


def detect_video_vendor(video_cfg):
    """根据视频配置的 api_url / model 识别厂商能力族群（kling / seedance / vidu / wan3 / veo / other）。"""
    if not isinstance(video_cfg, dict):
        return "other"
    u = str(video_cfg.get("api_url") or "").strip().lower()
    m = str(video_cfg.get("model") or "").strip().lower()
    if "kling" in u or "kling" in m:
        return "kling"
    if "volces.com" in u or "volcengine" in u or "seedance" in m:
        return "seedance"
    if "vidu" in u or "shengshu" in u or "vidu" in m:
        return "vidu"
    if "wan3" in m or ("aliyuncs" in u and "wan" in m):
        return "wan3"
    if "generativelanguage.googleapis.com" in u or "veo" in m:
        return "veo"
    return "other"


def route_model(importance, premium, economy):
    """关键镜头（hero/对白正脸）用高质量模型；氛围/过场用经济模型（E-18）。"""
    if importance in ("hero", "dialogue_closeup"):
        return premium
    return economy


def degrade_tier(tier):
    """供应商故障/限流时沿降级链切换（premium→standard→economy→None）。"""
    chain = enums.MODEL_TIER_CHAIN
    if tier not in chain:
        return None
    i = chain.index(tier)
    return chain[i + 1] if i + 1 < len(chain) else None


def classify_shot_tier(shot):
    """根据镜头号、角色数、核心道具/活体动势、景别、运镜、台词与提示词，自动判定混编路由档位。

    返回 (tier_id, reason_zh)。判定优先级：
    1) action（大动作物理/打斗/活体爆发镜，如大鱼跃水狂甩）→ 首选 Kling 3.0
    2) multi_character（≥2 角色同框 或 含核心生物/道具多资产锁）→ 首选 Seedance 2.5
    3) dialogue_closeup（第 1–2 镜黄金钩子 或 CU/ECU/MCU 有台词近景飙戏）→ 首选 Seedance 2.5（次选 Wan 3.0）
    4) standard（大场景/常规跑量镜头）→ 首选 Wan 3.0
    """
    if not isinstance(shot, dict):
        return "standard", "常规叙事镜头"
    prompt = str(shot.get("prompt") or "")
    cont = shot.get("continuity") if isinstance(shot.get("continuity"), dict) else {}
    action_text = (prompt + " " + str(cont.get("physical_beat") or "") + " " + str(cont.get("visual_action") or "")).lower()
    move = str(shot.get("move") or "")
    size = str(shot.get("size") or "").upper()
    dialogue = str(shot.get("dialogue") or "").strip()
    audio_mode = str(shot.get("audio_mode") or cont.get("audio_mode") or "").strip().lower()
    is_kinetic_sig = bool(cont.get("is_kinetic")) or any(kw in action_text for kw in _ACTION_KEYWORDS) or any(mv in move for mv in _ACTION_MOVES)
    # R2 声画耦合保护：tts_r2v 模式下，近景/中近景正脸对白镜（口型清晰可见）不派给无 audio_url 的静音物理模型（Kling），
    # 而是把纯静音爆发镜、ECU 道具动作插入镜与中远/全景动作镜专派 Kling 4.0，兼得物理爆发力与 100% 唇形耦合！
    is_talking_closeup_r2v = (audio_mode == "tts_r2v" and bool(dialogue) and size in ("CU", "ECU", "MCU", "OTS"))
    if is_kinetic_sig and not is_talking_closeup_r2v:
        return "action", "含高动量物理/活体爆发动作（推荐 Kling 4.0）"
    chars = [c for c in (shot.get("characters") or []) if str(c or "").strip()]
    matched_props = [p for p in (cont.get("matched_props") or []) if str(p or "").strip()]
    if len(chars) >= 2 or (len(chars) >= 1 and len(matched_props) >= 1):
        return "multi_character", "%d 人+%d 道具多主体强锁（推荐 Seedance 2.5）" % (len(chars), len(matched_props))
    shot_no = int(shot.get("shot_no") or 0)
    if shot_no in (1, 2):
        return "dialogue_closeup", "开场黄金 3 秒钩子镜（推荐 Seedance 2.5 / Wan 3.0）"
    if dialogue and size in ("CU", "ECU", "MCU", "OTS"):
        return "dialogue_closeup", "近景/特写台词情绪与微表情镜（推荐 Seedance 2.5 / Wan 3.0）"
    return "standard", "常规叙事/大场景镜头（推荐 Wan 3.0）"


def resolve_video_route(shot, default_cfg, policy, profiles_by_id):
    """按混编策略解析单条镜头最终使用的视频配置：

    1) 若项目/全局策略手动绑定了该档位 profile_id，优先严格执行手动绑定；
    2) 若开启智能自动发现（默认当模型中心已配置 ≥2 家有效视频供应商时即生效，除非显式设 auto_smart_route=False），
       自动按「动作→Kling 3.0 / 多主体道具与近景对白→Seedance 2.5 / 常规大场景→Wan 3.0」三模型黄金三角派发；
    3) 仅配置单模型或目标厂商缺 Key 时，无痛降级回默认主方案，零报错。
    """
    from . import config as sup_config
    tier, reason = classify_shot_tier(shot)
    pol = policy if isinstance(policy, dict) else {}
    enabled = bool(pol.get("enabled"))
    auto_smart = bool(pol.get("auto_smart_route", True))
    tier_profiles = pol.get("tier_profiles") if isinstance(pol.get("tier_profiles"), dict) else {}
    tier_takes = pol.get("tier_takes") if isinstance(pol.get("tier_takes"), dict) else {}
    takes = max(1, min(4, int(tier_takes.get(tier) or 1)))
    base_res = {
        "tier": tier,
        "reason": reason,
        "takes": takes,
        "routed": False,
        "fallback": False,
        "vendor": detect_video_vendor(default_cfg),
        "profile_id": default_cfg.get("profile_id"),
        "profile_name": default_cfg.get("profile_name") or default_cfg.get("provider_name") or "当前主方案",
        "video_cfg": dict(default_cfg or {}),
    }

    # 1) 手动显式混编绑定最高优先
    if enabled:
        pid = tier_profiles.get(tier)
        if pid:
            prof = (profiles_by_id or {}).get(pid) or (profiles_by_id or {}).get(str(pid))
            if prof:
                resolved = sup_config.resolve_profile_config(prof)
                vid = resolved.get("video")
                if vid and sup_config.is_configured(vid):
                    return {
                        "tier": tier,
                        "reason": reason,
                        "takes": takes,
                        "routed": True,
                        "fallback": False,
                        "vendor": detect_video_vendor(vid),
                        "profile_id": prof.get("id"),
                        "profile_name": prof.get("name") or "",
                        "video_cfg": vid,
                    }
            base_res["fallback"] = True

    # 2) 即插即用智能多模型自动发现（只要模型中心配齐 Kling/Seedance/Vidu/Wan 任意 2+ 家即可自动按镜型分工！）
    if auto_smart and not base_res["fallback"] and profiles_by_id:
        configured_by_vendor = {}
        for _pid, prof in (profiles_by_id or {}).items():
            if not isinstance(prof, dict):
                continue
            if prof.get("enabled") is False:
                continue
            vid = sup_config.resolve_profile_config(prof).get("video")
            if vid and sup_config.is_configured(vid):
                vnd = detect_video_vendor(vid)
                configured_by_vendor.setdefault(vnd, (prof, vid))
        if len(configured_by_vendor) >= 2:
            # V4.0 Wave 1A（D1 口型主权修复）：tts_r2v 模式下，凡露嘴对白镜（非 L-Cut 闭嘴反应镜）必须优先派给
            # 真正支持 reference_audio 音频驱动口型的 Wan 3.0，禁止派给会丢弃 audio_url 的静音 Seedance/Kling！
            _cont_r = shot.get("continuity") if isinstance(shot, dict) and isinstance(shot.get("continuity"), dict) else {}
            _am_r = str((shot.get("audio_mode") if isinstance(shot, dict) else "") or _cont_r.get("audio_mode") or "").strip().lower()
            _has_dlg_r = bool(str((shot.get("dialogue") if isinstance(shot, dict) else "") or "").strip())
            _is_lcut_react = bool(_cont_r.get("is_lcut_reaction") or _cont_r.get("mouth_closed_listener") or _cont_r.get("voice_over"))
            _sz_r = str((shot.get("size") if isinstance(shot, dict) else "") or "").upper()
            _need_audio_driven_lipsync = (
                _am_r == "tts_r2v"
                and _has_dlg_r
                and (not _is_lcut_react)
                and _sz_r in ("CU", "ECU", "MCU", "OTS", "MS", "")
            )
            prio = ("wan3", "seedance", "kling") if _need_audio_driven_lipsync else _TIER_VENDOR_PRIORITY.get(tier, ("wan3",))
            for want_vendor in prio:
                if want_vendor in configured_by_vendor:
                    prof, vid = configured_by_vendor[want_vendor]
                    is_same = (
                        str(vid.get("model") or "") == str(default_cfg.get("model") or "")
                        and str(vid.get("api_url") or "") == str(default_cfg.get("api_url") or "")
                    )
                    suffix = "（tts_r2v 音频驱动口型主权锁定 %s）" if _need_audio_driven_lipsync else "（自动匹配 %s）"
                    return {
                        "tier": tier,
                        "reason": reason + (suffix % want_vendor.upper()),
                        "takes": takes,
                        "routed": not is_same,
                        "fallback": False,
                        "vendor": want_vendor,
                        "profile_id": prof.get("id"),
                        "profile_name": prof.get("name") or want_vendor,
                        "video_cfg": vid,
                    }
    return base_res
