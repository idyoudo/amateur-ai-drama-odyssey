"""Stage 0.5 Showrunner 剧本围读与台词精修门（Table-Read & Dialogue Polish Gate）。

第一性原理：
- 头部番茄/红果短剧在进入分镜之前，必经一次「总编剧围读（Table-Read）」：
  1. 掐表控字数：按语速预算（`fast_hook` ≤15 字 / `warm_engaging` ≤18 字 / `cinematic_beat` ≤22 字）砍掉冗长说明文与播音腔，
     保证每句台词落在 2.0–3.2s 黄金爽感节奏内，彻底杜绝超长字幕挤压画面与口型拖沓；
  2. 黄金 3 秒冷开场：严禁第 1 场以慢节奏景物描写/「很久以前」式铺垫开篇，必须立刻抛冲突/悬念/高颜值萌点；
  3. 角色声线分化与去书卷气：剔除「众所周知、总而言之、命运的齿轮」等 AI 播音腔，让人物当面短打交锋；
  4. 情绪与 BGM 词表对齐：将 `bgm_mood` 规范化到 `retention.VALID_BGM_MOODS` 封闭集合。
"""
import copy
import json
import re
from typing import Any, Dict, List, Optional, Tuple

from film import acting as acting_mod
from film import safety as safety_mod
from film.script import retention as retention_mod

_PACING_CHAR_BUDGET = {
    "fast_hook": 15,
    "warm_engaging": 18,
    "cinematic_beat": 22,
}

_SLOW_OPENING_PATTERNS = (
    "很久以前", "从前有", "清晨的阳光洒在", "阳光洒在", "这一天风和日丽",
    "介绍一下", "平时总是", "安静的早晨", "宁静的午后",
)

_AI_CLICHE_PATTERNS = (
    "众所周知", "其实我一直", "总而言之", "作为一名", "你要明白",
    "不仅如此", "命运的齿轮", "综上所述", "由此可见",
)

_BGM_ALIAS_MAP = {
    "suspense": "mystery_tension",
    "tension": "mystery_tension",
    "thriller": "mystery_tension",
    "conflict": "confrontation_high",
    "angry": "confrontation_high",
    "slap": "confrontation_high",
    "cold": "humiliation_cold",
    "humiliation": "humiliation_cold",
    "payoff": "payoff_rise",
    "triumph": "payoff_rise",
    "warm": "warm_memory",
    "healing": "warm_memory",
    "cute": "warm_memory",
    "sad": "emotional_tear",
    "tear": "emotional_tear",
    "epic": "fantasy_epic",
    "romance": "romantic_pull",
}


def spoken_char_budget(narrative_pacing: str = "warm_engaging") -> int:
    """返回不同叙事节奏下的单句台词推荐上限字数（不含标点）。"""
    pk = str(narrative_pacing or "warm_engaging").strip().lower()
    return int(_PACING_CHAR_BUDGET.get(pk, 18))


def _core_len(line: str) -> int:
    return len(re.sub(r"[\s，。！？；：、,.!?;:…—\"'“”]+", "", str(line or "")))


def _normalize_bgm_mood(mood: str) -> str:
    m = str(mood or "").strip().lower()
    if m in retention_mod.VALID_BGM_MOODS:
        return m
    if m in _BGM_ALIAS_MAP:
        return _BGM_ALIAS_MAP[m]
    return "mystery_tension"


def _tighten_spoken_line(line: str, budget: int) -> str:
    """确定性压缩超长书面台词到口语短打预算内（保留核心冲突子句，不截断半个词）。"""
    raw = str(line or "").strip()
    if not raw:
        return ""
    # 剔除典型 AI 播音腔前缀
    for cliche in _AI_CLICHE_PATTERNS:
        raw = raw.replace(cliche + "，", "").replace(cliche, "")
    raw = raw.strip(" ，、；")
    if _core_len(raw) <= budget + 4:
        return raw
    # 按句末/逗号分句，优先保留最具冲击力的前 1–2 个短句直到触达预算
    parts = [p.strip() for p in re.split(r"([，。！？；…]+)", raw) if p.strip()]
    acc = ""
    i = 0
    while i < len(parts):
        seg = parts[i]
        punct = parts[i + 1] if (i + 1 < len(parts) and re.match(r"^[，。！？；…]+$", parts[i + 1])) else ""
        step = seg + punct
        if not acc:
            acc = step
        elif _core_len(acc + step) <= budget + 4:
            acc += step
        else:
            break
        i += 2 if punct else 1
    acc = acc.strip()
    if _core_len(acc) > budget + 6:
        # 仍超长则按字截断并补感叹/句号
        kept = []
        cnt = 0
        for ch in acc:
            kept.append(ch)
            if not re.match(r"[\s，。！？；：、,.!?;:…—\"'“”]", ch):
                cnt += 1
            if cnt >= budget + 2:
                break
        acc = "".join(kept).rstrip("，、；：") + "！"
    return acc


def audit_script_for_table_read(
    scenes: List[Dict[str, Any]],
    narrative_pacing: str = "fast_hook",
) -> Dict[str, Any]:
    """对剧本场次执行 Stage 0.5 确定性围读体检，输出问题清单与口语节奏统计。"""
    budget = spoken_char_budget(narrative_pacing)
    issues: List[Dict[str, Any]] = []
    total_lines = 0
    over_budget_lines = 0
    bookish_lines = 0

    scene_list = [s for s in (scenes or []) if isinstance(s, dict)]
    if scene_list:
        s0 = scene_list[0]
        s0_event = str(s0.get("event") or "")
        if any(p in s0_event for p in _SLOW_OPENING_PATTERNS):
            issues.append({
                "code": "TR_SLOW_OPENING",
                "scene_no": int(s0.get("number") or 1),
                "detail": "第1场开篇命中慢热/旁白式铺垫，违背黄金3秒冷开场法则",
            })
        s0_turns = s0.get("dialogue_turns") if isinstance(s0.get("dialogue_turns"), list) else []
        if not s0_turns and not str(s0.get("dialogue_sample") or "").strip():
            issues.append({
                "code": "TR_SILENT_OPENING",
                "scene_no": int(s0.get("number") or 1),
                "detail": "第1场缺少开篇钩子台词，前3秒易流失观众",
            })

    for idx, sc in enumerate(scene_list):
        sc_no = int(sc.get("number") or (idx + 1))
        mood = str(sc.get("bgm_mood") or "").strip().lower()
        if mood and mood not in retention_mod.VALID_BGM_MOODS:
            issues.append({
                "code": "TR_INVALID_BGM_MOOD",
                "scene_no": sc_no,
                "detail": "bgm_mood=%r 不在标准情绪色板集合内" % mood,
            })
        turns = sc.get("dialogue_turns") if isinstance(sc.get("dialogue_turns"), list) else []
        for ti, t in enumerate(turns):
            if not isinstance(t, dict):
                continue
            line = str(t.get("line") or "").strip()
            if not line:
                continue
            total_lines += 1
            clen = _core_len(line)
            if clen > budget + 4:
                over_budget_lines += 1
                issues.append({
                    "code": "TR_LINE_OVER_BUDGET",
                    "scene_no": sc_no,
                    "turn_idx": ti,
                    "detail": "第%d场第%d句台词 %d 字超过 %s 节奏预算(%d+4字)" % (
                        sc_no, ti + 1, clen, narrative_pacing, budget
                    ),
                })
            book_hit = acting_mod.detect_book_reading_dialogue(line)
            if book_hit:
                bookish_lines += 1
                issues.append({
                    "code": "TR_BOOKISH_DIALOGUE",
                    "scene_no": sc_no,
                    "turn_idx": ti,
                    "detail": book_hit,
                })

    return {
        "ok": len(issues) == 0,
        "budget_chars": budget,
        "narrative_pacing": narrative_pacing,
        "total_lines": total_lines,
        "over_budget_lines": over_budget_lines,
        "bookish_lines": bookish_lines,
        "issues": issues,
    }


def run_table_read_polish(
    title: str,
    genre: str,
    scenes: List[Dict[str, Any]],
    narrative_pacing: str = "fast_hook",
    text_adapter: Any = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """执行 Stage 0.5 Showrunner 围读与台词精修（支持真实 LLM 精修 + 确定性节奏收口）。"""
    budget = spoken_char_budget(narrative_pacing)
    working = copy.deepcopy(list(scenes or []))
    before_audit = audit_script_for_table_read(working, narrative_pacing=narrative_pacing)

    llm_used = False
    usage: Dict[str, Any] = {}
    elapsed_ms = 0

    has_real_llm = (
        text_adapter is not None
        and not getattr(text_adapter, "is_mock", False)
        and type(text_adapter).__name__ != "MockProvider"
        and len(working) > 0
    )
    if has_real_llm:
        sys_p = (
            "你是头部竖屏短剧（红果/抖音/番茄漫剧）总编剧 Showrunner，正在进行分镜前的 Stage 0.5 剧本围读精修。\n"
            "硬性原则：\n"
            "1) 每句对白严格控制在 %d 字以内（口语短打、带人物性格与潜台词，彻底删掉播音腔与解释性说明文）；\n"
            "2) 第 1 场前 3 秒必须以强画面动作/冲突钩子冷开场，严禁「很久以前/清晨阳光洒在」式慢铺垫；\n"
            "3) 严格保留原有场次数量、number、location_id、location、characters 与说话人 speaker 身份，不擅自增删人物或改换地点；\n"
            "4) 最后一场结尾保持高悬念或强情绪爆点，严禁平淡收尾；\n"
            "5) bgm_mood 仅使用标准值：mystery_tension / confrontation_high / humiliation_cold / payoff_rise / warm_memory / emotional_tear / fantasy_epic / romantic_pull。\n"
            "只输出严格 JSON（禁止 Markdown 代码块）：{\"scenes\": [...]}" % budget
        )
        usr_p = json.dumps({
            "title": str(title or ""),
            "genre": str(genre or ""),
            "narrative_pacing": narrative_pacing,
            "spoken_char_budget": budget,
            "audit_issues": before_audit["issues"][:12],
            "scenes": working,
        }, ensure_ascii=False)
        try:
            sub = text_adapter.submit({
                "system_prompt": sys_p,
                "prompt": usr_p,
                "enable_thinking": True,
                "json_mode": True,
                "max_tokens": 3600,
            })
            txt = safety_mod._extract_ai_text(sub)
            fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", txt)
            cand = fence.group(1).strip() if fence else txt
            parsed = json.loads(cand)
            new_scenes = parsed.get("scenes") if isinstance(parsed, dict) else (parsed if isinstance(parsed, list) else None)
            if isinstance(new_scenes, list) and len(new_scenes) == len(working):
                merged = []
                for orig, upd in zip(working, new_scenes):
                    if not isinstance(upd, dict):
                        merged.append(orig)
                        continue
                    item = dict(orig)
                    for k in ("event", "goal", "conflict", "result", "bgm_mood", "sfx_cue", "dialogue_sample"):
                        if upd.get(k) not in (None, ""):
                            item[k] = upd[k]
                    if isinstance(upd.get("dialogue_turns"), list) and upd["dialogue_turns"]:
                        item["dialogue_turns"] = upd["dialogue_turns"]
                    merged.append(item)
                working = merged
                llm_used = True
                usage = dict(sub.get("usage") or {})
                elapsed_ms = int(sub.get("elapsed_ms") or 0)
        except Exception:  # noqa: BLE001
            pass

    # 确定性兜底精修：规范 bgm_mood、收口超长书面台词、剥离第 1 场慢铺垫前缀
    lines_tightened = 0
    for idx, sc in enumerate(working):
        if not isinstance(sc, dict):
            continue
        sc["bgm_mood"] = _normalize_bgm_mood(sc.get("bgm_mood") or "mystery_tension")
        if idx == 0:
            ev = str(sc.get("event") or "").strip()
            for pat in _SLOW_OPENING_PATTERNS:
                if pat in ev:
                    ev = ev.replace(pat, "").strip(" ，。、")
            if ev:
                sc["event"] = ev
        turns = sc.get("dialogue_turns")
        if isinstance(turns, list):
            for t in turns:
                if not isinstance(t, dict):
                    continue
                old_line = str(t.get("line") or "").strip()
                if not old_line:
                    continue
                new_line = _tighten_spoken_line(old_line, budget)
                if new_line != old_line:
                    t["line"] = new_line
                    lines_tightened += 1
            if turns and isinstance(turns[0], dict) and turns[0].get("line"):
                sc["dialogue_sample"] = str(turns[0]["line"])
        elif str(sc.get("dialogue_sample") or "").strip():
            old_ds = str(sc["dialogue_sample"]).strip()
            new_ds = _tighten_spoken_line(old_ds, budget)
            if new_ds != old_ds:
                sc["dialogue_sample"] = new_ds
                lines_tightened += 1

    after_audit = audit_script_for_table_read(working, narrative_pacing=narrative_pacing)
    report = {
        "applied": True,
        "llm_used": llm_used,
        "narrative_pacing": narrative_pacing,
        "budget_chars": budget,
        "lines_tightened": lines_tightened,
        "issues_before": len(before_audit["issues"]),
        "issues_after": len(after_audit["issues"]),
        "after_audit": after_audit,
        "usage": usage,
        "elapsed_ms": elapsed_ms,
    }
    return working, report
