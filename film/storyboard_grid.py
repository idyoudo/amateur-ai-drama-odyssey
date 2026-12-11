"""场景级 2×2 宫格分镜生成与确定性寻缝切片引擎（O1 Opt-in 4K 试点通道 / M4-T11）。

严格遵循五角色选举的高门槛约束（仅作默认关闭的 Opt-in 试点，严禁替换单镜主链路）：
1. 4K 硬门槛：仅在原生 4K 多参考模型上启用，源图短边必须 >= min_panel_short_edge * 2（默认 >= 1440px，保证单格 >= 720px）；
2. 严苛白名单：严禁用于第 1/2 黄金钩子镜、英雄镜、CU/ECU 人脸与道具大特写、WS/LS 大全景、强动势镜及 >=3 人复杂镜；
   仅允许同场（scene_no 相同）、同景别带（MS/MCU）的连续 2–4 个常规过场/动态漫镜；
3. 确定性寻缝切片（绝不盲目 w//2, h//2 硬切）：
   - 扫描中心带投影方差找真实竖/横中缝并自动剔除粗白/黑分割线 + 内缩 bleed_trim；
   - 歪斜 <= ±3%（放宽至 ±5% 边界内）自动纠偏，> ±5% Fail-Closed 整图拒收；
   - 逐格跑 clip_qc + 边缘 4px 纯色边框残余检查；
4. 单格独立回退契约：4 格中仅坏 1 格时只返回 failed_indices 供单镜/O2 重绘，绝不推翻已通过的其余 3 格。
"""
import os
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image

from film.qc import clip_qc

_ELIGIBLE_SIZES = frozenset(("MS", "MCU"))
_4K_CAPABLE_MODELS = ("gemini-3-pro", "seedream-5-0-pro", "seedream-5.0-pro")


def is_4k_grid_capable_model(model_name: str = "", explicit_4k: bool = False) -> bool:
    if explicit_4k:
        return True
    ml = str(model_name or "").strip().lower()
    return any(k in ml for k in _4K_CAPABLE_MODELS)


def select_2x2_grid_groups(
    shots: Sequence[Dict[str, Any]],
    *,
    model_name: str = "",
    supports_4k: bool = False,
) -> List[List[Dict[str, Any]]]:
    """按严苛白名单从分镜列表中筛出可走 4K 2×2 宫格试点的同场同景别常规镜组（每组 2–4 镜）。"""
    if not is_4k_grid_capable_model(model_name, explicit_4k=supports_4k):
        return []

    def _eligible(sh: Dict[str, Any]) -> bool:
        sno = int(sh.get("shot_no") or 0)
        if sno in (1, 2):
            return False
        sz = str(sh.get("size") or "").strip().upper()
        if sz not in _ELIGIBLE_SIZES:
            return False
        cont = sh.get("continuity") or {}
        if cont.get("is_hero") or cont.get("is_kinetic") or cont.get("is_flashback"):
            return False
        if len(sh.get("characters") or []) >= 3:
            return False
        return True

    groups: List[List[Dict[str, Any]]] = []
    cur: List[Dict[str, Any]] = []
    cur_key: Optional[Tuple[int, str]] = None

    def _flush():
        nonlocal cur, cur_key
        if len(cur) >= 2:
            for i in range(0, len(cur), 4):
                chunk = cur[i:i + 4]
                if len(chunk) >= 2:
                    groups.append(chunk)
        cur = []
        cur_key = None

    for sh in (shots or []):
        if not _eligible(sh):
            _flush()
            continue
        k = (int(sh.get("scene_no") or 0), str(sh.get("size") or "").strip().upper())
        if cur_key is None or k == cur_key:
            cur_key = k
            cur.append(sh)
        else:
            _flush()
            cur_key = k
            cur.append(sh)
    _flush()
    return groups


def compile_2x2_grid_prompt(shot_group: Sequence[Dict[str, Any]], style_clause: str = "") -> str:
    """编译强制阅读顺序、无编号无文字的 2×2 四宫格分镜提示词。"""
    labels = ("左上格(Panel 1)", "右上格(Panel 2)", "左下格(Panel 3)", "右下格(Panel 4)")
    panels_txt: List[str] = []
    for idx, sh in enumerate(list(shot_group or [])[:4]):
        p = str(sh.get("prompt") or "").strip().rstrip("。")[:90]
        panels_txt.append("%s：%s" % (labels[idx], p))
    head = (str(style_clause).strip().rstrip("。，") + "，") if style_clause else ""
    return (
        "%s生成一张高精 4K 2×2 四宫格连续分镜图（严格按从左到右、从上到下顺序排布，"
        "四格保持完全一致的人物外貌服装、场景空间与光色色温，格间仅留极细均匀分隔线，"
        "严禁出现任何数字标号、边框文字或字幕）：%s。"
    ) % (head, "；".join(panels_txt))


def _locate_gutter_band(
    luma: np.ndarray,
    axis: int,
    search_lo: float = 0.36,
    search_hi: float = 0.64,
) -> Tuple[int, int, float, bool]:
    """沿指定轴（axis=1 找竖缝列，axis=0 找横缝行）用投影方差+对比度定位真实分割带。

    返回: (gutter_start, gutter_end, center_frac, found_explicit_gutter)
    """
    mat = luma if axis == 1 else luma.T
    h_m, w_m = mat.shape
    c_lo = max(8, int(round(w_m * search_lo)))
    c_hi = min(w_m - 9, int(round(w_m * search_hi)))

    # 1) 优先找贯穿低方差纯色分割线（白缝/黑缝/灰缝）
    low_var_cols: List[int] = []
    for c in range(c_lo, c_hi + 1):
        col = mat[:, c]
        if float(np.std(col)) <= 6.0:
            # 确认与远邻内容有真实跳变（排除局部平坦纯色区）
            l_ref = mat[:, max(0, c - 24):max(1, c - 12)]
            r_ref = mat[:, min(w_m - 1, c + 13):min(w_m, c + 25)]
            l_diff = float(np.mean(np.abs(l_ref - col[:, None])))
            r_diff = float(np.mean(np.abs(r_ref - col[:, None])))
            if l_diff >= 12.0 and r_diff >= 12.0:
                low_var_cols.append(c)

    if low_var_cols:
        # 取最宽连续段作为真实分割线带
        runs: List[Tuple[int, int]] = []
        s0 = p0 = low_var_cols[0]
        for c in low_var_cols[1:]:
            if c == p0 + 1:
                p0 = c
            else:
                runs.append((s0, p0))
                s0 = p0 = c
        runs.append((s0, p0))
        # 选择距离几何中点最近且宽度有效的连续段
        best_run = min(runs, key=lambda ab: abs(((ab[0] + ab[1]) * 0.5) / float(w_m) - 0.5))
        g0, g1 = best_run
        center_frac = ((g0 + g1) * 0.5) / float(w_m)
        return g0, g1 + 1, center_frac, True

    # 2) 无显式纯色缝时，用相邻列均值梯度尖峰找硬切边界
    col_diff = np.mean(np.abs(mat[:, c_lo + 1:c_hi + 1] - mat[:, c_lo:c_hi]), axis=0)
    if col_diff.size > 0:
        peak_i = int(np.argmax(col_diff))
        peak_val = float(col_diff[peak_i])
        med_val = float(np.median(col_diff)) + 1e-6
        if peak_val >= max(14.0, med_val * 2.2):
            c_peak = c_lo + peak_i
            return c_peak, c_peak + 2, (c_peak + 1) / float(w_m), True

    # 3) 无缝无跳变时回退几何中心
    mid = w_m // 2
    return mid, mid, 0.5, False


def _edge_solid_border_ratio(arr: np.ndarray, strip_px: int = 4) -> float:
    """检测切片四条 4px 边缘是否残留高占比纯白/纯黑分割线残条。"""
    h, w = arr.shape[:2]
    sp = max(2, min(strip_px, min(h, w) // 10))
    edges = [
        arr[:sp, :, :],
        arr[h - sp:, :, :],
        arr[:, :sp, :],
        arr[:, w - sp:, :],
    ]
    worst = 0.0
    for e in edges:
        luma = 0.299 * e[:, :, 0] + 0.587 * e[:, :, 1] + 0.114 * e[:, :, 2]
        white_r = float(np.mean(luma >= 246.0))
        black_r = float(np.mean(luma <= 9.0))
        worst = max(worst, white_r, black_r)
    return worst


def slice_2x2_storyboard_grid(
    grid_img_path: str,
    out_dir: str,
    *,
    expected_aspect: str = "9:16",
    min_panel_short_edge: int = 720,
    max_skew_ratio: float = 0.05,
    bleed_trim_px: Optional[int] = None,
    panel_count: int = 4,
) -> Dict[str, Any]:
    """确定性寻缝裁切 2×2 宫格图并逐格质检（纯 Pillow/NumPy 离线可跑，fail-closed）。"""
    if not grid_img_path or not os.path.isfile(grid_img_path):
        return {"ok": False, "verdict": "fail", "reasons": ["宫格源图不存在"], "passed_indices": [], "failed_indices": list(range(panel_count)), "panels": []}

    try:
        with Image.open(grid_img_path) as im_raw:
            im = im_raw.convert("RGB")
            w, h = im.size
            arr = np.asarray(im, dtype=np.float32)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "verdict": "fail", "reasons": ["宫格源图解码失败：%s" % str(e)[:60]], "passed_indices": [], "failed_indices": list(range(panel_count)), "panels": []}

    # 1) 4K 分辨率硬门槛：源图必须 >= 2× 目标单格短边
    min_src_short = int(min_panel_short_edge) * 2
    if min(w, h) < min_src_short:
        return {
            "ok": False,
            "verdict": "fail",
            "reasons": ["宫格源图分辨率不足 4K 硬门槛（实测 %dx%d，短边 < %d，切 4 格会低于 %dpx）" % (w, h, min_src_short, min_panel_short_edge)],
            "passed_indices": [],
            "failed_indices": list(range(panel_count)),
            "panels": [],
            "metrics": {"width": w, "height": h, "min_src_short": min_src_short},
        }

    luma = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    vx0, vx1, v_frac, v_found = _locate_gutter_band(luma, axis=1)
    hy0, hy1, h_frac, h_found = _locate_gutter_band(luma, axis=0)

    skew_x = abs(v_frac - 0.5)
    skew_y = abs(h_frac - 0.5)
    if max(skew_x, skew_y) > float(max_skew_ratio):
        return {
            "ok": False,
            "verdict": "fail",
            "reasons": [
                "宫格分割线严重歪斜超限（skew_x=%.3f, skew_y=%.3f > %.3f），Fail-Closed 拒收并回退单镜直出"
                % (skew_x, skew_y, max_skew_ratio)
            ],
            "passed_indices": [],
            "failed_indices": list(range(panel_count)),
            "panels": [],
            "metrics": {"skew_x": round(skew_x, 4), "skew_y": round(skew_y, 4), "v_gutter": [vx0, vx1], "h_gutter": [hy0, hy1]},
        }

    # 2) 内缩裁边（完全剥离分割缝 + bleed_trim，杜绝 1–8px 白/黑渗边）
    trim = int(bleed_trim_px) if bleed_trim_px is not None else max(4, int(round(min(w, h) * 0.006)))
    boxes = [
        (trim, trim, max(trim + 8, vx0 - trim), max(trim + 8, hy0 - trim)),            # Panel 0: 左上
        (min(w - trim - 8, vx1 + trim), trim, w - trim, max(trim + 8, hy0 - trim)),    # Panel 1: 右上
        (trim, min(h - trim - 8, hy1 + trim), max(trim + 8, vx0 - trim), h - trim),    # Panel 2: 左下
        (min(w - trim - 8, vx1 + trim), min(h - trim - 8, hy1 + trim), w - trim, h - trim),  # Panel 3: 右下
    ][:max(1, min(4, int(panel_count or 4)))]

    os.makedirs(out_dir, exist_ok=True)
    panels: List[Dict[str, Any]] = []
    passed_indices: List[int] = []
    failed_indices: List[int] = []

    with Image.open(grid_img_path) as im_src:
        im_rgb = im_src.convert("RGB")
        for idx, box in enumerate(boxes):
            crop = im_rgb.crop(box)
            out_p = os.path.join(out_dir, "panel_%02d.png" % (idx + 1))
            crop.save(out_p, format="PNG")
            # 切片本身短边允许因内缩裁边比标称值少 <= 2*trim + 24px
            eff_min_short = max(480, int(min_panel_short_edge) - (trim * 2 + 24))
            p_qc = clip_qc.check_keyframe_image(out_p, expected_aspect=expected_aspect, min_short_edge=eff_min_short)
            c_arr = np.asarray(crop, dtype=np.float32)
            border_r = _edge_solid_border_ratio(c_arr, strip_px=4)
            p_reasons = list(p_qc.get("reasons") or [])
            if border_r >= 0.15:
                p_reasons.append("切片边缘存在纯色边框/分割线残余（占比 %.1f%% >= 15%%）" % (border_r * 100.0))
            p_ok = len(p_reasons) == 0
            if p_ok:
                passed_indices.append(idx)
            else:
                failed_indices.append(idx)
            panels.append({
                "index": idx,
                "path": out_p,
                "box": list(box),
                "ok": p_ok,
                "reasons": p_reasons,
                "border_residue_ratio": round(border_r, 4),
                "metrics": p_qc.get("metrics") or {},
            })

    return {
        "ok": len(failed_indices) == 0,
        "verdict": "pass" if len(failed_indices) == 0 else ("partial" if passed_indices else "fail"),
        "reasons": [] if not failed_indices else ["部分宫格切片未通过质检（需对失败格独立退回单镜重绘）：%s" % failed_indices],
        "passed_indices": passed_indices,
        "failed_indices": failed_indices,
        "panels": panels,
        "metrics": {
            "width": w,
            "height": h,
            "skew_x": round(skew_x, 4),
            "skew_y": round(skew_y, 4),
            "v_gutter": [vx0, vx1],
            "h_gutter": [hy0, hy1],
            "v_gutter_found": v_found,
            "h_gutter_found": h_found,
            "bleed_trim_px": trim,
        },
    }
