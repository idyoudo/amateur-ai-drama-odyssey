#!/usr/bin/env python3
"""O4 角色多视角独立锚点包、机位动态路由与 B4 拼图门禁独立复测（纯 Python + Pillow/NumPy 离线可跑）。"""
import os
import sys
import tempfile

import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from film.casting import anchors as anc_mod
from film.qc import clip_qc

passed = 0
failed = 0


def check(name: str, cond: bool, detail: str = ""):
    global passed, failed
    if cond:
        passed += 1
    else:
        failed += 1
        print("FAIL:", name, detail)


def _save_clean_portrait(path: str, torso_rgb=(35, 50, 85)):
    """生成单人居中净版测试图（浅灰背景 + 人物头部与躯干服装色块 + 微纹理）。"""
    rng = np.random.RandomState(42)
    arr = np.full((320, 240, 3), 220, dtype=np.float32) + rng.normal(0, 2.0, (320, 240, 3))
    # 头部椭圆区
    yy, xx = np.ogrid[:320, :240]
    head = ((xx - 120) / 36.0) ** 2 + ((yy - 95) / 46.0) ** 2 <= 1.0
    arr[head] = np.array([210, 175, 150], dtype=np.float32)
    # 躯干服装区（y: 150..290, x: 65..175）
    arr[150:290, 65:175, :] = np.array(torso_rgb, dtype=np.float32) + rng.normal(0, 6.0, (140, 110, 3))
    Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).save(path)


def _save_3view_sheet(path: str):
    """负样本：未裁切的 3 格三视图拼图（含两条高对比纯白竖向分割线）。"""
    rng = np.random.RandomState(7)
    arr = rng.randint(40, 140, size=(320, 360, 3), dtype=np.uint8)
    arr[:, 118:123, :] = 255  # 1/3 竖缝
    arr[:, 238:243, :] = 255  # 2/3 竖缝
    Image.fromarray(arr).save(path)


def _save_2x2_grid(path: str):
    """负样本：未裁切的 2×2 四宫格拼图（含横竖纯黑分割线）。"""
    rng = np.random.RandomState(9)
    arr = rng.randint(80, 200, size=(320, 320, 3), dtype=np.uint8)
    arr[:, 158:163, :] = 0
    arr[158:163, :, :] = 0
    Image.fromarray(arr).save(path)


def main():
    full_pack = {
        "front_neutral": "/media/portrait/c1/front.png",
        "full_body": "/media/portrait/c1/full.png",
        "side_3q": "/media/portrait/c1/side.png",
        "back_ots": "/media/portrait/c1/back.png",
        "costumes": {
            "gala_red": {
                "front_neutral": "/media/portrait/c1/gala_front.png",
                "side_3q": "/media/portrait/c1/gala_side.png",
            }
        },
    }

    # 1. size × angle × is_ots_fg 全矩阵路由断言
    u, sl = anc_mod.select_character_anchor(full_pack, shot_size="WS", angle="平拍")
    check("route_ws_full_body", u.endswith("full.png") and sl == "full_body", (u, sl))

    u, sl = anc_mod.select_character_anchor(full_pack, shot_size="CU", angle="平拍")
    check("route_cu_front", u.endswith("front.png") and sl == "front_neutral", (u, sl))

    # 负样本 4 回归：CU + over_shoulder 绝不能误选 full_body，必须选 side_3q
    u, sl = anc_mod.select_character_anchor(full_pack, shot_size="CU", angle="over_shoulder")
    check("route_cu_ots_side_not_full", u.endswith("side.png") and sl == "side_3q", (u, sl))

    u, sl = anc_mod.select_character_anchor(full_pack, shot_size="MCU", angle="over_shoulder", is_ots_fg=True)
    check("route_ots_fg_back", u.endswith("back.png") and sl == "back_ots", (u, sl))

    # 服装版本化：换装后（gala_red）过肩/反打不回退第 1 集旧衣
    u, sl = anc_mod.select_character_anchor(full_pack, shot_size="MCU", angle="side", costume_state_id="gala_red")
    check("route_costume_side", u.endswith("gala_side.png") and sl == "gala_red:side_3q", (u, sl))

    u, sl = anc_mod.select_character_anchor(full_pack, shot_size="WS", angle="平拍", costume_state_id="gala_red")
    check("route_costume_no_regress_to_ep1", u.endswith("gala_front.png") and sl == "gala_red:front_neutral", (u, sl))

    # 2. 负样本 2：side_3q 与 back_ots 缺失时的确定性回退链
    partial_pack = {"front_neutral": "/media/portrait/c1/front.png"}
    u, sl = anc_mod.select_character_anchor(partial_pack, shot_size="MCU", angle="side")
    check("fallback_missing_side_to_front", u.endswith("front.png") and sl == "front_neutral", (u, sl))

    u, sl = anc_mod.select_character_anchor({}, shot_size="CU", fallback_portrait="/media/portrait/c1/fb.png")
    check("fallback_empty_pack_to_portrait", u.endswith("fb.png") and sl == "portrait_fallback", (u, sl))

    # 3. 懒按需视角推断
    sample_shots = [
        {"size": "WS", "characters": ["林舟"], "continuity": {"angle": "平拍"}},
        {"size": "MCU", "characters": ["林舟", "陈墨"], "continuity": {"angle": "过肩镜头", "ots_fg": "陈墨"}},
    ]
    check("infer_needed_linzhou", set(anc_mod.infer_needed_angles_for_shots("林舟", sample_shots)) == {"full_body", "side_3q"})
    check("infer_needed_chenmo", anc_mod.infer_needed_angles_for_shots("陈墨", sample_shots) == ["back_ots"])

    # 4. B4 多格拼图检测 & 躯干主色一致性（纯 Pillow/NumPy 离线）
    with tempfile.TemporaryDirectory() as td:
        p_front = os.path.join(td, "front.png")
        p_side_ok = os.path.join(td, "side_ok.png")
        p_full_drift = os.path.join(td, "full_drift.png")
        p_3view = os.path.join(td, "3view.png")
        p_2x2 = os.path.join(td, "2x2.png")

        _save_clean_portrait(p_front, torso_rgb=(35, 50, 85))
        _save_clean_portrait(p_side_ok, torso_rgb=(40, 54, 90))
        _save_clean_portrait(p_full_drift, torso_rgb=(220, 30, 35))  # 严重换衣漂移（深蓝变鲜红）
        _save_3view_sheet(p_3view)
        _save_2x2_grid(p_2x2)

        # 净版单人图必须通过 B4 检测
        qc_clean = clip_qc.check_is_multi_panel_sheet(p_front)
        check("b4_clean_single_passes", qc_clean["ok"] and not qc_clean["is_multi_panel"], str(qc_clean))

        # 负样本 1A：3 格三视图拼图必须拦截
        qc_3v = clip_qc.check_is_multi_panel_sheet(p_3view)
        check("b4_3view_sheet_blocked", (not qc_3v["ok"]) and qc_3v["is_multi_panel"], str(qc_3v))

        # 负样本 1B：2×2 四宫格拼图必须拦截
        qc_2x2 = clip_qc.check_is_multi_panel_sheet(p_2x2)
        check("b4_2x2_grid_blocked", (not qc_2x2["ok"]) and qc_2x2["is_multi_panel"], str(qc_2x2))

        # 躯干主色一致性：同衣通过，换衣漂移拦截（负样本 3）
        tc_ok = clip_qc.check_anchor_torso_color_consistency(p_side_ok, p_front)
        check("torso_color_same_pass", tc_ok["ok"] is True, str(tc_ok))

        tc_bad = clip_qc.check_anchor_torso_color_consistency(p_full_drift, p_front)
        check("torso_color_drift_blocked", tc_bad["ok"] is False, str(tc_bad))

    print("verify_anchors: %d passed, %d failed" % (passed, failed))
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
