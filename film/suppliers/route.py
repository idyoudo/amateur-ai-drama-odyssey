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
        "recommend": "火山方舟 Seedance 2.0/2.5 或 Google Veo 3.1",
        "desc": "第 1–2 镜开场钩子、近景/特写台词飙戏；需要端到端原生音画微表情与口型。",
    },
    {
        "id": "action",
        "label": "大动作物理 / 打斗奔跑",
        "recommend": "可灵 Kling 3.0",
        "desc": "推搡、追逐、打斗、撞击、跟拍/环绕大运动镜头；需要强物理受力不穿模。",
    },
    {
        "id": "multi_character",
        "label": "多人同框对手戏（≥2 人）",
        "recommend": "火山方舟 Seedance 2.0/2.5 或生数 Vidu Q2",
        "desc": "2–3 人同框对峙、情绪交互；需要多参考图绑定不换脸不串人。",
    },
)

SHOT_ROUTING_TIER_IDS = tuple(t["id"] for t in SHOT_ROUTING_TIERS)

_ACTION_KEYWORDS = (
    "打斗", "奔跑", "追逐", "推搡", "撞击", "爆破", "摔", "冲刺", "逃跑",
    "挥拳", "踢", "格斗", "搏斗", "拔剑", "飞跃", "坠落", "砸", "翻滚",
    "fight", "run", "chase", "push", "crash", "explode", "jump", "punch",
)
_ACTION_MOVES = ("跟", "环绕", "急推", "甩", "跟踪", "追踪")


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
    """根据镜头号、角色数、景别、运镜、台词与提示词，自动判定混编路由档位。

    返回 (tier_id, reason_zh)。判定优先级：
    1) action（大动作物理/打斗）
    2) multi_character（≥2 角色同框）
    3) dialogue_closeup（第 1–2 镜黄金钩子 或 CU/ECU/MCU 有台词镜）
    4) standard（常规跑量镜头）
    """
    if not isinstance(shot, dict):
        return "standard", "常规叙事镜头"
    prompt = str(shot.get("prompt") or "")
    cont = shot.get("continuity") if isinstance(shot.get("continuity"), dict) else {}
    action_text = (prompt + " " + str(cont.get("physical_beat") or "") + " " + str(cont.get("visual_action") or "")).lower()
    move = str(shot.get("move") or "")
    if any(kw in action_text for kw in _ACTION_KEYWORDS) or any(mv in move for mv in _ACTION_MOVES):
        return "action", "含大动作物理或动态运镜"
    chars = [c for c in (shot.get("characters") or []) if str(c or "").strip()]
    if len(chars) >= 2:
        return "multi_character", "%d 人同框对手戏" % len(chars)
    shot_no = int(shot.get("shot_no") or 0)
    size = str(shot.get("size") or "").upper()
    dialogue = str(shot.get("dialogue") or "").strip()
    if shot_no in (1, 2):
        return "dialogue_closeup", "开场黄金 3 秒钩子镜"
    if dialogue and size in ("CU", "ECU", "MCU", "OTS"):
        return "dialogue_closeup", "近景/特写台词情绪镜"
    return "standard", "常规跑量镜头"


def resolve_video_route(shot, default_cfg, policy, profiles_by_id):
    """按混编策略解析单条镜头最终使用的视频配置；未绑定或缺 Key 时无痛降级回默认主方案。"""
    from . import config as sup_config
    tier, reason = classify_shot_tier(shot)
    pol = policy if isinstance(policy, dict) else {}
    enabled = bool(pol.get("enabled"))
    tier_profiles = pol.get("tier_profiles") if isinstance(pol.get("tier_profiles"), dict) else {}
    tier_takes = pol.get("tier_takes") if isinstance(pol.get("tier_takes"), dict) else {}
    takes = max(1, min(4, int(tier_takes.get(tier) or 1)))
    base_res = {
        "tier": tier,
        "reason": reason,
        "takes": takes,
        "routed": False,
        "fallback": False,
        "profile_id": default_cfg.get("profile_id"),
        "profile_name": default_cfg.get("profile_name") or default_cfg.get("provider_name") or "当前主方案",
        "video_cfg": dict(default_cfg or {}),
    }
    if not enabled:
        return base_res
    pid = tier_profiles.get(tier)
    if not pid:
        return base_res
    prof = (profiles_by_id or {}).get(pid) or (profiles_by_id or {}).get(str(pid))
    if not prof:
        base_res["fallback"] = True
        return base_res
    resolved = sup_config.resolve_profile_config(prof)
    vid = resolved.get("video")
    if not vid or not sup_config.is_configured(vid):
        base_res["fallback"] = True
        return base_res
    return {
        "tier": tier,
        "reason": reason,
        "takes": takes,
        "routed": True,
        "fallback": False,
        "profile_id": prof.get("id"),
        "profile_name": prof.get("name") or "",
        "video_cfg": vid,
    }
