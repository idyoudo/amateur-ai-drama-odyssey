"""V2.0 商业短剧审美宪章与角色高颜值/萌系引擎（Commercial Aesthetic Constitution）。

第一性原理：
- 顶流漫剧（红果/皮克斯/追光/彩条屋）的「第一眼吸引力（Appeal）」来自明确的几何比例与光影规则，
  绝不能放任文本模型自由捏造「缺门牙、旧疤、皮肤粗糙、苦大仇深」等写实丑化特征；
- 自动根据项目画风与题材激活对应商业审美宪章，提供角色外貌净化、定妆照高颜值编译与反向丑化黑名单。
"""
import re
from typing import Any, Dict, Optional

AESTHETIC_PRESETS = {
    "pixar_cute_3d": {
        "key": "pixar_cute_3d",
        "label": "皮克斯/追光萌系治愈电影 3D",
        "style_clause": (
            "皮克斯与追光动画电影级 3D 渲染（《卢卡》《寻梦环游记》质感），"
            "温暖通透次表面散射柔光，色彩明快清新治愈，圆润讨喜商业角色造型，高精毛发与布料质感，绝非写实糙皮"
        ),
        "child_directive": (
            "3.2头身超可爱萌童比例，圆润饱满带微红苹果肌的小圆脸，超大明亮灵动眼睛带清晰高光眼神光，"
            "干净白嫩微暖次表面光皮肤，蓬松整齐清爽黑短发，自然温和灵动神态（避免僵硬大笑），干净鲜亮童装，极具观众缘的萌娃主角"
        ),
        "adult_directive": (
            "皮克斯动画电影风亲切讨喜成年配角，柔和圆润反差萌面部轮廓，干净暖光质感皮肤，神态自然沉稳温和（中性微表情），"
            "色彩明快利落服饰，气质爽朗亲切，绝不写实糙老或阴沉苦大仇深"
        ),
        "prop_directive": (
            "皮克斯/追光高精 3D 电影动画级主体资产图，色彩鲜活亮丽、材质晶莹通透带柔和暖高光，"
            "充满灵动生命力与视觉吸引力，干净纯浅灰白影棚背景，完整全身居中无裁切"
        ),
        "negative_appeal": (
            "丑陋, 狰狞, 恐怖谷, 缺牙, 豁牙, 脸疤, 脏污, 粗糙毛孔, 老人斑, 苦大仇深, 凶狠阴沉, "
            "写实糙汉, 死鱼僵硬, 灰暗死气, 拼贴多格, 三视图分格, 文字, 水印, 签名"
        ),
    },
    "guoman_handsome_3d": {
        "key": "guoman_handsome_3d",
        "label": "追光/红果爆款高颜值国漫 3D",
        "style_clause": (
            "追光/彩条屋顶级 3D 国漫电影 CG 渲染，高颜值商业主角审美，电影级轮廓光与次表面皮肤通透质感，"
            "飘逸发丝与精工服饰细节，绝非粗糙写实"
        ),
        "child_directive": (
            "高颜值灵动国漫少年/萌童比例，清澈明亮大眼带星点眼神光，五官精致讨喜，皮肤干净细腻，清爽灵气发型"
        ),
        "adult_directive": (
            "高颜值立体国漫电影人物造型，干净利落五官轮廓，通透柔光皮肤质感，气质出众极具主角辨识度"
        ),
        "prop_directive": (
            "顶级国漫 3D 电影资产渲染，材质通透华丽、光影精致饱满，纯浅色影棚底，完整居中无裁切"
        ),
        "negative_appeal": (
            "丑陋, 狰狞, 畸形, 粗糙毛孔, 皮肤脏污, 恐怖谷, 僵硬木偶, 拼贴多格, 文字, 水印"
        ),
    },
    "anime_cinematic_2d": {
        "key": "anime_cinematic_2d",
        "label": "新海诚/电影级精品日漫 2D",
        "style_clause": (
            "剧场版电影级 2D 精品赛璐璐动画，明亮清澈大眼与细腻高光，通透自然光线，鲜活治愈色彩"
        ),
        "child_directive": "可爱灵动剧场版动画萌童，明亮大眼高光，圆润软萌脸颊，干净柔和线稿与赛璐璐上色",
        "adult_directive": "剧场版动画清爽讨喜成年角色，线条干净利落，神态温暖生动",
        "prop_directive": "剧场版动画精绘主体设定图，色彩清透鲜亮，纯白底居中完整",
        "negative_appeal": "丑陋, 崩坏五官, 杂乱线条, 写实照片, 灰暗脏污, 多格拼贴, 文字, 水印",
    },
    "live_action_drama": {
        "key": "live_action_drama",
        "label": "高颜值真人影视短剧",
        "style_clause": "电影级真人影视打光与高颜值服化道，干净自然肤质，浅景深电影镜头质感",
        "child_directive": "五官端正可爱灵动的小演员，明亮有神的眼睛，自然健康肤色，清爽童装",
        "adult_directive": "形象清爽上镜的实力派演员，柔和电影布光，质感服装造型",
        "prop_directive": "电影道具棚拍实拍高清图，自然立体光影，纯色影棚底居中完整",
        "negative_appeal": "丑化, 畸形, 恐怖, 脏乱画质, 多格拼贴, 文字, 水印",
    },
}

_HEALING_CUTE_KWS = (
    "治愈", "成长", "童年", "儿童", "男孩", "女孩", "萌", "全龄",
    "大鱼", "鲤鱼", "宠物", "小狗", "小猫", "乡村", "阳光", "暖心", "冒险",
)

# 在萌系/高颜值商业漫剧里自动剔除的「LLM 自作聪明加的丑化词」（保剧情必需外貌，灭无谓丑化）
_UGLIFY_REPLACEMENTS = [
    (re.compile(r"[，、\s]*左?右?眉[尾头]?[有一]*道?[浅深]?白?旧?疤[痕]?"), ""),
    (re.compile(r"[，、\s]*门牙缺一?颗|缺门牙|豁牙"), "，笑容灿烂露出整齐小白牙"),
    (re.compile(r"[，、\s]*额头三道[深粗]?横?纹|满脸皱纹|沟壑纵横"), "，眉眼爽朗亲和"),
    (re.compile(r"[，、\s]*络腮胡茬|满脸胡茬|胡子拉碴"), "，修剪清爽的短胡须"),
    (re.compile(r"皮肤黝黑粗糙|皮肤粗糙|晒得黝黑"), "健康阳光暖色调干净皮肤"),
    (re.compile(r"板寸头额前一撮翘毛"), "清爽蓬松圆润小短发带一撮俏皮呆毛"),
    (re.compile(r"洗到发白的"), "干净明亮的"),
    (re.compile(r"国字脸"), "轮廓亲和圆润的脸型"),
]


def resolve_aesthetic_preset(
    style_key: str = "",
    genre: str = "",
    title: str = "",
    logline: str = "",
    explicit_aesthetic: str = "",
) -> Dict[str, Any]:
    """按项目画风与题材自动匹配商业顶流审美宪章（治愈/童趣/全龄 3D 自动激活皮克斯萌系 3D）。"""
    exp = str(explicit_aesthetic or "").strip().lower()
    if exp in AESTHETIC_PRESETS:
        return dict(AESTHETIC_PRESETS[exp])
    sk = str(style_key or "").strip().lower()
    if sk in AESTHETIC_PRESETS:
        return dict(AESTHETIC_PRESETS[sk])
    if sk in ("anime_2d", "anime", "japanese_2d", "comic_2d"):
        return dict(AESTHETIC_PRESETS["anime_cinematic_2d"])
    if sk in ("realistic", "live_action", "cinematic_real"):
        return dict(AESTHETIC_PRESETS["live_action_drama"])
    ctx = " ".join([str(genre or ""), str(title or ""), str(logline or "")])
    if any(k in ctx for k in _HEALING_CUTE_KWS):
        return dict(AESTHETIC_PRESETS["pixar_cute_3d"])
    return dict(AESTHETIC_PRESETS["guoman_handsome_3d"])


def sanitize_character_appeal(
    appearance: str,
    preset_key: str = "pixar_cute_3d",
    allow_scars: bool = False,
) -> str:
    """在萌系/高颜值商业宪章下自动净化 LLM 捏造的无谓丑化词（缺牙/眉疤/深皱纹/糙皮）。"""
    txt = str(appearance or "").strip()
    if not txt or preset_key not in ("pixar_cute_3d", "guoman_handsome_3d", "anime_cinematic_2d"):
        return txt
    out = txt
    for pat, repl in _UGLIFY_REPLACEMENTS:
        if allow_scars and "疤" in pat.pattern:
            continue
        out = pat.sub(repl, out)
    out = re.sub(r"[，、]{2,}", "，", out).strip(" ，、。")
    return out


def is_child_character(char_name: str = "", appearance: str = "", archetype: str = "") -> bool:
    probe = " ".join([str(char_name or ""), str(appearance or ""), str(archetype or "")])
    # 先排除成年人年龄与身份称谓（防 "29岁" 命中 "9岁" 或 "18岁" 命中 "8岁" 子串误判！）
    if re.search(r"(?<!\d)(?:1[3-9]|[2-9]\d)\s*岁", probe):
        return False
    if any(k in probe for k in (
        "大叔", "叔叔", "中年", "青年", "男性", "女性", "男士", "女士", "先生", "小姐",
        "豪门", "总裁", "少爷", "长者", "爷爷", "奶奶", "父亲", "母亲", "阿姨", "老者",
        "鉴宝师", "教授", "医生", "老板", "四十五", "五十", "三十", "二十", "十八岁", "十九岁",
    )):
        return False
    if re.search(r"(?<!\d)(?:[1-9]|1[0-2])\s*岁", probe):
        return True
    if re.search(r"(?<![十廿二三四五六七八九])[三四五六七八九十]岁", probe):
        return True
    return any(k in probe for k in (
        "男童", "女童", "萌童", "萌娃", "小孩", "儿童", "小学生", "小男孩", "小女孩", "幼童", "孩童",
    ))


def build_portrait_appeal_prompt(
    char_name: str,
    bible: Dict[str, Any],
    preset: Optional[Dict[str, Any]] = None,
    aspect_hint: str = "9:16 竖构图",
    view: str = "front_neutral",
) -> str:
    """编译商业顶流级高颜值/萌系单人净版定妆照提示词（支持 front_neutral 正面中性定妆与 full_body 全身装束立绘）。"""
    ps = preset or AESTHETIC_PRESETS["pixar_cute_3d"]
    vis = (bible or {}).get("visual") or {}
    per = (bible or {}).get("persona") or {}
    raw_app = str(vis.get("appearance") or "").strip()
    clean_app = sanitize_character_appeal(raw_app, preset_key=ps["key"])
    cos_txt = sanitize_character_appeal(str(vis.get("costume") or "").strip(), preset_key=ps["key"])
    prop_txt = str(vis.get("signature_prop") or "").strip()
    is_child = is_child_character(char_name, raw_app, str(per.get("archetype") or ""))
    role_dir = ps["child_directive"] if is_child else ps["adult_directive"]
    v = str(view or "front_neutral").strip().lower()
    if v == "full_body":
        framing_clause = (
            "严格保持参考图人物五官、发型与服化道完全一致，"
            "单人正面自然站姿全身立绘定妆板（头顶至双脚鞋履完整入画无裁切），"
            "中性平和表情、双手自然垂落或轻持道具，纯浅暖白柔和影棚背景，无分格、无文字、无拼贴、无多余路人"
        )
    else:
        framing_clause = (
            "单人正面居中胸像至半身清晰中性表情定妆锚点照（嘴唇自然轻合、眼神平静清澈，绝不做夸张咧嘴大笑以便后续任意喜怒哀乐演戏迁移），"
            "纯浅暖白柔和影棚背景，无分格、无文字、无拼贴、无多余路人"
        )
    parts = [
        ps["style_clause"],
        framing_clause,
        role_dir,
        clean_app,
        ("身穿" + cos_txt) if cos_txt else "",
        ("手持或佩戴道具：" + prop_txt) if prop_txt else "",
        "电影级柔和暖主光加精致眼眸高光，五官讨喜有观众缘，%s" % aspect_hint,
    ]
    return "，".join(x for x in parts if x)


# =====================================================================
# V2.0 商业创作母版（Production Recipes）× 双轴解耦（视觉审美轨 × 叙事节奏轨）
# 对标 CapCut / Runway / LTX Studio / 巨日禄 / Toonflow 最佳实践：
# 1) 1-Click 母版预填题材/画风/审美/节奏/音画/配乐，0 门槛上手；
# 2) 视觉皮肤（aesthetic_preset）与叙事节奏（narrative_pacing）彻底解耦，允许独立微调！
# =====================================================================

NARRATIVE_PACINGS = {
    "fast_hook": {
        "key": "fast_hook",
        "label": "红果极速爆款节奏（1.8–2.8s 快切 · 强钩子强反转）",
        "target_shot_sec": 2.4,
        "hook_rule": "前 3 秒必出强冲突或高能悬念画面，每 15 秒一次情绪转折，结尾强悬念断章",
    },
    "warm_engaging": {
        "key": "warm_engaging",
        "label": "治愈灵动节奏（2.5–3.5s · 情绪自然流畅）",
        "target_shot_sec": 3.0,
        "hook_rule": "前 3 秒高颜值萌点/奇观钩子入画，互动生动有呼吸感，温暖反转收尾",
    },
    "cinematic_beat": {
        "key": "cinematic_beat",
        "label": "电影剧场节奏（3.0–4.2s · 氛围光影与情绪递进）",
        "target_shot_sec": 3.6,
        "hook_rule": "注重空镜氛围、眼神留白与情绪层层推进，适合剧场版漫剧与精品短片",
    },
}

PRODUCTION_RECIPES = [
    {
        "id": "pixar_healing_cute",
        "name": "萌系治愈爆款（皮克斯/彩条屋 3D）",
        "badge": "萌娃/萌宠/全龄治愈",
        "desc": "3.2 头身软萌大眼角色 + 柔和暖光 + 鲜活萌宠/奇观生物强锁，适合《柳树下的大鱼》等高观众缘治愈成长剧。",
        "defaults": {
            "genre": "治愈/成长",
            "rating": "全龄",
            "style_key": "guoman_3d",
            "aesthetic_preset": "pixar_cute_3d",
            "narrative_pacing": "warm_engaging",
            "audio_mode": "tts_r2v",
            "bgm_mood": "warm_memory",
            "aspect": "9:16",
            "pause_after_assets": True,
        },
    },
    {
        "id": "hongguo_suspense_twist",
        "name": "红果高转化强反转（都市悬疑/逆袭打脸）",
        "badge": "红果/抖音爆款首选",
        "desc": "高颜值国漫 3D + 黄金 3 秒强冲突 + 1.8–2.8s 极速正反打 + 强断章钩子，专为高完播率商业短剧打造。",
        "defaults": {
            "genre": "都市悬疑",
            "rating": "12+",
            "style_key": "guoman_3d",
            "aesthetic_preset": "guoman_handsome_3d",
            "narrative_pacing": "fast_hook",
            "audio_mode": "tts_r2v",
            "bgm_mood": "mystery_tension",
            "aspect": "9:16",
            "pause_after_assets": True,
        },
    },
    {
        "id": "fantasy_pet_reversal",
        "name": "奇幻萌宠/国漫爽番（高颜值 + 神兽反转）",
        "badge": "玄幻/萌宠/年轻向",
        "desc": "追光高颜值国漫 3D + 核心神兽/灵宠 PROP_01 强锁 + 强物理动作爆发镜自动路由 Kling/首尾帧。",
        "defaults": {
            "genre": "奇幻冒险",
            "rating": "12+",
            "style_key": "guoman_3d",
            "aesthetic_preset": "guoman_handsome_3d",
            "narrative_pacing": "fast_hook",
            "audio_mode": "tts_r2v",
            "bgm_mood": "payoff_rise",
            "aspect": "9:16",
            "pause_after_assets": True,
        },
    },
    {
        "id": "cinematic_anime_2d",
        "name": "剧场版精品日漫（2D 光影情感）",
        "badge": "二次元/青春脑洞",
        "desc": "新海诚电影级 2D 赛璐璐光影 + 清澈大眼高光 + 细腻情感对白节奏，适合青春奇幻与二次元漫剧。",
        "defaults": {
            "genre": "青春奇幻",
            "rating": "12+",
            "style_key": "anime_cyber",
            "aesthetic_preset": "anime_cinematic_2d",
            "narrative_pacing": "cinematic_beat",
            "audio_mode": "tts_r2v",
            "bgm_mood": "warm_memory",
            "aspect": "9:16",
            "pause_after_assets": True,
        },
    },
    {
        "id": "live_action_short",
        "name": "高颜值真人影视短剧",
        "badge": "都市/职场/情感实拍感",
        "desc": "电影级真人布光与高颜值服化道 + 快节奏强冲突对白，适合现代都市、职场与家庭强戏剧短剧。",
        "defaults": {
            "genre": "都市情感",
            "rating": "12+",
            "style_key": "east_asian_original",
            "aesthetic_preset": "live_action_drama",
            "narrative_pacing": "fast_hook",
            "audio_mode": "tts_r2v",
            "bgm_mood": "confrontation_high",
            "aspect": "9:16",
            "pause_after_assets": True,
        },
    },
]

_RECIPE_BY_ID = {r["id"]: r for r in PRODUCTION_RECIPES}


def get_production_recipe(recipe_id: str) -> Optional[Dict[str, Any]]:
    rid = str(recipe_id or "").strip().lower()
    r = _RECIPE_BY_ID.get(rid)
    return dict(r) if r else None

