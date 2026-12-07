"""M4 分镜表生成（实现层）：从 Step Outline 的场次派生叙事驱动镜头表（M5 契约字段 + 资产槽位）。

每个场次派生 1–3 个镜头，按「建立空间/钩子 → 冲突推进 → 反应/悬念特写」编排景别与运镜（封闭枚举内确定性取值），
自动挂载 `@角色` 参考槽位与 `lipsync_needed` 省钱标记（仅近景正脸对白才需口型）。
依据：PRD/M4（分镜表字段）、PRD/M5（镜头语言枚举）、开源最佳实践（资产槽位 + 导演藏拙法）。
"""
from film import enums

# 按镜头在场内的戏剧位置分配景别/角度/运镜，避免机械循环导致的视觉平淡
_DRAMATIC_ROLES = (
    ("WS", "eye_level", "移", 3, "开场建立空间与氛围，第一时间交代冲突现场"),
    ("MCU", "over_shoulder", "推", 4, "核心动作与正反打博弈，推进目标与阻力"),
    ("CU", "low", "固定", 3, "情绪反应与微表情特写，定格反转或悬念钩子"),
)
_SIZE_CYCLE = ("WS", "MS", "MCU", "CU", "MLS", "LS")
_ANGLE_CYCLE = ("eye_level", "low", "high", "over_shoulder")
_MOVE_CYCLE = ("固定", "推", "摇", "跟", "移")
_DUR_CYCLE = (3, 4, 5, 2)


def _scene_action_text(sc, slot_idx):
    """按场内镜头位置抽取对应戏剧动作，确保每镜画面有明确叙事任务。"""
    event = (sc.get("event") or "").strip()
    goal = (sc.get("goal") or "").strip()
    conflict = (sc.get("conflict") or "").strip()
    result = (sc.get("result") or "").strip()
    if slot_idx == 0:
        return "事件：%s；目标：%s" % (event or "开场入戏", goal or "建立核心诉求")
    if slot_idx == 1:
        return "冲突升级：%s" % (conflict or event or "正面对峙")
    return "结果与钩子：%s" % (result or conflict or "情绪反转")


def make_shotlist(outline, characters=None, character_bibles=None, art_style="", aspect="9:16"):
    """由场次列表派生叙事驱动镜头表。返回 [shot dict, ...]（未落库）。"""
    characters = characters or ["主角"]
    bibles = character_bibles or {}
    shots = []
    no = 0
    for sc in outline["scenes"]:
        n = 1 + (sc["number"] % 3)  # 1–3 镜/场（确定性，兼容契约复测）
        for j in range(n):
            no += 1
            if n == 1:
                size = _SIZE_CYCLE[(sc["number"] + j) % len(_SIZE_CYCLE)]
                angle = _ANGLE_CYCLE[(sc["number"] * 2 + j) % len(_ANGLE_CYCLE)]
                move = _MOVE_CYCLE[(sc["number"] + j * 2) % len(_MOVE_CYCLE)]
                dur = _DUR_CYCLE[(sc["number"] + j) % len(_DUR_CYCLE)]
                beat_note = "单镜交代场次核心冲突与转折"
            else:
                role_idx = min(j, len(_DRAMATIC_ROLES) - 1)
                size, angle, move, dur, beat_note = _DRAMATIC_ROLES[role_idx]
            scene_chars = sc.get("characters") if isinstance(sc.get("characters"), list) and sc.get("characters") else characters
            char = scene_chars[(sc["number"] + j) % len(scene_chars)] if scene_chars else ""
            ref_slots = ["@%s" % char] if char else []
            bib = bibles.get(char) or {}
            vis = bib.get("visual") or {}
            anchor_desc = vis.get("appearance") or ""
            costume_desc = vis.get("costume") or ""
            action_text = _scene_action_text(sc, j)
            prompt_parts = []
            if ref_slots:
                prompt_parts.append("参考槽位：%s" % " ".join(ref_slots))
            if anchor_desc:
                prompt_parts.append("角色锁定：%s%s" % (anchor_desc, ("，" + costume_desc) if costume_desc else ""))
            prompt_parts.append("%s, %s, %s" % (size, angle, move))
            prompt_parts.append("%s镜头（%s）" % ("人物" if char else "空镜", beat_note))
            prompt_parts.append(action_text)
            if aspect:
                prompt_parts.append("构图：%s 安全框" % aspect)
            if art_style:
                prompt_parts.append("画风：%s" % art_style)
            prompt = "，".join(prompt_parts)
            # 连续性字段（剧本监督标准 E-57）：屏幕运动方向 / 视线 / 时间 / 参考槽位 / 口型省钱策略
            entry = "left" if (sc["number"] + j) % 2 == 0 else "right"
            exit_side = "right" if entry == "left" else "left"  # 左入右出
            dialogue = (sc.get("dialogue_sample") or "") if (j == 1 or n == 1) else ""
            lipsync_needed = bool(dialogue) and size in ("MCU", "CU") and angle != "over_shoulder"
            shots.append({
                "shot_no": no, "scene_no": sc["number"],
                "size": size, "angle": angle, "move": move,
                "duration": dur, "characters": [char] if char else [],
                "dialogue": dialogue, "prompt": prompt, "status": "待生成",
                "continuity": {"entry_side": entry, "exit_side": exit_side,
                               "eyeline": "right" if entry == "left" else "left",
                               "day_night": "day" if sc["number"] % 4 else "night",
                               "weather": "晴",
                               "ref_slots": ref_slots,
                               "lipsync_needed": lipsync_needed},
            })
    return shots


def validate_shot(shot):
    """镜头契约校验（fail-closed）：景别/角度/主运镜必须在封闭枚举内。"""
    v = []
    if shot.get("size") not in enums.SHOT_SIZES:
        v.append("景别非法：%r" % shot.get("size"))
    if shot.get("angle") not in enums.ANGLES:
        v.append("角度非法：%r" % shot.get("angle"))
    if shot.get("move") not in enums.MOVES:
        v.append("主运镜非法：%r" % shot.get("move"))
    if not shot.get("duration") or shot["duration"] <= 0:
        v.append("时长非正")
    return v
