"""V2.0 核心道具与活体生物资产库（Hero Prop & Living Creature Bible）。

第一性原理：
- 商业顶流漫剧采用「三位一体资产锁」：角色库 + 场景库 + 核心道具/生物库（PROP_01..）；
- 此前 AADO 只有人/景锚点、没有核心生物/道具锚点，导致《柳树下的大鱼》中大鲤鱼跨镜忽大忽小、
  从金红锦鲤变成灰白死鱼；
- 本模块自动从剧本/梗概提取高频关键生物与道具，锁定外观、花色、相对人物的尺寸比例与活体动势规范，
  并在分镜关键帧与视频生成阶段自动挂载为参考图，对强动势镜自动编译首尾双关键帧提示词。
"""
import re
from typing import Any, Dict, List, Optional, Sequence

from film import aesthetic as aesthetic_mod

# 通用关键生物/核心道具自动识别规则（完全可扩展，不限单一题材）
_CREATURE_TEMPLATES = [
    {
        "triggers": ("大鲤鱼", "金红大鲤鱼", "锦鲤", "大鱼", "红鲤鱼", "野生大鲤鱼"),
        "name": "七八斤金红大鲤鱼",
        "category": "living_creature",
        "aliases": ["大鱼", "大鲤鱼", "鲤鱼", "金红大鲤鱼", "野生大鲤鱼", "锦鲤", "鱼", "怪兽"],
        "scale_anchor": "肥硕饱满、体长约55厘米（宽度大于八岁男孩整个胸膛，重约七八斤），全剧严格锁定此硕大体型比例，严禁忽大忽小缩成巴掌小鱼",
        "visual_anchor": "鲜活耀眼的金红橙金色大鲤鱼，鳞片饱满泛晶莹湿润阳光水光，飘逸鲜红宽大尾鳍与背鳍有力舒展，灵动清亮大眼睛充满生气，严禁变成灰白死鱼或塑料玩具鱼",
        "kinetic_cue": "活蹦乱跳鲜活挣扎：鱼身大幅S形弓起剧烈扭动，鲜红尾鳍猛力拍打甩出漫天晶莹水花与飞溅水珠，满屏湿润动态张力，严禁僵直平躺像死鱼",
    },
    {
        "triggers": ("橘猫", "小奶猫", "灵猫", "黑猫", "白猫"),
        "name": "主角灵动小猫",
        "category": "living_creature",
        "aliases": ["小猫", "橘猫", "奶猫", "黑猫", "白猫", "猫咪", "猫"],
        "scale_anchor": "体长约35厘米的圆润毛茸萌猫，跨镜严格保持体型与毛色花纹一致",
        "visual_anchor": "皮克斯3D质感毛发蓬松柔顺、圆溜溜琥珀大眼带高光、表情灵动可爱",
        "kinetic_cue": "耳朵抖动、尾巴欢快高翘摇摆、跃动扑腾极具生命活力，严禁僵硬木偶姿态",
    },
    {
        "triggers": ("小狗", "金毛", "柴犬", "灵犬", "土狗", "大黄狗"),
        "name": "主角萌犬伙伴",
        "category": "living_creature",
        "aliases": ["小狗", "金毛", "柴犬", "大黄狗", "狗", "狗狗"],
        "scale_anchor": "体型与毛色跨镜严格锁定一致，严禁忽大忽小",
        "visual_anchor": "3D电影级蓬松柔亮毛发、水汪汪灵动大眼、活泼吐舌讨喜萌感",
        "kinetic_cue": "欢快甩尾跳跃、耳朵随奔跑弹动，充满活力动态",
    },
    {
        "triggers": ("神龙", "小金龙", "灵狐", "九尾狐", "神兽", "灵兽", "凤凰"),
        "name": "核心奇幻灵兽",
        "category": "living_creature",
        "aliases": ["神龙", "金龙", "灵狐", "神兽", "灵兽", "凤凰"],
        "scale_anchor": "全剧严格锁定灵兽体型、主色系与纹饰特征一致",
        "visual_anchor": "顶级国漫3D灵动奇幻神兽，通透灵光鳞羽与清澈灵动眼眸",
        "kinetic_cue": "流光环绕、身姿舒展腾跃，富有动量与空气流动感",
    },
]

_HERO_PROP_TEMPLATES = [
    {
        "triggers": ("古玉", "玉佩", "龙纹玉", "传家玉"),
        "name": "核心传家古玉佩",
        "category": "hero_prop",
        "aliases": ["古玉", "玉佩", "玉坠", "传家玉"],
        "scale_anchor": "掌心大小温润翠绿雕花古玉佩配红绳，跨镜严格保持纹饰与尺寸不变",
        "visual_anchor": "晶莹通透翡翠质感古玉佩，细腻浮雕云纹在光下泛柔和温润光晕",
        "kinetic_cue": "随动作轻晃折射细腻清光",
    },
    {
        "triggers": ("长剑", "神剑", "断剑", "古剑"),
        "name": "核心佩剑",
        "category": "hero_prop",
        "aliases": ["长剑", "神剑", "断剑", "古剑", "剑"],
        "scale_anchor": "标准长剑比例，剑格纹饰与剑鞘配色跨镜严格一致",
        "visual_anchor": "精工锻造金属拉丝剑身带微妙寒光，精致护手纹饰",
        "kinetic_cue": "挥剑带出锐利速度残影与金属反光",
    },
]

_KINETIC_ACTION_KWS = (
    "跃出", "跳出", "破水", "挣扎", "扭动", "甩尾", "扑腾", "水花", "飞溅",
    "拽", "猛拉", "弯成", "大弯", "弓形", "扑向", "冲向", "飞奔", "翻滚",
    "打斗", "挥剑", "放生", "摆尾", "游走", "拍打", "活蹦乱跳", "怪兽",
)


def extract_hero_props(
    title: str = "",
    logline: str = "",
    novel_text: str = "",
    scenes: Optional[Sequence[Dict[str, Any]]] = None,
    max_props: int = 2,
) -> List[Dict[str, Any]]:
    """从项目标题/梗概/剧本自动提取全剧核心生物与关键道具（PROP_01..），锁定跨镜外观与尺寸比例。"""
    chunks = [str(title or ""), str(logline or ""), str(novel_text or "")[:2500]]
    for sc in (scenes or []):
        if isinstance(sc, dict):
            chunks.append(str(sc.get("event") or ""))
            chunks.append(str(sc.get("conflict") or ""))
            chunks.append(str(sc.get("result") or ""))
            for dl in (sc.get("dialogue") or []):
                chunks.append(str(dl.get("line") if isinstance(dl, dict) else dl))
    full_txt = " ".join(chunks)

    found: List[Dict[str, Any]] = []
    seen_names = set()
    for tpl in list(_CREATURE_TEMPLATES) + list(_HERO_PROP_TEMPLATES):
        if any(t in full_txt for t in tpl["triggers"]):
            if tpl["name"] in seen_names:
                continue
            seen_names.add(tpl["name"])
            pid = "PROP_%02d" % (len(found) + 1)
            found.append({
                "prop_id": pid,
                "name": tpl["name"],
                "category": tpl["category"],
                "aliases": list(tpl["aliases"]),
                "scale_anchor": tpl["scale_anchor"],
                "visual_anchor": tpl["visual_anchor"],
                "kinetic_cue": tpl["kinetic_cue"],
                "image_key": "",
            })
            if len(found) >= max_props:
                break
    return found


def match_shot_props(
    shot_text: str,
    props_list: Optional[Sequence[Dict[str, Any]]],
) -> List[Dict[str, Any]]:
    """根据单镜提示词/台词/动作匹配需要强制挂载的核心生物/道具资产。"""
    txt = str(shot_text or "")
    if not txt or not props_list:
        return []
    matched: List[Dict[str, Any]] = []
    for prop in props_list:
        if not isinstance(prop, dict):
            continue
        aliases = [str(a) for a in (prop.get("aliases") or []) if str(a).strip()]
        name = str(prop.get("name") or "").strip()
        if (name and name in txt) or any(al in txt for al in aliases):
            matched.append(prop)
    return matched


def is_kinetic_action_shot(
    prompt: str = "",
    dialogue: str = "",
    physical_beat: str = "",
    matched_props: Optional[Sequence[Dict[str, Any]]] = None,
) -> bool:
    """判断本镜是否属于强动势/活体生物爆发镜头（需要活体物理指令与首尾双关键帧）。"""
    probe = " ".join([str(prompt or ""), str(dialogue or ""), str(physical_beat or "")])
    if any(k in probe for k in _KINETIC_ACTION_KWS):
        return True
    for p in (matched_props or []):
        if isinstance(p, dict) and p.get("category") == "living_creature":
            return True
    return False


def compile_prop_anchor_prompt(
    prop_spec: Dict[str, Any],
    aesthetic_preset: Optional[Dict[str, Any]] = None,
    aspect_hint: str = "9:16 竖构图",
) -> str:
    """编译核心生物/道具纯底高精资产参考图提示词（PROP_01）。"""
    ps = aesthetic_preset or aesthetic_mod.AESTHETIC_PRESETS["pixar_cute_3d"]
    is_living = prop_spec.get("category") == "living_creature"
    pose_txt = (
        "鲜活灵动微弓身动态姿态，充满生命张力与晶莹水光质感，绝非僵硬死物"
        if is_living else
        "正面微侧立体展示细节质感，完整居中无裁切"
    )
    parts = [
        ps["prop_directive"],
        "单一主体纯色浅暖白影棚背景设定图，无人物、无分格、无文字水印",
        "核心主体：%s" % str(prop_spec.get("name") or ""),
        str(prop_spec.get("visual_anchor") or ""),
        "体型比例设定：%s" % str(prop_spec.get("scale_anchor") or ""),
        pose_txt,
        aspect_hint,
    ]
    return "，".join(x for x in parts if x)


def compile_kinetic_end_frame_prompt(
    start_prompt: str,
    matched_props: Optional[Sequence[Dict[str, Any]]] = None,
) -> str:
    """为强动势动作镜编译「大位移尾帧（last_frame）」提示词，物理强制活鱼甩尾/水花炸裂/动作推进。"""
    kinetic_bits = []
    for p in (matched_props or []):
        if isinstance(p, dict) and p.get("kinetic_cue"):
            kinetic_bits.append(str(p["kinetic_cue"])[:70])
    extra = "；".join(kinetic_bits) or "主体姿态产生大幅物理位移与动态张力，水花/衣角/光影剧烈飞扬"
    base = re.sub(r"【多图参考强锁定：[^】]*】", "", str(start_prompt or "")).strip()[:160]
    return (
        "【首尾帧动作推进尾帧】严格继承图1的场景光影、角色造型与核心生物花色尺寸完全不变，"
        "但时间为2.5秒后的动态高潮瞬间：%s。%s。画面充满晶莹飞溅水花与速度张力，绝不静止僵硬，纯净无文字。"
    ) % (extra, base)
