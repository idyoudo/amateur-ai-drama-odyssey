"""角色卡与不变量（音色绑定 M3.7-F01 / 授权先于生成 M3.5-F02 / 商业角色圣经）。"""
from . import anchors

DEFAULT_EXPRESSIONS = ("冷峻克制", "震惊微愣", "压抑愤怒", "反击冷笑", "脆弱破防", "坚定凝视")

_VIEW_DIRECTIVES = {
    "front": "正面半身定妆照，直视镜头，五官清晰无遮挡，中性棚拍柔光，纯浅灰背景",
    "side": "90度正侧面轮廓定妆照，清晰展现鼻梁下颌线与发型结构，中性棚拍柔光，纯浅灰背景",
    "full_body": "正面全身站姿定妆照，完整展示身材比例、服装版型、配色与鞋履，中性棚拍柔光，纯浅灰背景",
    "sheet": "三视图角色设定图（正面/侧面/背面并排）+ 底部6格核心情绪表情特写，统一画风与配色，无乱码文字",
}


# 差异化默认外观与服装池（防角色圣经缺失时多名角色撞成同一套米色卫衣双胞胎）
_DISTINCT_COSTUME_SLOTS = (
    ("深炭灰夹克配白色内搭，深色长裤", "腕间旧表"),
    ("藏青色工装衬衫配卡其裤，肩背帆布包", "挂绳钥匙扣"),
    ("暖砖红针织开衫配深色长裤", "银色细耳钉"),
    ("军绿色户外马甲配浅灰短袖与深褐休闲裤", "折扇或帽子"),
    ("浅天蓝纯棉短袖配深蓝牛仔裤", "布艺随身袋"),
    ("燕麦色立领外套配黑色长裤", "金属框眼镜"),
)


def infer_character_traits(name, context_text="", slot_index=0):
    """基于角色称谓与原著/梗概语境自动推断年龄、性别与差异化衣着，根治全员回落同一青年模板撞脸。"""
    import re as _re
    nm = str(name or "").strip()
    ctx = str(context_text or "")
    # 仅截取角色名所在同一句且紧邻 ±14 字的语境，避免把前句其他角色的年龄（如「八岁的林小天……张叔」）误归到本角色
    near = ""
    if nm and ctx:
        for seg in _re.split(r"[。！？\n]+", ctx):
            if nm not in seg:
                continue
            for m in _re.finditer(_re.escape(nm), seg):
                s0 = max(0, m.start() - 12)
                s1 = min(len(seg), m.end() + 14)
                near += " " + seg[s0:s1]
    probe = nm + " " + near

    is_uncle_name = any(k in nm for k in ("叔", "伯", "爷", "爹", "爸", "老", "长老", "教授", "院长", "老板", "总裁"))
    is_female_name = any(k in nm for k in ("姐", "妹", "姨", "妈", "奶", "姑", "婆", "婶"))

    # 1) 儿童 / 少年识别（绝不把称谓明确为叔/伯/爷/妈/姐的长辈误判为儿童）
    m_age = _re.search(r"([一二三四五六七八九十\d]{1,2})\s*岁", probe)
    cn_num = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
    age_val = None
    if m_age:
        raw_a = m_age.group(1)
        if raw_a.isdigit():
            age_val = int(raw_a)
        elif raw_a in cn_num:
            age_val = cn_num[raw_a]
    is_child = (not is_uncle_name and not is_female_name) and (
        (age_val is not None and age_val <= 13)
        or any(k in probe for k in ("男孩", "男童", "女孩", "女童", "小家伙", "小学生", "童声"))
    )
    is_female = is_female_name or any(
        k in near for k in ("少女", "女孩", "女童", "年轻女子", "女性", "长发飘飘")
    )
    is_uncle = (not is_child and not is_female) and (
        is_uncle_name
        or any(k in near for k in ("大叔", "中年", "胡须", "魁梧", "长者", "老头"))
    )

    if is_child:
        age_str = "%d岁" % age_val if age_val else "8岁"
        if is_female:
            return {
                "archetype": "%s灵动小女孩" % age_str,
                "appearance": "%s可爱东亚小女孩，扎双马尾，圆润稚嫩脸庞，灵动大眼睛，身材娇小" % age_str,
                "costume": "浅鹅黄纯棉连衣裙配白色凉鞋",
                "signature_prop": "彩色发卡或小布包",
                "voice_key": "longanlingxin",
            }
        return {
            "archetype": "%s活泼小男孩" % age_str,
            "appearance": "%s可爱东亚小男孩，圆润稚嫩娃娃脸，浓眉大眼，利落短发，明显孩童身高比例" % age_str,
            "costume": "浅天蓝纯棉无袖背心配卡其色短裤和凉鞋",
            "signature_prop": "细长竹竿或童年小物件",
            "voice_key": "longjielidou",
        }
    if is_uncle:
        return {
            "archetype": "豪爽热情中年大叔",
            "appearance": "45岁成熟东亚中年男子，宽阔肩背，略带胡茬与笑纹，古铜健康肤色，戴深色眼镜或渔夫帽",
            "costume": "军绿色多口袋户外钓鱼马甲配深灰长袖与深卡其工装裤",
            "signature_prop": "遮阳渔夫帽与专业装备",
            "voice_key": "longlaotie",
        }
    if is_female:
        cos, prop = _DISTINCT_COSTUME_SLOTS[(slot_index + 2) % len(_DISTINCT_COSTUME_SLOTS)]
        return {
            "archetype": "灵动干练女性角色",
            "appearance": "26岁东亚女性，清秀立体五官，及肩顺滑深色长发，眼神清澈坚定",
            "costume": cos,
            "signature_prop": prop,
            "voice_key": "longanlingxin",
        }
    cos, prop = _DISTINCT_COSTUME_SLOTS[slot_index % len(_DISTINCT_COSTUME_SLOTS)]
    return {
        "archetype": "鲜明核心角色",
        "appearance": "28岁原创东亚男子，轮廓清晰利落，自然短发，辨识度高（槽位%d）" % (slot_index + 1),
        "costume": cos,
        "signature_prop": prop,
        "voice_key": "longanlufeng" if slot_index % 2 == 0 else "longshuo",
    }


def build_character_bible(name, archetype=None, flaw_contrast="表面温和克制，实则执念清晰",
                          obsession="完成本集核心目标", speech_style="自然口语短句、情绪鲜明",
                          appearance=None, costume=None, signature_prop=None,
                          art_style="电影级统一质感，皮肤纹理自然，角色辨识度高",
                          expressions=None, context_text="", slot_index=0):
    """构建商业短剧级「角色圣经」：缺失外貌/服装时按称谓与原著语境自动差异化推断，绝不撞双胞胎。"""
    inferred = infer_character_traits(name, context_text=context_text, slot_index=slot_index)
    return {
        "name": name,
        "persona": {
            "archetype": archetype or inferred["archetype"],
            "flaw_contrast": flaw_contrast,
            "obsession": obsession,
            "speech_style": speech_style,
        },
        "visual": {
            "appearance": appearance or inferred["appearance"],
            "costume": costume or inferred["costume"],
            "signature_prop": signature_prop or inferred["signature_prop"],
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
        vis.get("appearance") or "原创东亚面孔，五官端正清晰",
        "气质与神态：%s（%s）" % (per.get("archetype") or "核心角色", per.get("flaw_contrast") or "外冷内热"),
        "服装锁定：%s" % (vis.get("costume") or "简洁日常素色服饰"),
        "记忆道具：%s" % (vis.get("signature_prop") or "随身常备物件"),
        "拍摄视角：%s" % view_desc,
        "画风约束：%s" % (vis.get("art_style") or "电影级统一光影，高一致性角色设定图"),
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
