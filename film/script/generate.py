"""M2 剧本生成（实现层）：调文本适配器产出 Step Outline 并结构校验。

无凭据时走 MockProvider（确定性 outline）；有凭据后由真实 LLM 输出替换 Mock，解析/校验逻辑不变。
"""
from . import enums, outline, retention


PROMPT_TEMPLATE = (
    "你是商业短剧首席编剧。请围绕故事核「%s」生成高质量单集 Step Outline 与核心角色档案，"
    "输出严格 JSON（禁止 Markdown 包裹）：\n"
    "{\"characters\":[{\"name\":\"角色真名\",\"archetype\":\"人设标签\",\"flaw_contrast\":\"核心反差/缺陷\","
    "\"obsession\":\"核心执念\",\"speech_style\":\"说话风格\",\"appearance\":\"固定外貌锚定词（年龄/五官/发型/特征）\","
    "\"costume\":\"固定主色调服装\",\"signature_prop\":\"标志性道具\",\"voice_key\":\"longanlingxin或longanlufeng\"}],"
    "\"scenes\":[{\"number\":1,\"event\":\"具体可拍画面事件\",\"goal\":\"角色本场目标\",\"conflict\":\"直接阻碍与冲突\","
    "\"result\":\"场尾转折结果\",\"beats\":[\"Opening Image\"],\"characters\":[\"出场角色名\"],"
    "\"speaker\":\"本场台词说话人真名\",\"dialogue_sample\":\"≤18字核心强台词\"}]}\n"
    "硬性创作准则："
    "1) 紧扣提供的原著正文与角色真名，提取 2-4 名核心角色（绝对不要用「主角」「配角」泛称）；"
    "2) 输出 12-15 场高密度快节奏场次，第 1 场黄金3秒直接抛强冲突画面，最后 1 场必留强悬念断章；"
    "3) 视觉化动作替代心理独白，每场含 1 句有锋芒的短台词（≤18字）且准确填写 speaker 说话人真名，禁止播音腔和说教感；"
    "4) 每场 beats 从 Save the Cat 15 拍英文原名中依次分配（Opening Image 到 Final Image 全部覆盖）。"
    "只输出合法 JSON。")


SHORT_DRAMA_PROMPT_TEMPLATE = (
    "你是国内头部竖屏爆款短剧（红果/ReelShort S 级）总编剧兼分场导演。请围绕故事核「%s」将提供的原著正文改编为 1 集 **2–4 分钟高能连续竖屏短剧剧本**，"
    "输出严格 JSON（禁止 Markdown 包裹）：\n"
    "{\n"
    "  \"opening_hook\": \"0–3秒黄金开场强钩子（直接抛视觉奇观、强屈辱冲突或生死危机，严禁慢热铺垫）\",\n"
    "  \"ending_cliffhanger\": \"集尾最后3秒强断章卡点（信息惊天反转、新强敌压境或生死瞬间定格，逼观众立刻点下一集）\",\n"
    "  \"characters\": [\n"
    "    {\"name\": \"角色真名\", \"archetype\": \"人设标签\", \"flaw_contrast\": \"核心反差\",\n"
    "     \"obsession\": \"核心执念\", \"speech_style\": \"说话风格\",\n"
    "     \"appearance\": \"具体外貌锚定词（明确年龄/脸型/发型/眼镜或伤疤特征，严禁写‘轮廓立体/极具辨识度’等空话）\",\n"
    "     \"costume\": \"具体固定服装（如‘洗旧深灰连帽卫衣配牛仔裤’，严禁写‘固定主色调服装’）\",\n"
    "     \"signature_prop\": \"具体标志道具\", \"voice_key\": \"从音色池选独立不重复音色\"}\n"
    "  ],\n"
    "  \"locations\": [\n"
    "    {\"location_id\": \"LOC_01\", \"name\": \"具体场景名\", \"time_of_day\": \"日或夜或黄昏或清晨\",\n"
    "     \"weather\": \"晴或阴或暴雨或夜风\", \"lighting\": \"主光源方向与色温描述\",\n"
    "     \"visual_anchor\": \"建筑结构与标志陈设（30–60字，固定全场景统一美术）\",\n"
    "     \"ambient_sound\": \"indoor_hum或rain_storm或aquarium_hum或night_wind或city_street\"}\n"
    "  ],\n"
    "  \"scenes\": [\n"
    "    {\"number\": 1, \"location_id\": \"LOC_01\", \"location\": \"具体场景名\", \"time_of_day\": \"日\",\n"
    "     \"weather\": \"阴\", \"ambient_sound\": \"indoor_hum\",\n"
    "     \"bgm_mood\": \"mystery_tension或confrontation_high或humiliation_cold或payoff_rise或warm_memory\",\n"
    "     \"beat_role\": \"hook_0_3s或pressure_build或reversal_1或climax_slap或cliffhanger_freeze\",\n"
    "     \"power_shift\": \"本场强弱势地位变化（如：反派施压→主角隐忍反击）\",\n"
    "     \"info_gap\": \"本场新抛出的信息差/悬念（如：信封印章竟是十年前失踪案铁证）\",\n"
    "     \"sfx_cue\": \"none或impact_boom或riser_drop或cliff_sting或slap_hit\",\n"
    "     \"is_flashback\": false,\n"
    "     \"event\": \"按真实物理时间先后描述本场视觉事件\",\n"
    "     \"goal\": \"角色本场目标\", \"conflict\": \"直接冲突升级\", \"result\": \"场尾动作与情绪转折\",\n"
    "     \"characters\": [\"出场角色1\", \"出场角色2\"],\n"
    "     \"dialogue_turns\": [\n"
    "       {\"speaker\": \"出场角色1\", \"line\": \"6–20字口语化交锋短打台词（严禁念书稿/总结腔）\",\n"
    "        \"emotion\": \"暴怒或冷笑或惊恐或压抑\", \"vocal_delivery\": \"演戏语气如‘拍桌暴吼’或‘压低嗓音咬牙冷笑’\",\n"
    "        \"physical_beat\": \"说话同时的物理互动动作如‘一把抢过信封拍在桌上逼近半步’\"},\n"
    "       {\"speaker\": \"出场角色2\", \"line\": \"6–20字正面反击或接茬台词\",\n"
    "        \"emotion\": \"倔强或嘲讽\", \"vocal_delivery\": \"演戏语气如‘冷冷挑眉反问’\",\n"
    "        \"physical_beat\": \"说话同时的物理互动动作如‘毫不退让直视对方、手指攥紧门把’\"}\n"
    "     ]}\n"
    "  ]\n"
    "}\n"
    "硬性创作铁律：\n"
    "1) **4–5 个核心大场**（严禁拆成 12–15 个碎片流水账！每场演透 25–50 秒高密度冲突，每 45 秒必有一次反转或爽点）；\n"
    "2) 第 1 场 `beat_role=\"hook_0_3s\"` 黄金3秒直接抛最强冲突/异象（`sfx_cue=\"impact_boom\"`），最后 1 场 `beat_role=\"cliffhanger_freeze\"` 必留强悬念断章（`sfx_cue=\"cliff_sting\"`）；\n"
    "3) **每场必须含 2–4 轮有来有回的 A/B 角色短打对白 `dialogue_turns`**（每句 6–20 字、极度口语化、每轮必填 `vocal_delivery` 与 `physical_beat` 让台词和画面动作融为一体，严禁照着小说书稿念说明文！），每轮 `speaker` 严格属于本场 `characters`；\n"
    "4) 音色差异化分配（禁止全剧男女各挤 1 个音色！）：少年 `longjielidou`、少女 `longanlingxin`、都市/严厉女 `longxiaochun`、暴躁中年男 `longanlufeng`、豪爽大汉 `longlaotie`、低沉神秘男 `longanzhi`、干练青年男 `longshuo`；\n"
    "5) 角色外貌/服装与场景陈设必须写具体可画细节，严禁出现任何模板空词；同一物理地点（如同一片河岸/同一房间）必须全程复用同一个 `location_id`（如全集共用 `LOC_01`），严禁把同一地点拆成多个不同 LOC。\n"
    "只输出合法 JSON。"
)


def build_script_messages(logline, mode="half_hour", genre="", formula="",
                          characters=None, memory_context="", episode=1, existing_locations=None):
    """拆分为字节恒定 System（全季 1–500 集零变化，最大化 Qwen 前缀缓存命中）与动态 User（集号、出场角色、已有场景与原著片段）。"""
    if mode == "short_drama":
        sys_parts = [SHORT_DRAMA_PROMPT_TEMPLATE % logline]
    else:
        sys_parts = [PROMPT_TEMPLATE % logline]
    if genre:
        sys_parts.append("题材：%s。" % genre)
    if formula:
        sys_parts.append("优先遵循爆款叙事配方：%s。" % formula)
    sys_prompt = "\n".join(sys_parts)

    user_parts = ["当前为第 %d 集（形态：%s）。" % (episode, mode)]
    if characters:
        real_chars = [str(c) for c in characters if str(c) not in ("主角", "配角", "旁白", "画外音")][:12]
        if real_chars:
            user_parts.append("既有角色设定（请沿用这些真名）：%s。" % "；".join(real_chars))
    if existing_locations:
        loc_tags = []
        for l in existing_locations[:10]:
            if isinstance(l, dict) and l.get("name"):
                loc_tags.append("%s=%s" % (l.get("location_id") or "", l.get("name")))
        if loc_tags:
            user_parts.append("全剧既有核心场景（复现旧场景必须沿用原 location_id，新增场景请递增编号避免撞号）：%s。" % "；".join(loc_tags))
    if memory_context:
        user_parts.append("本集原著正文/前情记忆（请紧扣其中真实事件、人物与细节改编）：\n%s" % str(memory_context)[:6400])
    if mode == "short_drama":
        user_parts.append(
            "【输出格式铁律】必须返回单个顶层 JSON 对象（必须以 { 开头，严禁输出顶层数组 [...]，严禁把键名翻译成中文如 场景编号/画面描述/台词/旁白）。"
            "顶层必含英文键 opening_hook、ending_cliffhanger、characters（2–4名角色含 name/archetype/appearance/costume/signature_prop/voice_key）、"
            "locations（含 location_id/name/time_of_day/weather/lighting/visual_anchor/ambient_sound）、"
            "scenes（4–5场，每场必含 number/location_id/location/time_of_day/weather/ambient_sound/bgm_mood/beat_role/event/goal/conflict/result/characters/dialogue_turns[2–4轮含speaker/line/emotion/vocal_delivery/physical_beat]）。"
            "所有台词必须是角色口语交锋对白，严禁使用旁白替代！"
        )
    else:
        user_parts.append(
            "【输出格式铁律】必须返回单个顶层 JSON 对象（以 { 开头，严禁输出顶层数组或中文键名），"
            "顶层必含英文键 characters 与 scenes（12–15场，每场必含 number/event/goal/conflict/result/beats/characters/speaker/dialogue_sample）。"
        )
    user_prompt = "\n".join(user_parts)
    return sys_prompt, user_prompt


def build_script_prompt(logline, mode="half_hour", genre="", formula="",
                        characters=None, memory_context="", episode=1):
    """编译带爆款节奏、原著正文、角色设定与跨集记忆的商业编剧提示词（兼容单字符串接口）。"""
    sys_p, usr_p = build_script_messages(
        logline, mode=mode, genre=genre, formula=formula,
        characters=characters, memory_context=memory_context, episode=episode)
    return sys_p + "\n" + usr_p


def _normalize_beats(scenes):
    """保证合法 LLM 产出的场景列表覆盖全部 15 拍（防止模型翻译拍名或漏 1 拍导致整集真实剧本被丢弃）。"""
    valid_set = set(enums.BEATS_15)
    covered = set()
    for sc in scenes:
        cleaned = [b for b in (sc.get("beats") or []) if b in valid_set]
        sc["beats"] = cleaned
        covered.update(cleaned)
    missing = [b for b in enums.BEATS_15 if b not in covered]
    if missing and scenes:
        n = len(scenes)
        for idx, b in enumerate(missing):
            pos = min(n - 1, int(idx * n / float(len(missing))))
            if b not in scenes[pos]["beats"]:
                scenes[pos]["beats"].append(b)
    for i, sc in enumerate(scenes):
        if not sc["beats"]:
            sc["beats"] = [enums.BEATS_15[i % len(enums.BEATS_15)]]


def _parse_llm_outline(text, episode=1, mode="half_hour"):
    """尝试解析 LLM 返回的 JSON outline、角色圣经与场景定景；兼容对象 {"scenes":...} 与顶层数组 [...]；失败返回 None。"""
    import json as _json
    import re as _re
    if not text:
        return None
    if isinstance(text, (dict, list)):
        data = text
    else:
        s_txt = str(text).strip()
        fence = _re.search(r"```(?:json)?\s*([\s\S]*?)```", s_txt)
        cand = fence.group(1).strip() if fence else s_txt
        data = None
        try:
            data = _json.loads(cand)
        except Exception:
            for pat in (r"\{[\s\S]*\}", r"\[[\s\S]*\]"):
                m = _re.search(pat, cand)
                if m:
                    try:
                        data = _json.loads(m.group(0))
                        break
                    except Exception:
                        continue
        if data is None:
            return None
    if isinstance(data, list):
        # 兼容 qwen4-max 在 json_mode 下把整集对象包在单元素数组 [{"opening_hook":..., "scenes":[...]}] 中
        if len(data) == 1 and isinstance(data[0], dict) and isinstance(data[0].get("scenes"), list):
            data = data[0]
            scenes_raw = data.get("scenes")
        else:
            scenes_raw = data
            data = {"scenes": scenes_raw}
    else:
        if isinstance(data, dict) and not isinstance(data.get("scenes"), list):
            for _k in ("episode", "script", "data", "result"):
                sub_d = data.get(_k)
                if isinstance(sub_d, dict) and isinstance(sub_d.get("scenes"), list):
                    data = sub_d
                    break
            if not isinstance(data.get("scenes"), list):
                for _lk in ("场次", "分场", "剧本"):
                    if isinstance(data.get(_lk), list):
                        data = dict(data)
                        data["scenes"] = data[_lk]
                        break
        scenes_raw = (data or {}).get("scenes")
    if not isinstance(scenes_raw, list) or not scenes_raw:
        return None

    locs_raw = (data or {}).get("locations") or []
    loc_by_id = {}
    extracted_locations = []
    if isinstance(locs_raw, list):
        for li, loc in enumerate(locs_raw[:12], 1):
            if not isinstance(loc, dict) or not loc.get("name"):
                continue
            lid = str(loc.get("location_id") or ("LOC_%02d" % li)).strip()
            lrec = {
                "location_id": lid,
                "name": str(loc.get("name")).strip(),
                "time_of_day": str(loc.get("time_of_day") or "日").strip(),
                "weather": str(loc.get("weather") or "阴").strip(),
                "lighting": str(loc.get("lighting") or "").strip(),
                "visual_anchor": str(loc.get("visual_anchor") or "").strip(),
                "ambient_sound": str(loc.get("ambient_sound") or "indoor_hum").strip(),
            }
            loc_by_id[lid] = lrec
            extracted_locations.append(lrec)

    scenes = []
    seen_char_names = []
    seen_char_hints = {}
    substantive = 0
    for i, sc in enumerate(scenes_raw[:25], 1):
        if not isinstance(sc, dict):
            continue
        ev_raw = (sc.get("event") or sc.get("action") or sc.get("visual")
                  or sc.get("visual_event") or sc.get("scene_description")
                  or sc.get("description") or sc.get("summary")
                  or sc.get("事件") or sc.get("画面") or sc.get("画面描述")
                  or sc.get("场景描述") or sc.get("剧情") or sc.get("情节")
                  or sc.get("描述") or "")
        ev_txt = str(ev_raw).strip()
        if ev_txt and not ev_txt.startswith("余波与悬念延伸"):
            substantive += 1
        goal_txt = str(sc.get("goal") or sc.get("objective") or sc.get("目标") or "").strip()
        conf_txt = str(sc.get("conflict") or sc.get("obstacle") or sc.get("冲突") or "").strip()
        res_txt = str(sc.get("result") or sc.get("outcome") or sc.get("转折") or sc.get("结果") or "").strip()
        # 绝不塞入无意义的字面占位词「目标/冲突/结果」污染 M2 卡片与分镜；缺失时从事件/对白提炼简明语义
        if goal_txt in ("", "目标"):
            goal_txt = ""
        if conf_txt in ("", "冲突"):
            conf_txt = ""
        if res_txt in ("", "结果"):
            res_txt = ""
        num_val = sc.get("number") or sc.get("scene_no") or sc.get("场次") or sc.get("场景编号") or i
        try:
            if isinstance(num_val, str):
                _dm = _re.search(r"\d+", num_val)
                num_val = int(_dm.group(0)) if _dm else i
            else:
                num_val = int(num_val)
        except Exception:
            num_val = i
        lid = str(sc.get("location_id") or ("LOC_%02d" % i)).strip()
        lmeta = loc_by_id.get(lid) or {}
        loc_name = str(sc.get("location") or sc.get("地点") or sc.get("场景") or sc.get("场景名") or lmeta.get("name") or "").strip()
        tod = str(sc.get("time_of_day") or sc.get("时间") or sc.get("时段") or lmeta.get("time_of_day") or "日").strip()
        weather = str(sc.get("weather") or sc.get("天气") or sc.get("天气/光线") or lmeta.get("weather") or "阴").strip()
        amb = str(sc.get("ambient_sound") or lmeta.get("ambient_sound") or "").strip()
        if not amb or amb == "indoor_hum":
            _lp = loc_name + " " + str(lmeta.get("visual_anchor") or "")
            if any(k in _lp for k in ("河", "湖", "溪", "江", "海", "柳树", "草坡", "水岸", "岸边", "水库", "池塘")):
                amb = "river_cicada"
            elif any(k in _lp for k in ("街道", "马路", "广场", "市集", "户外", "公园", "山林", "村口")):
                amb = "outdoor_wind"
            else:
                amb = "indoor_hum"
        slug = ("%s · %s" % (loc_name, tod)) if loc_name else ("场景 %d · %s" % (i, tod))
        item = outline.make_scene(
            num_val, slug, ev_txt or ("事件 %d" % i),
            goal_txt or (ev_txt[:24] if ev_txt else ""),
            conf_txt or (ev_txt[24:56] if len(ev_txt) > 28 else ""),
            res_txt,
            sc.get("beats") or sc.get("节拍") or ["Opening Image"])
        item["location_id"] = lid
        item["location"] = loc_name or ("场景 %d" % i)
        item["time_of_day"] = tod
        item["weather"] = weather
        item["ambient_sound"] = amb
        item["bgm_mood"] = str(sc.get("bgm_mood") or "mystery_tension").strip()
        item["beat_role"] = str(sc.get("beat_role") or "").strip()
        item["power_shift"] = str(sc.get("power_shift") or "").strip()
        item["info_gap"] = str(sc.get("info_gap") or "").strip()
        item["sfx_cue"] = str(sc.get("sfx_cue") or "none").strip()
        item["is_flashback"] = bool(sc.get("is_flashback"))

        turns_raw = (
            sc.get("dialogue_turns")
            or sc.get("dialogues")
            or (sc.get("dialogue") if isinstance(sc.get("dialogue"), list) else None)
            or (sc.get("台词") if isinstance(sc.get("台词"), list) else None)
        )
        turns = []
        if isinstance(turns_raw, list):
            for t in turns_raw[:6]:
                if isinstance(t, dict):
                    ln_txt = str(t.get("line") or t.get("text") or t.get("content") or t.get("台词") or "").strip()
                    if ln_txt:
                        spk_t = str(t.get("speaker") or t.get("character") or t.get("role") or t.get("name") or t.get("说话人") or "").strip()
                        turns.append({
                            "speaker": spk_t,
                            "line": ln_txt,
                            "emotion": str(t.get("emotion") or t.get("情绪") or "").strip(),
                            "vocal_delivery": str(t.get("vocal_delivery") or t.get("tone") or t.get("delivery") or "").strip(),
                            "physical_beat": str(t.get("physical_beat") or t.get("action") or "").strip(),
                        })
        if turns:
            item["dialogue_turns"] = turns
            item["dialogue_sample"] = turns[0]["line"]
            if turns[0]["speaker"]:
                item["speaker"] = turns[0]["speaker"]
        else:
            dlg_raw = (sc.get("dialogue_sample") or sc.get("dialogue")
                       or sc.get("line") or sc.get("台词") or sc.get("台词/旁白")
                       or sc.get("对白") or sc.get("对话") or "")
            if isinstance(dlg_raw, str) and dlg_raw.strip():
                item["dialogue_sample"] = dlg_raw.strip()
            spk_raw = sc.get("speaker") or sc.get("character") or sc.get("说话人") or ""
            if isinstance(spk_raw, str) and spk_raw.strip():
                item["speaker"] = spk_raw.strip()

        if sc.get("hook"):
            item["hook"] = str(sc["hook"]).strip()
        chars_raw_sc = sc.get("characters") or sc.get("角色") or sc.get("出场人物") or sc.get("人物") or sc.get("登场角色")
        sc_chars = []
        if isinstance(chars_raw_sc, list) and chars_raw_sc:
            for _cr in chars_raw_sc:
                _cs = str(_cr).strip()
                if not _cs:
                    continue
                _cm = _re.match(r"^([^（(]+)[（(]([^）)]+)[）)]", _cs)
                if _cm:
                    _base_n = _cm.group(1).strip()
                    _hint_n = _cm.group(2).strip()
                    if _base_n:
                        _cs = _base_n
                        if _hint_n and _base_n not in seen_char_hints:
                            seen_char_hints[_base_n] = _hint_n
                if _cs and _cs not in sc_chars:
                    sc_chars.append(_cs)
            sc_chars = sc_chars[:4]
        for t in turns:
            sp_t = t.get("speaker") or ""
            if sp_t and sp_t not in sc_chars and sp_t not in ("主角", "配角", "旁白"):
                sc_chars.append(sp_t)
        if sc_chars:
            item["characters"] = sc_chars[:4]
            for cn in sc_chars[:4]:
                if cn not in seen_char_names and cn not in ("主角", "配角", "旁白"):
                    seen_char_names.append(cn)
        scenes.append(item)

    if mode == "short_drama":
        # 2–4 分钟竖屏短剧：接受 3–8 场实质高密度大场（不再强塞 Save the Cat 15 拍，保留商业短剧节拍角色）
        if len(scenes) < 3 or substantive < 3:
            return None
        default_roles = ["hook_0_3s", "pressure_build", "reversal_1", "climax_slap", "cliffhanger_freeze"]
        for si, sc in enumerate(scenes):
            if not sc.get("beat_role"):
                if si == 0:
                    sc["beat_role"] = "hook_0_3s"
                elif si == len(scenes) - 1:
                    sc["beat_role"] = "cliffhanger_freeze"
                else:
                    sc["beat_role"] = default_roles[min(si, len(default_roles) - 2)]
            sc["beats"] = [sc["beat_role"]]
        opening_hook = str((data or {}).get("opening_hook") or scenes[0].get("event") or "").strip()
        ending_cliff = str((data or {}).get("ending_cliffhanger") or scenes[-1].get("result") or "").strip()
        ol = {
            "form": "short_drama",
            "opening_hook": opening_hook,
            "ending_cliffhanger": ending_cliff,
            "scenes": scenes,
            "act1_break": 0.22,
            "midpoint": 0.50,
            "act2_break": 0.80,
            "truby_nodes": list(enums.TRUBY_NODES),
        }
    else:
        if len(scenes) < 6 or substantive < 6:
            return None
        while len(scenes) < 12:
            k = len(scenes) + 1
            last = scenes[-1]
            scenes.append(outline.make_scene(
                k, "SLUG", "余波与悬念延伸（接场 %d）" % last["number"],
                last["goal"], last["conflict"], last["result"], [enums.BEATS_15[(k - 1) % 15]]))
        _normalize_beats(scenes)
        ol = outline.make_outline("half_hour", scenes, 0.24, 0.50, 0.80, list(enums.TRUBY_NODES))

    chars_raw = (data or {}).get("characters") or (data or {}).get("角色")
    _BAD_CHAR_NAMES = {"主角", "配角", "旁白", "画外音", "路人", "群众"}
    if isinstance(chars_raw, list) and chars_raw:
        ol["extracted_characters"] = [
            c for c in chars_raw
            if isinstance(c, dict) and str(c.get("name") or "").strip()
            and str(c.get("name") or "").strip() not in _BAD_CHAR_NAMES
        ][:10]
    elif seen_char_names:
        ol["extracted_characters"] = [
            ({"name": cn, "archetype": seen_char_hints[cn]} if cn in seen_char_hints else {"name": cn})
            for cn in seen_char_names if cn not in _BAD_CHAR_NAMES
        ][:8]
    if extracted_locations:
        ol["extracted_locations"] = extracted_locations
    elif mode == "short_drama":
        # 从场次自动归纳去重场景列表
        auto_locs = []
        seen_lids = set()
        for sc in scenes:
            lid = sc.get("location_id") or ("LOC_%02d" % sc["number"])
            if lid in seen_lids:
                continue
            seen_lids.add(lid)
            auto_locs.append({
                "location_id": lid,
                "name": sc.get("location") or ("场景 %d" % sc["number"]),
                "time_of_day": sc.get("time_of_day") or "日",
                "weather": sc.get("weather") or "阴",
                "lighting": "电影感戏剧光影",
                "visual_anchor": sc.get("location") or "",
                "ambient_sound": sc.get("ambient_sound") or "indoor_hum",
            })
        ol["extracted_locations"] = auto_locs
    return ol


def _extract_llm_text(sub, result):
    raw_resp = None
    if isinstance(sub, dict) and (sub.get("text") or sub.get("data")):
        raw_resp = sub.get("text") or sub.get("data")
    elif isinstance(result, dict):
        raw_resp = result.get("text") or result.get("data")
    text = raw_resp
    if isinstance(text, dict):
        ch = text.get("choices")
        if isinstance(ch, list) and ch:
            text = (ch[0].get("message") or {}).get("content")
    return text


def _merge_usage(acc, extra):
    if not isinstance(extra, dict):
        return acc
    out = dict(acc or {})
    for k in ("prompt_tokens", "completion_tokens", "total_tokens", "cached_tokens", "input_tokens", "output_tokens"):
        if extra.get(k) is not None:
            out[k] = int(out.get(k) or 0) + int(extra.get(k) or 0)
    return out


def generate_outline(logline, adapter, episode=1, mode="half_hour",
                     genre="", formula="", characters=None, memory_context="", existing_locations=None):
    """调 LLM（或 Mock）生成 Step Outline，结构校验后返回 (outline, checkpoint)。

    真实 LLM：解析其 JSON 输出为 outline（同步带出角色圣经与累计 token 用量）；
    若首次输出被提前截断、空响应或键名异常，自动带格式提醒重试 1 次；仍失败或 Mock 则回退确定性 outline。
    结构不合规抛 ValueError（上游 worker 转 content_reject 失败，不自动重试）。
    """
    sys_prompt, user_prompt = build_script_messages(
        logline, mode=mode, genre=genre, formula=formula,
        characters=characters, memory_context=memory_context, episode=episode,
        existing_locations=existing_locations)
    sub = adapter.submit({
        "system_prompt": sys_prompt,
        "prompt": user_prompt,
        "enable_thinking": False,
        "json_mode": True,
        "max_tokens": 6144,
    })
    result = adapter.query(sub["task_id"])
    text = _extract_llm_text(sub, result)
    parsed = _parse_llm_outline(text, episode, mode=mode)
    total_usage = _merge_usage({}, sub.get("usage") if isinstance(sub, dict) else {})
    total_elapsed = int((sub.get("elapsed_ms") if isinstance(sub, dict) else 0) or 0)
    # 真实大模型偶发空响应、提前截断或改写 JSON 键名导致解析为 None 时，自动显式提醒重试 1 次
    if parsed is None and not str(sub.get("task_id", "")).startswith("mock:"):
        if mode == "short_drama":
            retry_prompt = (
                user_prompt
                + "\n【格式强约束】上次输出不符合英文 JSON 对象结构（可能误用了中文键名或顶层数组）。"
                "请严格输出单个顶层 JSON 对象 {...}，包含 opening_hook/ending_cliffhanger/characters/locations/scenes（4–5 场），"
                "每场严格使用英文键名 number/location_id/location/time_of_day/weather/ambient_sound/bgm_mood/beat_role/"
                "event/goal/conflict/result/characters/dialogue_turns（2–4 轮含 speaker/line/emotion/vocal_delivery/physical_beat）。"
            )
        else:
            retry_prompt = (
                user_prompt
                + "\n【格式强约束】上次输出不完整或键名缺失，请完整输出 12-15 场合法英文 JSON 对象，每场严格使用英文键名 "
                "number/event/goal/conflict/result/beats/characters/speaker/dialogue_sample，禁止提前截断。"
            )
        sub2 = adapter.submit({
            "system_prompt": sys_prompt,
            "prompt": retry_prompt,
            "enable_thinking": False,
            "json_mode": True,
            "max_tokens": 6144,
        })
        result2 = adapter.query(sub2["task_id"])
        total_usage = _merge_usage(total_usage, sub2.get("usage") if isinstance(sub2, dict) else {})
        total_elapsed += int((sub2.get("elapsed_ms") if isinstance(sub2, dict) else 0) or 0)
        text2 = _extract_llm_text(sub2, result2)
        parsed2 = _parse_llm_outline(text2, episode, mode=mode)
        if parsed2 is not None:
            sub, result, parsed = sub2, result2, parsed2
    real_llm = parsed is not None
    ol = parsed or _mock_outline(episode)
    retention_report = None
    if ol.get("form") == "short_drama":
        retention_report = retention.score_short_drama(ol)
        # 若为真实 LLM 且商业留存评分未达 S/A 级阈值（<72 或钩子/卡点否决），执行最多 1 次定向返工
        if real_llm and not retention_report["passed"] and not str(sub.get("task_id", "")).startswith("mock:"):
            repair_hint = retention.build_repair_instruction(retention_report)
            if repair_hint:
                sub_fix = adapter.submit({
                    "system_prompt": sys_prompt,
                    "prompt": user_prompt + "\n\n" + repair_hint,
                    "enable_thinking": False,
                    "json_mode": True,
                    "max_tokens": 6144,
                })
                res_fix = adapter.query(sub_fix["task_id"])
                total_usage = _merge_usage(total_usage, sub_fix.get("usage") if isinstance(sub_fix, dict) else {})
                total_elapsed += int((sub_fix.get("elapsed_ms") if isinstance(sub_fix, dict) else 0) or 0)
                txt_fix = _extract_llm_text(sub_fix, res_fix)
                parsed_fix = _parse_llm_outline(txt_fix, episode, mode=mode)
                if parsed_fix is not None:
                    rep_fix = retention.score_short_drama(parsed_fix)
                    if rep_fix["total"] >= retention_report["total"]:
                        ol = parsed_fix
                        retention_report = rep_fix
                        sub, result = sub_fix, res_fix
        ol["retention_score"] = retention_report
    else:
        violations = outline.validate_outline(ol)
        if violations:
            raise ValueError("生成的 outline 结构不合规：%s" % ";".join(violations))
    checkpoint = {
        "produced_keys": [result.get("result", {}).get("object_key", "llm/outline" if real_llm else "mock/outline")],
        "real_llm": real_llm,
        "usage": total_usage,
        "elapsed_ms": total_elapsed,
        "retention_score": retention_report,
    }
    return ol, checkpoint


def _mock_outline(episode=1):
    """确定性 Mock：每集场次数与节拍起点按集号变化（集间内容不同）；覆盖 15 拍 + 四节点。"""
    n = 18 + (episode % 4)          # 18–21 场
    start = (episode - 1) % 15      # 节拍起点按集偏移
    scenes = []
    for i in range(n):
        scenes.append(outline.make_scene(
            i + 1, "SLUG",
            "第 %d 集·事件 %d" % (episode, i + 1), "目标 %d" % (i + 1),
            "冲突 %d" % (i + 1), "结果 %d" % (i + 1),
            [enums.BEATS_15[(i + start) % 15]]))
    return outline.make_outline("half_hour", scenes, 0.24, 0.50, 0.80, list(enums.TRUBY_NODES))
