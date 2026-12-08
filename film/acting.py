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


def apply_vocal_timbre_shift(in_path: str, out_path: str, pitch_ratio: float = 1.0) -> bool:
    """用 FFmpeg asetrate+aresample+atempo 对儿童/多角色声道做保速微变调（无机械怪音），拉出真实 8 岁童声与多角色区分度。"""
    import shutil
    import subprocess
    r = float(pitch_ratio or 1.0)
    if abs(r - 1.0) < 0.025 or not shutil.which("ffmpeg"):
        return False
    r = max(0.85, min(1.22, r))
    inv = 1.0 / r
    # 先 48kHz 重采样再 asetrate 保速提/降音高，输出高质量 MP3
    af = "aresample=48000,asetrate=%.1f,aresample=48000,atempo=%.5f" % (48000.0 * r, inv)
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", in_path, "-af", af, "-c:a", "libmp3lame", "-q:a", "2", out_path]
    res = subprocess.run(cmd, capture_output=True, text=True)
    return res.returncode == 0

# CosyVoice v2/v3 官方严格情感标签映射（格式必须为 "你说话的情感是<val>。"）
_EMOTION_RULES = [
    (("暴怒", "愤怒", "怒吼", "咆哮", "狰狞", "厉声", "嘶吼", "崩溃", "发火", "咬牙", "拍桌", "喝斥"), "angry", 1.12, "怒目圆睁、咬牙低吼、情绪极具压迫感"),
    (("震惊", "惊恐", "骇然", "尖叫", "颤声", "惊呼", "惊喜", "惊叹", "惊讶", "吃惊", "不可置信", "急问"), "surprised", 1.10, "瞳孔骤缩、神情剧震、气息急促"),
    (("恐惧", "害怕", "慌张", "发抖", "畏惧", "紧张", "戒备", "压低"), "fearful", 1.04, "眼神警惕游移、声音紧绷发颤"),
    (("厌恶", "鄙夷", "冷笑", "嘲讽", "嘲弄", "尖酸", "轻蔑", "不屑", "嫌弃"), "disgusted", 0.98, "嘴角冷峭上扬、目光轻蔑锐利"),
    (("悲伤", "哽咽", "痛苦", "绝望", "委屈", "低落", "失落", "哀求", "伤心"), "sad", 0.90, "眼眶微红、神情隐忍克制、语调沉痛"),
    (("高兴", "喜悦", "得意", "狂喜", "欣喜", "微笑", "释然", "大笑", "爽快"), "happy", 1.06, "眉眼舒展、神采飞扬、语气明快"),
]

# 书稿朗诵腔 / 旁白总结腔黑名单（精准命中第三人称旁白与说教播音腔，不误杀自然口语）
BOOK_READING_PATTERNS = (
    re.compile(r"(他|她)心里(暗想|明白|觉得|不禁想)"),
    re.compile(r"(只见|此时此刻|就在这时|由此可见|显而易见)"),
    re.compile(r"(令人感到|让人不禁|仿佛在诉说|命运的齿轮)"),
    re.compile(r"在这个(充满|神秘|残酷|现代)的(世界|都市|时代)里"),
)


def pick_distinct_voice(char_info: Dict[str, Any], used_voices: Optional[List[str]] = None) -> str:
    """为角色分配差异化真实音色（优先匹配年龄/性别/性格，避免多角色撞音）。"""
    used = list(used_voices or [])
    raw_voice = str(char_info.get("voice_key") or "").strip()
    valid_keys = {v["voice_key"] for v in VOICE_ARCHETYPE_POOL}

    probe = " ".join(str(char_info.get(k) or "") for k in (
        "name", "archetype", "appearance", "speech_style", "flaw_contrast", "obsession"
    ))
    # 判断大致性别/年龄倾向
    is_boy = any(w in probe for w in ("7岁", "8岁", "9岁", "10岁", "11岁", "12岁", "13岁", "少年", "男孩", "小男孩", "儿童", "孩子", "哈利", "罗恩", "达力"))
    is_female = any(w in probe for w in ("女", "少女", "阿姨", "母亲", "妈妈", "姐妹", "佩妮", "赫敏", "小姐", "女士"))

    scored: List[Tuple[int, str]] = []
    for item in VOICE_ARCHETYPE_POOL:
        vk = item["voice_key"]
        score = 0
        if is_boy and item["gender"] == "boy":
            score += 30
        elif is_female and item["gender"] == "female":
            score += 28
        elif (not is_female and not is_boy) and item["gender"] == "male":
            score += 18
        elif is_female and item["gender"] != "female":
            score -= 25
        elif not is_female and item["gender"] == "female":
            score -= 20

        for tag in item["tags"]:
            if tag in probe:
                score += 8
        # 如果该音色已被其他角色占用，大幅降权确保角色声音差异化
        used_cnt = used.count(vk)
        score -= used_cnt * 16
        # 若原配置已指定合法且未撞音的音色，小幅尊重
        if raw_voice and raw_voice == vk and vk in valid_keys and used_cnt == 0:
            score += 6
        scored.append((score, vk))

    scored.sort(key=lambda x: -x[0])
    return scored[0][1] if scored else "longanlufeng"


def resolve_vocal_acting(
    emotion: str = "",
    dialogue: str = "",
    vocal_delivery: str = "",
    char_persona: str = "",
    voice_key: str = "",
) -> Dict[str, Any]:
    """将中文戏剧表演情绪编译为 CosyVoice / Qwen-Audio-3.0 情感演戏 instruction、语速 rate 与表演提示。"""
    probe = " ".join([str(emotion or ""), str(vocal_delivery or ""), str(dialogue or "")])
    emo_code = "neutral"
    rate = 1.02
    visual_cue = "眼神聚焦对手、口型自然清晰、情绪饱满递进"

    for kws, code, spd, vcue in _EMOTION_RULES:
        if any(k in probe for k in kws):
            emo_code = code
            rate = spd
            visual_cue = vcue
            break
    else:
        # 根据标点符号兜底判断急迫/爆发感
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
) -> str:
    """将静态分镜图提示词编译为「动作无缝衔接 + 声线精准 + 严禁画面字幕」演戏级动态视频导演指令。"""
    from film import safety as safety_mod
    base = str(base_prompt or "").strip().rstrip("。")
    dl = str(dialogue or "").strip()
    ps = safety_mod.scrub_ip_names(str(prev_state or "").strip().rstrip("。"))
    es = safety_mod.scrub_ip_names(str(end_state or "").strip().rstrip("。"))
    bridge_parts = []
    if ps and "开场建立" not in ps:
        bridge_parts.append("严格承接首帧与上一镜动作【%s】顺滑起步" % ps[:44])
    if es:
        bridge_parts.append("本镜收尾动作稳定定格于【%s】供下一镜自然衔接" % es[:44])
    bridge_clause = "，".join(bridge_parts)
    no_text_guard = "纯净无文字电影画面，严禁在画面中生成任何中英文字幕、文字气泡、花字或水印"

    if not dl:
        # 无台词纯动作/反应镜：强化物理运动连贯性与前后镜衔接
        parts = []
        if physical_beat:
            parts.append(safety_mod.scrub_ip_names(str(physical_beat).strip().rstrip("。")))
        if bridge_clause:
            parts.append(bridge_clause)
        parts.append("电影感连续实拍级动态运镜，人物动作连贯自然、呼吸与微表情真实流动，严禁画面静止凝固")
        parts.append(no_text_guard)
        motion_clause = "，".join(p for p in parts if p)
        return "%s。动态表演：%s。" % (base, motion_clause) if base else motion_clause + "。"

    acting = resolve_vocal_acting(emotion=emotion, dialogue=dl, vocal_delivery=vocal_delivery)
    pb = safety_mod.scrub_ip_names(str(physical_beat or "").strip().rstrip("。"))
    vd = str(vocal_delivery or "").strip().rstrip("。")
    chars = list(characters or [])
    has_listener = len(chars) >= 2

    raw_spk = str(speaker or "").strip() or (chars[0] if chars else "画面中主角")
    spk_label = "说话角色" if raw_spk in safety_mod._KNOWN_IP_VISUAL_MAP or (
        "·" in raw_spk and raw_spk.split("·", 1)[0].strip() in safety_mod._KNOWN_IP_VISUAL_MAP
    ) else raw_spk
    timbre_txt = ("用%s" % str(speaker_timbre).strip()) if str(speaker_timbre or "").strip() else ""

    perf_parts = []
    if bridge_clause:
        perf_parts.append(bridge_clause)
    if audio_driven:
        perf_parts.append(
            "音频驱动精准对口型表演：%s%s正开口说出中文台词“%s”，口型、下颌与呼吸节奏与参考音频严丝合缝同步"
            % (spk_label, timbre_txt, dl[:48])
        )
    elif native_speech:
        perf_parts.append(
            "原生声画同步表演镜头：%s%s情绪饱满地开口说出中文台词“%s”，唇部自然张合与语句节奏一致"
            % (spk_label, timbre_txt, dl[:48])
        )
    else:
        perf_parts.append(
            "说话表演镜头：%s情绪饱满地开口说出本镜台词，唇部自然张合、眉眼微表情随语句起伏"
            % spk_label
        )
    perf_parts.append(acting["visual_acting_cue"])
    if vd:
        perf_parts.append("语气神态：%s" % vd[:40])
    if pb:
        perf_parts.append("同步肢体互动：%s" % pb[:64])
    if has_listener:
        perf_parts.append("同框对手角色实时产生眼神回避、紧绷或反击的互动反应")
    perf_parts.append("严禁人物闭嘴发呆、严禁静态PPT式慢平移")
    perf_parts.append(no_text_guard)

    return "%s。动态表演：%s。" % (base, "，".join(perf_parts)) if base else "，".join(perf_parts) + "。"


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
