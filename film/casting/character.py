"""角色卡与不变量（音色绑定 M3.7-F01 / 授权先于生成 M3.5-F02 / 商业角色圣经）。"""
from . import anchors

DEFAULT_EXPRESSIONS = ("冷峻克制", "震惊微愣", "压抑愤怒", "反击冷笑", "脆弱破防", "坚定凝视")

_VIEW_DIRECTIVES = {
    "front": "正面半身定妆照，直视镜头，五官清晰无遮挡，中性棚拍柔光，纯浅灰背景",
    "side": "90度正侧面轮廓定妆照，清晰展现鼻梁下颌线与发型结构，中性棚拍柔光，纯浅灰背景",
    "full_body": "正面全身站姿定妆照，完整展示身材比例、服装版型、配色与鞋履，中性棚拍柔光，纯浅灰背景",
    "sheet": "三视图角色设定图（正面/侧面/背面并排）+ 底部6格核心情绪表情特写，统一画风与配色，无乱码文字",
}


def build_character_bible(name, archetype="隐忍反击型主角", flaw_contrast="表面温和克制，实则掌控欲与执念极强",
                          obsession="查明真相并夺回失去的一切", speech_style="短句克制、带反问锋芒，不废话",
                          appearance="东亚面孔，轮廓利落，眼神有故事感，利落深色短发",
                          costume="剪裁利落的深炭灰长风衣配低饱和内搭，面料质感真实",
                          signature_prop="腕间磨损旧表或随身标志性小物件",
                          art_style="电影质感写实光影，皮肤纹理自然，肤色通透，禁止塑料网红脸",
                          expressions=None):
    """构建商业短剧级「角色圣经」：戏剧反差层 + 视觉锁定层 + 核心表情表。"""
    return {
        "name": name,
        "persona": {
            "archetype": archetype,
            "flaw_contrast": flaw_contrast,
            "obsession": obsession,
            "speech_style": speech_style,
        },
        "visual": {
            "appearance": appearance,
            "costume": costume,
            "signature_prop": signature_prop,
            "art_style": art_style,
        },
        "expressions": list(expressions) if expressions else list(DEFAULT_EXPRESSIONS),
    }


def compile_anchor_prompt(bible, view="front"):
    """编译定妆锚点提示词：身份外貌锁定置顶（M5 规则），防服装/背景稀释人物一致性。"""
    name = bible.get("name") or "主角"
    vis = bible.get("visual") or {}
    per = bible.get("persona") or {}
    view_desc = _VIEW_DIRECTIVES.get(view, _VIEW_DIRECTIVES["front"])
    parts = [
        "[角色身份锁定：%s]" % name,
        vis.get("appearance") or "轮廓清晰、极具辨识度的主角面孔",
        "气质与神态：%s（%s）" % (per.get("archetype") or "立体主角", per.get("flaw_contrast") or "外冷内热"),
        "服装锁定：%s" % (vis.get("costume") or "固定主色调服装"),
        "记忆道具：%s" % (vis.get("signature_prop") or "固定随身配饰"),
        "拍摄视角：%s" % view_desc,
        "画风约束：%s" % (vis.get("art_style") or "电影级写实光影，高一致性角色设定图"),
    ]
    return "，".join(parts)


def make_character(name, anchor_list, voice_key=None, uses_real_likeness=False,
                   consent=None, voice_capabilities=None, bible=None):
    ch = {
        "name": name,
        "anchors": anchor_list,
        "voice_key": voice_key,
        "uses_real_likeness": uses_real_likeness,
        "consent": consent,          # 数字替身/肖像授权记录（M3.5-F01）
        "voice_capabilities": voice_capabilities or [],
    }
    if bible is not None:
        ch["bible"] = bible
    return ch


def validate_character(ch):
    """角色卡不变量（fail-closed）。返回违规列表，空 = 合规。"""
    v = []
    if not ch.get("name"):
        v.append("缺角色名")
    v += anchors.validate_anchors(ch.get("anchors", []))
    if not ch.get("voice_key"):
        v.append("角色未绑定音色（M3.7-F01：未绑定即阻断出片）")
    if ch.get("uses_real_likeness") and not ch.get("consent"):
        v.append("使用真人形象但无授权记录（M3.5-F02：未授权不得生成）")
    return v
