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

from film import enums, safety as safety_mod

_SIZE_ZH = {"WS": "全景", "LS": "远景", "MLS": "中远景", "MS": "中景", "MCU": "中近景", "CU": "特写", "ECU": "大特写"}
_ANGLE_ZH = {"eye_level": "平视", "low": "低机位仰拍", "high": "高机位俯拍", "over_shoulder": "过肩镜头", "dutch": "微倾构图"}
_VALID_SIZES = set(enums.SHOT_SIZES)
_VALID_ANGLES = set(enums.ANGLES)
_VALID_MOVES = set(enums.MOVES)
_VALID_TRANSITIONS = {"hard_cut", "fade_from_black", "dip_to_black", "flash_white", "dissolve"}


def _estimate_shot_ms(dialogue: str, is_establishing: bool = False, is_climax: bool = False) -> int:
    """按台词字数（4.2 字/秒 + 气口）与戏剧位置计算目标净时长（1800–4500ms）。"""
    t = str(dialogue or "").strip()
    if t:
        core_len = len(re.sub(r"[\s，。！？；：、,.!?;:\"“”'…\-]+", "", t))
        est = int((core_len / 4.2 + 0.75) * 1000)
        return max(2400, min(4500, est))
    if is_climax:
        return 3000
    if is_establishing:
        return 2600
    return 2400


def _match_in_pool(name: str, pool: List[str]) -> str:
    n = str(name or "").strip()
    if not n:
        return ""
    for p in pool:
        if n == p or n in p or p in n:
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
        if app and "轮廓立体" not in app:
            desc = app[:50]
            if cos and "固定主色调服装" not in cos:
                desc = "%s，身穿%s" % (desc, cos[:28])
            parts.append(desc)
        elif cn in safety_mod._KNOWN_IP_VISUAL_MAP:
            parts.append(safety_mod._KNOWN_IP_VISUAL_MAP[cn])
    return "；".join(parts)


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
) -> str:
    """编译干净、纯视觉、全剧画风锁定的生图/视频提示词（零工程词、零占位词、零未脱敏 IP 人名）。"""
    action_clean = str(visual_action or "").strip()
    if anti_celebrity:
        action_clean = safety_mod.scrub_ip_names(action_clean, characters=characters, character_bibles=bibles)
    cam_txt = "%s，%s，%s运镜，%s竖构图" % (
        _SIZE_ZH.get(size, "中景"), _ANGLE_ZH.get(angle, "平视"), move, aspect) if aspect == "9:16" else (
        "%s，%s，%s运镜，%s画幅" % (_SIZE_ZH.get(size, "中景"), _ANGLE_ZH.get(angle, "平视"), move, aspect))
    env_parts = [p for p in [loc_name, loc_anchor[:55] if loc_anchor else "", lighting[:40] if lighting else "",
                             ("%s/%s" % (time_of_day, weather)) if (time_of_day or weather) else ""] if p]
    env_txt = "场景：" + "，".join(env_parts) if env_parts else ""
    char_txt = _char_visual_clause(characters, bibles)
    parts = [style_preset["prompt_clause"], cam_txt]
    if env_txt:
        parts.append(env_txt)
    if char_txt:
        parts.append("人物：" + char_txt)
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
) -> List[Dict[str, Any]]:
    """无 LLM 或解析回退时的确定性导演连续分镜（严格遵守多角色、时间顺序、场景锚点与转场语义）。"""
    sc_no = int(sc.get("number") or (scene_idx + 1))
    loc_id = str(sc.get("location_id") or loc_meta.get("location_id") or ("LOC_%02d" % sc_no))
    loc_name = str(sc.get("location") or loc_meta.get("name") or ("场景 %d" % sc_no)).strip()
    loc_anchor = str(loc_meta.get("visual_anchor") or "").strip()
    lighting = str(loc_meta.get("lighting") or "").strip()
    tod = str(sc.get("time_of_day") or loc_meta.get("time_of_day") or "日").strip()
    weather = str(sc.get("weather") or loc_meta.get("weather") or "阴").strip()
    ambient = str(sc.get("ambient_sound") or loc_meta.get("ambient_sound") or "indoor_hum").strip()
    is_flashback = bool(sc.get("is_flashback"))

    sc_chars = [str(c).strip() for c in (sc.get("characters") or []) if str(c).strip()]
    if not sc_chars:
        sc_chars = [c for c in all_chars[:2] if c] or ["主角"]

    turns = sc.get("dialogue_turns") if isinstance(sc.get("dialogue_turns"), list) else []
    if not turns and str(sc.get("dialogue_sample") or "").strip():
        sp0 = str(sc.get("speaker") or sc_chars[0]).strip()
        turns = [{"speaker": sp0, "line": str(sc["dialogue_sample"]).strip(), "emotion": ""}]

    event = str(sc.get("event") or "").strip()
    conflict = str(sc.get("conflict") or "").strip()
    result = str(sc.get("result") or "").strip()

    raw_beats: List[Dict[str, Any]] = []
    # 1. 开场建立空间与起手动作镜
    raw_beats.append({
        "size": "WS" if scene_idx > 0 else "MS",
        "angle": "eye_level",
        "move": "推" if scene_idx == 0 else "移",
        "characters": sc_chars[:2],
        "speaker": "",
        "dialogue": "",
        "prev_state": "本场开场建立空间",
        "visual_action": event or ("在%s展开紧张对峙" % loc_name),
        "end_state": "空间与人物关系建立完成，冲突即将爆发",
        "is_establishing": True,
        "is_climax": False,
    })

    # 2. 每轮有来有回的对白正反打镜头（严格保证 speaker ∈ characters）
    for ti, turn in enumerate(turns[:4]):
        sp = _match_in_pool(turn.get("speaker") or sc_chars[ti % len(sc_chars)], sc_chars or all_chars)
        line = str(turn.get("line") or "").strip()
        emo = str(turn.get("emotion") or "").strip()
        other = next((c for c in sc_chars if c != sp), "")
        frame_chars = [sp] + ([other] if (other and ti % 2 == 0) else [])
        size = "MCU" if ti % 2 == 0 else "CU"
        angle = "over_shoulder" if (other and ti % 2 == 0) else ("low" if ti == len(turns) - 1 else "eye_level")
        move = "推" if ti % 2 == 0 else "固定"
        act_base = conflict if ti == 0 and conflict else ("%s直视对手，神情%s，情绪压迫感步步紧逼" % (sp, emo or "紧张"))
        raw_beats.append({
            "size": size,
            "angle": angle,
            "move": move,
            "characters": frame_chars,
            "speaker": sp,
            "dialogue": line,
            "prev_state": raw_beats[-1]["end_state"],
            "visual_action": act_base,
            "end_state": "%s说完台词，现场气氛进一步绷紧" % sp,
            "is_establishing": False,
            "is_climax": ti == len(turns) - 1,
        })

    # 3. 场尾动作结果/悬念反应镜
    if result:
        raw_beats.append({
            "size": "CU",
            "angle": "low",
            "move": "固定",
            "characters": sc_chars[:2],
            "speaker": "",
            "dialogue": "",
            "prev_state": raw_beats[-1]["end_state"],
            "visual_action": result,
            "end_state": result[:48],
            "is_establishing": False,
            "is_climax": True,
        })

    shots_out = []
    no = start_shot_no
    for bi, b in enumerate(raw_beats):
        no += 1
        if scene_idx == 0 and bi == 0:
            trans_in = "fade_from_black"
        elif bi == 0:
            trans_in = "flash_white" if is_flashback else "dip_to_black"
        else:
            trans_in = "hard_cut"

        dur_ms = _estimate_shot_ms(b["dialogue"], is_establishing=b["is_establishing"], is_climax=b["is_climax"])
        prompt = _compile_clean_prompt(
            b["visual_action"], b["size"], b["angle"], b["move"],
            loc_name, loc_anchor, lighting, tod, weather,
            b["characters"], bibles, style_preset, aspect=aspect, anti_celebrity=anti_celebrity,
        )
        shots_out.append({
            "shot_no": no,
            "scene_no": sc_no,
            "size": b["size"],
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
                "bgm_mood": str(sc.get("bgm_mood") or "mystery_tension"),
                "speaker": b["speaker"],
                "voice_over": False,
                "prev_state": b["prev_state"],
                "visual_action": b["visual_action"],
                "end_state": b["end_state"],
                "props_state": {},
                "duration_target_ms": dur_ms,
                "transition_in": trans_in,
                "safe_style": style_preset["key"],
                "ref_policy": "scene_anchor" if bi == 0 else "prev_shot_chain",
                "aspect": aspect,
                "eyeline": "right" if bi % 2 == 0 else "left",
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
) -> Tuple[Optional[List[Dict[str, Any]]], Dict[str, Any], int]:
    """调用真实大模型按单场物理时间轴一次性产出 4–6 个高度连贯分镜 JSON。"""
    sc_no = int(sc.get("number") or (scene_idx + 1))
    loc_id = str(sc.get("location_id") or loc_meta.get("location_id") or ("LOC_%02d" % sc_no))
    loc_name = str(sc.get("location") or loc_meta.get("name") or ("场景 %d" % sc_no)).strip()
    loc_anchor = str(loc_meta.get("visual_anchor") or "").strip()
    lighting = str(loc_meta.get("lighting") or "").strip()
    tod = str(sc.get("time_of_day") or loc_meta.get("time_of_day") or "日").strip()
    weather = str(sc.get("weather") or loc_meta.get("weather") or "阴").strip()
    ambient = str(sc.get("ambient_sound") or loc_meta.get("ambient_sound") or "indoor_hum").strip()
    is_flashback = bool(sc.get("is_flashback"))

    sc_chars = [str(c).strip() for c in (sc.get("characters") or []) if str(c).strip()] or all_chars[:3]
    turns = sc.get("dialogue_turns") if isinstance(sc.get("dialogue_turns"), list) else []
    if not turns and str(sc.get("dialogue_sample") or "").strip():
        turns = [{"speaker": str(sc.get("speaker") or (sc_chars[0] if sc_chars else "")), "line": str(sc["dialogue_sample"]).strip()}]

    sys_p = (
        "你是好莱坞与头部竖屏短剧总导演。任务：把给定的【单场戏】按严格物理时间先后顺序，拆解为 **4–6 个连贯电影分镜**，"
        "输出严格 JSON（禁止 Markdown 包裹）：\n"
        "{\"shots\": [\n"
        "  {\"size\": \"WS或MS或MCU或CU或ECU\", \"angle\": \"eye_level或low或high或over_shoulder\",\n"
        "   \"move\": \"固定或推或摇或跟或移\",\n"
        "   \"characters\": [\"画面中真实可见的角色真名(0-3人)\"],\n"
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
        "3) 景别交替递进（开场建立空间 → 正反打冲突推进 → 情绪反应/悬念特写），严禁连续 3 镜同景别；"
        "4) 全场锁定同一空间与光照方向，严禁擅自改换房间或昼夜。"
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
        "event": sc.get("event") or "",
        "goal": sc.get("goal") or "",
        "conflict": sc.get("conflict") or "",
        "result": sc.get("result") or "",
        "dialogue_turns": turns,
        "visual_style": style_preset["label"],
    }, ensure_ascii=False)

    try:
        sub = text_adapter.submit({
            "system_prompt": sys_p,
            "prompt": usr_p,
            "enable_thinking": False,
            "json_mode": True,
            "max_tokens": 1800,
        })
        txt = safety_mod._extract_ai_text(sub)
        fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", txt)
        cand = fence.group(1).strip() if fence else txt
        data = json.loads(cand)
        raw_shots = data.get("shots") if isinstance(data, dict) else (data if isinstance(data, list) else None)
        if not isinstance(raw_shots, list) or len(raw_shots) < 2:
            return None, {}, 0

        shots_out = []
        no = start_shot_no
        for bi, rs in enumerate(raw_shots[:7]):
            if not isinstance(rs, dict):
                continue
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
            if dialogue and speaker and not any(_match_in_pool(speaker, [x]) == x for x in sh_chars):
                sh_chars = [speaker] + sh_chars[:2]
            if not sh_chars and sc_chars:
                sh_chars = [sc_chars[0]]

            visual_action = str(rs.get("visual_action") or "").strip() or (sc.get("event") or "人物对峙")
            prev_st = str(rs.get("prev_state") or "").strip()
            end_st = str(rs.get("end_state") or "").strip()
            props_st = rs.get("props_state") if isinstance(rs.get("props_state"), dict) else {}

            if scene_idx == 0 and bi == 0:
                trans_in = "fade_from_black"
            elif bi == 0:
                trans_in = "flash_white" if is_flashback else "dip_to_black"
            else:
                trans_in = "hard_cut"

            dur_ms = _estimate_shot_ms(dialogue, is_establishing=(bi == 0), is_climax=(bi == len(raw_shots) - 1))
            prompt = _compile_clean_prompt(
                visual_action, size, angle, move,
                loc_name, loc_anchor, lighting, tod, weather,
                sh_chars, bibles, style_preset, aspect=aspect, anti_celebrity=anti_celebrity,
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
                    "bgm_mood": str(sc.get("bgm_mood") or "mystery_tension"),
                    "speaker": speaker,
                    "voice_over": False,
                    "prev_state": prev_st,
                    "visual_action": visual_action,
                    "end_state": end_st,
                    "props_state": props_st,
                    "duration_target_ms": dur_ms,
                    "transition_in": trans_in,
                    "safe_style": style_preset["key"],
                    "ref_policy": "scene_anchor" if bi == 0 else "prev_shot_chain",
                    "aspect": aspect,
                    "eyeline": "right" if bi % 2 == 0 else "left",
                },
            })
        if not shots_out:
            return None, {}, 0
        return shots_out, (sub.get("usage") or {}), int(sub.get("elapsed_ms") or 0)
    except Exception:  # noqa: BLE001
        return None, {}, 0


def generate_continuous_storyboard(
    scenes: List[Dict[str, Any]],
    visual_constitution: Optional[Dict[str, Any]] = None,
    characters: Optional[List[str]] = None,
    character_bibles: Optional[Dict[str, Any]] = None,
    locations: Optional[List[Dict[str, Any]]] = None,
    text_adapter: Any = None,
    aspect: str = "9:16",
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """生成整集高度连续分镜表，返回 (shots, meta)。"""
    vc = visual_constitution or {}
    style_key = str(vc.get("style_key") or "guoman_3d").strip()
    anti_celeb = bool(vc.get("anti_celebrity", True))
    preset = safety_mod.get_style_preset(style_key)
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

    for si, sc in enumerate(scenes or []):
        lid = str(sc.get("location_id") or "")
        lname = str(sc.get("location") or "")
        loc_meta = loc_by_id.get(lid) or loc_by_name.get(lname) or {}
        sc_shots = None
        if use_llm:
            sc_shots, u, ms = _llm_scene_shots(
                sc, si, len(all_shots), prev_scene_end, loc_meta,
                all_chars, bibles, preset, text_adapter,
                aspect=aspect, anti_celebrity=anti_celeb,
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
                sc, si, len(all_shots), loc_meta,
                all_chars, bibles, preset,
                aspect=aspect, anti_celebrity=anti_celeb,
            )
        all_shots.extend(sc_shots)
        if sc_shots:
            prev_scene_end = (sc_shots[-1].get("continuity") or {}).get("end_state") or prev_scene_end

    meta = {
        "style_key": preset["key"],
        "llm_scenes": llm_scenes,
        "total_scenes": len(scenes or []),
        "total_shots": len(all_shots),
        "usage": total_usage,
        "elapsed_ms": total_ms,
    }
    return all_shots, meta
