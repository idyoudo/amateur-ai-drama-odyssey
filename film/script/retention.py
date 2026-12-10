"""商业顶流短剧 5 维确定性观赏性评分器（Retention & Entertainment Scorer）。

纯 Python（兼容 3.9.6），零外部依赖，确定性可复测。
按商业短剧（红果 / ReelShort / AI 漫剧）留存规律，对单集剧本与分镜打出 0–100 分：
  1. hook_power (0–20)         — 黄金 3 秒开篇冲击力（硬否决线 ≥12）
  2. conflict_density (0–20)   — 冲突密度与位势翻转
  3. dialogue_sharpness (0–20) — 对白短打交锋与去播音腔
  4. emotional_arc (0–20)      — 情绪色板切换与张力起伏
  5. cliffhanger_pull (0–20)   — 结尾强卡点与禁闭合平收（硬否决线 ≥12）
放行标准：total >= 72 且 hook_power >= 12 且 cliffhanger_pull >= 12。
"""
import re
from typing import Any, Dict, List, Optional

VALID_HOOK_TYPES = {
    "in_medias_res_crisis", "status_humiliation", "result_first",
    "secret_reveal_tease", "countdown_ultimatum",
}
VALID_CLIFF_TYPES = {
    "last_second_reversal", "identity_bomb", "interrupted_crisis",
    "betrayal_stab", "bigger_threat",
}
VALID_BGM_MOODS = {
    "mystery_tension", "conflict_hype", "emotional_tear",
    "fantasy_epic", "romantic_pull",
    "confrontation_high", "humiliation_cold", "payoff_rise", "warm_memory",
}

_HOOK_ACTION_WORDS = (
    "抽打", "掐", "跪", "炸", "刀", "血", "滚", "退婚", "当众", "冲进", "破门",
    "砸", "曝光", "抢", "碎纸机", "枪", "推开", "撕", "巴掌", "死", "弹窗", "异变",
    "消失", "裂开", "警报", "失控", "震碎", "扑",
)
_SLOW_OPENING_BLACKLIST = (
    "很久以前", "清晨的阳光", "阳光洒在", "介绍一下", "这一天风和日丽", "平时总是", "从前有",
)
_INFO_GAP_WORDS = (
    "竟是", "居然", "竟然", "只剩", "倒计时", "真相", "秘密", "为什么", "谁", "到底",
    "不可能", "怎么会", "密码", "隐藏", "身份", "骗局",
)
_SHARP_DIALOGUE_WORDS = (
    "凭什么", "闭嘴", "做梦", "证据", "敢", "休想", "跪", "放开", "别碰", "滚",
    "错了", "真相", "不是", "谁", "别动", "知道", "藏", "怕", "骗",
)
_AI_LECTURE_BLACKLIST = (
    "众所周知", "其实我一直", "总而言之", "作为一名", "你要明白", "不仅如此", "命运的齿轮",
    "综上所述", "由此可见",
)
_FLAT_ENDING_BLACKLIST = (
    "各自离开", "松了口气", "回家休息", "一切恢复平静", "明天再说", "微笑着转身",
    "夜色渐深", "相视一笑", "慢慢睡去", "平静地结束",
)
_CLIFF_SIGNAL_WORDS = (
    "真相", "身份", "推门", "破门", "来电", "枪", "血", "反杀", "觉醒", "背叛",
    "别动", "你是谁", "竟是", "监控", "遗嘱", "冷笑", "黑影", "红眼", "裂隙",
    "全息", "悬浮", "倒计时", "突然", "凝视", "僵住", "打断", "谁在", "看我", "另一面",
)
_POS_EMO_WORDS = ("反杀", "笑", "亮", "赢", "突破", "震撼", "温暖", "蛋糕", "生日", "守护", "觉醒", "爽")
_NEG_EMO_WORDS = ("怒", "血", "碎", "跪", "辱", "骂", "撕", "崩溃", "瘫", "痛", "绝望", "怕", "暗", "冷")


def _bigrams(text: str):
    s = re.sub(r"[\s，。！？；：、,.!?;:\-\(\)（）\"'“”]+", "", str(text or ""))
    if len(s) < 2:
        return {s} if s else set()
    return {s[i:i + 2] for i in range(len(s) - 1)}


def _jaccard(a: str, b: str) -> float:
    sa, sb = _bigrams(a), _bigrams(b)
    if not sa or not sb:
        return 0.0
    return float(len(sa & sb)) / float(len(sa | sb))


def _scene_valence(sc: Dict[str, Any]) -> float:
    txt = " ".join(str(sc.get(k) or "") for k in ("event", "conflict", "result"))
    pos = sum(1 for w in _POS_EMO_WORDS if w in txt)
    neg = sum(1 for w in _NEG_EMO_WORDS if w in txt)
    tot = pos + neg
    if tot == 0:
        return 0.0
    return max(-1.0, min(1.0, float(pos - neg) / float(max(2, tot))))


def score_short_drama(
    outline: Dict[str, Any],
    shots: Optional[List[Dict[str, Any]]] = None,
    episode_plan: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """对单集短剧剧本与可选分镜执行 5 维确定性打分（0–100）。"""
    scenes = list((outline or {}).get("scenes") or [])
    oh_raw = (outline or {}).get("opening_hook")
    oh = oh_raw if isinstance(oh_raw, dict) else ({"visual_shock": str(oh_raw).strip(), "hook_line": str(oh_raw).strip()} if str(oh_raw or "").strip() else {})
    ec_raw = (outline or {}).get("ending_cliffhanger")
    ec = ec_raw if isinstance(ec_raw, dict) else ({"freeze_visual": str(ec_raw).strip(), "last_line": str(ec_raw).strip()} if str(ec_raw or "").strip() else {})
    shot_list = list(shots or [])
    issues: List[Dict[str, Any]] = []

    if not scenes:
        zero_dims = {k: 0 for k in ("hook_power", "conflict_density", "dialogue_sharpness", "emotional_arc", "cliffhanger_pull")}
        return {
            "ok": False, "passed": False, "total_score": 0, "total": 0,
            "dimensions": zero_dims, "scores": zero_dims,
            "issues": [{"dim": "structure", "severity": "blocker", "msg": "剧本无任何场次"}],
            "repair_instruction": "请输出 4–5 个强冲突核心大场剧本。",
        }

    first_sc = scenes[0]
    last_sc = scenes[-1]

    # ---------- 1. 黄金钩子力 (0-20) ----------
    d_hook = 0.0
    if isinstance(oh, dict) and oh.get("visual_shock") and oh.get("hook_line"):
        d_hook += 4.0 if str(oh.get("hook_type") or "") in VALID_HOOK_TYPES else 2.5
    elif str(first_sc.get("event") or "").strip():
        d_hook += 1.5

    if shot_list:
        s0 = shot_list[0]
        c0 = s0.get("continuity") or {}
        dur0 = int(c0.get("duration_target_ms") or (int(s0.get("duration") or 3) * 1000))
        if dur0 <= 3300 and c0.get("transition_in") != "fade_from_black" and (s0.get("dialogue") or s0.get("size") in ("MCU", "CU", "ECU")):
            d_hook += 6.0
        elif dur0 <= 3800:
            d_hook += 3.0
        else:
            issues.append({"dim": "hook_power", "severity": "blocker", "msg": "第 1 镜节奏偏慢（%dms 或含黑场淡入），未实现黄金3秒直入" % dur0})
    else:
        t0 = ((first_sc.get("dialogue_turns") or [{}])[0].get("line") if first_sc.get("dialogue_turns") else first_sc.get("dialogue_sample")) or oh.get("hook_line") or ""
        t0_len = len(re.sub(r"[\s，。！？、,.!?]+", "", str(t0)))
        if 4 <= t0_len <= 20:
            d_hook += 6.0
        elif t0_len > 0:
            d_hook += 3.5

    hook_txt = " ".join([str(oh.get("visual_shock") or ""), str(oh.get("hook_line") or ""), str(first_sc.get("event") or ""), str(first_sc.get("conflict") or "")])
    if any(w in hook_txt for w in _HOOK_ACTION_WORDS):
        d_hook += 3.0
    else:
        issues.append({"dim": "hook_power", "severity": "warn", "msg": "开场第 1 场视觉冲突词偏弱，建议前 3 秒直接抛出强动作/奇观"})
    if not any(w in hook_txt for w in _SLOW_OPENING_BLACKLIST):
        d_hook += 3.0
    else:
        issues.append({"dim": "hook_power", "severity": "blocker", "msg": "开场命中慢热铺垫黑名单，请删去背景介绍直接进冲突"})

    info_gap_txt = str(oh.get("info_gap") or first_sc.get("info_gap") or "")
    if len(info_gap_txt) >= 6 or any(w in hook_txt for w in _INFO_GAP_WORDS) or "？" in hook_txt or "?" in hook_txt:
        d_hook += 4.0
    else:
        d_hook += 1.5
    d_hook = min(20.0, round(d_hook, 1))

    # ---------- 2. 冲突密度与反转 (0-20) ----------
    d_conf = 0.0
    valid_c = sum(1 for sc in scenes if len(str(sc.get("conflict") or "").strip()) >= 6 and str(sc.get("conflict") or "").strip() != "冲突")
    cov = float(valid_c) / float(len(scenes))
    d_conf += 5.0 * min(1.0, cov / 0.9)

    shifts = [str(sc.get("power_shift") or "").strip() for sc in scenes if str(sc.get("power_shift") or "").strip()]
    flips = sum(1 for i in range(1, len(shifts)) if shifts[i] != shifts[i - 1])
    if flips >= 2:
        d_conf += 6.0
    elif flips == 1:
        d_conf += 4.0
    else:
        # 兼容未显式填 power_shift 的剧本：按 result 是否含转折推进给基础分
        real_res = sum(1 for sc in scenes if len(str(sc.get("result") or "").strip()) >= 8)
        d_conf += 4.0 if real_res >= max(3, len(scenes) - 1) else 2.0

    max_sim = 0.0
    for i in range(1, len(scenes)):
        a = str(scenes[i - 1].get("conflict") or "") + str(scenes[i - 1].get("result") or "")
        b = str(scenes[i].get("conflict") or "") + str(scenes[i].get("result") or "")
        max_sim = max(max_sim, _jaccard(a, b))
    if max_sim < 0.45:
        d_conf += 5.0
    elif max_sim < 0.65:
        d_conf += 3.0
    else:
        issues.append({"dim": "conflict_density", "severity": "warn", "msg": "相邻场次冲突重复度过高（%.2f），存在原地注水" % max_sim})

    twist_cnt = sum(1 for sc in scenes if sc.get("info_gap") or sc.get("beat_role") in ("midpoint_twist", "payoff_or_reversal", "cliffhanger_cut"))
    if twist_cnt >= max(2, len(scenes) // 2):
        d_conf += 4.0
    else:
        d_conf += 2.5 if len(scenes) >= 4 else 1.5
    d_conf = min(20.0, round(d_conf, 1))

    # ---------- 3. 对白交锋度 (0-20) ----------
    d_dlg = 0.0
    all_lines: List[str] = []
    switch_hits = 0
    switch_total = 0
    speakers_seen = set()
    for sc in scenes:
        turns = sc.get("dialogue_turns") if isinstance(sc.get("dialogue_turns"), list) else []
        if not turns and sc.get("dialogue_sample"):
            turns = [{"speaker": sc.get("speaker") or "", "line": sc.get("dialogue_sample")}]
        prev_sp = ""
        for t in turns:
            ln = str((t or {}).get("line") or "").strip()
            sp = str((t or {}).get("speaker") or "").strip()
            if not ln:
                continue
            all_lines.append(ln)
            if sp:
                speakers_seen.add(sp)
                if prev_sp:
                    switch_total += 1
                    if sp != prev_sp:
                        switch_hits += 1
                prev_sp = sp

    if switch_total >= max(2, len(scenes) - 1) and len(speakers_seen) >= 2:
        sw_ratio = float(switch_hits) / float(max(1, switch_total))
        d_dlg += 6.0 if sw_ratio >= 0.75 else (4.0 if sw_ratio >= 0.5 else 2.0)
    else:
        issues.append({"dim": "dialogue_sharpness", "severity": "warn", "msg": "多轮 A/B 交替对白偏少，建议每场 2–4 轮短打交锋"})
        d_dlg += 2.0 if all_lines else 0.0

    if all_lines:
        good_len = sum(1 for ln in all_lines if 4 <= len(re.sub(r"[\s，。！？；：、,.!?;:…—]+", "", ln)) <= 24)
        long_cnt = sum(1 for ln in all_lines if len(ln) > 34)
        len_ratio = float(good_len) / float(len(all_lines))
        d_dlg += max(0.0, (5.0 if len_ratio >= 0.75 else 3.0) - long_cnt * 1.5)
        sharp_cnt = sum(1 for ln in all_lines if any(p in ln for p in ("？", "?", "！", "!", "……", "——")) or any(w in ln for w in _SHARP_DIALOGUE_WORDS))
        sharp_ratio = float(sharp_cnt) / float(len(all_lines))
        d_dlg += 5.0 if sharp_ratio >= 0.4 else (3.0 if sharp_ratio >= 0.2 else 1.5)
        lecture_hits = sum(1 for ln in all_lines if any(b in ln for b in _AI_LECTURE_BLACKLIST))
        d_dlg += max(0.0, 4.0 - lecture_hits * 2.0)
        if lecture_hits:
            issues.append({"dim": "dialogue_sharpness", "severity": "warn", "msg": "台词命中 %d 处播音/说教腔黑名单" % lecture_hits})
    d_dlg = min(20.0, round(d_dlg, 1))

    # ---------- 4. 情绪起伏与节奏 (0-20) ----------
    d_emo = 0.0
    moods = {str(sc.get("bgm_mood") or "").strip() for sc in scenes if str(sc.get("bgm_mood") or "").strip()}
    if len(moods) >= 2:
        d_emo += 5.0
    else:
        d_emo += 2.5
        issues.append({"dim": "emotional_arc", "severity": "warn", "msg": "全集 bgm_mood 单一，建议至少包含 2 种情绪切换以拉大张力"})

    vals = [_scene_valence(sc) for sc in scenes]
    span = (max(vals) - min(vals)) if vals else 0.0
    if span >= 0.6:
        d_emo += 5.0
    elif span >= 0.25:
        d_emo += 3.5
    else:
        d_emo += 2.0

    if shot_list:
        sizes = {str(s.get("size") or "") for s in shot_list if s.get("size")}
        consec_bad = any(
            shot_list[i].get("size") == shot_list[i - 1].get("size") == shot_list[i - 2].get("size")
            for i in range(2, len(shot_list))
        )
        d_emo += (3.0 if len(sizes) >= 3 and not consec_bad else 1.5)
        durs = [int((s.get("continuity") or {}).get("duration_target_ms") or (int(s.get("duration") or 3) * 1000)) for s in shot_list]
        var_ok = (max(durs) - min(durs)) >= 600 if len(durs) >= 3 else True
        d_emo += 3.0 if var_ok else 1.5
    else:
        d_emo += 5.0 if 3 <= len(scenes) <= 6 else 2.5

    d_emo += 4.0 if (episode_plan is None or any(sc.get("beat_role") for sc in scenes) or len(scenes) >= 4) else 2.5
    d_emo = min(20.0, round(d_emo, 1))

    # ---------- 5. 结尾留存卡点 (0-20) ----------
    d_cliff = 0.0
    if isinstance(ec, dict) and ec.get("freeze_visual") and ec.get("last_line"):
        d_cliff += 4.0 if str(ec.get("cliff_type") or "") in VALID_CLIFF_TYPES else 2.5
    elif str(last_sc.get("result") or "").strip():
        d_cliff += 2.0

    cliff_txt = " ".join([
        str(ec.get("freeze_visual") or ""), str(ec.get("last_line") or ""),
        str(ec.get("unresolved_question") or ""),
        str(last_sc.get("result") or ""),
        str(((last_sc.get("dialogue_turns") or [{}])[-1].get("line")) if last_sc.get("dialogue_turns") else (last_sc.get("dialogue_sample") or "")),
    ])
    if any(w in cliff_txt for w in _FLAT_ENDING_BLACKLIST):
        issues.append({"dim": "cliffhanger_pull", "severity": "blocker", "msg": "结尾命中闭合平收黑名单，必须改为强悬念/突发反转断章"})
    else:
        d_cliff += 6.0

    if any(w in cliff_txt for w in _CLIFF_SIGNAL_WORDS) or "？" in cliff_txt or "……" in cliff_txt or "!" in cliff_txt or "！" in cliff_txt:
        d_cliff += 6.0
    else:
        d_cliff += 2.0
        issues.append({"dim": "cliffhanger_pull", "severity": "warn", "msg": "结尾悬念信号偏弱，建议卡在真相半揭/破门/反杀瞬间"})

    if shot_list:
        sl = shot_list[-1]
        cl = sl.get("continuity") or {}
        if sl.get("size") in ("CU", "ECU") or cl.get("sfx_cue") == "cliff_sting" or cl.get("is_cliffhanger"):
            d_cliff += 4.0
        else:
            d_cliff += 2.0
    else:
        d_cliff += 4.0 if (ec.get("freeze_visual") or len(str(last_sc.get("result") or "")) >= 12) else 2.0
    d_cliff = min(20.0, round(d_cliff, 1))

    total = round(d_hook + d_conf + d_dlg + d_emo + d_cliff, 1)
    ok = (total >= 72.0) and (d_hook >= 12.0) and (d_cliff >= 12.0) and not any(x["severity"] == "blocker" for x in issues)

    dims = {
        "hook_power": d_hook,
        "conflict_density": d_conf,
        "dialogue_sharpness": d_dlg,
        "emotional_arc": d_emo,
        "cliffhanger_pull": d_cliff,
    }
    report = {
        "ok": ok,
        "passed": ok,
        "total_score": total,
        "total": total,
        "dimensions": dims,
        "scores": dims,
        "issues": issues,
        "scene_count": len(scenes),
        "dialogue_lines": len(all_lines),
        "bgm_moods": sorted(moods),
    }
    report["repair_instruction"] = build_repair_instruction(report)
    return report


def build_repair_instruction(report: Dict[str, Any]) -> str:
    """根据 5 维得分与问题列表生成可直接拼入 LLM 的靶向改稿指令。"""
    if report.get("ok"):
        return ""
    dims = report.get("dimensions") or {}
    parts = []
    if dims.get("hook_power", 20) < 12:
        parts.append("【黄金3秒强化】删去开场环境铺垫，第1场第1镜直接切入冲突/奇观最高点并配8-16字劈脸强台词，填写合法 opening_hook。")
    if dims.get("conflict_density", 20) < 11:
        parts.append("【冲突反转强化】全集4-5场必须设计至少2次强弱位势反转（power_shift 变化），相邻场次冲突严禁复读。")
    if dims.get("dialogue_sharpness", 20) < 11:
        parts.append("【对白交锋强化】每场至少2-4轮 A/B 交替短打对话（每句6-22字），删去说教播音腔。")
    if dims.get("emotional_arc", 20) < 10:
        parts.append("【情绪起伏强化】全集至少使用2种不同 bgm_mood（如 humiliation_cold / mystery_tension 切 confrontation_high / payoff_rise / warm_memory），拉开情绪落差。")
    if dims.get("cliffhanger_pull", 20) < 12:
        parts.append("【结尾强卡点强化】删除一切平和离场结尾，把最后2秒卡在突发闯入/真相半露/绝境反杀特写定格，填写完整 ending_cliffhanger。")
    for it in (report.get("issues") or [])[:4]:
        if it.get("severity") == "blocker":
            parts.append("【阻断修正】" + str(it.get("msg") or ""))
    return "\n".join(parts)
