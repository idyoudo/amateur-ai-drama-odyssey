"""AADO V4.0 统一视觉宪章与光影圣经（Unified Art & Lighting Constitution）。

第一性原理：
- 历史架构中 `film/safety.py`（防撞脸画风）与 `film/aesthetic.py`（商业审美宪章）各自独立拼接提示词，
  容易产生「暗黑奇幻二次元」与「明亮清澈治愈日漫」、「非真人摄影」与「电影实拍质感」等自相矛盾的词条，
  导致扩散模型注意力撕裂、画面掉档。
- 本模块作为项目级视觉风格的**单一事实来源（SSOT）**：
  1. `resolve_art_bible(...)` 统一收敛 `style_key` + `explicit_aesthetic` + 题材上下文，输出零矛盾的单一 `style_clause`；
  2. `detect_style_contradictions(prompt_text)` 提供确定性门禁，拦截任何互相冲突的画风/光影词条；
  3. `sanitize_character_bible_once(bible, preset_key)` 在角色入库/落盘时一次性永久净化 LLM 捏造的丑化词；
  4. `compile_slot_bound_prompt(...)` 结合 `safety.scrub_ip_names(..., compact_slots=...)` 做到：
     - 知名 IP 人名 100% 脱敏（阻断 FaceDetectionSuspect）；
     - 原创角色走紧凑槽位绑定（`图1人物A` / `图2人物B`），杜绝 70 字重复外貌括号膨胀与丑化词复活。
"""
import copy
from typing import Any, Dict, List, Optional, Tuple

from film import aesthetic as aes_mod
from film import safety as safety_mod

# 统一视觉宪章补充映射（以 aesthetic_key 为主键，自带防撞脸非真人/原创声明，彻底消除双源拼接冲突）
_UNIFIED_STYLE_CLAUSES: Dict[str, Dict[str, str]] = {
    "pixar_cute_3d": {
        "style_clause": (
            "皮克斯与追光动画电影级 3D CG 渲染，温暖通透次表面散射柔光，色彩明快清新治愈，"
            "圆润讨喜原创虚构角色建模，高精毛发与布料质感，非真人摄影，绝无真实明星肖像特征"
        ),
        "color_palette": "温暖明快琥珀金与清透水蓝，柔和次表面暖肤光，高明度治愈影调",
        "lighting_default": "温暖明亮自然日光加柔和轮廓光",
    },
    "guoman_handsome_3d": {
        "style_clause": (
            "追光/彩条屋顶级 3D 国漫电影 CG 渲染，高颜值原创虚构东亚角色五官建模，"
            "电影级轮廓光与次表面皮肤通透质感，飘逸发丝与精工服饰，非真人摄影，绝无真实明星肖像特征"
        ),
        "color_palette": "高对比冷暖电影戏剧色板（深青冷影搭配琥珀暖主光），通透精致肤色",
        "lighting_default": "电影级冷暖戏剧对比光与发丝轮廓光",
    },
    "anime_cinematic_2d": {
        "style_clause": (
            "剧场版电影级 2D 精品赛璐璐动画，精致清晰线稿与通透自然光影，鲜活清澈色彩，"
            "原创虚构二次元角色面孔，非真人照片"
        ),
        "color_palette": "通透剧场版赛璐璐天空蓝与暖阳金，清新高亮层次",
        "lighting_default": "剧场版通透自然日光与细腻高光边缘",
    },
    "live_action_drama": {
        "style_clause": (
            "现代东方都市精品影视实拍质感，普通原创东亚素人高颜值面孔，电影级布光与浅景深质感，"
            "自然胶片颗粒，绝无任何国内外真实明星或知名影视演员肖像特征"
        ),
        "color_palette": "现代电影质感自然胶片色板，温和冷暖分离与柔和皮肤高光",
        "lighting_default": "电影级柔光主灯与自然环境实用光",
    },
}

# 互斥画风/光影词对（任何单条提示词中同时命中两侧即构成画风矛盾）
_CONTRADICTION_PAIRS: List[Tuple[str, Tuple[str, ...], Tuple[str, ...]]] = [
    (
        "暗黑阴郁画风 vs 明亮治愈画风冲突",
        ("暗黑奇幻", "阴郁暗黑", "暗黑赛博"),
        ("明亮清澈", "鲜活治愈", "清新治愈", "温暖通透"),
    ),
    (
        "非真人动画声明 vs 真人实拍质感冲突",
        ("非真人摄影", "非真人照片", "3D 国漫", "3D CG", "赛璐璐动画"),
        ("电影实拍质感", "真人影视", "实拍高清"),
    ),
    (
        "高颜值细嫩肤质 vs 写实粗糙丑化冲突",
        ("通透柔光皮肤", "白嫩微暖次表面", "干净细腻", "绝非写实糙皮"),
        ("粗糙毛孔", "写实糙汉", "皮肤黝黑粗糙", "老人斑"),
    ),
    (
        "纯净无字禁令 vs 要求画面字幕冲突",
        ("严禁在画面中生成任何中英文字幕", "纯净无文字画面"),
        ("画面底部显示字幕", "大号醒目花字"),
    ),
]


def resolve_art_bible(
    style_key: str = "",
    genre: str = "",
    title: str = "",
    logline: str = "",
    explicit_aesthetic: str = "",
) -> Dict[str, Any]:
    """解析项目统一视觉与光影宪章（单一事实来源，保证 style_clause 零自相矛盾）。"""
    sk = str(style_key or "").strip().lower()
    exp = str(explicit_aesthetic or "").strip().lower()

    # 若显式指定了 aesthetic_preset，直接以它为主轴；否则兼容旧 style_key 推断
    if not exp and sk in ("anime_cyber", "anime_2d", "anime", "japanese_2d", "comic_2d"):
        exp = "anime_cinematic_2d"
    elif not exp and sk in ("east_asian_original", "realistic", "live_action", "cinematic_real"):
        exp = "live_action_drama"

    preset = aes_mod.resolve_aesthetic_preset(
        style_key=sk,
        genre=genre,
        title=title,
        logline=logline,
        explicit_aesthetic=exp,
    )
    akey = str(preset.get("key") or "guoman_handsome_3d")
    unified = _UNIFIED_STYLE_CLAUSES.get(akey) or _UNIFIED_STYLE_CLAUSES["guoman_handsome_3d"]

    # 仅在用户明确选了暗黑赛博二次元且未强制明亮治愈预设时，保留适度赛博悬疑语气但不引入明亮治愈冲突词
    style_clause = unified["style_clause"]
    if sk == "stylized_25d" and akey == "guoman_handsome_3d":
        style_clause = (
            "电影级 2.5D 半厚涂数字绘画质感，强烈冷暖光影氛围，高颜值原创虚构人物面孔，"
            "非真人摄影，绝无真实明星肖像特征"
        )

    return {
        "aesthetic_key": akey,
        "style_key": sk or ("east_asian_original" if akey == "live_action_drama" else "guoman_3d"),
        "label": str(preset.get("label") or akey),
        "style_clause": style_clause,
        "negative_prompt": str(preset.get("negative_appeal") or ""),
        "color_palette": unified["color_palette"],
        "lighting_default": unified["lighting_default"],
        "aesthetic_preset": preset,
    }


def detect_style_contradictions(prompt_text: str) -> List[str]:
    """确定性扫描提示词中的互相冲突画风/光影词条；返回冲突描述列表（空列表表示合规）。"""
    txt = str(prompt_text or "")
    if not txt:
        return []
    hits: List[str] = []
    for label, left_kws, right_kws in _CONTRADICTION_PAIRS:
        l_hit = next((k for k in left_kws if k in txt), None)
        r_hit = next((k for k in right_kws if k in txt), None)
        if l_hit and r_hit:
            hits.append("%s（同时出现「%s」与「%s」）" % (label, l_hit, r_hit))
    return hits


def sanitize_character_bible_once(
    bible: Optional[Dict[str, Any]],
    preset_key: str = "pixar_cute_3d",
    allow_scars: bool = False,
) -> Dict[str, Any]:
    """写入期一次性永久净化角色圣经中的无谓丑化特征（防后续场景/提示词反复复活）。"""
    out = copy.deepcopy(bible) if isinstance(bible, dict) else {}
    vis = out.get("visual")
    if not isinstance(vis, dict):
        vis = {}
        out["visual"] = vis
    for field in ("appearance", "costume"):
        raw = str(vis.get(field) or "").strip()
        if raw:
            vis[field] = aes_mod.sanitize_character_appeal(
                raw, preset_key=preset_key, allow_scars=allow_scars
            )
    vis["_appeal_sanitized"] = str(preset_key or "pixar_cute_3d")
    return out


def compile_slot_bound_prompt(
    text: str,
    char_slot_map: Optional[Dict[str, str]] = None,
    characters: Optional[List[str]] = None,
    character_bibles: Optional[Dict[str, Any]] = None,
    preset_key: str = "pixar_cute_3d",
) -> str:
    """紧凑槽位绑定 + 知名 IP 脱敏：
    - 知名 IP 专名 100% 替换为视觉描述（阻断 FaceDetectionSuspect）；
    - 原创角色若提供了 `char_slot_map`（如 `{"林小天": "图1人物A"}`），直接用短槽位词替换，
      彻底消除 70 字括号外貌在单条提示词中反复出现 3~5 次的膨胀问题。
    """
    return safety_mod.scrub_ip_names(
        text,
        characters=characters,
        character_bibles=character_bibles,
        compact_slots=char_slot_map,
        aesthetic_preset_key=preset_key,
    )
