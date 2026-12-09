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
            "干净白嫩微暖次表面光皮肤，蓬松整齐清爽黑短发，天真元气灿烂笑容，干净鲜亮童装，极具观众缘的萌娃主角"
        ),
        "adult_directive": (
            "皮克斯动画电影风亲切讨喜成年配角，柔和圆润反差萌面部轮廓，干净暖光质感皮肤，眼神和善带笑意，"
            "色彩明快利落服饰，气质爽朗幽默，绝不写实糙老或阴沉苦大仇深"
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
    if any(k in probe for k in ("大叔", "叔叔", "中年", "四十五", "45岁", "五十", "长者", "爷爷", "父亲", "母亲", "阿姨")):
        return False
    return any(k in probe for k in ("岁男孩", "岁女孩", "八岁", "8岁", "七岁", "7岁", "九岁", "9岁", "十岁", "10岁", "男童", "女童", "萌童", "小孩", "儿童", "小学生", "小男孩", "小女孩"))


def build_portrait_appeal_prompt(
    char_name: str,
    bible: Dict[str, Any],
    preset: Optional[Dict[str, Any]] = None,
    aspect_hint: str = "9:16 竖构图",
) -> str:
    """编译商业顶流级高颜值/萌系单人净版定妆照提示词。"""
    ps = preset or AESTHETIC_PRESETS["pixar_cute_3d"]
    vis = (bible or {}).get("visual") or {}
    per = (bible or {}).get("persona") or {}
    raw_app = str(vis.get("appearance") or "").strip()
    clean_app = sanitize_character_appeal(raw_app, preset_key=ps["key"])
    cos_txt = sanitize_character_appeal(str(vis.get("costume") or "").strip(), preset_key=ps["key"])
    prop_txt = str(vis.get("signature_prop") or "").strip()
    is_child = is_child_character(char_name, raw_app, str(per.get("archetype") or ""))
    role_dir = ps["child_directive"] if is_child else ps["adult_directive"]
    parts = [
        ps["style_clause"],
        "单人正面居中半身至七分身清晰定妆锚点照，纯浅暖白柔和影棚背景，无分格、无文字、无拼贴、无多余路人",
        role_dir,
        clean_app,
        ("身穿" + cos_txt) if cos_txt else "",
        ("手持或佩戴道具：" + prop_txt) if prop_txt else "",
        "电影级柔和暖主光加精致眼眸高光，五官讨喜有观众缘，%s" % aspect_hint,
    ]
    return "，".join(x for x in parts if x)
