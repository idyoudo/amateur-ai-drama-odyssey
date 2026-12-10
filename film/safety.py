"""防肖像风控（FaceDetectionSuspect）核心模块：风格化预设 + 去知名 IP/人物名改写。

解决小说改编（如欧美经典 IP）在写实生图/图生视频时因画风撞脸知名演员触发百炼
`FaceDetectionSuspect` 风控的问题：
1. 提供 4 套高通过率视觉风格预设（3D 国漫 / 暗黑二次元 / 东方原创素人写实 / 2.5D 厚涂）。
2. 自动将提示词中的知名人物专名替换为纯视觉外貌描述（剧本与台词仍保留原名，仅视觉层脱敏）。
3. 可选调用文本大模型（如 Qwen4-Max）进行电影感重写，无额度/离线时自动回退确定性安全改写。
"""
import re

SAFE_STYLE_PRESETS = [
    {
        "key": "guoman_3d",
        "label": "东方现代国漫 3D 电影风（推荐）",
        "badge": "通过率最高",
        "desc": "追光/深海级 3D 国漫电影 CG 渲染，全新原创东亚虚构角色建模，彻底规避真人演员撞脸。",
        "prompt_clause": "高精 3D 国漫电影 CG 质感渲染，全新原创虚构东亚角色五官建模，非真人摄影，绝无任何真实明星或知名影视演员肖像特征",
    },
    {
        "key": "anime_cyber",
        "label": "暗黑赛博二次元电影风",
        "badge": "风格鲜明",
        "desc": "高细节电影级二次元动画，赛璐璐戏剧光影，悬疑奇幻氛围强且零真人撞脸风险。",
        "prompt_clause": "高细节电影级暗黑奇幻二次元动画风格，精致赛璐璐光影，原创二次元虚构角色面孔，非真人照片",
    },
    {
        "key": "east_asian_original",
        "label": "东方现代写实 · 原创素颜面孔",
        "badge": "保留写实",
        "desc": "保留都市写实电影感，但将人物彻底重构为普通原创东亚青年/中年面孔，避开欧美知名演员。",
        "prompt_clause": "现代东方都市悬疑电影实拍质感，普通原创东亚素人面孔，自然胶片光影，非任何国内外明星或知名影视演员肖像",
    },
    {
        "key": "stylized_25d",
        "label": "2.5D 厚涂插画电影风",
        "badge": "高质感",
        "desc": "电影级 2.5D 半厚涂数字绘画质感，光影层次极强，适合奇幻/悬疑短剧大片感。",
        "prompt_clause": "电影级 2.5D 半厚涂数字绘画质感，强烈冷暖光影氛围，风格化原创虚构人物脸部，非真人摄影",
    },
]

_PRESET_BY_KEY = {p["key"]: p for p in SAFE_STYLE_PRESETS}

# 常见易触发知名影视演员肖像风控的经典 IP 人名兜底映射（纯视觉描述）
_KNOWN_IP_VISUAL_MAP = {
    "哈利·波特": "瘦削黑发东亚少年（戴细圆框眼镜、穿深色连帽卫衣）",
    "哈利波特": "瘦削黑发东亚少年（戴细圆框眼镜、穿深色连帽卫衣）",
    "哈利": "黑发戴眼镜的瘦削少年",
    "鲁伯·海格": "身材魁梧、留着浓密黑胡须的温和巨汉（穿厚重工装大衣）",
    "海格": "魁梧留浓密胡须的温和巨汉",
    "弗农·德思礼": "身材微胖、神情严厉的中年西装男子",
    "弗农": "微胖严厉的中年西装男子",
    "佩妮·德思礼": "神情紧绷、穿着整齐的瘦削中年女性",
    "佩妮": "神情紧绷的瘦削中年女性",
    "赫敏·格兰杰": "眼神聪慧、留棕色微卷长发的年轻少女",
    "赫敏": "聪慧的年轻少女",
    "罗恩·韦斯莱": "个子高挑、性格直爽的红棕短发少年",
    "罗恩": "直爽的年轻少年",
    "伏地魔": "身披黑袍、面容隐于阴影中的神秘反派",
    "邓布利多": "白发长须、气度沉稳的年长智者",
    "斯内普": "穿黑色高领长风衣、神情冷峻的瘦削中年男子",
    "小天狼星": "气质冷峻不羁的黑发青年男子",
    "卢平": "温润略显疲惫的年轻男教师",
    "马尔福": "神情傲慢的浅发贵气少年",
    "塞德里克": "阳光挺拔的校园青年",
    "汤姆·里德尔": "英俊但眼神冰冷的神秘黑发青年",
}


def get_style_preset(style_key="guoman_3d"):
    return _PRESET_BY_KEY.get(str(style_key or "").strip(), SAFE_STYLE_PRESETS[0])


def scrub_known_ip_only(text):
    """仅脱敏已知高危经典 IP 人名（不动原创角色名），用于紧凑槽位绑定前置清理。"""
    out = str(text or "")
    for k in sorted(_KNOWN_IP_VISUAL_MAP.keys(), key=len, reverse=True):
        if k in out:
            out = out.replace(k, _KNOWN_IP_VISUAL_MAP[k])
    return out


def scrub_ip_names(text, characters=None, character_bibles=None, compact_slots=None, aesthetic_preset_key="pixar_cute_3d"):
    """把视觉提示词中的知名人物/项目角色专名替换为纯视觉描述或紧凑图位槽，阻断撞脸并杜绝外貌重复膨胀。"""
    from film import aesthetic as aes_mod

    out = str(text or "")
    out = re.sub(r"参考槽位：@[^，,\n]+[，,]?\s*", "", out)
    bibles = character_bibles or {}
    slots = compact_slots if isinstance(compact_slots, dict) else {}

    # 1. 先按项目角色圣经/槽位替换（长名优先，避免短名误伤）
    names = sorted(
        set(list(characters or []) + list(bibles.keys()) + list(slots.keys())),
        key=lambda x: len(str(x or "")),
        reverse=True,
    )
    for cn in names:
        cn_s = str(cn or "").strip()
        if not cn_s or cn_s in ("主角", "配角"):
            continue
        is_known_ip = (cn_s in _KNOWN_IP_VISUAL_MAP) or (
            "·" in cn_s and cn_s.split("·", 1)[0].strip() in _KNOWN_IP_VISUAL_MAP
        )
        if not is_known_ip and cn_s in slots and str(slots.get(cn_s) or "").strip():
            # V4.0 紧凑槽位绑定：原创角色已有参考定妆图时，直接用「图1人物A」替代 70 字重复外貌括号
            repl = str(slots[cn_s]).strip()
        else:
            bib = bibles.get(cn_s) or {}
            vis = bib.get("visual") or {}
            raw_app = str(vis.get("appearance") or "").strip()
            raw_cos = str(vis.get("costume") or "").strip()
            app = aes_mod.sanitize_character_appeal(raw_app, preset_key=aesthetic_preset_key) if raw_app else ""
            cos = aes_mod.sanitize_character_appeal(raw_cos, preset_key=aesthetic_preset_key) if raw_cos else ""
            if app and "轮廓立体、极具辨识度" not in app:
                repl = "原创角色（%s%s）" % (app[:45], ("，" + cos[:24]) if cos else "")
            elif cn_s in _KNOWN_IP_VISUAL_MAP:
                repl = _KNOWN_IP_VISUAL_MAP[cn_s]
            else:
                repl = "原创虚构角色"
        out = out.replace("@" + cn_s, repl).replace(cn_s, repl)
        if "·" in cn_s:
            short = cn_s.split("·", 1)[0].strip()
            if len(short) >= 2 and short in _KNOWN_IP_VISUAL_MAP:
                out = out.replace(short, _KNOWN_IP_VISUAL_MAP[short])

    # 2. 兜底替换已知高危经典 IP 人名
    out = scrub_known_ip_only(out)

    # 清理旧占位锁定词与多余逗号
    out = re.sub(r"角色锁定：轮廓立体、极具辨识度[^，,]*[，,]?\s*", "", out)
    out = re.sub(r"[，,]{2,}", "，", out).strip(" ，,\n")
    return out


def _extract_ai_text(sub):
    """兼容 OpenAICompatText（text 为原始 JSON dict）与普通字符串返回，提取纯文本内容。"""
    if not isinstance(sub, dict):
        return str(sub or "").strip()
    raw = sub.get("text")
    if isinstance(raw, dict):
        choices = raw.get("choices")
        if isinstance(choices, list) and choices:
            msg = (choices[0] or {}).get("message") or {}
            content = msg.get("content")
            if isinstance(content, str):
                return content.strip()
            if isinstance(content, list):
                parts = [str(x.get("text") or "") for x in content if isinstance(x, dict)]
                return "".join(parts).strip()
        out = raw.get("output")
        if isinstance(out, dict) and isinstance(out.get("text"), str):
            return out["text"].strip()
        return ""
    return str(raw or "").strip()


def de_celebrity_prompt(prompt, characters=None, character_bibles=None,
                        style_key="guoman_3d", custom_hint="", text_adapter=None):
    """生成防撞脸安全视觉提示词。

    返回 (safe_prompt, ai_rewritten, usage, elapsed_ms)。
    若传入真实文本适配器则由 AI 精炼改写为电影感安全画面描述；失败/离线时自动回退确定性改写。
    """
    preset = get_style_preset(style_key)
    cleaned = scrub_ip_names(prompt, characters=characters, character_bibles=character_bibles)
    extra = str(custom_hint or "").strip()
    det_parts = [p for p in [cleaned, extra, preset["prompt_clause"]] if p]
    fallback_prompt = "，".join(det_parts)

    if text_adapter is None or getattr(text_adapter, "is_mock", False) or type(text_adapter).__name__ == "MockProvider":
        return fallback_prompt, False, {}, 0

    sys_p = (
        "你是资深 AI 影视分镜提示词安全优化师。"
        "任务：把用户提供的镜头描述改写为一段 60–110 字的中文画面提示词，用于 AI 生图与图生视频。"
        "硬性规则：1) 绝对禁止出现任何真实明星、影视演员、知名 IP 人物专名（必须改写成外貌/年龄/服装/动作）；"
        "2) 严格融入指定画风，彻底避免触发人脸肖像风控；3) 保留原镜头的景别、运镜、环境光影与核心戏剧动作；"
        "4) 只输出改写后的纯提示词文本，禁止任何解释、引号或前缀。"
    )
    usr_p = "目标画风：%s（%s）\n原镜头描述：%s%s" % (
        preset["label"], preset["prompt_clause"], cleaned or "现代奇幻悬疑镜头",
        ("\n导演额外要求：" + extra) if extra else "",
    )
    try:
        sub = text_adapter.submit({"system_prompt": sys_p, "prompt": usr_p,
                                   "enable_thinking": False, "max_tokens": 220})
        txt = _extract_ai_text(sub).strip('"“”')
        if len(txt) >= 18 and not txt.startswith("{"):
            # 二次脱敏兜底，确保 AI 输出中绝不回流 IP 专名
            txt = scrub_ip_names(txt, characters=characters, character_bibles=character_bibles)
            if "非真人" not in txt and "原创" not in txt:
                txt = txt + "，" + preset["prompt_clause"]
            return txt, True, (sub.get("usage") or {}), int(sub.get("elapsed_ms") or 0)
    except Exception:  # noqa: BLE001
        pass
    return fallback_prompt, False, {}, 0
