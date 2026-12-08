"""分集格式预设与推荐（2026-10 调研）。

平台口径（公开资料）：
- 抖音真人短剧：2026-06-05 起单集 ≤3 分钟，建议约 1 分 30 秒，竖屏。
- 红果漫剧：常见约 1 分钟/集、60–120 集/季；平台扶持偏好 60 分钟以上成片。
- 快手星芒：竖屏短剧，行业常见 1–3 分钟/集。
- YouTube Shorts：官方支持 ≤3 分钟，9:16。
- YouTube 长视频：8–15 分钟/集，16:9。

本模块只提供建议，不强制；创建项目时用户可手动覆盖。
"""
import math

from film import hits as hits_mod

PLATFORMS = {
    "hongguo": {
        "name": "红果漫剧", "aspect": "9:16", "episode_seconds": 60,
        "seconds_range": (45, 180), "episodes_range": (60, 120), "default_episodes": 60,
        "chapters_per_ep": 1.5, "words_per_ep": 1.5,
        "note": "常见约 1 分钟/集、60–120 集/季；扶持偏好 60 分钟以上成片",
    },
    "douyin": {
        "name": "抖音短剧", "aspect": "9:16", "episode_seconds": 90,
        "seconds_range": (60, 180), "episodes_range": (60, 100), "default_episodes": 60,
        "chapters_per_ep": 1.5, "words_per_ep": 1.5,
        "note": "单集上限 3 分钟、建议约 1 分 30 秒（2026-06-05 起）",
    },
    "kuaishou": {
        "name": "快手星芒", "aspect": "9:16", "episode_seconds": 90,
        "seconds_range": (60, 180), "episodes_range": (60, 100), "default_episodes": 60,
        "chapters_per_ep": 1.5, "words_per_ep": 1.5,
        "note": "竖屏短剧，行业常见 1–3 分钟/集",
    },
    "youtube_shorts": {
        "name": "YouTube Shorts", "aspect": "9:16", "episode_seconds": 150,
        "seconds_range": (60, 180), "episodes_range": (30, 60), "default_episodes": 30,
        "chapters_per_ep": 3.0, "words_per_ep": 3.0,
        "note": "官方支持 ≤3 分钟，9:16；适合连续追更的短单元",
    },
    "youtube": {
        "name": "YouTube 长视频", "aspect": "16:9", "episode_seconds": 600,
        "seconds_range": (480, 900), "episodes_range": (6, 12), "default_episodes": 8,
        "chapters_per_ep": 15.0, "words_per_ep": 10.0,
        "note": "8–15 分钟/集，16:9；适合合集与深度叙事",
    },
    "tv30": {
        "name": "传统 30 分钟", "aspect": "2.39:1", "episode_seconds": 1800,
        "seconds_range": (1320, 2700), "episodes_range": (6, 12), "default_episodes": 6,
        "chapters_per_ep": 20.0, "words_per_ep": 20.0,
        "note": "6–12 集 × 22–45 分钟；传统剧集规格",
    },
}

SOURCE_TYPES = ("original", "novel")

# 分发渠道（与投放平台对齐；tv30 是制作包型，不作为分发渠道）
DISTRIBUTION_CHANNELS = ("hongguo", "douyin", "kuaishou", "youtube_shorts", "youtube")


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def recommend(platform="hongguo", source_type="original", words_wan=0, chapters=0, genre="", char_count=0):
    """返回一季的建议分集数、单集秒数与理由；短篇原著按真实体量推荐，不强行凑长季。"""
    key = platform if platform in PLATFORMS else "hongguo"
    p = PLATFORMS[key]
    per = p["episode_seconds"]
    lo, hi = p["episodes_range"]
    raw = p["default_episodes"]
    reasons = []

    total_chars = int(char_count) if (char_count and int(char_count) > 0) else int(round((words_wan or 0) * 10000))
    if not total_chars and chapters:
        total_chars = int(chapters * 2500)

    is_short_novel = False
    if source_type == "novel":
        has_chars = bool((char_count and int(char_count) > 0) or (words_wan and float(words_wan) > 0))
        # 无章节标记的长篇（chapters<=1 且字数>=3000）不得把 chapters=1 当作 1 章短篇误判！
        has_real_chapters = bool(chapters and int(chapters) >= 2) or (bool(chapters and int(chapters) == 1) and not (has_chars and total_chars >= 3000))
        # 按单集目标时长推算合理每集原著字数（短剧 ~700 字/分钟，长剧 ~150 字/分钟）
        ep_min = max(1.0, float(per) / 60.0)
        chars_per_ep_target = max(450.0, 500.0 * ep_min) if per <= 300 else max(3000.0, 180.0 * ep_min)

        if (has_chars and total_chars < 30000) or (not has_chars and has_real_chapters and int(chapters) <= 10):
            is_short_novel = True
            by_chars = max(1, int(round(total_chars / chars_per_ep_target))) if has_chars else 0
            by_ch = max(1, int(round(int(chapters) / p["chapters_per_ep"]))) if has_real_chapters else 0
            if by_chars and by_ch:
                raw = min(lo, max(1, min(by_chars, max(by_ch, 1)) if total_chars < 3000 else max(by_chars, by_ch)))
            else:
                raw = max(1, by_chars or by_ch)
            if has_chars:
                reasons.append("原著约 %d 字（%d 章），属短篇体量，推荐先做 %d 集短片（避免硬凑 %d 集长季导致每集字数过稀）" % (
                    total_chars, int(chapters or 1), raw, lo))
            else:
                reasons.append("原著仅 %d 章，属短篇体量，推荐先做 %d 集短片（避免硬凑 %d 集长季）" % (
                    int(chapters), raw, lo))
        elif has_real_chapters:
            raw = int(round(chapters / p["chapters_per_ep"]))
            reasons.append("按 %d 章、每集约 %.1f 章估算" % (chapters, p["chapters_per_ep"]))
        elif has_chars:
            raw = max(1, int(round(total_chars / chars_per_ep_target)))
            reasons.append("按约 %.1f 万字、每集约 %d 字估算" % (total_chars / 10000.0, int(chars_per_ep_target)))
        else:
            reasons.append("未填原著规模，按平台默认季长")
    else:
        reasons.append("原创项目按平台默认季长")

    if is_short_novel:
        episodes = _clamp(raw, 1, hi)
        seasons = 1
    else:
        episodes = _clamp(raw, lo, hi)
        seasons = max(1, int(math.ceil(raw / float(hi)))) if raw > hi else 1
        if seasons > 1:
            episodes = _clamp(int(round(raw / float(seasons))), lo, hi)
        if raw < lo:
            reasons.append("内容偏短，建议补充支线或做成 %d 集短季" % lo)
        elif seasons > 1:
            reasons.append("全书约 %d 集，建议分 %d 季，每季约 %d 集" % (raw, seasons, episodes))

    season_minutes = round(episodes * per / 60.0, 1)
    if genre:
        reasons.append("%s题材：首集前 3 秒给冲突，每集结尾留反转" % genre)
    reasons.append(p["note"])

    # 工业化分季估算器（附加字段，覆盖 1/3 短篇到 500 集长篇，不破坏原 recommend 契约）
    tiers = []
    tier_list = (1, 3, 20, 60, 100, 300, 500) if is_short_novel else (20, 60, 100, 300, 500)
    for t_eps in tier_list:
        chars_per_ep = int(total_chars / t_eps) if total_chars else 0
        # 短篇单集适配 400–2500 字/集；商业长季短剧黄金原著配比约 220–800 字/集
        if t_eps <= 3 and total_chars > 0:
            fit = "推荐" if (300 <= chars_per_ep <= 2500) else ("偏密" if chars_per_ep > 2500 else "偏稀")
        else:
            fit = "推荐" if (220 <= chars_per_ep <= 800) else ("偏密" if chars_per_ep > 800 else ("偏稀" if chars_per_ep > 0 else "标准"))
        tiers.append({
            "episodes": t_eps,
            "arcs": max(1, (t_eps + 9) // 10),
            "chars_per_ep": chars_per_ep,
            "fit": fit,
            "suggested_seconds": 180 if t_eps >= 300 else (120 if t_eps >= 100 else per),
        })

    return {
        "platform_key": key,
        "platform": p["name"],
        "source_type": source_type,
        "aspect": p["aspect"],
        "episodes": episodes,
        "episode_seconds": per,
        "episode_minutes": round(per / 60.0, 2),
        "season_minutes": season_minutes,
        "total_episodes": raw,
        "seasons": seasons,
        "reason": "；".join(reasons),
        "manual_allowed": True,
        "hit_formula": hits_mod.formula_for_genre(genre),
        "hook_types": [{"type": t, "desc": d} for t, d in hits_mod.HOOK_TYPES[:3]],
        "estimator": {
            "total_chars": total_chars,
            "duration_options": [60, 120, 180, 240],
            "tiers": tiers,
        },
    }


def public_presets():
    return {
        "platforms": {
            k: {"name": v["name"], "aspect": v["aspect"],
                "episode_seconds": v["episode_seconds"], "note": v["note"],
                "episodes_range": list(v["episodes_range"]),
                "seconds_range": list(v["seconds_range"])}
            for k, v in PLATFORMS.items()
        },
        "source_types": list(SOURCE_TYPES),
    }


def public_channels():
    return {"channels": [{"key": k, "name": PLATFORMS[k]["name"],
                          "aspect": PLATFORMS[k]["aspect"],
                          "note": PLATFORMS[k]["note"]}
                         for k in DISTRIBUTION_CHANNELS]}
