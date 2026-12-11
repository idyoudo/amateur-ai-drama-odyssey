"""锚点图集与多视角独立锚点动态路由（M3.2-F03 + O4 / M3-T10）。

遵循五角色选举决议（去切片单图懒派生 + 服装状态版本化 + 严守 B4 红线）：
1. 保留 M3.2-F03 锚点图集契约（make_anchor / validate_anchors，每角色 3–8 张、覆盖 ≥3 视角）；
2. 严禁 2×2 / 三视图拼图直灌或切图，所有衍生视角（full_body / side_3q / back_ots）均以过审
   front_neutral 为母图按需独立单图派生，保留原生全分辨率与单图独立重试隔离；
3. 支持按 (character_id, costume_state_id) 槽位版本化，换装/战损后优先使用同服装槽位，
   绝不静默回退第 1 集旧衣造成反打穿帮；
4. 纯函数确定性路由，按 (shot_size, angle, is_ots_fg, costume_state_id) 严格仅返回 1 张最匹配净图。
"""
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from . import enums

ANCHOR_VIEWS: Tuple[str, ...] = ("front_neutral", "full_body", "side_3q", "back_ots")


def make_anchor(view, image_key):
    return {"view": view, "image_key": image_key}


def validate_anchors(anchors):
    """锚点图集不变量（fail-closed）。返回违规列表，空 = 合规。"""
    v = []
    if len(anchors) < 3:
        v.append("锚点 <3 张（当前 %d）" % len(anchors))
    if len(anchors) > 8:
        v.append("锚点 >8 张（当前 %d）" % len(anchors))
    views = {a.get("view") for a in anchors}
    if len(views) < 3:
        v.append("锚点覆盖视角 <3（当前 %d）" % len(views))
    for a in anchors:
        if a.get("view") not in enums.ANCHOR_VIEWS:
            v.append("非法视角：%r" % (a.get("view"),))
    return v

_WIDE_SIZES = frozenset(("WS", "LS", "MLS", "MS"))
_BACK_ANGLE_KEYS = ("back", "rear", "ots_fg", "behind", "背影", "后背", "过肩前景", "背对")
_SIDE_ANGLE_KEYS = ("side", "profile", "three_quarter", "3/4", "ots", "over_shoulder", "过肩", "侧脸", "侧拍", "斜侧")


def normalize_anchor_view(view: str) -> str:
    v = str(view or "front_neutral").strip().lower()
    if v in ("clean", "front", "front_neutral", "neutral"):
        return "front_neutral"
    if v in ("full", "full_body", "body"):
        return "full_body"
    if v in ("side", "side_3q", "three_quarter", "3q", "profile"):
        return "side_3q"
    if v in ("back", "back_ots", "rear", "ots_fg"):
        return "back_ots"
    return v


def _pick_first_valid(
    pack: Dict[str, Any],
    order: Sequence[str],
    url_validator: Optional[Callable[[str], bool]] = None,
) -> Tuple[str, str]:
    for slot in order:
        u = str(pack.get(slot) or "").strip()
        if not u:
            continue
        if url_validator is None or bool(url_validator(u)):
            return u, slot
    return "", ""


def select_character_anchor(
    anchor_pack: Optional[Dict[str, Any]],
    *,
    shot_size: str = "MCU",
    angle: str = "",
    is_ots_fg: bool = False,
    costume_state_id: str = "",
    fallback_portrait: str = "",
    url_validator: Optional[Callable[[str], bool]] = None,
) -> Tuple[str, str]:
    """按 (景别, 机位角度, 是否过肩前景, 服装槽位) 确定性选择唯一单张角色参考图。

    返回: (selected_url, selected_slot_name)
    """
    pack = anchor_pack if isinstance(anchor_pack, dict) else {}
    sz = str(shot_size or "MCU").strip().upper()
    ang = str(angle or "").strip().lower()
    cid = str(costume_state_id or "").strip()

    is_back = bool(is_ots_fg) or any(k in ang for k in _BACK_ANGLE_KEYS)
    is_side = (not is_back) and any(k in ang for k in _SIDE_ANGLE_KEYS)

    if is_back:
        pref_order: Tuple[str, ...] = ("back_ots", "side_3q", "front_neutral", "full_body")
    elif is_side:
        pref_order = ("side_3q", "front_neutral", "full_body", "back_ots")
    elif sz in _WIDE_SIZES:
        pref_order = ("full_body", "front_neutral", "side_3q", "back_ots")
    else:
        pref_order = ("front_neutral", "side_3q", "full_body", "back_ots")

    # 服装状态版本化：若指定了非默认 costume_state_id 且存在对应槽位，优先在同一服装槽内路由，防穿回第 1 集旧衣
    if cid:
        costumes = pack.get("costumes") or {}
        if isinstance(costumes, dict) and isinstance(costumes.get(cid), dict):
            u, slot = _pick_first_valid(costumes[cid], pref_order, url_validator=url_validator)
            if u:
                return u, "%s:%s" % (cid, slot)

    u, slot = _pick_first_valid(pack, pref_order, url_validator=url_validator)
    if u:
        return u, slot

    fb = str(fallback_portrait or "").strip()
    if fb and (url_validator is None or bool(url_validator(fb))):
        return fb, "portrait_fallback"
    return "", ""


def infer_needed_angles_for_shots(char_name: str, shots: Sequence[Dict[str, Any]]) -> List[str]:
    """扫描分镜列表，按需懒判定该角色实际需要哪些衍生视角（减少无效定妆费）。"""
    cn = str(char_name or "").strip()
    if not cn:
        return []
    needed: List[str] = []
    seen = set()

    def _add(v: str):
        if v not in seen:
            seen.add(v)
            needed.append(v)

    for sh in (shots or []):
        chars = [str(x).strip() for x in (sh.get("characters") or []) if str(x).strip()]
        cont = sh.get("continuity") or {}
        ots_fg = str(cont.get("ots_fg") or "").strip()
        if cn not in chars and cn != ots_fg:
            continue
        sz = str(sh.get("size") or "MCU").strip().upper()
        ang = str(cont.get("angle") or sh.get("angle") or "").strip().lower()
        if cn == ots_fg or any(k in ang for k in _BACK_ANGLE_KEYS):
            _add("back_ots")
        elif any(k in ang for k in _SIDE_ANGLE_KEYS):
            _add("side_3q")
        if sz in _WIDE_SIZES:
            _add("full_body")
    return needed


def build_derived_angle_prompt(
    char_name: str,
    view: str,
    bible: Optional[Dict[str, Any]] = None,
    *,
    style_clause: str = "",
    aspect_hint: str = "9:16 竖构图",
    costume_desc: str = "",
) -> str:
    """为独立单图衍生视角（side_3q / back_ots）编译纯净单帧提示词（严禁拼图/多格/文字）。"""
    v = normalize_anchor_view(view)
    bib = bible if isinstance(bible, dict) else {}
    vis = bib.get("visual") if isinstance(bib.get("visual"), dict) else {}
    app = str(vis.get("appearance") or "").strip()[:80]
    cos = str(costume_desc or vis.get("costume") or "").strip()[:80]
    parts: List[str] = []
    if style_clause:
        parts.append(str(style_clause).strip().rstrip("。，"))
    if v == "side_3q":
        parts.append(
            "严格继承图1角色同一张脸、发型与服装细节，生成单人 3/4 侧脸半身定妆净图（%s），视线自然看向画面一侧，柔和中性平光、纯浅灰单一背景"
            % aspect_hint
        )
    elif v == "back_ots":
        parts.append(
            "严格继承图1角色的发型、发色、耳廓轮廓、肩颈比例与后背衣领服装细节，生成单人背面微侧 3/4 过肩视角定妆净图（%s），人物背对镜头不回望，柔和中性平光、纯浅灰单一背景"
            % aspect_hint
        )
    else:
        parts.append("严格继承图1角色外貌与服装，单人正面中性表情净图（%s），纯浅灰背景" % aspect_hint)
    if app:
        parts.append("外貌特征：%s" % app)
    if cos:
        parts.append("服装保持一致：%s" % cos)
    parts.append("单一完整画面仅含1名角色，严禁分屏、三视图拼图、边框或文字标签")
    return "，".join(parts) + "。"
