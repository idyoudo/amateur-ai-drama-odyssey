"""500 集超大规模长篇小说分季与单元（Arc）确定性规划引擎。

纯 Python（兼容 3.9.6），零外部依赖，0 付费模型调用，毫秒级完成 10–20 万字小说到 1–500 集精确映射：
1. 严格保证不变量：ep[i]["char_end"] == ep[i+1]["char_start"]，零重叠、零漏字、100% 覆盖正文与全部章尾高潮；
2. 切分点向段落换行与句末标点吸附，杜绝拦腰截断对白；
3. 按商业 10 集单元（Arc）爽点阶梯自动分配每集戏剧节拍（开篇立钩/首次小爽/中点反转/最强卡点/单元大高潮）；
4. 配合 SQL `SUBSTR(novels.text, overlap_start+1, len)` 实现单集 O(1) 原著切片读取，彻底消灭 500 次全文正则扫描。
"""
import bisect
import re
from typing import Any, Dict, List, Optional

_CHAPTER_STRICT_RE = re.compile(
    r"(?:^|\n)[ \t]*(第[零一二三四五六七八九十百千万0-9]{1,7}[章节回卷集部][^\n]{0,40}|Chapter\s+\d+[^\n]{0,40})(?=[ \t]*(?:\n|$))",
    re.IGNORECASE,
)
_SENT_END_CHARS = set("。！？!?…\n")

# 商业短剧 10 集单元（Arc）标准爽点节拍表（1..10；情绪键与 director_storyboard / compose 统一）
ARC_BEAT_TABLE = {
    1: ("开篇立钩 · 新危机压境", 2, "mystery_tension"),
    2: ("受压蓄势 · 发现暗线筹码", 1, "humiliation_cold"),
    3: ("★ 首次小爽点 · 当众反击打脸", 2, "confrontation_high"),
    4: ("反派反扑 · 局势升级逼宫", 2, "mystery_tension"),
    5: ("情感撕裂 · 身份/秘密险些暴露", 2, "warm_memory"),
    6: ("★ 中点大反转 · 局势逆转或新势力入场", 2, "confrontation_high"),
    7: ("至暗时刻 · 退路封死倒计时", 2, "humiliation_cold"),
    8: ("绝境布局 · 暗藏底牌蓄力", 2, "payoff_rise"),
    9: ("★★ 付费黄金卡点 · 终极对决临门一脚", 3, "confrontation_high"),
    10: ("★★★ 单元大高潮 · 清算反派并抛下单元巨坑", 3, "payoff_rise"),
}


def index_novel_structure(text: str) -> Dict[str, Any]:
    """一次扫描建立小说章节偏移索引（防正文 `1. 条目` 误判为章）。"""
    raw = str(text or "")
    n = len(raw)
    matches = list(_CHAPTER_STRICT_RE.finditer(raw))
    chapters: List[Dict[str, Any]] = []
    for i, m in enumerate(matches):
        st = m.start()
        if raw[st:st + 1] == "\n":
            st += 1
        title = m.group(1).strip()
        ed = matches[i + 1].start() if (i + 1) < len(matches) else n
        if ed - st < 120:
            # 极短目录行（含正文前的目录块首行）跳过，不锚定到目录上
            continue
        chapters.append({
            "chapter_no": len(chapters) + 1,
            "title": title[:64],
            "char_start": st,
            "char_end": ed,
            "char_count": max(0, ed - st),
        })
    if chapters:
        for i in range(len(chapters) - 1):
            chapters[i]["char_end"] = chapters[i + 1]["char_start"]
            chapters[i]["char_count"] = chapters[i]["char_end"] - chapters[i]["char_start"]
        chapters[-1]["char_end"] = n
        chapters[-1]["char_count"] = max(0, n - chapters[-1]["char_start"])
        body_start = chapters[0]["char_start"]
    else:
        body_start = 0
    return {
        "total_chars": n,
        "body_start": body_start,
        "body_end": n,
        "chapter_count": len(chapters),
        "chapters": chapters,
    }


def _snap_boundary(raw: str, target: int, min_pos: int, max_pos: int) -> int:
    """将目标切分点吸附到最近段落换行或句末标点，严禁越界或产生空集。"""
    n = len(raw)
    t = max(min_pos, min(max_pos, target))
    if t <= min_pos or t >= max_pos or t >= n:
        return t
    win = min(140, max(24, (max_pos - min_pos) // 3))
    lo = max(min_pos, t - win)
    hi = min(max_pos, t + win)

    # 1. 优先吸附双换行段落边界
    best_para = None
    best_dist = win + 1
    pos = raw.find("\n\n", lo, hi)
    while pos != -1:
        cand = pos + 2
        if min_pos <= cand <= max_pos:
            d = abs(cand - t)
            if d < best_dist:
                best_dist = d
                best_para = cand
        pos = raw.find("\n\n", pos + 1, hi)
    if best_para is not None:
        return best_para

    # 2. 次优吸附单换行或句末标点（含紧随的右引号）
    best_sent = None
    best_dist = win + 1
    for i in range(lo, hi):
        ch = raw[i]
        if ch in _SENT_END_CHARS:
            cand = i + 1
            if cand < n and raw[cand] in "”」’\"":
                cand += 1
            if min_pos <= cand <= max_pos:
                d = abs(cand - t)
                if d < best_dist:
                    best_dist = d
                    best_sent = cand
    return best_sent if best_sent is not None else t


def plan_season(
    text: str,
    total_episodes: int = 500,
    target_episode_seconds: int = 180,
    arc_size: int = 10,
    genre: str = "",
) -> Dict[str, Any]:
    """将任意体量小说（如 10–20 万字）确定性规划为 Season → Arcs → 1..N 集精确蓝图。"""
    raw = str(text or "")
    eps = max(1, min(1000, int(total_episodes or 1)))
    arc_sz = max(5, min(50, int(arc_size or 10)))
    target_sec = max(60, min(3600, int(target_episode_seconds or 180)))

    idx = index_novel_structure(raw)
    b_start = idx["body_start"]
    b_end = idx["body_end"]
    body_len = max(1, b_end - b_start)
    chapters = idx["chapters"]
    ch_starts = [c["char_start"] for c in chapters]

    # 计算 eps + 1 个严格单调非降边界点（当正文极短 body_len < eps 时绝不产生 char_start > char_end 倒置）
    bounds = [b_start]
    step = float(body_len) / float(eps)
    for k in range(1, eps):
        ideal = int(round(b_start + k * step))
        prev = bounds[-1]
        if body_len >= eps:
            rem = eps - k
            min_p = min(b_end - rem, prev + max(1, int(step * 0.45)))
            max_p = max(min_p, min(b_end - rem, prev + max(2, int(step * 1.55))))
            snapped = _snap_boundary(raw, ideal, min_p, max_p)
            bounds.append(max(prev + 1, min(b_end - rem, snapped)))
        else:
            bounds.append(max(prev, min(b_end, ideal)))
    bounds.append(b_end)

    density = float(body_len) / float(eps)
    if density >= 1500:
        adapt_mode = "compress"
    elif density >= 700:
        adapt_mode = "balanced"
    else:
        adapt_mode = "expand_drama"

    episodes: List[Dict[str, Any]] = []
    arcs: List[Dict[str, Any]] = []
    arc_map: Dict[int, Dict[str, Any]] = {}

    for ep in range(1, eps + 1):
        cs = bounds[ep - 1]
        ce = bounds[ep]
        ov = max(b_start, cs - 80) if ep > 1 else cs
        arc_no = ((ep - 1) // arc_sz) + 1
        pos_in_arc = ((ep - 1) % arc_sz) + 1
        beat_key = min(10, max(1, int(round(pos_in_arc * 10.0 / float(arc_sz)))))
        beat_tag, cliff_lv, default_mood = ARC_BEAT_TABLE[beat_key]
        season_no = ((ep - 1) // 100) + 1

        if chapters:
            c1 = max(0, bisect.bisect_right(ch_starts, cs) - 1)
            c2 = max(c1, bisect.bisect_right(ch_starts, max(cs, ce - 1)) - 1)
            ch_start_no = chapters[c1]["chapter_no"]
            ch_end_no = chapters[c2]["chapter_no"]
            ch_title = chapters[c1]["title"]
        else:
            ch_start_no = 1
            ch_end_no = 1
            ch_title = "正文"

        est_shots = max(14, min(36, int(round(target_sec / 6.5))))
        ep_rec = {
            "season_no": season_no,
            "arc_no": arc_no,
            "pos_in_arc": pos_in_arc,
            "episode_no": ep,
            "char_start": cs,
            "char_end": ce,
            "overlap_start": ov,
            "char_count": max(0, ce - cs),
            "chapter_start": ch_start_no,
            "chapter_end": ch_end_no,
            "chapter_title": ch_title,
            "emotion_tag": beat_tag,
            "bgm_mood": default_mood,
            "cliffhanger_level": cliff_lv,
            "est_duration_sec": target_sec,
            "est_shots": est_shots,
            "status": "planned",
        }
        episodes.append(ep_rec)

        if arc_no not in arc_map:
            a_rec = {
                "arc_no": arc_no,
                "season_no": season_no,
                "start_episode": ep,
                "end_episode": ep,
                "chapter_start": ch_start_no,
                "chapter_end": ch_end_no,
                "title": "第 %d 单元（E%03d–E%03d · %s）" % (arc_no, ep, min(eps, ep + arc_sz - 1), ch_title[:16]),
            }
            arc_map[arc_no] = a_rec
            arcs.append(a_rec)
        else:
            arc_map[arc_no]["end_episode"] = ep
            arc_map[arc_no]["chapter_end"] = ch_end_no

    return {
        "total_episodes": eps,
        "season_count": ((eps - 1) // 100) + 1,
        "arc_size": arc_sz,
        "arc_count": len(arcs),
        "total_chars": idx["total_chars"],
        "body_chars": body_len,
        "chapter_count": idx["chapter_count"],
        "chars_per_episode": round(density, 1),
        "adapt_mode": adapt_mode,
        "est_total_hours": round((eps * target_sec) / 3600.0, 2),
        "est_total_shots": sum(e["est_shots"] for e in episodes),
        "genre": genre,
        "arcs": arcs,
        "episodes": episodes,
    }


def slice_by_plan(full_text: str, ep_plan: Dict[str, Any]) -> str:
    """按 episode_plan 精准提取本集原著切片（含 80 字只读前情衔接预览）。"""
    raw = str(full_text or "")
    cs = int(ep_plan.get("char_start") or 0)
    ce = int(ep_plan.get("char_end") or len(raw))
    ov = int(ep_plan.get("overlap_start") if ep_plan.get("overlap_start") is not None else cs)
    prev_bridge = raw[ov:cs].strip() if ov < cs else ""
    body = raw[cs:ce].strip()
    if prev_bridge:
        return "【前情衔接只读】%s\n【本集改编正文（第 %d 集 · %s）】\n%s" % (
            prev_bridge, int(ep_plan.get("episode_no") or 1), ep_plan.get("emotion_tag") or "", body)
    return "【本集改编正文（第 %d 集 · %s）】\n%s" % (
        int(ep_plan.get("episode_no") or 1), ep_plan.get("emotion_tag") or "", body)
