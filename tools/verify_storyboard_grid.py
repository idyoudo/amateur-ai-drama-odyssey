#!/usr/bin/env python3
"""O1 4K 2×2 宫格寻缝切片 + 尾帧拉普拉斯精选 + 上游无对白 Multi-Beat 合镜独立复测（纯 Pillow/NumPy 离线）。"""
import os
import sys
import tempfile

import numpy as np
from PIL import Image, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from film import director_storyboard as dsb
from film import storyboard_grid as sg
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


def _make_textured_panel(w: int, h: int, seed: int) -> np.ndarray:
    """生成带真实梯度与纹理的模拟电影帧（通过 Tier-1 清晰度与方差检查）。"""
    rng = np.random.RandomState(seed)
    yy = np.linspace(40, 190, h, dtype=np.float32)[:, None]
    xx = np.linspace(30, 170, w, dtype=np.float32)[None, :]
    r = (yy * 0.7 + xx * 0.3) % 210 + 20
    g = (yy * 0.4 + xx * 0.6) % 190 + 25
    b = (yy * 0.2 + xx * 0.8) % 200 + 20
    arr = np.stack([r, g, b], axis=-1) + rng.normal(0, 14.0, (h, w, 3))
    # 画明显前景几何轮廓保证清晰度
    arr[h // 4:h // 2, w // 4:w // 2, :] = np.array([195, 145, 115], dtype=np.float32) + rng.normal(0, 8.0, (h // 2 - h // 4, w // 2 - w // 4, 3))
    return np.clip(arr, 15, 235).astype(np.uint8)


def _assemble_2x2(w: int, h: int, split_x_frac=0.5, split_y_frac=0.5, gutter_px=8, gutter_val=255, bad_panel_idx=None) -> np.ndarray:
    canvas = np.full((h, w, 3), gutter_val, dtype=np.uint8)
    vx = int(round(w * split_x_frac))
    hy = int(round(h * split_y_frac))
    hg = gutter_px // 2
    rects = [
        (0, 0, vx - hg, hy - hg),
        (vx + hg, 0, w, hy - hg),
        (0, hy + hg, vx - hg, h),
        (vx + hg, hy + hg, w, h),
    ]
    for idx, (x0, y0, x1, y1) in enumerate(rects):
        pw, ph = x1 - x0, y1 - y0
        if bad_panel_idx == idx:
            canvas[y0:y1, x0:x1, :] = 0  # 纯黑坏格
        else:
            canvas[y0:y1, x0:x1, :] = _make_textured_panel(pw, ph, seed=100 + idx)
    return canvas


def main():
    # ---------- A. O1 白名单与 4K 硬门槛 ----------
    shots = [
        {"shot_no": 1, "scene_no": 1, "size": "MCU", "characters": ["林舟"], "continuity": {}},  # 禁 shot 1
        {"shot_no": 2, "scene_no": 1, "size": "MCU", "characters": ["林舟"], "continuity": {}},  # 禁 shot 2
        {"shot_no": 3, "scene_no": 1, "size": "MS", "characters": ["林舟"], "continuity": {}},
        {"shot_no": 4, "scene_no": 1, "size": "MS", "characters": ["林舟"], "continuity": {}},
        {"shot_no": 5, "scene_no": 1, "size": "CU", "characters": ["林舟"], "continuity": {}},  # 禁 CU
        {"shot_no": 6, "scene_no": 1, "size": "MCU", "characters": ["林舟"], "continuity": {"is_hero": True}},  # 禁 hero
        {"shot_no": 7, "scene_no": 1, "size": "MCU", "characters": ["林舟"], "continuity": {}},
        {"shot_no": 8, "scene_no": 1, "size": "MCU", "characters": ["林舟"], "continuity": {}},
    ]
    check("o1_non_4k_model_returns_empty", sg.select_2x2_grid_groups(shots, model_name="wan2.7-image-pro") == [])
    grps = sg.select_2x2_grid_groups(shots, model_name="gemini-3-pro-image-preview")
    check("o1_4k_whitelist_groups_only_eligible",
          len(grps) == 2 and [s["shot_no"] for s in grps[0]] == [3, 4] and [s["shot_no"] for s in grps[1]] == [7, 8],
          str([[s["shot_no"] for s in g] for g in grps]))

    # ---------- B. O1 确定性寻缝切片 + 5 大 QA 负样本 ----------
    with tempfile.TemporaryDirectory() as td:
        # 4K 门槛拦截：短边 < 1440px 拒收
        p_low = os.path.join(td, "low_res.png")
        Image.fromarray(_assemble_2x2(1080, 1920)).save(p_low)
        r_low = sg.slice_2x2_storyboard_grid(p_low, os.path.join(td, "out_low"), expected_aspect="9:16")
        check("o1_sub_4k_rejected", not r_low["ok"] and "4K" in r_low["reasons"][0], str(r_low))

        # 负样本 1：52%/48% 轻偏宫格（自动寻缝纠偏通过）
        p_mild = os.path.join(td, "mild_skew.png")
        Image.fromarray(_assemble_2x2(1480, 2600, split_x_frac=0.52, split_y_frac=0.48, gutter_px=10, gutter_val=255)).save(p_mild)
        r_mild = sg.slice_2x2_storyboard_grid(p_mild, os.path.join(td, "out_mild"), expected_aspect="9:16")
        check("neg1_mild_52_48_skew_autocorrect_pass", r_mild["ok"] and len(r_mild["passed_indices"]) == 4, str(r_mild))

        # 负样本 2：60%/40% 严重歪斜（Fail-Closed 必拦截）
        p_sev = os.path.join(td, "severe_skew.png")
        Image.fromarray(_assemble_2x2(1480, 2600, split_x_frac=0.60, split_y_frac=0.40, gutter_px=10, gutter_val=255)).save(p_sev)
        r_sev = sg.slice_2x2_storyboard_grid(p_sev, os.path.join(td, "out_sev"), expected_aspect="9:16")
        check("neg2_severe_60_40_skew_blocked", not r_sev["ok"] and "歪斜" in r_sev["reasons"][0], str(r_sev))

        # 负样本 3：12px 粗白分割线（切片边缘白残余=0）
        p_white = os.path.join(td, "thick_white.png")
        Image.fromarray(_assemble_2x2(1480, 2600, split_x_frac=0.50, split_y_frac=0.50, gutter_px=12, gutter_val=255)).save(p_white)
        r_white = sg.slice_2x2_storyboard_grid(p_white, os.path.join(td, "out_white"), expected_aspect="9:16")
        check("neg3_12px_white_gutter_zero_residue",
              r_white["ok"] and all(p["border_residue_ratio"] < 0.05 for p in r_white["panels"]),
              str([p["border_residue_ratio"] for p in r_white["panels"]]))

        # 负样本 4：单格全黑坏格（精准隔离 failed_indices=[2]，保留其余 3 个好格！）
        p_one_bad = os.path.join(td, "one_black.png")
        Image.fromarray(_assemble_2x2(1480, 2600, split_x_frac=0.50, split_y_frac=0.50, gutter_px=10, gutter_val=255, bad_panel_idx=2)).save(p_one_bad)
        r_bad = sg.slice_2x2_storyboard_grid(p_one_bad, os.path.join(td, "out_bad"), expected_aspect="9:16")
        check("neg4_single_black_panel_isolated",
              (not r_bad["ok"]) and r_bad["verdict"] == "partial" and r_bad["failed_indices"] == [2] and r_bad["passed_indices"] == [0, 1, 3],
              str(r_bad))

        # 负样本 5：4 格画幅错配（1:1 方格冒充 9:16 竖屏，被 aspect_err 拦截）
        p_sq = os.path.join(td, "square_wrong_ar.png")
        Image.fromarray(_assemble_2x2(1600, 1600, split_x_frac=0.50, split_y_frac=0.50, gutter_px=8, gutter_val=255)).save(p_sq)
        r_sq = sg.slice_2x2_storyboard_grid(p_sq, os.path.join(td, "out_sq"), expected_aspect="9:16")
        check("neg5_aspect_mismatch_blocked", (not r_sq["ok"]) and len(r_sq["failed_indices"]) == 4, str(r_sq))

        # ---------- C. 片尾 3 帧拉普拉斯最清晰帧精选（替代 O3 尾帧模糊） ----------
        sharp_arr = _make_textured_panel(320, 480, seed=7)
        p_sharp = os.path.join(td, "tail_sharp.png")
        p_blur = os.path.join(td, "tail_blur.png")
        p_blk = os.path.join(td, "tail_black.png")
        Image.fromarray(sharp_arr).save(p_sharp)
        Image.fromarray(sharp_arr).filter(ImageFilter.GaussianBlur(radius=6.0)).save(p_blur)
        Image.fromarray(np.zeros((480, 320, 3), dtype=np.uint8)).save(p_blk)
        picked = clip_qc.pick_sharpest_frame([p_blur, p_blk, p_sharp])
        check("tail_frame_picks_sharpest_over_blur_and_black",
              picked["ok"] and picked["best_path"] == p_sharp,
              str(picked))

    # ---------- D. 上游无对白动作 1-Shot Multi-Beat 合镜（替代 O3） ----------
    sb_shots = [
        {"shot_no": 1, "scene_no": 1, "size": "MCU", "duration": 2.5, "dialogue": "站住别动！", "prompt": "警探举枪警告", "characters": ["林舟"], "continuity": {"location": "巷口"}},
        {"shot_no": 2, "scene_no": 1, "size": "MS", "duration": 2.4, "dialogue": "", "prompt": "黑衣人翻越铁门", "characters": ["黑衣人"], "continuity": {"location": "巷口", "end_state": "落地翻滚"}},
        {"shot_no": 3, "scene_no": 1, "size": "MCU", "duration": 2.6, "dialogue": "", "prompt": "黑衣人抓起掉落U盘冲入雨幕", "characters": ["黑衣人"], "continuity": {"location": "巷口", "end_state": "消失在拐角"}},
        {"shot_no": 4, "scene_no": 1, "size": "MCU", "duration": 2.5, "dialogue": "", "prompt": "听者反应镜", "characters": ["林舟"], "continuity": {"location": "巷口", "is_lcut_reaction": True}},
    ]
    bundled, cnt = dsb.bundle_silent_action_multibeat(sb_shots)
    check("multibeat_merges_only_silent_action_pair",
          cnt == 1 and len(bundled) == 3 and bundled[0]["dialogue"] == "站住别动！"
          and bundled[1]["duration"] == 5.0 and "[0s-2.4s]" in bundled[1]["prompt"] and "[2.4s-5.0s]" in bundled[1]["prompt"]
          and bundled[1]["continuity"]["multi_beat_merged"] is True and bundled[1]["continuity"]["end_state"] == "消失在拐角"
          and [s["shot_no"] for s in bundled] == [1, 2, 3],
          str(bundled))

    print("verify_storyboard_grid: %d passed, %d failed" % (passed, failed))
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
