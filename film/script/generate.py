"""M2 剧本生成（实现层）：调文本适配器产出 Step Outline 并结构校验。

无凭据时走 MockProvider（确定性 outline）；有凭据后由真实 LLM 输出替换 Mock，解析/校验逻辑不变。
"""
from . import enums, outline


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


def build_script_messages(logline, mode="half_hour", genre="", formula="",
                          characters=None, memory_context="", episode=1):
    """拆分为固定 System（全剧不变，最大化 Qwen 前缀缓存命中）与动态 User（仅本集号与原著片段）。"""
    sys_parts = [PROMPT_TEMPLATE % logline]
    if genre:
        sys_parts.append("题材：%s。" % genre)
    if formula:
        sys_parts.append("优先遵循爆款叙事配方：%s。" % formula)
    if mode == "short_drama":
        sys_parts.append("竖屏短剧强节奏约束：总计 12-15 场，每场 1-2 个强视觉动作，台词短促有力≤18字。")
    if characters:
        real_chars = [str(c) for c in characters[:6] if str(c) not in ("主角", "配角")]
        if real_chars:
            sys_parts.append("既有角色设定（请沿用这些真名）：%s。" % "；".join(real_chars))
    sys_prompt = "\n".join(sys_parts)

    user_parts = ["当前为第 %d 集（形态：%s）。" % (episode, mode)]
    if memory_context:
        user_parts.append("本集原著正文/前情记忆（请紧扣其中真实事件、人物与细节改编）：\n%s" % str(memory_context)[:2200])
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


def _parse_llm_outline(text, episode=1):
    """尝试解析 LLM 返回的 JSON outline 与角色圣经；兼容对象 {"scenes":...} 与顶层数组 [...]；失败返回 None。"""
    import json as _json
    import re as _re
    if not text:
        return None
    if isinstance(text, (dict, list)):
        data = text
    else:
        s_txt = str(text).strip()
        # 优先剥离 code fence 直接 json.loads（兼容顶层 {...} 和顶层 [...]）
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
        scenes_raw = data
        data = {"scenes": scenes_raw}
    else:
        scenes_raw = (data or {}).get("scenes")
    if not isinstance(scenes_raw, list) or not scenes_raw:
        return None
    scenes = []
    seen_char_names = []
    substantive = 0
    for i, sc in enumerate(scenes_raw[:25], 1):
        if not isinstance(sc, dict):
            continue
        ev_raw = (sc.get("event") or sc.get("action") or sc.get("visual")
                  or sc.get("事件") or sc.get("画面") or sc.get("描述") or "")
        ev_txt = str(ev_raw).strip()
        if ev_txt and not ev_txt.startswith("余波与悬念延伸"):
            substantive += 1
        goal_txt = str(sc.get("goal") or sc.get("objective") or sc.get("目标") or "").strip()
        conf_txt = str(sc.get("conflict") or sc.get("obstacle") or sc.get("冲突") or "").strip()
        res_txt = str(sc.get("result") or sc.get("outcome") or sc.get("转折") or sc.get("结果") or "").strip()
        num_val = sc.get("number") or sc.get("scene_no") or sc.get("场次") or i
        try:
            num_val = int(num_val)
        except Exception:
            num_val = i
        item = outline.make_scene(
            num_val, "SLUG", ev_txt or ("事件 %d" % i),
            goal_txt or "目标", conf_txt or "冲突",
            res_txt or "结果", sc.get("beats") or sc.get("节拍") or ["Opening Image"])
        dlg_raw = (sc.get("dialogue_sample") or sc.get("dialogue")
                   or sc.get("line") or sc.get("台词") or "")
        if str(dlg_raw).strip():
            item["dialogue_sample"] = str(dlg_raw).strip()
        spk_raw = sc.get("speaker") or sc.get("说话人") or ""
        if str(spk_raw).strip():
            item["speaker"] = str(spk_raw).strip()
        if sc.get("hook"):
            item["hook"] = str(sc["hook"]).strip()
        chars_raw_sc = sc.get("characters") or sc.get("角色")
        if isinstance(chars_raw_sc, list) and chars_raw_sc:
            sc_chars = [str(c).strip() for c in chars_raw_sc if str(c).strip()][:3]
            item["characters"] = sc_chars
            for cn in sc_chars:
                if cn not in seen_char_names and cn not in ("主角", "配角"):
                    seen_char_names.append(cn)
        scenes.append(item)
    # 严防模型提前截断（如仅返回 1 场残片）或键名完全不匹配导致的假通过：至少 6 场真实实质场次
    if len(scenes) < 6 or substantive < 6:
        return None
    # 若 LLM 只给了 6-11 场，保留真实内容并补齐尾声节奏场以满足 half_hour 12 场下限
    while len(scenes) < 12:
        k = len(scenes) + 1
        last = scenes[-1]
        scenes.append(outline.make_scene(
            k, "SLUG", "余波与悬念延伸（接场 %d）" % last["number"],
            last["goal"], last["conflict"], last["result"], [enums.BEATS_15[(k - 1) % 15]]))
    _normalize_beats(scenes)
    ol = outline.make_outline("half_hour", scenes, 0.24, 0.50, 0.80, list(enums.TRUBY_NODES))
    chars_raw = (data or {}).get("characters") or (data or {}).get("角色")
    if isinstance(chars_raw, list) and chars_raw:
        ol["extracted_characters"] = [c for c in chars_raw if isinstance(c, dict) and c.get("name")][:6]
    elif seen_char_names:
        # 兜底：若模型直接返回了顶层 scenes 数组而未附带 characters 节点，自动从出场角色真名合成角色档案
        ol["extracted_characters"] = [{"name": cn} for cn in seen_char_names[:4]]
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


def generate_outline(logline, adapter, episode=1, mode="half_hour",
                     genre="", formula="", characters=None, memory_context=""):
    """调 LLM（或 Mock）生成 Step Outline，结构校验后返回 (outline, checkpoint)。

    真实 LLM：解析其 JSON 输出为 outline（同步带出角色圣经与 token 用量）；
    若首次输出被提前截断或键名异常（<6 场实质内容），自动带格式提醒重试 1 次；仍失败或 Mock 则回退确定性 outline。
    结构不合规抛 ValueError（上游 worker 转 content_reject 失败，不自动重试）。
    """
    sys_prompt, user_prompt = build_script_messages(
        logline, mode=mode, genre=genre, formula=formula,
        characters=characters, memory_context=memory_context, episode=episode)
    sub = adapter.submit({
        "system_prompt": sys_prompt,
        "prompt": user_prompt,
        "enable_thinking": False,
        "json_mode": True,
    })
    result = adapter.query(sub["task_id"])
    text = _extract_llm_text(sub, result)
    parsed = _parse_llm_outline(text, episode)
    # 真实大模型偶发提前截断或改写 JSON 键名导致解析为 None 时，自动显式提醒重试 1 次
    if parsed is None and text and not str(sub.get("task_id", "")).startswith("mock:"):
        retry_prompt = (
            user_prompt
            + "\n【格式强约束】上次输出不完整或键名缺失，请完整输出 12-15 场合法 JSON，每场严格使用英文键名 "
            "number/event/goal/conflict/result/beats/characters/speaker/dialogue_sample，禁止提前截断。"
        )
        sub2 = adapter.submit({
            "system_prompt": sys_prompt,
            "prompt": retry_prompt,
            "enable_thinking": False,
            "json_mode": True,
        })
        result2 = adapter.query(sub2["task_id"])
        text2 = _extract_llm_text(sub2, result2)
        parsed2 = _parse_llm_outline(text2, episode)
        if parsed2 is not None:
            sub, result, parsed = sub2, result2, parsed2
    real_llm = parsed is not None
    ol = parsed or _mock_outline(episode)
    violations = outline.validate_outline(ol)
    if violations:
        raise ValueError("生成的 outline 结构不合规：%s" % ";".join(violations))
    usage = (sub.get("usage") if isinstance(sub, dict) else None) or {}
    elapsed_ms = (sub.get("elapsed_ms") if isinstance(sub, dict) else 0) or 0
    checkpoint = {
        "produced_keys": [result.get("result", {}).get("object_key", "llm/outline" if real_llm else "mock/outline")],
        "real_llm": real_llm,
        "usage": usage,
        "elapsed_ms": elapsed_ms,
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
