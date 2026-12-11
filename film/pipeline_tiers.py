"""V4.5 可配置分层画质与商业混动流水线规格（Configurable Hybrid Quality-Tier Pipelines）。

第一性原理：
- 决定 AI 漫剧「像不像顶流」的 70% 视觉权重在「前期固定母图资产 + 关键帧生图模型（仅占 ~5% 成本）」，
  而 85%–92% 的总成本集中在「视频大模型按秒计费」；
- 因此默认采用 **`commercial_hybrid`（番茄商业混动档 · 约 ¥18–32 / 集）**：
  1. 前期重投母图与关键帧：优先使用顶级多参考图模型（Gemini Image / Nano Banana → Seedream 5.0 → 百炼 Wan 2.7）；
  2. 视频按需二八混动：自动识别每集最具冲击力的 25%–35% 高能爆点镜（黄金首镜、活体/道具爆发镜、高潮情绪特写、悬念尾镜）
     跑 **720P I2V + 1080P 超分锐化**，其余 65%–75% 常规镜走 **1080P 精修关键帧缓动动态漫**，同轨 CIE-Lab 校色+统一胶片颗粒无缝混剪；
- 同时保留完整可配置空间：
  - **预算充足 / 打造旗舰样片** → 一键切换 `hd_flagship`（100% 镜头真视频 + 原生 1080P，约 ¥140–250/集）；
  - **经济全动态** → `standard_draft`（100% 720P 单主方案 + 精准控秒，约 ¥40–60/集）；
  - **零视频费测款/动态漫** → `animatic_preview`（0% 视频大模型，约 ¥6–12/集）；
  - **自定义细粒度覆盖（`production_policy`）**：支持按项目微调 `video_coverage_mode`、`hybrid_video_ratio`（10%–80%）、
    `video_gen_resolution`（`720P`/`1080P`）、`max_video_heal_per_ep` 与长季漏斗模式 `season_funnel_mode`（前 3 集加码冲完播，第 4–500 集商业混动复用母图）！
"""
import math
from typing import Any, Dict, List, Optional, Sequence

DEFAULT_QUALITY_TIER = "commercial_hybrid"

QUALITY_TIERS: List[Dict[str, Any]] = [
    {
        "id": "commercial_hybrid",
        "label": "番茄商业混动档（默认推荐）",
        "badge": "默认 · 省 80% 顶流画质",
        "tagline": "Gemini/Seedream 电影级母图 + 30% 爆点 720P I2V 超分 + 70% 1080P 精修动态漫",
        "cost_range_zh": "约 ¥18–32 / 集（按 20 镜/60s 计 · 500 集约 ¥1–1.5 万）",
        "cost_level": "balanced",
        "description": (
            "对标头部番茄/红果高 ROI 漫剧工业化方案：把预算重投在前置固定母图与高颜值关键帧（优先 Gemini Image / Seedream 5.0），"
            "自动精选每集前 3 秒钩子、核心动作爆发、高潮特写与悬念尾镜（约 30% 镜头）跑 720P 真视频并 Lanczos 锐化超分至 1080P，"
            "其余 70% 对白/反应镜走 1080P 电影缓动动态漫，同轨 CIE-Lab 校色与统一胶片颗粒无缝合成，兼顾电影级观感与规模化盈利。"
        ),
        "spec": {
            "prefer_flagship_image": True,
            "image_priority": ["gemini", "seedream", "primary"],
            "keyframe_best_of_n": 2,
            "video_coverage_mode": "hybrid_hero",
            "hybrid_video_ratio": 0.30,
            "video_gen_resolution": "720P",
            "use_multi_model_video": True,
            "skip_video_generation": False,
            "resolution_tier": "1080p",
            "crf": 17,
            "preset": "medium",
            "unsharp": True,
            "run_vlm_qc": True,
            "enable_r3_r5_heal": True,
            "max_video_heal_per_ep": 2,
            "default_gates": ["gate1_assets"],
            "est_cny_per_shot": 1.45,
        },
    },
    {
        "id": "hd_flagship",
        "label": "不差钱 · 全量高清顶流档",
        "badge": "100% 真视频 · 1080P",
        "tagline": "全集 100% 镜头原生 1080P 三模型混编 + 2 抽 1 选美 + 全量自愈门禁",
        "cost_range_zh": "约 ¥140–250 / 集（高预算精品样片）",
        "cost_level": "high",
        "description": (
            "预算充足或打造前 3 集吸睛样片时启用：1080P 全高清母版，全部 100% 镜头均调用云端视频大模型（原生 1080P），"
            "启用 Gemini/Seedream 旗舰生图 + Pairwise VLM 2 抽 1 择优 + 三模型视频混编与全量 R3/R5 闭环自愈。"
        ),
        "spec": {
            "prefer_flagship_image": True,
            "image_priority": ["gemini", "seedream", "primary"],
            "keyframe_best_of_n": 2,
            "video_coverage_mode": "all_shots",
            "hybrid_video_ratio": 1.0,
            "video_gen_resolution": "1080P",
            "use_multi_model_video": True,
            "skip_video_generation": False,
            "resolution_tier": "1080p",
            "crf": 17,
            "preset": "medium",
            "unsharp": True,
            "run_vlm_qc": True,
            "enable_r3_r5_heal": True,
            "max_video_heal_per_ep": 6,
            "default_gates": ["gate1_assets", "gate2_animatic"],
            "est_cny_per_shot": 10.5,
        },
    },
    {
        "id": "standard_draft",
        "label": "经济全动态档",
        "badge": "100% 720P · 省 70%",
        "tagline": "全镜头 720P 百炼单主方案 + 精准控秒 + 0 费用核心门禁",
        "cost_range_zh": "约 ¥40–60 / 集（全动态省钱档）",
        "cost_level": "medium",
        "description": (
            "希望全集 100% 镜头都有真视频动作但严控单价：关键帧 1 抽 1 直出，视频全走 720P 单主方案并紧贴台词秒数请求，"
            "不消耗高价 1080P 或多模型专精额度，保留核心技术门禁。"
        ),
        "spec": {
            "prefer_flagship_image": False,
            "image_priority": ["primary"],
            "keyframe_best_of_n": 1,
            "video_coverage_mode": "all_shots",
            "hybrid_video_ratio": 1.0,
            "video_gen_resolution": "720P",
            "use_multi_model_video": False,
            "skip_video_generation": False,
            "resolution_tier": "720p",
            "crf": 20,
            "preset": "veryfast",
            "unsharp": False,
            "run_vlm_qc": False,
            "enable_r3_r5_heal": False,
            "max_video_heal_per_ep": 1,
            "default_gates": ["gate1_assets"],
            "est_cny_per_shot": 2.8,
        },
    },
    {
        "id": "animatic_preview",
        "label": "零视频费动态漫档",
        "badge": "0 视频 Token · ¥10/集",
        "tagline": "1080P 精修关键帧 + 真实情感配音 + 电影缓动推拉 + 商业动态字幕",
        "cost_range_zh": "约 ¥6–12 / 集（测款/轻漫剧省 95%）",
        "cost_level": "low",
        "description": (
            "皮克斯 Story Reel / 番茄轻漫剧同款：0 次视频大模型调用，全部使用顶级关键帧 + 电影缓动推拉震屏"
            "+ 真实角色情感配音 + 商业音效/BGM + 字级字幕，极速低成本验证题材与留存数据。"
        ),
        "spec": {
            "prefer_flagship_image": True,
            "image_priority": ["gemini", "seedream", "primary"],
            "keyframe_best_of_n": 1,
            "video_coverage_mode": "none_animatic",
            "hybrid_video_ratio": 0.0,
            "video_gen_resolution": "720P",
            "use_multi_model_video": False,
            "skip_video_generation": True,
            "resolution_tier": "1080p",
            "crf": 18,
            "preset": "medium",
            "unsharp": True,
            "run_vlm_qc": False,
            "enable_r3_r5_heal": False,
            "max_video_heal_per_ep": 0,
            "default_gates": ["gate1_assets"],
            "est_cny_per_shot": 0.45,
        },
    },
]

_TIER_BY_ID = {t["id"]: t for t in QUALITY_TIERS}
VALID_QUALITY_TIERS = tuple(_TIER_BY_ID.keys())
VALID_VIDEO_COVERAGE_MODES = ("hybrid_hero", "all_shots", "none_animatic")
VALID_VIDEO_GEN_RESOLUTIONS = ("720P", "1080P")
VALID_SEASON_FUNNEL_MODES = ("uniform", "hook_first_3")


def normalize_quality_tier(tier_id: Optional[str] = "") -> str:
    """归一化画质流水线 ID，非法或空值默认返回 commercial_hybrid（番茄商业混动档）。"""
    tid = str(tier_id or "").strip().lower()
    return tid if tid in _TIER_BY_ID else DEFAULT_QUALITY_TIER


def get_quality_tier(tier_id: Optional[str] = "") -> Dict[str, Any]:
    """返回完整的画质流水线配置字典（含深拷贝 spec）。"""
    base = _TIER_BY_ID[normalize_quality_tier(tier_id)]
    out = dict(base)
    out["spec"] = dict(base["spec"])
    return out


def resolve_production_policy(
    tier_id: Optional[str] = "",
    overrides: Optional[Dict[str, Any]] = None,
    episode_no: int = 1,
    total_episodes: int = 1,
) -> Dict[str, Any]:
    """合并档位默认规则、用户自定义生产策略覆盖与长季漏斗策略，输出确定性执行契约。"""
    norm_tier = normalize_quality_tier(tier_id)
    spec = dict(_TIER_BY_ID[norm_tier]["spec"])
    ov = overrides if isinstance(overrides, dict) else {}

    if ov.get("video_coverage_mode") in VALID_VIDEO_COVERAGE_MODES:
        spec["video_coverage_mode"] = str(ov["video_coverage_mode"])
        spec["skip_video_generation"] = (spec["video_coverage_mode"] == "none_animatic")
    if ov.get("hybrid_video_ratio") is not None:
        try:
            r = float(ov["hybrid_video_ratio"])
            spec["hybrid_video_ratio"] = round(max(0.10, min(1.0, r)), 2)
        except (TypeError, ValueError):
            pass
    if str(ov.get("video_gen_resolution") or "").upper() in VALID_VIDEO_GEN_RESOLUTIONS:
        spec["video_gen_resolution"] = str(ov["video_gen_resolution"]).upper()
    if ov.get("prefer_flagship_image") is not None:
        spec["prefer_flagship_image"] = bool(ov["prefer_flagship_image"])
    if ov.get("max_video_heal_per_ep") is not None:
        try:
            spec["max_video_heal_per_ep"] = max(0, min(8, int(ov["max_video_heal_per_ep"])))
        except (TypeError, ValueError):
            pass

    funnel_mode = str(ov.get("season_funnel_mode") or "uniform").strip().lower()
    if funnel_mode not in VALID_SEASON_FUNNEL_MODES:
        funnel_mode = "uniform"
    try:
        funnel_boost_eps = max(1, min(10, int(ov.get("funnel_boost_episodes") or 3)))
    except (TypeError, ValueError):
        funnel_boost_eps = 3
    funnel_boost_applied = False
    if (
        funnel_mode == "hook_first_3"
        and int(total_episodes or 1) >= 4
        and int(episode_no or 1) <= funnel_boost_eps
        and spec["video_coverage_mode"] == "hybrid_hero"
    ):
        # 商业漏斗策略：前 3 集吸睛钩子集自动将真视频比例提升至 50%（仍用 720P→1080P 超分控成本），第 4..500 集回落至商业混动比例
        spec["hybrid_video_ratio"] = max(float(spec.get("hybrid_video_ratio") or 0.30), 0.50)
        funnel_boost_applied = True

    spec["tier_id"] = norm_tier
    spec["season_funnel_mode"] = funnel_mode
    spec["funnel_boost_episodes"] = funnel_boost_eps
    spec["funnel_boost_applied"] = funnel_boost_applied
    return spec


def select_hybrid_video_shots(
    shots: Sequence[Dict[str, Any]],
    policy: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """商业混动档导演级爆点镜选择器（确定性 + 口型可见度优先 + 支持单镜手动锁定 + 防三连扎堆）：

    根据 `video_coverage_mode` 与 `hybrid_video_ratio` 决定本集哪些镜头跑云端真视频 I2V，
    哪些镜头走 1080P 精修关键帧缓动动态漫：
    - 优先尊重导演单镜手动锁定 `continuity.pin_render_mode`（`i2v` / `animatic_hybrid`）；
    - `all_shots`：100% 镜头跑真视频（除非单镜手动钉为 `animatic_hybrid`）；
    - `none_animatic`：0% 镜头跑真视频（除非单镜手动钉为 `i2v`）；
    - `hybrid_hero`：按番茄/红果真实导演规则精选 `ceil(N * ratio)` 个真视频镜：
        Tier S: 首镜（0–3s 黄金钩子）与尾镜（强悬念/收尾爆点）；
        Tier A: 强动势/活体生物/核心道具爆发镜（`is_kinetic` / `is_insert_ecu` / `matched_props`）；
        Tier A+: 正面露嘴对白特写（`CU`/`ECU` 且非旁白/非过肩背影/非 L-Cut，杜绝大脸闭嘴腹语感！）；
        Tier B: 高能情绪/强音效镜，同时把旁白/过肩背影/全景/反应镜留给 1080P 动态漫；
        防扎堆采用「连贯 2 镜放行、第 3 连镜扣分」规则，既保正反打对骂连贯又防全挤前半段。
    """
    pol = policy or resolve_production_policy(DEFAULT_QUALITY_TIER)
    mode = str(pol.get("video_coverage_mode") or "hybrid_hero")
    shot_list = list(shots or [])
    if not shot_list:
        return {
            "video_shot_nos": set(),
            "animatic_shot_nos": set(),
            "reasons": {},
            "video_count": 0,
            "animatic_count": 0,
            "mode": mode,
        }

    all_nos = [int(s.get("shot_no") or (i + 1)) for i, s in enumerate(shot_list)]
    pinned_i2v = set()
    pinned_anim = set()
    for i, sh in enumerate(shot_list):
        sno = all_nos[i]
        cont = sh.get("continuity") or {}
        pin = str(cont.get("pin_render_mode") or "").strip().lower()
        if pin == "i2v":
            pinned_i2v.add(sno)
        elif pin == "animatic_hybrid":
            pinned_anim.add(sno)

    if mode == "all_shots":
        vnos = (set(all_nos) - pinned_anim) | pinned_i2v
        anos = set(all_nos) - vnos
        rsn = {n: ("导演手动锁定动态漫" if n in pinned_anim else "全动态模式（100% 真视频）") for n in all_nos}
        return {"video_shot_nos": vnos, "animatic_shot_nos": anos, "reasons": rsn, "video_count": len(vnos), "animatic_count": len(anos), "mode": mode}
    if mode == "none_animatic":
        vnos = set(pinned_i2v)
        anos = set(all_nos) - vnos
        rsn = {n: ("导演手动升级真视频" if n in pinned_i2v else "零视频费动态漫模式") for n in all_nos}
        return {"video_shot_nos": vnos, "animatic_shot_nos": anos, "reasons": rsn, "video_count": len(vnos), "animatic_count": len(anos), "mode": mode}

    ratio = float(pol.get("hybrid_video_ratio") or 0.30)
    target_k = max(min(2, len(shot_list)), min(len(shot_list), int(math.ceil(len(shot_list) * ratio))))
    target_k = max(target_k, len(pinned_i2v))

    scored = []
    reasons: Dict[int, str] = {}
    for idx, sh in enumerate(shot_list):
        sno = all_nos[idx]
        cont = sh.get("continuity") or {}
        sz_raw = str(sh.get("size") or "MCU").strip()
        sz_up = sz_raw.upper()
        is_closeup = (sz_up in ("CU", "ECU", "MCU")) or any(k in sz_raw for k in ("特写", "大特写", "极特写", "近景", "中近景"))
        is_wide = (sz_up in ("WS", "LS", "EWS")) or any(k in sz_raw for k in ("全景", "远景", "大远景", "空镜"))
        ang_raw = str(sh.get("angle") or "").strip()
        ang = ang_raw.lower()
        emo = str(cont.get("emotion") or "").lower()
        sfx = str(cont.get("sfx_cue") or "none").lower()
        dlg = str(sh.get("dialogue") or "").strip()
        pr_txt = str(sh.get("prompt") or "")
        is_vo = bool(cont.get("voice_over")) or any(k in dlg for k in ("画外音", "旁白", "内心独白", "（OS", "(OS"))
        is_lcut = bool(cont.get("is_lcut_reaction"))
        # 修正 OTS 误杀：导演分镜把双人正脸对白也标为 over_shoulder（焦点给说话人正脸），仅在背影/后脑/听者反应时才视为藏嘴镜头
        is_back_or_hidden_mouth = (
            any(k in pr_txt for k in ("背影", "背对镜头", "侧背影", "后脑", "看不见嘴", "听者反应"))
            or (
                (ang == "over_shoulder" or "过肩" in ang_raw)
                and (not dlg or is_vo or is_lcut or ("背影" in pr_txt) or ("听者" in pr_txt))
            )
        )
        score = 0.0
        why = []

        if idx == 0 or bool(cont.get("is_hook")):
            score += 100.0
            why.append("黄金3秒开篇钩子")
        if idx == len(shot_list) - 1 or bool(cont.get("is_cliffhanger")):
            score += 90.0
            why.append("集尾强悬念/收尾爆点")
        if bool(cont.get("is_kinetic")) or bool(cont.get("is_insert_ecu")):
            score += 55.0
            why.append("强物理动作/极特写爆发")
        if cont.get("matched_props"):
            score += 35.0
            why.append("核心活体/道具互动")
        # 导演口型可见度法则：正面露嘴说话特写/中近景优先给真视频，杜绝「大脸闭嘴腹语感」
        if dlg and (not is_vo) and (not is_lcut) and (not is_back_or_hidden_mouth) and is_closeup:
            score += 45.0
            why.append("正面露嘴特写口型优先")
        elif is_vo or is_lcut or is_back_or_hidden_mouth:
            score -= 22.0
        if sfx in ("impact_boom", "slap_hit", "riser_drop", "cliff_sting", "water_splash"):
            score += 24.0
            why.append("强音效冲击节拍")
        if any(k in emo for k in ("shout", "怒", "震", "惊", "哭", "崩", "急", "哭泣", "爆发")) or ("！" in dlg and is_closeup):
            score += 22.0
            why.append("高能情绪特写")
        if is_closeup:
            score += 10.0
        elif is_wide or ("空镜" in pr_txt):
            score -= 18.0
        scored.append((score, idx, sno, " + ".join(why) if why else "节奏均衡精选"))

    selected_idx = set()
    selected_nos = set()
    # 先放入导演手动置顶的真视频镜
    for idx, sno in enumerate(all_nos):
        if sno in pinned_i2v:
            selected_idx.add(idx)
            selected_nos.add(sno)
            reasons[sno] = "导演手动升级为真视频 I2V"

    # 贪心择优：允许 2 镜高潮正反打连贯真视频，仅对「第 3 连镜」施压防扎堆
    while len(selected_nos) < target_k:
        best_cand = None
        best_eff = -1e9
        for base_sc, idx, sno, why in scored:
            if sno in selected_nos or sno in pinned_anim:
                continue
            three_in_row = (
                ((idx - 1) in selected_idx and (idx - 2) in selected_idx)
                or ((idx + 1) in selected_idx and (idx + 2) in selected_idx)
                or ((idx - 1) in selected_idx and (idx + 1) in selected_idx)
            )
            adj_pen = 18.0 if three_in_row else 0.0
            eff = base_sc - adj_pen
            if eff > best_eff:
                best_eff = eff
                best_cand = (idx, sno, why)
        if best_cand is None:
            break
        b_idx, b_sno, b_why = best_cand
        selected_idx.add(b_idx)
        selected_nos.add(b_sno)
        reasons[b_sno] = b_why

    anim_nos = set(all_nos) - selected_nos
    for n in anim_nos:
        reasons[n] = "导演手动锁定 1080P 动态漫" if n in pinned_anim else "1080P 精修关键帧缓动动态漫（省 80% 视频费）"

    return {
        "video_shot_nos": selected_nos,
        "animatic_shot_nos": anim_nos,
        "reasons": reasons,
        "video_count": len(selected_nos),
        "animatic_count": len(anim_nos),
        "mode": mode,
    }


def build_hybrid_composition_hint(shot: Dict[str, Any], is_animatic: bool = True) -> str:
    """Wave 2 Plan-Before-Paint 混动前置藏嘴构图锁：
    在关键帧生图之前，对已规划为 2.5D 静态动态漫的有台词镜头注入「过肩/背影/听者反应/手部道具特写」约束，
    从第一性原理彻底根治「声音在说话、画面正面大脸却闭嘴不动」的腹语蜡像感（¥0 额外算力）。
    """
    if not is_animatic or not isinstance(shot, dict):
        return ""
    dlg = str(shot.get("dialogue") or "").strip()
    if not dlg:
        return ""
    cont = shot.get("continuity") or {}
    pr_txt = str(shot.get("prompt") or "")
    is_vo = bool(cont.get("voice_over")) or any(k in dlg for k in ("画外音", "旁白", "内心独白", "（OS", "(OS"))
    if is_vo or bool(cont.get("is_lcut_reaction")) or bool(cont.get("mouth_closed_listener")):
        return ""
    if any(k in pr_txt for k in ("背影", "侧背影", "背对镜头", "后脑", "藏嘴", "不露嘴", "听者反应")):
        return ""
    sz_u = str(shot.get("size") or "MCU").strip().upper()
    if sz_u in ("WS", "LS", "EWS"):
        return ""
    return (
        "【2.5D 动态漫藏嘴构图锁】本镜走 1080P 精修 2.5D 电影动态漫：优先采用过肩 OTS 侧背影、听者微表情反应、"
        "或手部动作/关键道具局部特写构图，避免说话人正面大脸张嘴特写，人物唇部自然闭合，杜绝静态画面腹语感"
    )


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


def estimate_episode_cost(
    shot_count: int,
    tier_id: Optional[str] = "",
    overrides: Optional[Dict[str, Any]] = None,
    episode_no: int = 1,
    total_episodes: int = 1,
) -> Dict[str, Any]:
    """基于镜头数、画质档位与自定义策略，透明拆算单集人民币成本（生图/配音/文本/视频分项估算）。"""
    tier = get_quality_tier(tier_id)
    pol = resolve_production_policy(tier_id, overrides=overrides, episode_no=episode_no, total_episodes=total_episodes)
    n = max(1, int(shot_count or 18))
    mode = pol["video_coverage_mode"]
    ratio = float(pol.get("hybrid_video_ratio") or 0.0)
    vid_res = str(pol.get("video_gen_resolution") or "720P").upper()

    if mode == "none_animatic":
        vid_shots = 0
    elif mode == "all_shots":
        vid_shots = n
    else:
        vid_shots = max(min(2, n), min(n, int(math.ceil(n * ratio))))

    # 透明分项单价（基于 2026 百炼/方舟/Gemini 官方公开单价实测均值）：
    # - 文本+VLM+TTS：随镜头数线性增长
    # - 生图（母图首集摊 ¥2.8，第 2..N 集复用 ¥0；旗舰 Gemini/Seedream 约 ¥0.32/张，主方案约 ¥0.24/张）
    anchor_cny = (2.8 if bool(pol.get("prefer_flagship_image")) else 1.8) if int(episode_no or 1) == 1 else 0.0
    kf_unit = 0.32 if bool(pol.get("prefer_flagship_image")) else 0.24
    kf_mult = 1.4 if int(pol.get("keyframe_best_of_n") or 1) >= 2 else 1.05
    image_cny = round(anchor_cny + n * kf_unit * kf_mult, 1)
    text_tts_cny = round(0.6 + n * (0.06 if bool(pol.get("run_vlm_qc", True)) else 0.03), 1)
    # 视频：精准控秒平均 3.6s/镜；720P 约 ¥0.62/s（≈¥2.25/镜），1080P 约 ¥1.65/s（≈¥6.0/镜），含 25% 期望自愈预留
    per_vid_shot = (6.8 if bool(pol.get("use_multi_model_video")) else 5.8) if vid_res == "1080P" else (
        2.6 if bool(pol.get("use_multi_model_video")) else 2.2
    )
    heal_cap = int(pol.get("max_video_heal_per_ep") or 0) if vid_shots > 0 else 0
    heal_reserve = round(min(vid_shots, heal_cap) * 0.25 * per_vid_shot, 1)
    video_cny = round(vid_shots * per_vid_shot + heal_reserve, 1)
    est = round(image_cny + text_tts_cny + video_cny, 1)

    return {
        "tier_id": tier["id"],
        "label": tier["label"],
        "shots": n,
        "video_shots": vid_shots,
        "animatic_shots": n - vid_shots,
        "video_gen_resolution": vid_res,
        "estimated_cny": est,
        "breakdown_cny": {
            "image": image_cny,
            "text_vlm_tts": text_tts_cny,
            "video": video_cny,
        },
        "cost_range_zh": tier["cost_range_zh"],
        "cost_level": tier["cost_level"],
        "funnel_boost_applied": bool(pol.get("funnel_boost_applied")),
    }


def estimate_season_cost(
    episodes: int,
    shots_per_episode: int = 20,
    tier_id: Optional[str] = "",
    overrides: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """估算整季（含 100/500 集）总算力成本，显式体现第 2..N 集母图 0 成本复用与前 3 集漏斗加码。"""
    eps = max(1, int(episodes or 1))
    ep1 = estimate_episode_cost(shots_per_episode, tier_id=tier_id, overrides=overrides, episode_no=1, total_episodes=eps)
    total = 0.0
    if eps <= 10:
        for ep in range(1, eps + 1):
            total += estimate_episode_cost(shots_per_episode, tier_id=tier_id, overrides=overrides, episode_no=ep, total_episodes=eps)["estimated_cny"]
    else:
        ov = overrides if isinstance(overrides, dict) else {}
        try:
            boost_n = min(eps, max(1, int(ov.get("funnel_boost_episodes") or 3))) if str(ov.get("season_funnel_mode") or "") == "hook_first_3" else 1
        except (TypeError, ValueError):
            boost_n = 3 if str(ov.get("season_funnel_mode") or "") == "hook_first_3" else 1
        for ep in range(1, boost_n + 1):
            total += estimate_episode_cost(shots_per_episode, tier_id=tier_id, overrides=overrides, episode_no=ep, total_episodes=eps)["estimated_cny"]
        steady = estimate_episode_cost(shots_per_episode, tier_id=tier_id, overrides=overrides, episode_no=boost_n + 1, total_episodes=eps)["estimated_cny"]
        total += steady * (eps - boost_n)
    return {
        "episodes": eps,
        "shots_per_episode": int(shots_per_episode or 20),
        "tier_id": ep1["tier_id"],
        "ep1_cny": ep1["estimated_cny"],
        "steady_ep_cny": estimate_episode_cost(shots_per_episode, tier_id=tier_id, overrides=overrides, episode_no=max(2, eps), total_episodes=eps)["estimated_cny"],
        "season_total_cny": round(total, 1),
    }


def public_quality_tiers() -> List[Dict[str, Any]]:
    """供 /api/formats 与前端展示的完整四档画质流水线元数据。"""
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
