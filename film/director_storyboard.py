"""M4 AI 导演连续分镜引擎（Directorial Continuity Storyboarder）。

彻底取代机械取模（1 + n%3）、单人硬限制与抽象摘要切片，按「单场完整物理时间轴」生成高度连贯的结构化分镜：
1. 保留全剧唯一画风锁（visual_constitution.style_key）与场景锚点（location_id/location/day_night/weather）；
2. 支持多角色同框（characters[] 0–3 人），强制 speaker ∈ characters（非 VO 时），彻底杜绝音画人物错配；
3. 按时间因果输出 prev_state → visual_action → end_state 与 props_state，杜绝物理时间倒序；
4. 按台词长度动态计算剪辑净时长（duration_target_ms 1800–4500ms）与转场语义（hard_cut / dip_to_black / flash_white）；
5. 自动执行视觉层 IP 脱敏，并接入 film/preflight_qc.py 自检闭环。
"""
import json
import re
from typing import Any, Dict, List, Optional, Tuple

from film import acting as acting_mod, art_bible as art_bible_mod, enums, safety as safety_mod

_SIZE_ZH = {"WS": "全景", "LS": "远景", "MLS": "中远景", "MS": "中景", "MCU": "中近景", "CU": "特写", "ECU": "大特写"}
_ANGLE_ZH = {"eye_level": "平视", "low": "低机位仰拍", "high": "高机位俯拍", "over_shoulder": "过肩镜头", "dutch": "微倾构图"}
_VALID_SIZES = set(enums.SHOT_SIZES)
_VALID_ANGLES = set(enums.ANGLES)
_VALID_MOVES = set(enums.MOVES)
_VALID_TRANSITIONS = {"hard_cut", "fade_from_black", "dip_to_black", "flash_white", "dissolve"}
_VALID_SFX = {"none", "impact_boom", "riser_drop", "cliff_sting", "slap_hit"}

# 五大商业短剧情绪光影脚本（与 film/enums.py 光比/色温/面光对齐；严禁含 Q2 风格词；M5.3-F06 体积介质条件锁）
LIGHTING_COLOR_SCRIPTS = {
    "mystery_tension": {
        "mood": "mystery_tension",
        "key_cct": "4400K冷青主光",
        "fill_cct": "5600K微弱环境补光",
        "clock": "10点方向侧逆光",
        "face_pattern": "伦勃朗三角侧光",
        "ratio": "6:1高反差",
        "grade_preset": "mystery_teal",
    },
    "confrontation_high": {
        "mood": "confrontation_high",
        "key_cct": "5200K冷硬顶侧光",
        "fill_cct": "3200K低位暖红轮廓反光",
        "clock": "2点方向硬侧光",
        "face_pattern": "硬边分割光",
        "ratio": "8:1强压迫光比",
        "grade_preset": "confrontation_crush",
    },
    "humiliation_cold": {
        "mood": "humiliation_cold",
        "key_cct": "6500K惨白冷光",
        "fill_cct": "5600K低饱和暗影",
        "clock": "12点方向顶光",
        "face_pattern": "眼窝压暗冷光",
        "ratio": "4:1冷峻光比",
        "grade_preset": "humiliation_bleach",
    },
    "payoff_rise": {
        "mood": "payoff_rise",
        "key_cct": "3800K暖金主光",
        "fill_cct": "5000K冷蓝边缘轮廓光",
        "clock": "4点方向侧主光",
        "face_pattern": "立体暖金轮廓光",
        "ratio": "5:1戏剧光比",
        "grade_preset": "payoff_gold",
    },
    "warm_memory": {
        "mood": "warm_memory",
        "key_cct": "3200K柔和暖光",
        "fill_cct": "4200K漫射软补光",
        "clock": "9点方向斜柔光",
        "face_pattern": "柔和环绕面光",
        "ratio": "2:1轻柔光比",
        "grade_preset": "warm_amber",
    },
}

_VOLUMETRIC_MEDIA_KEYWORDS = ("暴雨", "大雨", "雨", "雾", "浓雾", "烟", "尘", "沙尘", "雪", "蒸汽")


_MOOD_ALIASES = {
    "conflict_hype": "confrontation_high",
    "emotional_tear": "warm_memory",
    "fantasy_epic": "payoff_rise",
    "mystery_cinematic": "mystery_tension",
}


_INTERIOR_LOC_KEYWORDS = ("室内", "房间", "办公室", "客厅", "厨房", "卧室", "审讯室", "电梯", "车内", "走廊", "大厅", "礼堂", "书房", "病房", "会议室", "实验室", "牢房", "酒馆", "咖啡馆", "阁楼", "地下室", "INT")


def resolve_lighting_script(bgm_mood, tod="", weather="", loc_name="", loc_lighting="", is_flashback=False):
    """按场景情绪/内外景/昼夜/天气解析结构化光影脚本：日间外景锁死 5400K 自然日光，室内戏锁死室内实用光，绝不互相打架。"""
    raw_mood = str(bgm_mood or "mystery_tension").strip()
    mood_key = _MOOD_ALIASES.get(raw_mood, raw_mood)
    if is_flashback:
        base = dict(LIGHTING_COLOR_SCRIPTS["warm_memory"])
        base["grade_preset"] = "flashback_desat"
    else:
        base = dict(LIGHTING_COLOR_SCRIPTS.get(mood_key) or LIGHTING_COLOR_SCRIPTS["mystery_tension"])
    tod_str = str(tod or "").strip()
    is_daytime = any(k in tod_str for k in ("日", "白天", "午", "上午", "下午", "晴", "晨")) and not any(k in tod_str for k in ("黄昏", "傍晚", "夕阳", "夜"))
    is_interior = any(k in str(loc_name or "") for k in _INTERIOR_LOC_KEYWORDS)
    env_probe = "%s %s %s" % (weather or "", loc_name or "", loc_lighting or "")
    has_media = any(k in env_probe for k in _VOLUMETRIC_MEDIA_KEYWORDS)
    clean_loc = str(loc_lighting or "").strip()
    if clean_loc and not has_media:
        clean_loc = clean_loc.replace("体积光", "侧逆轮廓光").replace("丁达尔", "清晰主光")

    if is_daytime and not is_flashback and not is_interior:
        # 日间外景连续场景强锁稳定太阳方向与 5400K 自然日光，防止 4 场戏跨度内从正午冷白跳成粉红夕阳！
        base["clock"] = "10点方向稳定自然日光"
        base["key_cct"] = "5400K恒定自然日光"
        base["grade_preset"] = "warm_amber" if mood_key in ("payoff_rise", "warm_memory") else base.get("grade_preset", "mystery_teal")
        clause_parts = [base["clock"], base["key_cct"], "场景光影色温前后一致"]
    elif is_interior and not is_flashback:
        # 室内场景严禁强塞室外日光，保持恒定室内主光源
        base["clock"] = "室内固定主光源方向"
        base["key_cct"] = clean_loc[:24] if clean_loc else base["key_cct"]
        clause_parts = [base["clock"], base["key_cct"], base["ratio"], "室内光色前后统一"]
    else:
        clause_parts = [base["clock"], base["key_cct"], base["face_pattern"], base["ratio"]]
    if has_media:
        clause_parts.append("空气介质轻薄光束层次")
    if clean_loc and not is_interior and not is_daytime and clean_loc not in clause_parts:
        clause_parts.append(clean_loc[:24])
    base["has_volumetric_media"] = has_media
    base["is_interior"] = is_interior
    base["prompt_clause"] = "、".join(p for p in clause_parts if p)
    return base


def _estimate_shot_ms(dialogue: str, is_establishing: bool = False, is_climax: bool = False, narrative_pacing: str = "") -> int:
    """按台词字数（4.2 字/秒 + 气口）、叙事节奏（fast_hook/warm_engaging/cinematic_beat）与戏剧位置计算目标净时长。"""
    t = str(dialogue or "").strip()
    is_fast = (str(narrative_pacing or "").strip().lower() == "fast_hook")
    if t:
        core_len = len(re.sub(r"[\s，。！？；：、,.!?;:\"“”'…\-]+", "", t))
        rate = 4.6 if is_fast else 4.2
        pad = 0.55 if is_fast else 0.75
        est = int((core_len / rate + pad) * 1000)
        hi = 3600 if is_fast else 4300
        lo = 2000 if is_fast else 2400
        return max(lo, min(hi, est))
    if is_fast:
        return 2000 if not is_establishing else 2200
    if is_climax:
        return 3000
    if is_establishing:
        return 2600
    return 2400


def _match_in_pool(name: str, pool: List[str]) -> str:
    n = str(name or "").strip()
    if not n:
        return ""
    # 两阶段匹配：1) 精确匹配优先；2) 子串/姓氏前缀匹配（长度 >= 2，避免单字或短名误伤长名）
    for p in pool:
        if n == p:
            return p
    if len(n) >= 2:
        for p in pool:
            if n in p or (len(p) >= 2 and p in n):
                return p
            if "·" in p and n == p.split("·", 1)[0].strip():
                return p
            if "·" in n and p == n.split("·", 1)[0].strip():
                return p
    return n


def _char_visual_clause(names: List[str], bibles: Dict[str, Any]) -> str:
    parts = []
    for cn in names[:3]:
        bib = bibles.get(cn) or {}
        vis = bib.get("visual") or {}
        app = str(vis.get("appearance") or "").strip()
        cos = str(vis.get("costume") or "").strip()
        prop = str(vis.get("signature_prop") or "").strip()
        if app and "轮廓立体" not in app:
            desc = app[:50]
            if cos and "固定主色调服装" not in cos:
                desc = "%s，身穿%s" % (desc, cos[:32])
            if prop and len(prop) <= 24:
                desc = "%s，随身携带%s" % (desc, prop)
            parts.append(desc)
        elif cn in safety_mod._KNOWN_IP_VISUAL_MAP:
            parts.append(safety_mod._KNOWN_IP_VISUAL_MAP[cn])
    return "；".join(parts)


def assign_scene_relational_blocking(scene_chars: List[str]) -> Dict[str, Dict[str, str]]:
    """V4.0 关系型 180° 轴线机位契约（Relational 3-Field Blocking）：
    按角色身份（而非镜头序号 bi % 2）在整场内锁定每位角色的稳定站位与视线方向：
    - 角色 A 固定 screen_side='left'  → 说话时视线朝右 eyeline='right'，过肩前景 ots_fg=角色 B；
    - 角色 B 固定 screen_side='right' → 说话时视线朝左 eyeline='left'，过肩前景 ots_fg=角色 A；
    - 第三角色起按奇偶稳定分配，保证整场任意次正反打零跳轴。
    """
    ordered: List[str] = []
    for c in (scene_chars or []):
        cs = str(c or "").strip()
        if cs and cs not in ordered:
            ordered.append(cs)
    blocking: Dict[str, Dict[str, str]] = {}
    for idx, ch in enumerate(ordered):
        side = "left" if (idx % 2 == 0) else "right"
        eyeline = "right" if side == "left" else "left"
        opp = ""
        if len(ordered) >= 2:
            opp = ordered[1] if idx == 0 else ordered[0]
        blocking[ch] = {
            "screen_side": side,
            "eyeline": eyeline,
            "ots_fg": opp,
        }
    return blocking


def _resolve_shot_blocking(
    blocking: Dict[str, Dict[str, str]],
    speaker: str = "",
    frame_chars: Optional[List[str]] = None,
    fallback_idx: int = 0,
) -> Dict[str, str]:
    """根据本镜主语角色（说话人优先，其次首位可见角色）查表得到 180° 轴线三元组。"""
    subj = str(speaker or "").strip()
    fchars = [str(c).strip() for c in (frame_chars or []) if str(c).strip()]
    if not subj and fchars:
        subj = fchars[0]
    if subj and subj in blocking:
        info = dict(blocking[subj])
        # 若前景角色不在本镜双人列表，仅在有对手时保留合理 ots_fg
        if len(fchars) < 2:
            info["ots_fg"] = ""
        elif info.get("ots_fg") == subj:
            info["ots_fg"] = next((c for c in fchars if c != subj), "")
        return info
    side = "left" if (fallback_idx % 2 == 0) else "right"
    return {
        "screen_side": side,
        "eyeline": "right" if side == "left" else "left",
        "ots_fg": "",
    }


def _compile_clean_prompt(
    visual_action: str,
    size: str,
    angle: str,
    move: str,
    loc_name: str,
    loc_anchor: str,
    lighting: str,
    time_of_day: str,
    weather: str,
    characters: List[str],
    bibles: Dict[str, Any],
    style_preset: Dict[str, Any],
    aspect: str = "9:16",
    anti_celebrity: bool = True,
    props_state: Optional[Dict[str, Any]] = None,
    eyeline: str = "",
    speaker: str = "",
) -> str:
    """编译干净、纯视觉、全剧画风锁定的生图提示词（注入道具状态、180°视线方位与精准单口型 OTS 纵深构图）。"""
    action_clean = str(visual_action or "").strip()
    if anti_celebrity:
        action_clean = safety_mod.scrub_ip_names(action_clean, characters=characters, character_bibles=bibles)
    cam_txt = "%s，%s，%s运镜，%s竖构图" % (
        _SIZE_ZH.get(size, "中景"), _ANGLE_ZH.get(angle, "平视"), move, aspect) if aspect == "9:16" else (
        "%s，%s，%s运镜，%s画幅" % (_SIZE_ZH.get(size, "中景"), _ANGLE_ZH.get(angle, "平视"), move, aspect))
    env_parts = [p for p in [loc_name, loc_anchor[:55] if loc_anchor else "", lighting[:96] if lighting else "",
                             ("%s/%s" % (time_of_day, weather)) if (time_of_day or weather) else ""] if p]
    env_txt = "场景：" + "，".join(env_parts) if env_parts else ""
    char_txt = _char_visual_clause(characters, bibles)
    parts = [style_preset["prompt_clause"], cam_txt]
    if env_txt:
        parts.append(env_txt)
    if char_txt:
        parts.append("人物：" + char_txt)
    # 番茄漫剧/电影级正反打纵深与防张错嘴铁律：双人说话中近景强制过肩 OTS，听者背对前景仅露虚化肩背（不露嘴），焦点与高光全给说话人正脸
    if speaker and len(characters or []) >= 2 and size in ("MCU", "CU", "ECU", "MS"):
        parts.append("电影级过肩纵深构图：前景一侧仅露对手虚化背影与肩部轮廓（背对镜头不露脸不露嘴），中景主光与清晰焦平面完全对准说话人正脸与眼神光")
    if characters and eyeline in ("left", "right"):
        eye_txt = "视线朝向画面右侧（遵循180度轴线）" if eyeline == "right" else "视线朝向画面左侧（遵循180度轴线）"
        parts.append(eye_txt)
    if isinstance(props_state, dict) and props_state:
        p_items = ["%s=%s" % (str(k)[:16], str(v)[:18]) for k, v in list(props_state.items())[:3] if str(v).strip()]
        if p_items:
            parts.append("关键道具状态：" + "、".join(p_items))
    if action_clean:
        parts.append("画面动作：" + action_clean)
    prompt = "。".join(p.strip("。， ") for p in parts if p) + "。"
    if anti_celebrity:
        prompt = safety_mod.scrub_ip_names(prompt, characters=characters, character_bibles=bibles)
    return prompt


def _deterministic_scene_shots(
    sc: Dict[str, Any],
    scene_idx: int,
    start_shot_no: int,
    loc_meta: Dict[str, Any],
    all_chars: List[str],
    bibles: Dict[str, Any],
    style_preset: Dict[str, Any],
    aspect: str = "9:16",
    anti_celebrity: bool = True,
    is_last_scene: bool = False,
    narrative_pacing: str = "",
) -> List[Dict[str, Any]]:
    """无 LLM 或解析回退时的确定性导演连续分镜（严格遵守多角色、时间顺序、黄金3秒、场景锚点、五维光影、关系型180°轴线与断章卡点）。"""
    sc_no = int(sc.get("number") or (scene_idx + 1))
    loc_id = str(sc.get("location_id") or loc_meta.get("location_id") or ("LOC_%02d" % sc_no))
    loc_name = str(sc.get("location") or loc_meta.get("name") or ("场景 %d" % sc_no)).strip()
    loc_anchor = str(loc_meta.get("visual_anchor") or "").strip()
    tod = str(sc.get("time_of_day") or loc_meta.get("time_of_day") or "日").strip()
    weather = str(sc.get("weather") or loc_meta.get("weather") or "阴").strip()
    ambient = str(sc.get("ambient_sound") or loc_meta.get("ambient_sound") or "indoor_hum").strip()
    bgm_mood = str(sc.get("bgm_mood") or "mystery_tension").strip()
    beat_role = str(sc.get("beat_role") or "").strip()
    scene_sfx = str(sc.get("sfx_cue") or "none").strip()
    if scene_sfx not in _VALID_SFX:
        scene_sfx = "none"
    is_flashback = bool(sc.get("is_flashback"))
    light_script = resolve_lighting_script(
        bgm_mood, tod=tod, weather=weather, loc_name=loc_name,
        loc_lighting=str(loc_meta.get("lighting") or ""), is_flashback=is_flashback,
    )
    lighting = light_script["prompt_clause"]

    sc_chars = [str(c).strip() for c in (sc.get("characters") or []) if str(c).strip()]
    if not sc_chars:
        sc_chars = [c for c in all_chars[:2] if c] or ["主角"]
    scene_blocking = assign_scene_relational_blocking(sc_chars)
    pacing_key = str(narrative_pacing or "").strip().lower()

    turns = sc.get("dialogue_turns") if isinstance(sc.get("dialogue_turns"), list) else []
    if not turns and str(sc.get("dialogue_sample") or "").strip():
        sp0 = str(sc.get("speaker") or sc_chars[0]).strip()
        turns = [{"speaker": sp0, "line": str(sc["dialogue_sample"]).strip(), "emotion": ""}]

    event = str(sc.get("event") or "").strip()
    conflict = str(sc.get("conflict") or "").strip()
    result = str(sc.get("result") or "").strip()

    raw_beats: List[Dict[str, Any]] = []
    # 1. 开场建立空间镜：
    #    - 短剧快节奏（fast_hook / warm_engaging）第 1 场且有对白时，禁上静默 WS 空镜，直接切进高能 MCU/CU 钩子镜；
    #    - 电影节奏 / 默认模式 / 无对白纯视觉场 / 跨地点换场时保留空间建立镜。
    is_short_hook_open = (scene_idx == 0) and bool(turns) and pacing_key in ("fast_hook", "warm_engaging")
    need_est_ws = ((scene_idx == 0 and not is_short_hook_open) or (not turns) or bool(sc.get("_location_changed")))
    if need_est_ws:
        raw_beats.append({
            "size": "WS",
            "angle": "eye_level",
            "move": "推" if scene_idx == 0 else "移",
            "characters": sc_chars[:3],
            "speaker": "",
            "dialogue": "",
            "prev_state": "本场开场建立空间",
            "visual_action": event or ("在%s展开紧张对峙" % loc_name),
            "end_state": "空间与人物关系建立完成，冲突即将爆发",
            "is_establishing": True,
            "is_climax": False,
        })

    # 2. 每轮有来有回的对白正反打镜头（最多支持 6 轮对白，强制 speaker 在首位，确保音画与参考图锁定说话人）
    used_turns = turns[:6]
    char_pool = sc_chars + [c for c in all_chars if c not in sc_chars]
    for ti, turn in enumerate(used_turns):
        sp = _match_in_pool(turn.get("speaker") or sc_chars[ti % len(sc_chars)], char_pool)
        line = str(turn.get("line") or "").strip()
        emo = str(turn.get("emotion") or "").strip()
        vdel = str(turn.get("vocal_delivery") or "").strip()
        pbeat = str(turn.get("physical_beat") or "").strip()
        other = next((c for c in sc_chars if c != sp), "")
        frame_chars = [sp] + ([other] if (other and ti % 2 == 0) else [])
        size = "MCU" if ti % 2 == 0 else "CU"
        is_last_turn = (ti == len(used_turns) - 1)
        angle = "over_shoulder" if (other and ti % 2 == 0) else ("low" if is_last_turn else "eye_level")
        move = "推" if ti % 2 == 0 else "固定"
        act_base = pbeat or (conflict if ti == 0 and conflict and conflict != "冲突" else ("%s正面直视对手，神情%s，情绪饱满递进" % (sp, emo or "专注")))
        prev_st_cur = raw_beats[-1]["end_state"] if raw_beats else "承接上一场同一地点无缝切换"
        raw_beats.append({
            "size": size,
            "angle": angle,
            "move": move,
            "characters": frame_chars,
            "speaker": sp,
            "dialogue": line,
            "emotion": emo,
            "vocal_delivery": vdel,
            "physical_beat": pbeat,
            "prev_state": prev_st_cur,
            "visual_action": act_base,
            "end_state": "%s说完台词并完成动作，对手实时回应" % sp,
            "is_establishing": False,
            "is_climax": is_last_turn,
        })

    # 3. 场尾动作结果/悬念反应镜：仅在存在实质视觉结果（绝非字面占位词「结果」）且为集尾或纯动作收尾时保留，杜绝机械填塞哑巴空镜
    has_real_result = bool(result) and (result not in ("结果", "余波"))
    if has_real_result and (is_last_scene or not used_turns):
        raw_beats.append({
            "size": "CU",
            "angle": "low",
            "move": "固定",
            "characters": sc_chars[:3],
            "speaker": "",
            "dialogue": "",
            "prev_state": raw_beats[-1]["end_state"] if raw_beats else "本场尾声",
            "visual_action": result,
            "end_state": result[:48],
            "is_establishing": False,
            "is_climax": True,
        })

    shots_out = []
    no = start_shot_no
    for bi, b in enumerate(raw_beats):
        no += 1
        is_ep_hook = (scene_idx == 0 and bi == 0)
        is_ep_cliff = (is_last_scene and bi == len(raw_beats) - 1)
        if is_ep_hook:
            # 黄金3秒法则：首镜直接硬切开炸，严禁慢黑场淡入流失前3秒留存
            trans_in = "hard_cut"
        elif bi == 0:
            trans_in = "flash_white" if is_flashback else "dip_to_black"
        else:
            trans_in = "hard_cut"

        size = b["size"]
        if is_ep_cliff and size in ("WS", "LS", "MLS", "MS"):
            size = "CU"

        dur_ms = _estimate_shot_ms(
            b["dialogue"],
            is_establishing=b["is_establishing"],
            is_climax=b["is_climax"],
            narrative_pacing=pacing_key,
        )
        if is_ep_hook:
            dur_ms = max(2200, min(3000, dur_ms))

        shot_sfx = "none"
        if is_ep_hook:
            shot_sfx = scene_sfx if scene_sfx != "none" else "impact_boom"
        elif is_ep_cliff:
            shot_sfx = "cliff_sting"
        elif bi == len(raw_beats) - 1 and scene_sfx != "none":
            shot_sfx = scene_sfx
        elif beat_role == "climax_slap" and b.get("is_climax"):
            shot_sfx = "slap_hit"
        elif beat_role == "reversal_1" and bi == len(raw_beats) - 1:
            shot_sfx = "riser_drop"

        blk = _resolve_shot_blocking(scene_blocking, speaker=b["speaker"], frame_chars=b["characters"], fallback_idx=bi)
        eyeline = blk["eyeline"]
        prompt = _compile_clean_prompt(
            b["visual_action"], size, b["angle"], b["move"],
            loc_name, loc_anchor, lighting, tod, weather,
            b["characters"], bibles, style_preset, aspect=aspect, anti_celebrity=anti_celebrity,
            eyeline=eyeline, speaker=b["speaker"],
        )
        sp_vk = ((bibles.get(b["speaker"]) or {}).get("voice_key") or "") if b["speaker"] else ""
        sp_per = str((((bibles.get(b["speaker"]) or {}).get("persona") or {}).get("archetype") or "")) if b["speaker"] else ""
        video_prompt = acting_mod.compile_performance_video_prompt(
            prompt, dialogue=b["dialogue"], speaker=b["speaker"],
            emotion=b.get("emotion") or "", physical_beat=b.get("physical_beat") or b["visual_action"],
            vocal_delivery=b.get("vocal_delivery") or "", characters=b["characters"], size=size,
            prev_state=b.get("prev_state") or "", end_state=b.get("end_state") or "",
            speaker_timbre=acting_mod.get_speaker_vocal_timbre(sp_vk, sp_per),
            move=b["move"], target_sec=dur_ms / 1000.0,
            compact_i2v=True,
        )
        shots_out.append({
            "shot_no": no,
            "scene_no": sc_no,
            "size": size,
            "angle": b["angle"],
            "move": b["move"],
            "duration": max(2, int(round(dur_ms / 1000.0))),
            "characters": b["characters"],
            "dialogue": b["dialogue"],
            "prompt": prompt,
            "status": "待生成",
            "continuity": {
                "location_id": loc_id,
                "location": loc_name,
                "day_night": tod,
                "weather": weather,
                "ambient_sound": ambient,
                "bgm_mood": bgm_mood,
                "beat_role": beat_role,
                "sfx_cue": shot_sfx,
                "lighting_script": light_script,
                "grade_preset": light_script["grade_preset"],
                "is_flashback": is_flashback,
                "is_hook": is_ep_hook,
                "is_cliffhanger": is_ep_cliff,
                "speaker": b["speaker"],
                "emotion": b.get("emotion") or "",
                "vocal_delivery": b.get("vocal_delivery") or "",
                "physical_beat": b.get("physical_beat") or "",
                "video_prompt": video_prompt,
                "voice_over": False,
                "is_lcut_reaction": False,
                "mouth_closed_listener": False,
                "prev_state": b["prev_state"],
                "visual_action": b["visual_action"],
                "end_state": b["end_state"],
                "props_state": {},
                "duration_target_ms": dur_ms,
                "transition_in": trans_in,
                "safe_style": style_preset["key"],
                "ref_policy": "scene_anchor" if bi == 0 else "prev_shot_chain",
                "aspect": aspect,
                "screen_side": blk["screen_side"],
                "eyeline": eyeline,
                "ots_fg": blk["ots_fg"],
            },
        })
    return shots_out


def _llm_scene_shots(
    sc: Dict[str, Any],
    scene_idx: int,
    start_shot_no: int,
    prev_scene_end: str,
    loc_meta: Dict[str, Any],
    all_chars: List[str],
    bibles: Dict[str, Any],
    style_preset: Dict[str, Any],
    text_adapter: Any,
    aspect: str = "9:16",
    anti_celebrity: bool = True,
    is_last_scene: bool = False,
    narrative_pacing: str = "",
    props: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[Optional[List[Dict[str, Any]]], Dict[str, Any], int]:
    """调用真实大模型按单场物理时间轴一次性产出 4–6 个高度连贯分镜 JSON。"""
    sc_no = int(sc.get("number") or (scene_idx + 1))
    loc_id = str(sc.get("location_id") or loc_meta.get("location_id") or ("LOC_%02d" % sc_no))
    loc_name = str(sc.get("location") or loc_meta.get("name") or ("场景 %d" % sc_no)).strip()
    loc_anchor = str(loc_meta.get("visual_anchor") or "").strip()
    tod = str(sc.get("time_of_day") or loc_meta.get("time_of_day") or "日").strip()
    weather = str(sc.get("weather") or loc_meta.get("weather") or "阴").strip()
    ambient = str(sc.get("ambient_sound") or loc_meta.get("ambient_sound") or "indoor_hum").strip()
    bgm_mood = str(sc.get("bgm_mood") or "mystery_tension").strip()
    beat_role = str(sc.get("beat_role") or "").strip()
    scene_sfx = str(sc.get("sfx_cue") or "none").strip()
    if scene_sfx not in _VALID_SFX:
        scene_sfx = "none"
    is_flashback = bool(sc.get("is_flashback"))
    light_script = resolve_lighting_script(
        bgm_mood, tod=tod, weather=weather, loc_name=loc_name,
        loc_lighting=str(loc_meta.get("lighting") or ""), is_flashback=is_flashback,
    )
    lighting = light_script["prompt_clause"]

    sc_chars = [str(c).strip() for c in (sc.get("characters") or []) if str(c).strip()] or all_chars[:3]
    scene_blocking = assign_scene_relational_blocking(sc_chars)
    turns = sc.get("dialogue_turns") if isinstance(sc.get("dialogue_turns"), list) else []
    if not turns and str(sc.get("dialogue_sample") or "").strip():
        turns = [{"speaker": str(sc.get("speaker") or (sc_chars[0] if sc_chars else "")), "line": str(sc["dialogue_sample"]).strip()}]

    pacing_key = str(narrative_pacing or "").strip().lower()
    pacing_rule = ""
    if pacing_key == "fast_hook":
        pacing_rule = (
            "5) 【红果极速强反转节奏（fast_hook）硬要求】：单镜台词严控 <=16 字（超过则拆给正反打两镜，确保对白镜平均 <=3.5s 不拖沓）；"
            "本场必须包含至少 1 个无人物、无台词（characters=[], dialogue=''）的 2 秒核心道具/证据/物理撞击 ECU 大特写插入镜（如碎裂仿品、紫光防伪码、拍案瞬间），打破双人中景舞台感。"
        )
    elif pacing_key == "warm_engaging":
        pacing_rule = (
            "5) 【萌系治愈灵动节奏（warm_engaging）】：单镜台词精炼 <=18 字，关键物理爆发（如跃水甩尾）尽量独立成无台词动作特写镜增强张力。"
        )
    prop_briefs = [
        {"prop_id": pr.get("prop_id"), "name": pr.get("name"), "visual_anchor": str(pr.get("visual_anchor") or "")[:48]}
        for pr in (props or [])[:3] if isinstance(pr, dict) and pr.get("name")
    ]

    sys_p = (
        "你是好莱坞与头部竖屏短剧总导演。任务：把给定的【单场戏】按严格物理时间先后顺序，拆解为 **4–6 个连贯电影分镜**，"
        "输出严格 JSON（禁止 Markdown 包裹）：\n"
        "{\"shots\": [\n"
        "  {\"size\": \"WS或MS或MCU或CU或ECU\", \"angle\": \"eye_level或low或high或over_shoulder\",\n"
        "   \"move\": \"固定或推或摇或跟或移\",\n"
        "   \"characters\": [\"画面中真实可见的角色真名(0-3人，道具/证据插入极特写填空数组[])\"],\n"
        "   \"speaker\": \"本镜台词说话人真名(无台词填空串，有台词时必须包含在characters中)\",\n"
        "   \"dialogue\": \"本镜台词(必须原样复用剧本dialogue_turns，无台词填空串)\",\n"
        "   \"prev_state\": \"承接上一镜结束时的物理画面与道具状态\",\n"
        "   \"visual_action\": \"40–80字纯可视化动作与表情描写（禁止出现任何知名IP人名，改用外貌衣着代指；禁止写‘事件/目标/冲突’等抽象词）\",\n"
        "   \"end_state\": \"本镜结束时的物理画面与道具状态（供下一镜无缝衔接）\",\n"
        "   \"props_state\": {\"关键道具英文键\": \"当前状态英文值如intact/shredded/vanished/open\"}\n"
        "  }\n"
        "]}\n"
        "铁律：1) 物理因果严格单向推进，绝不可时间倒序或重复演同一动作；"
        "2) 必须把剧本中的每一轮 dialogue_turns 依次分配到对应说话人的正反打镜头中，保证声画人物 100% 匹配；"
        "3) 景别交替递进（开场建立空间 → 正反打冲突推进 → 道具/证据极特写 → 情绪反应/悬念特写），严禁连续 3 镜同景别；"
        "4) 全场锁定同一空间与光照方向，严禁擅自改换房间或昼夜。"
        + ("\n" + pacing_rule if pacing_rule else "")
    )
    usr_p = json.dumps({
        "scene_no": sc_no,
        "location": loc_name,
        "location_visual_anchor": loc_anchor,
        "lighting": lighting,
        "time_of_day": tod,
        "weather": weather,
        "is_flashback": is_flashback,
        "prev_scene_end": prev_scene_end,
        "scene_characters": sc_chars,
        "hero_props": prop_briefs,
        "narrative_pacing": pacing_key or "warm_engaging",
        "event": sc.get("event") or "",
        "goal": sc.get("goal") or "",
        "conflict": sc.get("conflict") or "",
        "result": sc.get("result") or "",
        "dialogue_turns": turns,
        "visual_style": style_preset["label"],
    }, ensure_ascii=False)

    def _norm_line_cmp(s_txt: str) -> str:
        return re.sub(r"[\s，。！？；：、,.!?;:…—\"'“”]+", "", str(s_txt or ""))

    try:
        data = None
        sub = {}
        for _att in range(2):
            sub = text_adapter.submit({
                "system_prompt": sys_p,
                "prompt": usr_p,
                "enable_thinking": False,
                "json_mode": True,
                "max_tokens": 3200,
            })
            txt = safety_mod._extract_ai_text(sub)
            fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", txt)
            cand = fence.group(1).strip() if fence else txt
            try:
                data = json.loads(cand)
                break
            except Exception:  # noqa: BLE001
                data = None
        if data is None:
            return None, {}, 0
        if isinstance(data, list) and len(data) == 1 and isinstance(data[0], dict) and "shots" in data[0]:
            data = data[0]
        raw_shots = data.get("shots") if isinstance(data, dict) else (data if isinstance(data, list) else None)
        if not isinstance(raw_shots, list) or len(raw_shots) < 2:
            return None, {}, 0

        shots_out = []
        capped_shots = [rs for rs in raw_shots[:7] if isinstance(rs, dict)]
        if len(capped_shots) < 2:
            return None, {}, 0
        no = start_shot_no
        for bi, rs in enumerate(capped_shots):
            no += 1
            size = str(rs.get("size") or "MS").strip()
            if size not in _VALID_SIZES:
                size = "MCU" if rs.get("dialogue") else "MS"
            angle = str(rs.get("angle") or "eye_level").strip()
            if angle not in _VALID_ANGLES:
                angle = "eye_level"
            move = str(rs.get("move") or "推").strip()
            if move not in _VALID_MOVES:
                move = "推"

            raw_c = rs.get("characters")
            sh_chars = []
            if isinstance(raw_c, list):
                for c in raw_c[:3]:
                    matched = _match_in_pool(str(c), sc_chars + all_chars)
                    if matched and matched not in sh_chars and matched not in ("主角", "配角"):
                        sh_chars.append(matched)
            dialogue = str(rs.get("dialogue") or "").strip()
            speaker = _match_in_pool(str(rs.get("speaker") or "").strip(), sc_chars + all_chars) if dialogue else ""
            if dialogue and speaker:
                sh_chars = [speaker] + [x for x in sh_chars if x != speaker][:2]
            # 允许无台词的 ECU 道具/证据极特写镜保持空人物列表（避免强行塞主角脸破坏道具特写）
            if not sh_chars and sc_chars and not (size == "ECU" and not dialogue):
                sh_chars = [sc_chars[0]]

            visual_action = str(rs.get("visual_action") or "").strip() or (sc.get("event") or "人物对峙")
            prev_st = str(rs.get("prev_state") or "").strip()
            end_st = str(rs.get("end_state") or "").strip()
            props_st = rs.get("props_state") if isinstance(rs.get("props_state"), dict) else {}

            is_ep_hook = (scene_idx == 0 and bi == 0)
            is_ep_cliff = (is_last_scene and bi == len(capped_shots) - 1)
            if is_ep_hook:
                trans_in = "hard_cut"
            elif bi == 0:
                trans_in = "flash_white" if is_flashback else "dip_to_black"
            else:
                trans_in = "hard_cut"

            if is_ep_cliff and size in ("WS", "LS", "MLS", "MS"):
                size = "CU"

            dur_ms = _estimate_shot_ms(
                dialogue, is_establishing=(bi == 0), is_climax=(bi == len(capped_shots) - 1),
                narrative_pacing=pacing_key,
            )
            if is_ep_hook:
                dur_ms = max(2200, min(3000, dur_ms))

            shot_sfx = "none"
            if is_ep_hook:
                shot_sfx = scene_sfx if scene_sfx != "none" else "impact_boom"
            elif is_ep_cliff:
                shot_sfx = "cliff_sting"
            elif bi == len(capped_shots) - 1 and scene_sfx != "none":
                shot_sfx = scene_sfx
            elif beat_role == "climax_slap" and bi == len(capped_shots) - 1:
                shot_sfx = "slap_hit"
            elif beat_role == "reversal_1" and bi == len(capped_shots) - 1:
                shot_sfx = "riser_drop"

            if dialogue and speaker and len(sh_chars) >= 2 and size in ("MCU", "CU", "MS"):
                angle = "over_shoulder"
            blk = _resolve_shot_blocking(scene_blocking, speaker=speaker, frame_chars=sh_chars, fallback_idx=bi)
            eyeline = blk["eyeline"]
            is_lcut = bool(rs.get("is_lcut_reaction"))
            mouth_closed = bool(rs.get("mouth_closed_listener")) if is_lcut else False
            prompt = _compile_clean_prompt(
                visual_action, size, angle, move,
                loc_name, loc_anchor, lighting, tod, weather,
                sh_chars, bibles, style_preset, aspect=aspect, anti_celebrity=anti_celebrity,
                props_state=props_st, eyeline=eyeline, speaker=speaker,
            )
            matched_turn = {}
            if dialogue:
                norm_d = _norm_line_cmp(dialogue)
                matched_turn = next((t for t in turns if _norm_line_cmp(t.get("line") or "") == norm_d), {})
                if not matched_turn and norm_d:
                    matched_turn = next((t for t in turns if norm_d in _norm_line_cmp(t.get("line") or "") or _norm_line_cmp(t.get("line") or "") in norm_d), {})
            sh_emo = str(rs.get("emotion") or matched_turn.get("emotion") or "").strip()
            sh_vdel = str(rs.get("vocal_delivery") or matched_turn.get("vocal_delivery") or "").strip()
            sh_pbeat = str(rs.get("physical_beat") or matched_turn.get("physical_beat") or "").strip()
            sp_vk = ((bibles.get(speaker) or {}).get("voice_key") or "") if speaker else ""
            sp_per = str((((bibles.get(speaker) or {}).get("persona") or {}).get("archetype") or "")) if speaker else ""
            video_prompt = acting_mod.compile_performance_video_prompt(
                prompt, dialogue=dialogue, speaker=speaker,
                emotion=sh_emo, physical_beat=sh_pbeat or visual_action,
                vocal_delivery=sh_vdel, characters=sh_chars, size=size,
                prev_state=prev_st, end_state=end_st,
                speaker_timbre=acting_mod.get_speaker_vocal_timbre(sp_vk, sp_per),
                move=move, target_sec=dur_ms / 1000.0,
                compact_i2v=True,
            )
            shots_out.append({
                "shot_no": no,
                "scene_no": sc_no,
                "size": size,
                "angle": angle,
                "move": move,
                "duration": max(2, int(round(dur_ms / 1000.0))),
                "characters": sh_chars,
                "dialogue": dialogue,
                "prompt": prompt,
                "status": "待生成",
                "continuity": {
                    "location_id": loc_id,
                    "location": loc_name,
                    "day_night": tod,
                    "weather": weather,
                    "ambient_sound": ambient,
                    "bgm_mood": bgm_mood,
                    "beat_role": beat_role,
                    "sfx_cue": shot_sfx,
                    "lighting_script": light_script,
                    "grade_preset": light_script["grade_preset"],
                    "is_flashback": is_flashback,
                    "is_hook": is_ep_hook,
                    "is_cliffhanger": is_ep_cliff,
                    "speaker": speaker,
                    "emotion": sh_emo,
                    "vocal_delivery": sh_vdel,
                    "physical_beat": sh_pbeat,
                    "video_prompt": video_prompt,
                    "voice_over": False,
                    "is_lcut_reaction": is_lcut,
                    "mouth_closed_listener": mouth_closed,
                    "prev_state": prev_st,
                    "visual_action": visual_action,
                    "end_state": end_st,
                    "props_state": props_st,
                    "duration_target_ms": dur_ms,
                    "transition_in": trans_in,
                    "safe_style": style_preset["key"],
                    "ref_policy": "scene_anchor" if bi == 0 else "prev_shot_chain",
                    "aspect": aspect,
                    "screen_side": blk["screen_side"],
                    "eyeline": eyeline,
                    "ots_fg": blk["ots_fg"],
                },
            })
        if not shots_out:
            return None, {}, 0
        return shots_out, (sub.get("usage") or {}), int(sub.get("elapsed_ms") or 0)
    except Exception:  # noqa: BLE001
        return None, {}, 0


def _enforce_fast_hook_inserts(
    all_shots: List[Dict[str, Any]],
    props: Optional[List[Dict[str, Any]]],
    style_preset: Dict[str, Any],
    aspect: str = "9:16",
) -> List[Dict[str, Any]]:
    """红果 fast_hook 确定性视觉冲击护栏：若整集缺少无台词 ECU 道具/动作极特写插入镜，自动在高潮/反转节点插入 2–3 个 2s 极特写，既打破双人中景舞台感，又自然为 Kling 4.0 提供纯静音物理镜。"""
    if len(all_shots) < 4:
        return all_shots
    existing_ecu = sum(
        1 for s in all_shots
        if str(s.get("size") or "").upper() == "ECU" and not str(s.get("dialogue") or "").strip()
    )
    need = max(0, 3 - existing_ecu)
    if need <= 0:
        return all_shots
    hero_prop = next((p for p in (props or []) if isinstance(p, dict) and p.get("name")), None)
    if hero_prop:
        p_name = str(hero_prop.get("name") or "").strip()
        p_vis = str(hero_prop.get("visual_anchor") or p_name).strip()[:56]
        p_kin = str(hero_prop.get("kinetic_cue") or "光束扫过表面折射出冷冽高光，镜头急推聚焦核心细节").strip()[:56]
        p_id = str(hero_prop.get("prop_id") or "")
        cues = [
            ("冲击物证极特写：%s 骤然特写，%s，纯实体质感无人物入镜" % (p_name, p_vis), "impact_boom"),
            ("细节反转极特写：%s，%s，高反差硬光凸显瞬间爆点" % (p_name, p_kin), "riser_drop"),
            ("悬念定格极特写：%s 局部微距质感，镜头急推压迫感拉满" % p_name, "cliff_sting"),
        ]
    else:
        # 彻底消灭字面「关键证物道具」幻觉：无独立道具资产时，自动切为电影级手部动作/眼眸反光细节特写
        p_kin = "镜头急推聚焦骤然绷紧的指节与锋利反光细节，压迫感拉满"
        p_id = ""
        cues = [
            ("戏剧张力微距特写：主角骤然攥紧的双手与衣袖褶皱微距，桌面硬光阴影切割构图", "impact_boom"),
            ("细节反转微距特写：锐利眼眸倒映冷暖光斑瞬间收瞳，高反差硬光压迫感爆发", "riser_drop"),
            ("悬念定格微距特写：指尖轻叩桌面震动光影微尘，镜头急推情绪骤停", "cliff_sting"),
        ]

    # 选最多 `need` 个分散的高潮/反转前插位（按集进度 25% / 55% / 80%）
    anchors = [int(len(all_shots) * f) for f in (0.25, 0.55, 0.80)][:need]
    out: List[Dict[str, Any]] = []
    inserted = 0
    for idx, sh in enumerate(all_shots):
        out.append(sh)
        if inserted < need and idx in anchors:
            cue_txt, sfx = cues[inserted % len(cues)]
            base_c = dict(sh.get("continuity") or {})
            ins_prompt = "%s。大特写（ECU），急推运镜，%s，%s，%s。纯物体微距画面、无人脸、无文字。" % (
                style_preset["prompt_clause"],
                str(base_c.get("location") or "主场景"),
                cue_txt,
                str((base_c.get("lighting_script") or {}).get("prompt_clause") or "高反差戏剧侧光"),
            )
            ins_cont = dict(base_c)
            ins_cont.update({
                "speaker": "",
                "dialogue": "",
                "is_kinetic": True,
                "is_insert_ecu": True,
                "matched_props": [p_id] if p_id else list(base_c.get("matched_props") or []),
                "sfx_cue": sfx,
                "duration_target_ms": 2000,
                "transition_in": "hard_cut",
                "visual_action": cue_txt,
                "physical_beat": p_kin,
                "aspect": aspect,
                "ref_policy": "scene_anchor",
            })
            out.append({
                "shot_no": 0,
                "scene_no": sh.get("scene_no") or 1,
                "size": "ECU",
                "angle": "eye_level",
                "move": "急推",
                "duration": 2,
                "characters": [],
                "dialogue": "",
                "prompt": ins_prompt,
                "status": "待生成",
                "continuity": ins_cont,
            })
            inserted += 1
    for i, sh in enumerate(out, start=1):
        sh["shot_no"] = i
    return out


def apply_visual_subcut(
    shots: List[Dict[str, Any]],
    max_subcuts_per_scene: int = 2,
    min_dialogue_chars: int = 16,
    min_duration_sec: float = 3.6,
) -> Tuple[List[Dict[str, Any]], int]:
    """Wave 2 Visual Sub-Cut 快剪分镜引擎：压出红果/番茄 1.8–2.4s 顶流 ASL 节奏。

    当单镜台词较长（≥16 汉字且 ≥3.6s）时，自动拆成「主说近景镜（~56%）+ 听者反应/细节特写 L-Cut 镜（~44%）」，
    配合 Master EDL 的 L-Cut 音频延展，彻底消除 5–6 秒站桩说话的沉闷感，同时零增加额外配音成本。
    """
    out: List[Dict[str, Any]] = []
    scene_cuts: Dict[int, int] = {}
    total_subcuts = 0
    for sh in (shots or []):
        if not isinstance(sh, dict):
            continue
        cont = dict(sh.get("continuity") or {})
        sno_sc = int(sh.get("scene_no") or 1)
        dlg = str(sh.get("dialogue") or "").strip()
        dur = float(sh.get("duration") or 0.0)
        dlg_cjk = re.sub(r"[\s，。！？；：、,.!?;:…—\"'“”‘’（）()]+", "", dlg)
        can_cut = (
            len(dlg_cjk) >= int(min_dialogue_chars)
            and dur >= float(min_duration_sec)
            and scene_cuts.get(sno_sc, 0) < int(max_subcuts_per_scene)
            and not bool(cont.get("is_hook"))
            and not bool(cont.get("is_cliffhanger"))
            and not bool(cont.get("is_insert_ecu"))
            and not bool(cont.get("is_lcut_reaction"))
            and not bool(cont.get("voice_over"))
        )
        if not can_cut:
            out.append(sh)
            continue

        lead_dur = round(max(1.8, min(dur - 1.4, dur * 0.56)), 2)
        react_dur = round(max(1.4, dur - lead_dur), 2)
        lead_sh = dict(sh)
        lead_cont = dict(cont)
        lead_cont["subcut_role"] = "speaker_lead"
        lead_cont["lcut_carry"] = True
        lead_sh["duration"] = lead_dur
        lead_sh["continuity"] = lead_cont
        out.append(lead_sh)

        # 选择听者角色（优先选同镜非说话人；无第二人时切手部/神情微特写）
        speaker = str(cont.get("speaker") or "").strip()
        chars = [str(c).strip() for c in (sh.get("characters") or []) if str(c).strip()]
        listeners = [c for c in chars if c != speaker]
        react_chars = listeners[:1] if listeners else chars[:1]
        base_prompt = str(sh.get("prompt") or "")
        if listeners:
            react_prompt = (
                "电影反打反应特写（L-Cut 藏嘴听者镜头）：%s神情骤然定格、眼神微震、嘴唇紧闭无说话动作，"
                "前景带虚化过肩边缘，浅景深电影光影延续同场色温；严禁人物张嘴说话。"
                % listeners[0]
            )
            react_size = "CU"
            react_angle = "over_shoulder"
        else:
            react_prompt = (
                "电影局部细节极特写（L-Cut 节奏切镜）：紧扣本场情绪节拍的手部动作/关键道具/眼神微特写，"
                "不露正脸嘴部，浅景深延续同场光线色温（承接：%s）。"
                % base_prompt[:48]
            )
            react_size = "ECU"
            react_angle = "eye_level"

        react_cont = {
            k: v for k, v in cont.items()
            if k not in ("is_hook", "is_cliffhanger", "is_insert_ecu", "speaker")
        }
        react_cont["is_lcut_reaction"] = True
        react_cont["mouth_closed_listener"] = True
        react_cont["subcut_role"] = "reaction_lcut"
        react_cont["subcut_parent_shot_no"] = int(sh.get("shot_no") or len(out))
        react_cont["speaker"] = ""
        react_cont["pin_render_mode"] = "animatic_hybrid"
        out.append({
            "shot_no": 0,
            "scene_no": sno_sc,
            "size": react_size,
            "angle": react_angle,
            "move": "微推",
            "duration": react_dur,
            "characters": react_chars,
            "dialogue": "",
            "prompt": react_prompt,
            "continuity": react_cont,
        })
        scene_cuts[sno_sc] = scene_cuts.get(sno_sc, 0) + 1
        total_subcuts += 1

    for i, sh in enumerate(out, start=1):
        sh["shot_no"] = i
    return out, total_subcuts


def generate_continuous_storyboard(
    scenes: List[Dict[str, Any]],
    visual_constitution: Optional[Dict[str, Any]] = None,
    characters: Optional[List[str]] = None,
    character_bibles: Optional[Dict[str, Any]] = None,
    locations: Optional[List[Dict[str, Any]]] = None,
    text_adapter: Any = None,
    aspect: str = "9:16",
    narrative_pacing: str = "",
    props: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """生成整集高度连续分镜表，返回 (shots, meta)。"""
    vc = visual_constitution or {}
    style_key = str(vc.get("style_key") or "guoman_3d").strip()
    explicit_aesthetic = str(vc.get("aesthetic_preset") or "").strip()
    anti_celeb = bool(vc.get("anti_celebrity", True))
    unified_bible = art_bible_mod.resolve_art_bible(
        style_key=style_key, explicit_aesthetic=explicit_aesthetic,
    )
    base_preset = safety_mod.get_style_preset(style_key)
    preset = dict(base_preset)
    preset["prompt_clause"] = unified_bible["style_clause"]
    preset["label"] = unified_bible["label"]
    bibles = character_bibles or {}
    all_chars = [str(c).strip() for c in (characters or list(bibles.keys())) if str(c).strip() and str(c).strip() not in ("主角", "配角")]
    loc_by_id = {}
    loc_by_name = {}
    for loc in (locations or []):
        if isinstance(loc, dict):
            if loc.get("location_id"):
                loc_by_id[str(loc["location_id"])] = loc
            if loc.get("name"):
                loc_by_name[str(loc["name"])] = loc

    use_llm = (
        text_adapter is not None
        and not getattr(text_adapter, "is_mock", False)
        and type(text_adapter).__name__ != "MockProvider"
    )

    all_shots: List[Dict[str, Any]] = []
    prev_scene_end = "剧集开场"
    total_usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "cached_tokens": 0}
    total_ms = 0
    llm_scenes = 0

    scene_list = list(scenes or [])
    prev_loc_key = ""
    for si, sc in enumerate(scene_list):
        sc_copy = dict(sc) if isinstance(sc, dict) else {}
        lid = str(sc_copy.get("location_id") or "")
        lname = str(sc_copy.get("location") or "")
        cur_loc_key = lid or lname
        sc_copy["_location_changed"] = bool(si > 0 and cur_loc_key and prev_loc_key and cur_loc_key != prev_loc_key)
        if cur_loc_key:
            prev_loc_key = cur_loc_key
        loc_meta = loc_by_id.get(lid) or loc_by_name.get(lname) or {}
        is_last = (si == len(scene_list) - 1)
        sc_shots = None
        if use_llm:
            sc_shots, u, ms = _llm_scene_shots(
                sc_copy, si, len(all_shots), prev_scene_end, loc_meta,
                all_chars, bibles, preset, text_adapter,
                aspect=aspect, anti_celebrity=anti_celeb,
                is_last_scene=is_last,
                narrative_pacing=narrative_pacing,
                props=props,
            )
            if sc_shots:
                llm_scenes += 1
                total_ms += ms
                for k in ("prompt_tokens", "completion_tokens", "total_tokens"):
                    total_usage[k] += int(u.get(k) or 0)
                ptd = u.get("prompt_tokens_details") or {}
                total_usage["cached_tokens"] += int(ptd.get("cached_tokens") or 0)
        if not sc_shots:
            sc_shots = _deterministic_scene_shots(
                sc_copy, si, len(all_shots), loc_meta,
                all_chars, bibles, preset,
                aspect=aspect, anti_celebrity=anti_celeb,
                is_last_scene=is_last,
                narrative_pacing=narrative_pacing,
            )
        all_shots.extend(sc_shots)
        if sc_shots:
            prev_scene_end = (sc_shots[-1].get("continuity") or {}).get("end_state") or prev_scene_end

    visual_subcuts = 0
    if str(narrative_pacing or "").strip().lower() == "fast_hook":
        all_shots = _enforce_fast_hook_inserts(all_shots, props, preset, aspect=aspect)
        all_shots, visual_subcuts = apply_visual_subcut(all_shots, max_subcuts_per_scene=2)

    # 同地点同时段调色锁（E2）：同一 (location_id, day_night) 非闪回镜头统一 grade_preset，消除切场 LUT 跳色
    loc_grade_lock: Dict[Tuple[str, str], str] = {}
    for sh in all_shots:
        cont = sh.get("continuity") or {}
        if cont.get("is_flashback"):
            continue
        lk = (str(cont.get("location_id") or cont.get("location") or ""), str(cont.get("day_night") or ""))
        gp = str(cont.get("grade_preset") or "").strip()
        if lk[0] and gp:
            if lk not in loc_grade_lock:
                loc_grade_lock[lk] = gp
            else:
                cont["grade_preset"] = loc_grade_lock[lk]

    meta = {
        "style_key": preset["key"],
        "llm_scenes": llm_scenes,
        "total_scenes": len(scenes or []),
        "total_shots": len(all_shots),
        "visual_subcuts": visual_subcuts,
        "usage": total_usage,
        "elapsed_ms": total_ms,
    }
    return all_shots, meta


def bundle_silent_action_multibeat(
    shots: List[Dict[str, Any]],
    max_bundle_sec: float = 7.0,
    max_single_sec: float = 3.2,
) -> Tuple[List[Dict[str, Any]], int]:
    """O3 低成本零债替代：上游分镜层「1-Shot Multi-Beat」无对白动作合镜（严禁碰对白镜）。

    规则：
    - 仅合并同场（scene_no 相同）、同地点、连续 2 个**完全无对白**且非开场全景（WS）/非 L-Cut 反应镜的短动作镜（单镜 ≤ max_single_sec，合计 ≤ max_bundle_sec）；
    - 合并为 1 条带 `[0s-t1s] ... [t1s-t2s] ...` 时间节拍的单镜 Shot，100% 维持 `1 Shot = 1 Video Task = 1 UsageLog` 不变量，
      零事后 FFmpeg 切分对齐风险，同时消除短动作镜 4–5s 最小计费浪费与起停冻帧感。
    """
    import copy as _copy
    src = list(shots or [])
    if len(src) < 2:
        return src, 0

    def _is_eligible(sh: Dict[str, Any]) -> bool:
        if str(sh.get("dialogue") or "").strip():
            return False
        cont = sh.get("continuity") or {}
        if cont.get("is_lcut_reaction") or cont.get("mouth_closed_listener") or cont.get("is_flashback"):
            return False
        sz = str(sh.get("size") or "").strip().upper()
        if sz in ("WS", "LS"):
            return False
        dur = float(sh.get("duration") or (float(sh.get("duration_ms") or 0) / 1000.0) or 0.0)
        return 0.8 <= dur <= float(max_single_sec)

    out: List[Dict[str, Any]] = []
    merged_count = 0
    i = 0
    while i < len(src):
        cur = _copy.deepcopy(src[i])
        if i + 1 < len(src) and _is_eligible(cur) and _is_eligible(src[i + 1]):
            nxt = src[i + 1]
            c1 = cur.get("continuity") or {}
            c2 = nxt.get("continuity") or {}
            same_scene = int(cur.get("scene_no") or 0) == int(nxt.get("scene_no") or -1)
            same_loc = str(c1.get("location_id") or c1.get("location") or "") == str(c2.get("location_id") or c2.get("location") or "")
            d1 = float(cur.get("duration") or (float(cur.get("duration_ms") or 0) / 1000.0) or 2.5)
            d2 = float(nxt.get("duration") or (float(nxt.get("duration_ms") or 0) / 1000.0) or 2.5)
            if same_scene and same_loc and (d1 + d2) <= float(max_bundle_sec):
                tot = round(d1 + d2, 2)
                p1 = str(cur.get("prompt") or "").strip().rstrip("。")
                p2 = str(nxt.get("prompt") or "").strip().rstrip("。")
                cur["prompt"] = "[0s-%.1fs] %s；[%.1fs-%.1fs] %s。" % (d1, p1, d1, tot, p2)
                cur["duration"] = tot
                if "duration_ms" in cur:
                    cur["duration_ms"] = int(round(tot * 1000))
                # 合并出场角色（去重保序）
                ch_merged = list(cur.get("characters") or [])
                for cn in (nxt.get("characters") or []):
                    if cn not in ch_merged:
                        ch_merged.append(cn)
                cur["characters"] = ch_merged
                c_new = dict(c1)
                c_new["multi_beat_merged"] = True
                c_new["merged_from_shots"] = [int(cur.get("shot_no") or (i + 1)), int(nxt.get("shot_no") or (i + 2))]
                if c2.get("end_state"):
                    c_new["end_state"] = c2["end_state"]
                cur["continuity"] = c_new
                out.append(cur)
                merged_count += 1
                i += 2
                continue
        out.append(cur)
        i += 1

    # 重新严格编号 1..N（遵守 Q5 严格递增不变量）
    for idx, sh in enumerate(out, 1):
        sh["shot_no"] = idx
    return out, merged_count
