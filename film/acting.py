"""P0 音画表演合一引擎（Audio-Visual Acting Unity Engine）。

彻底根治「念书稿配音 + 闭嘴发呆视频 + 错位字幕」生产事故：
1. 角色多音色差异化选角池（8+ 真实百炼系统音色，按年龄/性别/性格自动防撞音，告别全剧男女各 1 音）；
2. 情绪演戏声调编译器（映射 CosyVoice v2/v3 官方 instruction 情感控制 + 动态语速 rate）；
3. 说话表演视频提示词编译器（把静态分镜图提示词转为「口型张合 + 面部情绪 + 说话肢体互动 + 对手反应」导演指令）；
4. 书稿朗诵腔/说明文对白检测器（阻断播音腔与旁白式台词进入付费渲染）。
"""
import re
from typing import Any, Dict, List, Optional, Tuple

# 真实阿里云百炼系统音色池（支持 CosyVoice v2/v3 与 Qwen-Audio TTS，按角色原型自动分配）
VOICE_ARCHETYPE_POOL = [
    {"voice_key": "longjielidou", "label": "清亮少年音", "gender": "boy", "tags": ("少年", "男孩", "11岁", "12岁", "13岁", "儿童", "孩子", "学生", "顽皮")},
    {"voice_key": "longanlingxin", "label": "清澈女声/少女", "gender": "female", "tags": ("少女", "女孩", "女主", "灵动", "清亮", "温柔", "年轻女性")},
    {"voice_key": "longxiaochun", "label": "干练都市女声", "gender": "female", "tags": ("中年女性", "女强人", "母亲", "阿姨", "锐利", "尖酸", "高冷", "严厉女")},
    {"voice_key": "longanlufeng", "label": "沉稳爆发男声", "gender": "male", "tags": ("中年男", "暴躁", "严厉", "反派", "老板", "总裁", "父亲", "发福")},
    {"voice_key": "longlaotie", "label": "粗犷豪爽男声", "gender": "male", "tags": ("巨人", "大汉", "糙汉", "直爽", "豪迈", "胡子", "魁梧", "管理员")},
    {"voice_key": "longshu", "label": "低沉磁性男声", "gender": "male", "tags": ("神秘", "教授", "导师", "冷峻", "阴沉", "黑衣", "反派头目", "长者")},
    {"voice_key": "longshuo", "label": "干练青年男声", "gender": "male", "tags": ("青年", "男主", "学长", "警探", "律师", "精英", "干练")},
    {"voice_key": "longanyang", "label": "全情绪演戏标杆音", "gender": "male", "tags": ("情绪", "主角", "多变", "爆发")},
]

# CosyVoice v2/v3 官方严格情感标签映射（格式必须为 "你说话的情感是<val>。"）
_EMOTION_RULES = [
    (("暴怒", "愤怒", "怒吼", "咆哮", "狰狞", "厉声", "嘶吼", "崩溃", "发火", "咬牙", "拍桌", "喝斥"), "angry", 1.12, "怒目圆睁、咬牙低吼、情绪极具压迫感"),
    (("震惊", "惊恐", "骇然", "尖叫", "颤声", "惊呼", "不可置信", "急问"), "surprised", 1.10, "瞳孔骤缩、神情剧震、气息急促"),
    (("恐惧", "害怕", "慌张", "发抖", "畏惧", "紧张", "戒备", "压低"), "fearful", 1.04, "眼神警惕游移、声音紧绷发颤"),
    (("厌恶", "鄙夷", "冷笑", "嘲讽", "嘲弄", "尖酸", "轻蔑", "不屑", "嫌弃"), "disgusted", 0.98, "嘴角冷峭上扬、目光轻蔑锐利"),
    (("悲伤", "哽咽", "痛苦", "绝望", "委屈", "低落", "失落", "哀求", "伤心"), "sad", 0.90, "眼眶微红、神情隐忍克制、语调沉痛"),
    (("高兴", "喜悦", "得意", "狂喜", "欣喜", "微笑", "释然", "大笑", "爽快"), "happy", 1.06, "眉眼舒展、神采飞扬、语气明快"),
]

# 书稿朗诵腔 / 旁白总结腔黑名单（商业短剧对白严禁出现）
BOOK_READING_PATTERNS = (
    re.compile(r"(他|她|我)心里(想|暗想|明白|觉得)"),
    re.compile(r"(只见|此时此刻|就在这时|原来如此|由此可见|显而易见)"),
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
    is_boy = any(w in probe for w in ("11岁", "12岁", "13岁", "少年", "男孩", "小男孩", "哈利", "罗恩", "达力"))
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


def resolve_vocal_acting(emotion: str = "", dialogue: str = "", vocal_delivery: str = "") -> Dict[str, Any]:
    """将中文戏剧表演情绪编译为 CosyVoice v2/v3 官方 instruction、语速 rate 与表演提示。"""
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

    # CosyVoice v2/v3 严格格式：中文固定句式 + 句号结尾
    instruction = "你正在进行闲聊互动，你说话的情感是%s。" % emo_code if emo_code != "neutral" else ""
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
) -> str:
    """将静态分镜图提示词编译为「演戏级动态视频导演指令」（彻底消除闭嘴发呆与声画割裂）。"""
    base = str(base_prompt or "").strip().rstrip("。")
    dl = str(dialogue or "").strip()
    if not dl:
        # 无台词纯动作/反应镜：强化物理运动连贯性
        motion_clause = "电影感连续实拍级动态运镜，人物动作连贯自然、呼吸与微表情真实流动，严禁画面静止凝固"
        if physical_beat:
            motion_clause = "%s；%s" % (str(physical_beat).strip().rstrip("。"), motion_clause)
        return "%s。动态表演：%s。" % (base, motion_clause) if base else motion_clause

    acting = resolve_vocal_acting(emotion=emotion, dialogue=dl, vocal_delivery=vocal_delivery)
    pb = str(physical_beat or "").strip().rstrip("。")
    vd = str(vocal_delivery or "").strip().rstrip("。")
    chars = list(characters or [])
    has_listener = len(chars) >= 2

    perf_parts = []
    if audio_driven:
        perf_parts.append("音频驱动精准对口型表演：说话角色正开口说出本镜台词，下颌与唇形随语音节奏自然张合")
    else:
        perf_parts.append("说话表演镜头：画面中说话角色情绪饱满地张嘴说出对白，唇部自然开合、眉眼微表情随台词起伏")
    perf_parts.append(acting["visual_acting_cue"])
    if vd:
        perf_parts.append("语气神态：%s" % vd[:40])
    if pb:
        perf_parts.append("同步肢体互动：%s" % pb[:64])
    if has_listener:
        perf_parts.append("同框对手角色实时产生眼神回避、紧绷或反击的互动反应")
    perf_parts.append("严禁人物闭嘴发呆、严禁静态PPT式慢平移")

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
