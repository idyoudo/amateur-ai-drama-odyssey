"""P0 音画表演合一引擎（Audio-Visual Acting Unity Engine）。

彻底根治「念书稿配音 + 闭嘴发呆视频 + 错位字幕」生产事故：
1. 角色多音色差异化选角池（8+ 真实百炼系统音色，按年龄/性别/性格自动防撞音，告别全剧男女各 1 音）；
2. 情绪演戏声调编译器（映射 CosyVoice v2/v3 官方 instruction 情感控制 + 动态语速 rate）；
3. 说话表演视频提示词编译器（把静态分镜图提示词转为「口型张合 + 面部情绪 + 说话肢体互动 + 对手反应」导演指令）；
4. 书稿朗诵腔/说明文对白检测器（阻断播音腔与旁白式台词进入付费渲染）。
"""
import re
from typing import Any, Dict, List, Optional, Tuple

# 真实阿里云百炼系统音色池（支持 CosyVoice v2/v3 与 Qwen-Audio-3.0 TTS，含多角色声学变调系数防 6+ 角色撞音与儿童老气）
VOICE_ARCHETYPE_POOL = [
    {"voice_key": "longjielidou", "qwen3_voice": "longanlingxin", "pitch_ratio": 1.135, "vocal_timbre": "8岁天真活泼小男孩的清脆稚嫩童声", "persona_hint": "清脆稚嫩的8岁小男孩童声", "label": "清亮少年童音", "gender": "boy", "tags": ("少年", "男孩", "7岁", "8岁", "9岁", "10岁", "11岁", "12岁", "13岁", "儿童", "孩子", "学生", "顽皮", "小天")},
    {"voice_key": "longanlingxin", "qwen3_voice": "longanlingxin", "pitch_ratio": 1.00, "vocal_timbre": "温柔清澈的年轻女声", "persona_hint": "温柔清澈的年轻女声", "label": "清澈女声/少女", "gender": "female", "tags": ("少女", "女孩", "女主", "灵动", "清亮", "温柔", "年轻女性")},
    {"voice_key": "longxiaochun", "qwen3_voice": "longanlingxin", "pitch_ratio": 0.94, "vocal_timbre": "干练沉稳的都市成熟女声", "persona_hint": "干练锐利的都市成熟女声", "label": "干练都市女声", "gender": "female", "tags": ("中年女性", "女强人", "母亲", "阿姨", "锐利", "尖酸", "高冷", "严厉女")},
    {"voice_key": "longanlufeng", "qwen3_voice": "longanlufeng", "pitch_ratio": 1.00, "vocal_timbre": "热情爽朗的青年男声", "persona_hint": "热情爽朗的青年男声", "label": "沉稳爆发男声", "gender": "male", "tags": ("青年", "男主", "开朗", "热情", "暴躁", "严厉", "老板", "总裁")},
    {"voice_key": "longlaotie", "qwen3_voice": "longanzhi", "pitch_ratio": 0.95, "vocal_timbre": "豪爽粗犷的中年大叔低厚男声", "persona_hint": "豪爽粗犷的中年大叔声音", "label": "粗犷豪爽男声", "gender": "male", "tags": ("大叔", "叔叔", "巨人", "大汉", "糙汉", "直爽", "豪迈", "胡子", "魁梧", "管理员", "张叔", "李叔")},
    {"voice_key": "longanzhi", "qwen3_voice": "longanzhi", "pitch_ratio": 0.91, "vocal_timbre": "低沉睿智的长者/成熟男声", "persona_hint": "低沉睿智的成熟男声", "label": "低沉睿智男声", "gender": "male", "tags": ("神秘", "教授", "导师", "冷峻", "阴沉", "黑衣", "反派头目", "长者", "父亲")},
    {"voice_key": "longshuo", "qwen3_voice": "longanlufeng", "pitch_ratio": 1.04, "vocal_timbre": "干练清亮的青年男声", "persona_hint": "干练果断的青年男声", "label": "干练青年男声", "gender": "male", "tags": ("学长", "警探", "律师", "精英", "干练")},
    {"voice_key": "longanyang", "qwen3_voice": "longanlufeng", "pitch_ratio": 0.97, "vocal_timbre": "富有戏剧张力的男声", "persona_hint": "富有戏剧张力的男声", "label": "全情绪演戏标杆音", "gender": "male", "tags": ("情绪", "主角", "多变", "爆发")},
]

# 实测 qwen-audio-3.0-tts-plus 在百炼 Token Plan 上稳定返回 HTTP 200 且支持 Freestyle instruction 的系统音色
QWEN_AUDIO_3_VERIFIED_VOICES = ("longanlingxin", "longanlufeng", "longanzhi")
_VOICE_TO_QWEN3 = {v["voice_key"]: v["qwen3_voice"] for v in VOICE_ARCHETYPE_POOL}
_VOICE_TO_PERSONA = {v["voice_key"]: v["persona_hint"] for v in VOICE_ARCHETYPE_POOL}
_VOICE_TO_PITCH = {v["voice_key"]: float(v["pitch_ratio"]) for v in VOICE_ARCHETYPE_POOL}
_VOICE_TO_TIMBRE = {v["voice_key"]: v["vocal_timbre"] for v in VOICE_ARCHETYPE_POOL}

VALID_AUDIO_MODES = ("first_frame_native", "first_frame_tts", "tts_r2v")


def normalize_audio_mode(mode: str = "") -> str:
    m = str(mode or "").strip().lower()
    return m if m in VALID_AUDIO_MODES else "first_frame_native"


def resolve_compatible_voice(voice_key: str, model: str = "") -> str:
    """按目标 TTS 模型将选角音色映射到实测可用的系统音色（儿童/少年映射到高音域女声底音+声学提调，彻底告别成年男声老气感）。"""
    vk = str(voice_key or "").strip() or "longanlufeng"
    m = str(model or "").lower()
    if "qwen-audio-3" in m or "qwen-audio" in m:
        if vk in _VOICE_TO_QWEN3:
            return _VOICE_TO_QWEN3[vk]
        if vk in QWEN_AUDIO_3_VERIFIED_VOICES:
            return vk
        return "longanlufeng"
    return vk


def get_voice_pitch_ratio(voice_key: str, model: str = "") -> float:
    """仅当底层模型需要音色复用（如 qwen-audio-3.0 仅 3 个系统音色）时返回声学声道变调比，拉开儿童/少女/大叔/长者声线差异。"""
    m = str(model or "").lower()
    if "qwen-audio-3" in m or "qwen-audio" in m:
        return float(_VOICE_TO_PITCH.get(str(voice_key or "").strip(), 1.0))
    return 1.0


def get_speaker_vocal_timbre(voice_key: str = "", char_persona: str = "") -> str:
    """生成给原生音画视频模型（Wan 3.0）听的明确年龄/声线指示，防儿童角色开口变成年老气男声。"""
    vk = str(voice_key or "").strip()
    if vk in _VOICE_TO_TIMBRE:
        return _VOICE_TO_TIMBRE[vk]
    p = str(char_persona or "")
    if any(k in p for k in ("岁", "童", "男孩", "少年", "孩子", "小孩", "顽童")):
        return "8岁天真活泼小男孩的清脆稚嫩童声"
    if any(k in p for k in ("女", "少女", "阿姨", "母亲")):
        return "自然清澈的女声"
    if any(k in p for k in ("大叔", "叔叔", "长者", "老")):
        return "豪爽厚实的中年大叔男声"
    return ""


def apply_vocal_timbre_shift(in_path: str, out_path: str, pitch_ratio: float = 1.0, trim_silence: bool = True) -> bool:
    """用 FFmpeg 做头尾静音修剪与保速声道微变调（带 timeout 护栏，防僵死）。"""
    import shutil
    import subprocess
    r = float(pitch_ratio or 1.0)
    need_pitch = abs(r - 1.0) >= 0.025
    if (not need_pitch and not trim_silence) or not shutil.which("ffmpeg"):
        return False
    r = max(0.85, min(1.22, r))
    inv = 1.0 / r
    filters = ["aresample=48000"]
    if trim_silence:
        # 温和修剪前导冗余静音，保留自然气口
        filters.append("silenceremove=start_periods=1:start_duration=0.05:start_threshold=-42dB")
    if need_pitch:
        filters.append("asetrate=%.1f,aresample=48000,atempo=%.5f" % (48000.0 * r, inv))
    af = ",".join(filters)
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", in_path, "-af", af, "-c:a", "libmp3lame", "-q:a", "2", out_path]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    return res.returncode == 0


_STAGE_DIR_RE = re.compile(r"[（(【\[*]([^）)】\]*]{1,24})[）)】\]*]")
_SPEAKER_PREFIX_RE = re.compile(r"^[\u4e00-\u9fffA-Za-z0-9·]{1,10}\s*[：:]\s*")


def normalize_tts_text(raw_text: str) -> Tuple[str, str, str]:
    """清洗对白文本（E4）：剥离（冷笑）/[压低声音] 等舞台指示进入演技提示词，绝不让 TTS 念出括号文字！

    返回 (tts_text, subtitle_text, extracted_cues)。
    """
    s = " ".join(str(raw_text or "").strip().split())
    if not s:
        return "", "", ""
    s = _SPEAKER_PREFIX_RE.sub("", s).strip()
    cues: List[str] = []

    def _cap(m):
        inner = m.group(1).strip()
        if inner:
            cues.append(inner)
        return ""

    clean = _STAGE_DIR_RE.sub(_cap, s)
    clean = re.sub(r"\.{3,}|…{2,}", "……", clean)
    clean = re.sub(r"[！!]{3,}", "！！", clean)
    clean = re.sub(r"[？?]{3,}", "？？", clean)
    clean = " ".join(clean.split()).strip("，、 ")
    sub_txt = clean or s
    tts_txt = re.sub(r"[\"“”'‘’《》<>]", "", sub_txt).strip() or sub_txt
    return tts_txt, sub_txt, "、".join(cues)[:60]

# CosyVoice v2/v3 官方严格情感标签映射（格式必须为 "你说话的情感是<val>。"）
_EMOTION_RULES = [
    (("暴怒", "愤怒", "怒吼", "咆哮", "狰狞", "厉声", "嘶吼", "崩溃", "发火", "咬牙", "拍桌", "喝斥"), "angry", 1.12, "怒目圆睁、咬牙低吼、情绪极具压迫感"),
    (("震惊", "惊恐", "骇然", "尖叫", "颤声", "惊呼", "惊喜", "惊叹", "惊讶", "吃惊", "不可置信", "急问"), "surprised", 1.10, "瞳孔骤缩、神情剧震、气息急促"),
    (("恐惧", "害怕", "慌张", "发抖", "畏惧", "紧张", "戒备", "压低"), "fearful", 1.04, "眼神警惕游移、声音紧绷发颤"),
    (("厌恶", "鄙夷", "冷笑", "嘲讽", "嘲弄", "尖酸", "轻蔑", "不屑", "嫌弃"), "disgusted", 0.98, "嘴角冷峭上扬、目光轻蔑锐利"),
    (("悲伤", "哽咽", "痛苦", "绝望", "委屈", "低落", "失落", "哀求", "伤心"), "sad", 0.90, "眼眶微红、神情隐忍克制、语调沉痛"),
    (("高兴", "喜悦", "得意", "狂喜", "欣喜", "微笑", "释然", "大笑", "爽快"), "happy", 1.06, "眉眼舒展、神采飞扬、语气明快"),
    (("温柔", "温和", "柔声", "轻柔", "温暖", "暖心", "亲切", "慈祥"), "happy", 0.96, "眉眼柔和、语气温暖轻柔、自然真诚"),
]

# 书稿朗诵腔 / 旁白总结腔黑名单（精准命中第三人称旁白与说教播音腔，不误杀自然口语）
BOOK_READING_PATTERNS = (
    re.compile(r"(他|她)心里(暗想|明白|觉得|不禁想)"),
    re.compile(r"(只见|此时此刻|就在这时|由此可见|显而易见)"),
    re.compile(r"(令人感到|让人不禁|仿佛在诉说|命运的齿轮)"),
    re.compile(r"在这个(充满|神秘|残酷|现代)的(世界|都市|时代)里"),
)


_RELATIONAL_FEMALE_NOISE_RE = re.compile(r"(?:保护|寻找|照顾|为了|失去|思念|救出|面对)\s*(?:女儿|母亲|妈妈|妻子|姐姐|妹妹|女友|女孩)")
_RELATIONAL_MALE_NOISE_RE = re.compile(r"(?:保护|寻找|照顾|为了|失去|思念|救出|面对)\s*(?:儿子|父亲|爸爸|丈夫|哥哥|弟弟|男友|男孩)")


def pick_distinct_voice(char_info: Dict[str, Any], used_voices: Optional[List[str]] = None) -> str:
    """为角色分配差异化真实音色（优先读取显式 gender/age，解耦年龄与性别防止女童被误配男童音）。"""
    used = list(used_voices or [])
    raw_voice = str(char_info.get("voice_key") or "").strip()
    valid_keys = {v["voice_key"] for v in VOICE_ARCHETYPE_POOL}

    explicit_gender = str(char_info.get("gender") or "").strip().lower()
    # 人口学身份（性别/年龄/童声）仅从「自身属性字段」判定，绝不把描述与对手关系的 flaw_contrast/obsession 混入（防「被小孩碾压」把 45 岁大叔错判为男童！）
    self_probe = " ".join(str(char_info.get(k) or "") for k in ("name", "appearance", "age", "archetype"))
    self_probe = _RELATIONAL_FEMALE_NOISE_RE.sub("", _RELATIONAL_MALE_NOISE_RE.sub("", self_probe))
    probe_raw = " ".join(str(char_info.get(k) or "") for k in (
        "name", "archetype", "appearance", "speech_style"
    ))
    probe = _RELATIONAL_FEMALE_NOISE_RE.sub("", _RELATIONAL_MALE_NOISE_RE.sub("", probe_raw))

    is_female = (
        explicit_gender in ("female", "f", "女", "女性")
        or any(w in self_probe for w in (
            "女性", "女童", "小女孩", "女孩", "少女", "女主", "女强人", "阿姨",
            "母亲", "妈妈", "辣妈", "宝妈", "老妈", "生母", "养母", "继母", "后妈", "娘亲", "大娘", "大妈",
            "小姐", "女士", "姑姑", "奶奶", "婆婆", "婶婶", "嫂子", "姐姐", "妹妹", "姐妹", "姨妈", "妻子", "媳妇", "闺女", "闺蜜",
            "美人", "佳人", "瓜子脸", "柳叶眉", "红唇", "双马尾", "高马尾", "马尾", "长发女", "旗袍", "连衣裙", "高跟鞋",
        ))
    )
    is_male_explicit = (
        explicit_gender in ("male", "m", "男", "男性")
        or any(w in self_probe for w in ("男性", "男童", "小男孩", "男孩", "少年", "男主", "大叔", "叔叔", "大汉", "糙汉", "父亲", "爸爸", "爷爷", "老板", "中年男人", "胡茬", "少爷", "公子", "先生"))
    )
    is_adult = (
        any(w in self_probe for w in ("中年", "大叔", "叔叔", "老炮", "胡茬", "长者", "父亲", "爸爸", "爷爷", "母亲", "妈妈", "辣妈", "宝妈", "老妈", "阿姨", "老板", "总裁", "教授", "导师", "青年", "成年", "少爷", "小姐", "女士"))
        or bool(re.search(r"(?:[2-8]\d|二十|三十|四十|五十|六十|七十)\s*(?:多)?岁", self_probe))
    )
    is_child_age = (not is_adult) and any(w in self_probe for w in ("7岁", "8岁", "9岁", "10岁", "11岁", "12岁", "13岁", "七岁", "八岁", "九岁", "十岁", "儿童", "小孩", "孩子", "小学生", "顽童"))
    # 关键修复（E4+声线防污染）：先判成年与性别再判童龄，45 岁大叔绝不因 flaw_contrast 提了一句「小孩」被误配男童音！
    is_boy = (not is_female) and (not is_adult) and (
        any(w in self_probe for w in ("男童", "小男孩", "男孩", "少年", "顽童"))
        or (is_child_age and (is_male_explicit or not is_female))
    )

    scored: List[Tuple[int, str]] = []
    for item in VOICE_ARCHETYPE_POOL:
        vk = item["voice_key"]
        score = 0
        if is_female:
            score += 32 if item["gender"] == "female" else -28
            if is_child_age and vk == "longanlingxin":
                score += 12
        elif is_boy:
            score += 32 if item["gender"] == "boy" else (-22 if item["gender"] == "female" else -6)
        else:
            score += 18 if item["gender"] == "male" else -22

        for tag in item["tags"]:
            if tag in probe:
                score += 8
        used_cnt = used.count(vk)
        score -= used_cnt * 16
        if raw_voice and raw_voice == vk and vk in valid_keys and used_cnt == 0:
            score += 6
        scored.append((score, vk))

    scored.sort(key=lambda x: -x[0])
    return scored[0][1] if scored else "longanlufeng"


_NEGATED_EMO_RE = re.compile(r"(?:别|不要|不用|不必|没|不是|切勿|莫)\s*(?:发火|生气|害怕|慌张|紧张|哭|难过|伤心|生气|激动|愤怒)")


def resolve_vocal_acting(
    emotion: str = "",
    dialogue: str = "",
    vocal_delivery: str = "",
    char_persona: str = "",
    voice_key: str = "",
) -> Dict[str, Any]:
    """将中文戏剧表演情绪编译为情感演戏 instruction、语速 rate 与表演提示（优先显式情绪与语气，忽略否定词误触发）。"""
    emo_probe = " ".join([str(emotion or ""), str(vocal_delivery or "")]).strip()
    dlg_probe = _NEGATED_EMO_RE.sub("", str(dialogue or ""))
    emo_code = "neutral"
    rate = 1.02
    visual_cue = "眼神聚焦对手、口型自然清晰、情绪饱满递进"

    matched_rule = False
    for target_probe in (emo_probe, dlg_probe):
        if not target_probe:
            continue
        for kws, code, spd, vcue in _EMOTION_RULES:
            if any(k in target_probe for k in kws):
                emo_code = code
                rate = spd
                visual_cue = vcue
                matched_rule = True
                break
        if matched_rule:
            break
    if not matched_rule:
        dl = str(dialogue or "")
        if "？！" in dl or "!?" in dl or dl.count("！") >= 2 or dl.count("!") >= 2:
            emo_code = "angry"
            rate = 1.10
            visual_cue = "情绪激动爆发、语速急促、身体前倾施压"
        elif "……" in dl or "..." in dl:
            emo_code = "fearful"
            rate = 0.92
            visual_cue = "压低声音、欲言又止、眼神紧张微颤"
        elif "？" in dl or "?" in dl:
            emo_code = "surprised"
            rate = 1.06
            visual_cue = "挑眉质问、目光直刺对手"

    # 结合角色声线人设 + 情绪标签（兼容 CosyVoice 严格标签与 Qwen-Audio-3.0 Freestyle 指令）
    persona_hint = str(char_persona or "").strip() or _VOICE_TO_PERSONA.get(str(voice_key or "").strip(), "")
    if emo_code != "neutral":
        if persona_hint:
            instruction = "请用%s演绎台词，你说话的情感是%s。" % (persona_hint[:36], emo_code)
        else:
            instruction = "你正在进行闲聊互动，你说话的情感是%s。" % emo_code
    elif persona_hint:
        instruction = "请用%s自然口语演绎这段对话，富有生活感与真情实感。" % persona_hint[:36]
    else:
        instruction = ""
    return {
        "emotion_code": emo_code,
        "instruction": instruction,
        "rate": round(rate, 2),
        "visual_acting_cue": visual_cue,
    }


_STATIC_I2V_BOILERPLATE_RE = re.compile(
    r"(?:高精\s*3D\s*国漫电影\s*CG\s*质感渲染[^。！？]*[。，]?|"
    r"全新原创虚构[^。！？]*[。，]?|"
    r"非真人摄影[^。！？]*[。，]?|"
    r"绝无任何真实明星[^。！？]*[。，]?|"
    r"原创虚构面孔[^。！？]*[。，]?|"
    r"电影质感写实光影[^。！？]*[。，]?|"
    r"9:16\s*竖构图[^。！？]*[。，]?|"
    r"16:9\s*横构图[^。！？]*[。，]?)"
)


def _extract_i2v_motion_core(raw_prompt: str) -> str:
    """I2V 首帧已锁死静态画风与服装，剥离前置静态画风/防撞脸样板词，保留真正可演的场景动作核心。"""
    s = _STATIC_I2V_BOILERPLATE_RE.sub("", str(raw_prompt or "")).strip(" ，。、；")
    # 去掉前缀景别/角度机械罗列（如「中近景，过肩镜头，推运镜，」）把真实人物动作提到第 0 字
    s = re.sub(r"^(?:(?:大远景|远景|全景|中远景|中景|中近景|近景|特写|大特写|平视|仰拍|俯拍|低机位仰拍|过肩镜头|推运镜|拉运镜|摇运镜|移运镜|跟运镜|固定运镜)[，、\s]*)+", "", s)
    s = re.sub(r"[，、]{2,}", "，", s).strip(" ，。、；")
    return s[:140].rstrip("，、 ")


def compile_performance_video_prompt(
    base_prompt: str,
    dialogue: str = "",
    speaker: str = "",
    emotion: str = "",
    physical_beat: str = "",
    vocal_delivery: str = "",
    characters: Optional[List[str]] = None,
    size: str = "MCU",
    audio_driven: bool = False,
    prev_state: str = "",
    end_state: str = "",
    speaker_timbre: str = "",
    native_speech: bool = True,
    move: str = "",
    target_sec: float = 0.0,
    compact_i2v: bool = False,
    vendor: str = "",
) -> str:
    """将分镜编译为「动作置顶 + 动作无缝衔接 + 声线精准 + 严禁画面字幕 + 尊重固定机位」演戏级动态视频导演指令。"""
    from film import safety as safety_mod
    raw_base = str(base_prompt or "").strip().rstrip("。")
    # 精简 I2V 模式：先剥离首帧已锁死的静态画风与防撞脸废话，再截断，绝不把真正动作切丢！
    if compact_i2v:
        base = _extract_i2v_motion_core(raw_base)
    else:
        base = raw_base
    _, dl, _ = normalize_tts_text(str(dialogue or ""))
    ps = safety_mod.scrub_ip_names(str(prev_state or "").strip().rstrip("。"))
    es = safety_mod.scrub_ip_names(str(end_state or "").strip().rstrip("。"))
    bridge_parts = []
    if ps and "开场建立" not in ps:
        bridge_parts.append("严格承接首帧与上一镜动作【%s】顺滑起步" % ps[:44])
    if es:
        bridge_parts.append("本镜收尾动作稳定定格于【%s】供下一镜自然衔接" % es[:44])
    if target_sec and float(target_sec) >= 1.5:
        bridge_parts.append("前%.1f秒内完成核心动作与台词节拍" % min(4.5, float(target_sec)))
    bridge_clause = "，".join(bridge_parts)
    no_text_guard = "纯净无文字画面，严禁在画面中生成任何中英文字幕或水印"
    one_shot_guard = "单镜头一镜到底，严禁镜内切镜"
    is_locked_cam = (str(move or "").strip() == "固定") or ("固定运镜" in raw_base)

    if not dl:
        parts = [one_shot_guard]
        if bridge_clause:
            parts.append(bridge_clause)
        if physical_beat:
            parts.append(safety_mod.scrub_ip_names(str(physical_beat).strip().rstrip("。"))[:100])
        if is_locked_cam:
            parts.append("固定机位稳拍，人物动作与微表情自然流动，人物闭口不说话")
        else:
            parts.append("平稳运镜跟拍，人物动作连贯自然，人物闭口不说话")
        parts.append(no_text_guard)
        motion_clause = "，".join(p for p in parts if p)
        res_txt = "%s。%s。" % (base[:240], motion_clause) if base else motion_clause + "。"
        if vendor:
            from film.suppliers import dialect as _dialect_v
            return _dialect_v.compile_video_dialect(
                res_txt, vendor, move=move, size=size, duration=int(round(target_sec or 0))
            )["prompt"]
        return res_txt

    acting = resolve_vocal_acting(emotion=emotion, dialogue=dl, vocal_delivery=vocal_delivery)
    pb = safety_mod.scrub_ip_names(str(physical_beat or "").strip().rstrip("。"))
    vd = str(vocal_delivery or "").strip().rstrip("。")
    chars = list(characters or [])
    has_listener = len(chars) >= 2

    raw_spk = str(speaker or "").strip() or (chars[0] if chars else "说话人")
    spk_label = "说话人" if raw_spk in safety_mod._KNOWN_IP_VISUAL_MAP or (
        "·" in raw_spk and raw_spk.split("·", 1)[0].strip() in safety_mod._KNOWN_IP_VISUAL_MAP
    ) else raw_spk
    timbre_txt = ("用%s" % str(speaker_timbre).strip()) if str(speaker_timbre or "").strip() else ""

    perf_parts = [one_shot_guard]
    if is_locked_cam:
        perf_parts.append("固定机位稳拍")
    if audio_driven:
        # 零串词 + 单口型锁定 + 跨镜动作桥接：默认 tts_r2v 商业混动模式必须真正承接 prev_state/end_state！
        if ps and "开场建立" not in ps:
            perf_parts.append("承接%s顺滑起步" % ps[:36])
        if es:
            perf_parts.append("收尾稳定定格于%s" % es[:36])
        speaker_lock = ("画面中仅%s面向镜头精准对口型" % spk_label) if has_listener else "说话人面向镜头精准对口型"
        perf_parts.append(
            "保持图1人物外貌服装与场景光影不变，%s，跟随音频1（Audio 1）只说这一句：“%s”，说完立刻闭口做表情，绝不念其他任何字词"
            % (speaker_lock, dl[:48])
        )
    elif native_speech:
        if ps and "开场建立" not in ps:
            perf_parts.append("承接%s起步" % ps[:36])
        if es:
            perf_parts.append("收尾定格%s" % es[:36])
        perf_parts.append(
            "原生声画同步表演：仅%s%s面向镜头只说这一句：“%s”，唇部张合自然，说完立刻闭口，绝不念多余字词"
            % (spk_label, timbre_txt, dl[:48])
        )
    else:
        perf_parts.append(
            "说话表演镜头：仅%s面向镜头清晰开口说话，唇部自然张合"
            % spk_label
        )
    perf_parts.append(acting["visual_acting_cue"])
    if pb:
        perf_parts.append("肢体动作：%s" % pb[:88])
    if has_listener:
        perf_parts.append("其余对手角色背对镜头或全程严格闭嘴静听、绝不张嘴抢口型")
    perf_parts.append("严禁人物闭嘴发呆")
    perf_parts.append(no_text_guard)

    res_txt = "%s。%s。" % (base[:240], "，".join(perf_parts)) if base else "，".join(perf_parts) + "。"
    if vendor:
        from film.suppliers import dialect as _dialect_v
        return _dialect_v.compile_video_dialect(
            res_txt, vendor,
            audio_mode=("tts_r2v" if audio_driven else ""),
            has_audio_url=bool(audio_driven),
            move=move, size=size, duration=int(round(target_sec or 0)),
        )["prompt"]
    return res_txt


def detect_book_reading_dialogue(line: str) -> Optional[str]:
    """检测台词是否像照着小说书稿朗诵/旁白说明文。命中返回原因，否则返回 None。"""
    s = str(line or "").strip()
    if not s:
        return None
    for pat in BOOK_READING_PATTERNS:
        m = pat.search(s)
        if m:
            return "命中书面/旁白朗诵腔「%s」，请改为角色当面交锋的口语短打" % m.group(0)
    core = re.sub(r"[\s，。！？；：、,.!?;:…—\"'“”]+", "", s)
    if len(core) > 32:
        return "单句台词过长（%d 字），易呈现照本宣科朗读感，请压缩至 6–22 字短打" % len(core)
    return None
