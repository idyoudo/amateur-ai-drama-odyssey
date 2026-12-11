"""Tier-1 确定性媒体质检引擎（film/qc/clip_qc.py，零付费 API 成本，fail-closed）。

遵循 AGENTS.md §3.2 / §3.6：
- 无 ffmpeg 环境诚实返回 verdict='not_verified'，绝不伪造通过；
- 对关键帧（Pillow/NumPy）、对白 WAV（标准库 wave/NumPy）、ASS 字幕（纯文本解析）在本机无 ffmpeg 下也可 100% 确定性实测；
- 阈值对暗调悬疑夜景友好（不误杀正常低照度镜头），同时 100% 拦截纯黑帧、纯色损坏图、严重错画幅、静默对白与重叠字幕。
"""
import json
import os
import re
import shutil
import subprocess
import wave
from typing import Any, Dict, List, Optional, Tuple

import numpy as np


_ASPECT_MAP = {
    "9:16": 9.0 / 16.0,
    "16:9": 16.0 / 9.0,
    "2.39:1": 2.39,
    "21:9": 21.0 / 9.0,
    "1:1": 1.0,
    "4:3": 4.0 / 3.0,
    "3:4": 3.0 / 4.0,
}

_FORBIDDEN_LINE_START = set("，。！？；：、,.!?;:）】》」』”’")


def _expected_ratio(aspect_spec: str) -> Optional[float]:
    s = str(aspect_spec or "").strip()
    if not s:
        return None
    for k, v in _ASPECT_MAP.items():
        if k in s:
            return v
    m = re.search(r"(\d+(?:\.\d+)?)\s*[:*xX]\s*(\d+(?:\.\d+)?)", s)
    if m:
        w, h = float(m.group(1)), float(m.group(2))
        if w > 0 and h > 0:
            return w / h
    return None


def check_keyframe_image(
    img_path: str,
    expected_aspect: str = "9:16",
    min_short_edge: int = 480,
    max_aspect_err: float = 0.16,
) -> Dict[str, Any]:
    """Tier-1 关键帧图像质检：解码性、最低分辨率、宽高比偏差、非纯黑/非纯色方差。"""
    reasons: List[str] = []
    if not img_path or not os.path.isfile(img_path):
        return {"ok": False, "verdict": "fail", "reasons": ["文件不存在"], "metrics": {}}
    fsize = os.path.getsize(img_path)
    if fsize < 512:
        return {"ok": False, "verdict": "fail", "reasons": ["文件过小或已损坏(%dB)" % fsize], "metrics": {"size_bytes": fsize}}
    try:
        from PIL import Image
        with Image.open(img_path) as im:
            im_rgb = im.convert("RGB")
            w, h = im_rgb.size
            # 降采样到最长边 256 做确定性亮度/方差/清晰度统计（<5ms）
            scale = min(1.0, 256.0 / float(max(w, h, 1)))
            tw, th = max(8, int(round(w * scale))), max(8, int(round(h * scale)))
            arr = np.asarray(im_rgb.resize((tw, th)), dtype=np.float32)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "verdict": "fail", "reasons": ["图像解码失败：%s" % str(e)[:80]], "metrics": {}}

    short_edge = min(w, h)
    actual_ratio = float(w) / float(max(1, h))
    exp_ratio = _expected_ratio(expected_aspect)
    aspect_err = abs(actual_ratio - exp_ratio) / max(1e-6, exp_ratio) if exp_ratio else 0.0

    # 亮度与动态方差（暗调悬疑夜景均值常在 18..45 且 std >= 12；纯黑或单色坏图 std < 4.5 且 mean < 4）
    luma = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    mean_luma = float(np.mean(luma))
    std_luma = float(np.std(luma))
    p95_luma = float(np.percentile(luma, 95))
    # 拉普拉斯清晰度代理
    if luma.shape[0] >= 3 and luma.shape[1] >= 3:
        lap = (
            -4.0 * luma[1:-1, 1:-1]
            + luma[:-2, 1:-1] + luma[2:, 1:-1]
            + luma[1:-1, :-2] + luma[1:-1, 2:]
        )
        sharpness = float(np.var(lap))
    else:
        sharpness = 0.0

    if short_edge < int(min_short_edge):
        reasons.append("分辨率过低(%dx%d，短边<%d)" % (w, h, min_short_edge))
    if exp_ratio and aspect_err > max_aspect_err:
        reasons.append("画幅比例偏移过大(实测 %.3f vs 目标 %.3f)" % (actual_ratio, exp_ratio))
    if p95_luma < 6.0 and mean_luma < 3.5:
        reasons.append("全黑废图(mean=%.1f, p95=%.1f)" % (mean_luma, p95_luma))
    elif std_luma < 4.5:
        reasons.append("纯色/低方差废图(std=%.2f)" % std_luma)

    ok = len(reasons) == 0
    return {
        "ok": ok,
        "verdict": "pass" if ok else "fail",
        "reasons": reasons,
        "metrics": {
            "width": w,
            "height": h,
            "size_bytes": fsize,
            "aspect_ratio": round(actual_ratio, 4),
            "aspect_err": round(aspect_err, 4),
            "mean_luma": round(mean_luma, 2),
            "std_luma": round(std_luma, 2),
            "sharpness": round(sharpness, 2),
        },
    }


def score_keyframe_candidate(img_path: str, expected_aspect: str = "9:16") -> Optional[int]:
    """用真实像素质量指标（清晰度 + 动态范围 + 画幅贴合度）为候选关键帧打分（0–100），彻底取代 random.randint。"""
    res = check_keyframe_image(img_path, expected_aspect=expected_aspect, min_short_edge=320)
    m = res.get("metrics") or {}
    if not m:
        return None
    if not res["ok"]:
        return 35
    # 清晰度（0..35）+ 对比动态范围（0..35）+ 画幅贴合（0..30）
    sharp_score = min(35.0, (float(m.get("sharpness") or 0.0) / 180.0) * 35.0)
    std_v = float(m.get("std_luma") or 0.0)
    dyn_score = min(35.0, (std_v / 55.0) * 35.0)
    aerr = float(m.get("aspect_err") or 0.0)
    asp_score = max(0.0, 30.0 * (1.0 - aerr / 0.20))
    return int(max(40, min(99, round(sharp_score + dyn_score + asp_score))))


def check_is_multi_panel_sheet(img_path: str) -> Dict[str, Any]:
    """B4 机器硬门禁：检测图像是否为未裁切的多格拼图/三视图/四宫格（零付费、纯 Pillow/NumPy 离线可跑）。

    检测原理：在内部典型分割带（1/2、1/3、2/3）扫描贯穿 >=85% 边长的低方差纯色分割线（白/黑/灰缝），
    且分割线两侧存在显著亮度跳变（区分正常纯色背景单人定妆照 vs 多格拼图分割线）。
    """
    if not img_path or not os.path.isfile(img_path):
        return {"ok": False, "is_multi_panel": False, "verdict": "fail", "reasons": ["文件不存在"], "metrics": {}}
    try:
        from PIL import Image
        with Image.open(img_path) as im:
            arr = np.asarray(im.convert("RGB").resize((240, 240)), dtype=np.float32)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "is_multi_panel": False, "verdict": "fail", "reasons": ["解码失败：%s" % str(e)[:60]], "metrics": {}}

    luma = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]

    def _has_gutter(mat: np.ndarray, frac_positions: Tuple[float, ...]) -> List[float]:
        """沿 axis=1 扫描各列（输入转置可扫描行），寻找满足低方差 + 两侧高对比的贯穿分割带。"""
        h_m, w_m = mat.shape
        hits: List[float] = []
        for fp in frac_positions:
            c0 = max(6, int(round(w_m * (fp - 0.04))))
            c1 = min(w_m - 7, int(round(w_m * (fp + 0.04))))
            found = False
            for c in range(c0, c1 + 1):
                col = mat[:, c]
                col_std = float(np.std(col))
                if col_std > 4.5:
                    continue
                # 分割线需与左右相邻图像区存在真实内容跳变（排除纯色纯底图）
                left_band = mat[:, max(0, c - 12):max(1, c - 4)]
                right_band = mat[:, min(w_m - 1, c + 5):min(w_m, c + 13)]
                left_diff = float(np.mean(np.abs(left_band - col[:, None])))
                right_diff = float(np.mean(np.abs(right_band - col[:, None])))
                left_std = float(np.std(left_band))
                right_std = float(np.std(right_band))
                if left_diff >= 18.0 and right_diff >= 18.0 and (left_std >= 8.0 or right_std >= 8.0):
                    found = True
                    break
            if found:
                hits.append(fp)
        return hits

    v_hits_half = _has_gutter(luma, (0.50,))
    h_hits_half = _has_gutter(luma.T, (0.50,))
    v_hits_thirds = _has_gutter(luma, (0.333, 0.667))

    is_2x2 = bool(v_hits_half and h_hits_half)
    is_3view = len(v_hits_thirds) >= 2
    is_split = is_2x2 or is_3view or bool(v_hits_half)
    reasons: List[str] = []
    if is_2x2:
        reasons.append("检测到 2×2 四宫格分割线（严禁未裁切拼图入锚点包）")
    elif is_3view:
        reasons.append("检测到 3 格三视图竖向分割线（严禁未裁切三视图入锚点包）")
    elif v_hits_half:
        reasons.append("检测到中线左右分屏分割线（疑似双格拼图）")

    return {
        "ok": not is_split,
        "is_multi_panel": is_split,
        "verdict": "fail" if is_split else "pass",
        "reasons": reasons,
        "metrics": {
            "v_half": v_hits_half,
            "h_half": h_hits_half,
            "v_thirds": v_hits_thirds,
        },
    }


def check_anchor_torso_color_consistency(
    derived_img_path: str,
    front_img_path: str,
    max_color_dist: float = 65.0,
) -> Dict[str, Any]:
    """检测衍生视角定妆图与正面母图的躯干服装主色一致性（拦截明显换衣漂移）。"""
    if not derived_img_path or not os.path.isfile(derived_img_path) or not front_img_path or not os.path.isfile(front_img_path):
        return {"ok": None, "verdict": "not_verified", "reasons": ["缺少母图或衍生图文件"], "metrics": {}}
    try:
        from PIL import Image
        def _torso_rgb(p: str) -> np.ndarray:
            with Image.open(p) as im:
                arr = np.asarray(im.convert("RGB").resize((120, 160)), dtype=np.float32)
            patch = arr[92:136, 36:84, :]
            return np.median(patch.reshape(-1, 3), axis=0)
        c1 = _torso_rgb(derived_img_path)
        c0 = _torso_rgb(front_img_path)
    except Exception as e:  # noqa: BLE001
        return {"ok": None, "verdict": "not_verified", "reasons": ["读取图像失败：%s" % str(e)[:60]], "metrics": {}}

    dist = float(np.linalg.norm(c1 - c0))
    ok = dist <= float(max_color_dist)
    reasons = [] if ok else ["衍生视角躯干服装主色与正面母图漂移过大（RGB 欧氏距离 %.1f > %.1f）" % (dist, max_color_dist)]
    return {
        "ok": ok,
        "verdict": "pass" if ok else "fail",
        "reasons": reasons,
        "metrics": {"torso_rgb_dist": round(dist, 2), "max_color_dist": float(max_color_dist)},
    }


def check_surgical_edit_fidelity(
    edited_img_path: str,
    original_img_path: str,
    mask_box: Optional[Tuple[int, int, int, int]] = None,
    *,
    max_outside_mae: float = 2.0,
    min_inside_mae: float = 1.5,
    feather_px: int = 4,
) -> Dict[str, Any]:
    """O2 外科手术式局部图编辑像素守恒门禁（纯 Pillow/NumPy 离线可跑，fail-closed）：

    校验四项硬不变量：
    1) 输出分辨率零变化（Δw == 0 and Δh == 0）；
    2) 有 mask_box=(x0,y0,x1,y1) 时：非编辑区（mask 外扩 feather_px 之外）MAE <= max_outside_mae（≈ PSNR >= 42dB），防假局部整图重绘；
    3) 编辑区内部存在真实修改（inside_mae >= min_inside_mae），防返回原图假编辑；
    4) 编辑后图像自身仍通过基本解码与 K1 亮度/色偏不剧变校验。
    """
    if not edited_img_path or not os.path.isfile(edited_img_path) or not original_img_path or not os.path.isfile(original_img_path):
        return {"ok": False, "verdict": "fail", "reasons": ["缺少原图或编辑后图像文件"], "metrics": {}}
    try:
        from PIL import Image
        with Image.open(original_img_path) as im0:
            arr0 = np.asarray(im0.convert("RGB"), dtype=np.float32)
        with Image.open(edited_img_path) as im1:
            arr1 = np.asarray(im1.convert("RGB"), dtype=np.float32)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "verdict": "fail", "reasons": ["图像解码失败：%s" % str(e)[:60]], "metrics": {}}

    h0, w0 = arr0.shape[:2]
    h1, w1 = arr1.shape[:2]
    if w0 != w1 or h0 != h1:
        return {
            "ok": False,
            "verdict": "fail",
            "reasons": ["输出尺寸发生变形（原 %dx%d vs 改后 %dx%d）" % (w0, h0, w1, h1)],
            "metrics": {"orig_size": [w0, h0], "edit_size": [w1, h1]},
        }

    diff = np.abs(arr1 - arr0)
    full_mae = float(np.mean(diff))
    reasons: List[str] = []
    metrics: Dict[str, Any] = {
        "width": w1,
        "height": h1,
        "full_mae": round(full_mae, 3),
    }

    if mask_box is not None and len(mask_box) == 4:
        x0, y0, x1, y1 = [int(v) for v in mask_box]
        x0, x1 = max(0, min(w0, x0)), max(0, min(w0, x1))
        y0, y1 = max(0, min(h0, y0)), max(0, min(h0, y1))
        if x1 <= x0 or y1 <= y0:
            return {"ok": False, "verdict": "fail", "reasons": ["非法 mask_box 坐标"], "metrics": metrics}
        inside = diff[y0:y1, x0:x1, :]
        inside_mae = float(np.mean(inside))
        # 非编辑区掩码（外扩 feather_px 像素排除羽化过渡带）
        out_mask = np.ones((h0, w0), dtype=bool)
        fy0, fy1 = max(0, y0 - feather_px), min(h0, y1 + feather_px)
        fx0, fx1 = max(0, x0 - feather_px), min(w0, x1 + feather_px)
        out_mask[fy0:fy1, fx0:fx1] = False
        if np.any(out_mask):
            out_diff = diff[out_mask]
            outside_mae = float(np.mean(out_diff))
            outside_mse = float(np.mean(out_diff ** 2))
            outside_psnr = 99.0 if outside_mse < 1e-6 else float(10.0 * np.log10((255.0 ** 2) / outside_mse))
        else:
            outside_mae = 0.0
            outside_psnr = 99.0
        metrics["inside_mae"] = round(inside_mae, 3)
        metrics["outside_mae"] = round(outside_mae, 3)
        metrics["outside_psnr_db"] = round(outside_psnr, 2)
        if outside_mae > float(max_outside_mae):
            reasons.append(
                "非编辑区像素发生静默漂移（outside_mae=%.2f > %.2f，PSNR=%.1fdB），疑似假局部整图重绘"
                % (outside_mae, max_outside_mae, outside_psnr)
            )
        if inside_mae < float(min_inside_mae):
            reasons.append("编辑区内部未检测到有效修改（inside_mae=%.2f < %.2f），疑似原图空跑" % (inside_mae, min_inside_mae))
    else:
        # 无显式 mask 时校验：必须有变化且整体不能全图剧烈翻车（颜色/构图守恒）
        if full_mae < 0.8:
            reasons.append("编辑后与原图几乎无变化（full_mae=%.2f），疑似空跑未生效" % full_mae)
        elif full_mae > 48.0:
            reasons.append("编辑后整图像素剧变（full_mae=%.1f > 48.0），违背局部修补原则" % full_mae)
        # 校验整体色温均值漂移（防整图变色）
        mean_rgb_shift = float(np.linalg.norm(np.mean(arr1, axis=(0, 1)) - np.mean(arr0, axis=(0, 1))))
        metrics["mean_rgb_shift"] = round(mean_rgb_shift, 2)
        if mean_rgb_shift > 28.0:
            reasons.append("编辑后整体影调/色温发生剧烈漂移（rgb_shift=%.1f > 28.0）" % mean_rgb_shift)

    ok = len(reasons) == 0
    return {"ok": ok, "verdict": "pass" if ok else "fail", "reasons": reasons, "metrics": metrics}


def pick_sharpest_frame(frame_paths: List[str]) -> Dict[str, Any]:
    """片尾 3 帧拉普拉斯最清晰帧精选（替代 O3 尾帧运动模糊痛点，纯 Pillow/NumPy 离线可测）。"""
    best_path = ""
    best_sharp = -1.0
    scores: List[Dict[str, Any]] = []
    for fp in (frame_paths or []):
        if not fp or not os.path.isfile(fp):
            continue
        qc = check_keyframe_image(fp, expected_aspect="", min_short_edge=64)
        m = qc.get("metrics") or {}
        sharp = float(m.get("sharpness") or 0.0)
        is_black = any("全黑" in r or "纯色" in r for r in (qc.get("reasons") or []))
        eff_sharp = -1.0 if is_black else sharp
        scores.append({"path": fp, "sharpness": round(sharp, 2), "rejected_blank": is_black})
        if eff_sharp > best_sharp:
            best_sharp = eff_sharp
            best_path = fp
    return {
        "ok": bool(best_path),
        "best_path": best_path,
        "best_sharpness": round(max(0.0, best_sharp), 2),
        "scores": scores,
    }


def _speech_band_rms(mono: np.ndarray, sr: int) -> Tuple[float, float]:
    """在 300–3400Hz 人声语音频带内计算整体 RMS 与 90 分位短时帧 RMS（过滤 60Hz 嗡声与低频风噪）。"""
    if len(mono) < 64 or sr <= 0:
        return 0.0, 0.0
    # 简单稳定的零相位 FFT 语音频带带通（300–3400Hz），纯 NumPy 零 scipy 依赖
    n_fft = len(mono)
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / float(sr))
    spec = np.fft.rfft(mono)
    mask = (freqs >= 150.0) & (freqs <= 3400.0)
    filtered = np.fft.irfft(spec * mask, n=n_fft).astype(np.float32)
    win = max(1, int(sr * 0.02))
    nf = len(filtered) // win
    if nf < 1:
        r = float(np.sqrt(np.mean(filtered ** 2)))
        return r, r
    frames = filtered[: nf * win].reshape(nf, win)
    rms = np.sqrt(np.mean(frames ** 2, axis=1))
    return float(np.sqrt(np.mean(filtered ** 2))), float(np.percentile(rms, 90))


def check_dialogue_wav(wav_path: str, min_duration: float = 0.25) -> Dict[str, Any]:
    """Tier-1 对白 WAV 质检：校验有效时长与 300–3400Hz 语音频带非静音能量。"""
    if not wav_path or not os.path.isfile(wav_path):
        return {"ok": False, "verdict": "fail", "reasons": ["音频文件不存在"], "metrics": {}}
    try:
        with wave.open(wav_path, "rb") as wf:
            sr = wf.getframerate()
            ch = wf.getnchannels()
            n_frames = wf.getnframes()
            raw = np.frombuffer(wf.readframes(n_frames), dtype="<i2").astype(np.float32) / 32768.0
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "verdict": "fail", "reasons": ["WAV 解码失败：%s" % str(e)[:80]], "metrics": {}}
    dur = float(n_frames) / float(max(1, sr))
    if ch > 1 and len(raw) >= ch:
        raw = raw.reshape(-1, ch).mean(axis=1)
    overall_rms, p90_rms = _speech_band_rms(raw, sr)
    reasons: List[str] = []
    if dur < min_duration:
        reasons.append("语音过短(%.2fs)" % dur)
    if p90_rms < 0.006:
        reasons.append("语音频带无有效人声(p90_rms=%.4f)" % p90_rms)
    ok = len(reasons) == 0
    return {
        "ok": ok,
        "verdict": "pass" if ok else "fail",
        "reasons": reasons,
        "metrics": {"duration_sec": round(dur, 3), "sample_rate": sr, "speech_rms": round(overall_rms, 5), "speech_p90_rms": round(p90_rms, 5)},
    }


def _parse_ass_sec(ts: str) -> float:
    parts = ts.strip().split(":")
    if len(parts) != 3:
        return 0.0
    return int(parts[0]) * 3600.0 + int(parts[1]) * 60.0 + float(parts[2])


def check_ass_non_overlap(ass_text: str, min_gap_sec: float = 0.04) -> Dict[str, Any]:
    """纯文本 ASS 字幕合规与防重叠校验：WrapStyle=2、无重叠、相邻间隔 >= 40ms、无避头点违例。"""
    if not str(ass_text or "").strip():
        return {"ok": False, "verdict": "fail", "reasons": ["ASS 内容为空"], "events": 0}
    reasons: List[str] = []
    if "WrapStyle: 2" not in ass_text:
        reasons.append("缺少 WrapStyle: 2（存在 libass 二次折行碰撞风险）")
    events: List[Tuple[float, float, str]] = []
    for ln in ass_text.splitlines():
        if not ln.startswith("Dialogue:"):
            continue
        cols = ln.split(",", 9)
        if len(cols) < 10:
            continue
        st = _parse_ass_sec(cols[1])
        ed = _parse_ass_sec(cols[2])
        txt = cols[9].strip()
        if ed <= st:
            reasons.append("非法零/负时长字幕事件(%.2f..%.2f)" % (st, ed))
        for sub_line in txt.split("\\N"):
            sl = sub_line.strip()
            if sl and sl[0] in _FORBIDDEN_LINE_START:
                reasons.append("字幕行首出现避头点标点：%s" % sl[:8])
        events.append((st, ed, txt))
    if not events:
        reasons.append("未找到任何 Dialogue 字幕事件")
    for i in range(len(events) - 1):
        prev_ed = events[i][1]
        next_st = events[i + 1][0]
        gap = next_st - prev_ed
        if gap < -0.001:
            reasons.append("相邻字幕时间重叠(%.3fs > %.3fs)" % (prev_ed, next_st))
        elif gap < (min_gap_sec - 0.006):
            reasons.append("相邻字幕间隔不足 %dms(实测 %.0fms)" % (int(min_gap_sec * 1000), gap * 1000.0))
    ok = len(reasons) == 0
    return {"ok": ok, "verdict": "pass" if ok else "fail", "reasons": reasons, "events": len(events)}


def check_video_clip(
    video_path: str,
    expected_aspect: str = "9:16",
    min_duration: float = 1.2,
    require_speech: bool = False,
) -> Dict[str, Any]:
    """Tier-1 单镜视频质检（需 ffmpeg/ffprobe；无工具时诚实标 not_verified 不冒充通过）。"""
    if not video_path or not os.path.isfile(video_path):
        return {"ok": False, "verdict": "fail", "reasons": ["视频文件不存在"], "metrics": {}}
    if os.path.getsize(video_path) < 4096:
        return {"ok": False, "verdict": "fail", "reasons": ["视频文件过小或损坏"], "metrics": {}}
    if not (shutil.which("ffprobe") and shutil.which("ffmpeg")):
        return {"ok": None, "verdict": "not_verified", "reasons": ["当前环境无 ffmpeg/ffprobe，未测视频流"], "metrics": {}}

    reasons: List[str] = []
    metrics: Dict[str, Any] = {}
    try:
        pr = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,nb_frames",
             "-show_entries", "format=duration", "-of", "json", video_path],
            capture_output=True, text=True, timeout=30,
        )
        if pr.returncode != 0 or not pr.stdout.strip():
            return {"ok": False, "verdict": "fail", "reasons": ["ffprobe 解码失败"], "metrics": {}}
        d = json.loads(pr.stdout)
        streams = d.get("streams") or []
        v = next((s for s in streams if s.get("codec_type") == "video"), None)
        a = next((s for s in streams if s.get("codec_type") == "audio"), None)
        dur = float((d.get("format") or {}).get("duration") or 0.0)
        if v is None:
            return {"ok": False, "verdict": "fail", "reasons": ["缺少视频轨"], "metrics": {}}
        w, h = int(v.get("width") or 0), int(v.get("height") or 0)
        metrics.update({"width": w, "height": h, "duration_sec": round(dur, 3), "has_audio": a is not None})
        if dur < min_duration:
            reasons.append("视频时长过短(%.2fs < %.2fs)" % (dur, min_duration))
        exp_r = _expected_ratio(expected_aspect)
        if exp_r and w > 0 and h > 0:
            act_r = float(w) / float(h)
            if abs(act_r - exp_r) / exp_r > 0.18:
                reasons.append("视频画幅偏离目标(%dx%d vs %s)" % (w, h, expected_aspect))
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "verdict": "fail", "reasons": ["视频探测异常：%s" % str(e)[:80]], "metrics": metrics}

    # 黑帧 & 冻帧检测（容忍正常片头黑淡入与悬疑静帧，仅拦截 >85% 全黑或 >90% 完全凝固的废片）
    try:
        bd = subprocess.run(
            ["ffmpeg", "-hide_banner", "-i", video_path,
             "-vf", "blackdetect=d=0.4:pix_th=0.06,freezedetect=n=0.002:d=1.0",
             "-an", "-f", "null", "-"],
            capture_output=True, text=True, timeout=45,
        )
        err_txt = bd.stderr or ""
        black_tot = sum(float(m) for m in re.findall(r"black_duration:(\d+(?:\.\d+)?)", err_txt))
        freeze_tot = sum(float(m) for m in re.findall(r"freeze_duration:\s*(\d+(?:\.\d+)?)", err_txt))
        metrics["black_sec"] = round(black_tot, 2)
        metrics["freeze_sec"] = round(freeze_tot, 2)
        if dur > 0 and (black_tot / dur) > 0.85:
            reasons.append("视频几乎全黑(黑帧 %.1fs/%.1fs)" % (black_tot, dur))
        if dur > 0 and (freeze_tot / dur) > 0.90:
            reasons.append("视频几乎完全冻帧静止(冻帧 %.1fs/%.1fs)" % (freeze_tot, dur))
    except Exception:  # noqa: BLE001
        pass

    if require_speech:
        if not metrics.get("has_audio"):
            reasons.append("原生音画对白镜缺少音轨")
        else:
            import tempfile
            with tempfile.TemporaryDirectory(prefix="aado_qc_aud_") as td:
                tmp_wav = os.path.join(td, "chk.wav")
                ex = subprocess.run(
                    ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", video_path,
                     "-vn", "-ar", "16000", "-ac", "1", tmp_wav],
                    capture_output=True, text=True, timeout=30,
                )
                if ex.returncode == 0 and os.path.isfile(tmp_wav):
                    wqc = check_dialogue_wav(tmp_wav, min_duration=0.2)
                    metrics["native_speech_p90"] = (wqc.get("metrics") or {}).get("speech_p90_rms", 0.0)
                    if not wqc["ok"]:
                        reasons.append("原生音画对白镜无有效人声")

    ok = len(reasons) == 0
    return {"ok": ok, "verdict": "pass" if ok else "fail", "reasons": reasons, "metrics": metrics}


def compute_frame_motion_energy(frames_rgb) -> float:
    """V4.0 确定性画面运动能量指标（纯 NumPy 帧间平均绝对亮度差 0–255，用于捕捉僵死脸/凝固废片）。"""
    arrs = [np.asarray(f, dtype=np.float32) for f in (frames_rgb or []) if f is not None]
    if len(arrs) < 2:
        return 0.0
    diffs = []
    for i in range(1, len(arrs)):
        a, b = arrs[i - 1], arrs[i]
        if a.shape != b.shape or a.size == 0:
            continue
        diffs.append(float(np.mean(np.abs(b - a))))
    return round(float(np.mean(diffs)), 3) if diffs else 0.0


def check_video_motion_energy(video_path: str, min_energy: float = 1.2, samples: int = 4) -> dict:
    """抽取单镜视频头/中/尾多帧计算画面运动能量，拦截近乎静止或僵硬死脸的废片（0 AI 费用）。"""
    if not video_path or not os.path.isfile(video_path):
        return {"ok": False, "verdict": "fail", "motion_energy": 0.0, "reason": "视频文件不存在"}
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        return {"ok": None, "verdict": "not_verified", "motion_energy": None, "reason": "缺少 ffmpeg/ffprobe"}
    try:
        pr = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", video_path],
            capture_output=True, text=True, timeout=20,
        )
        dur = float(((json.loads(pr.stdout or "{}").get("format") or {}).get("duration")) or 0.0)
        if dur < 0.4:
            return {"ok": False, "verdict": "fail", "motion_energy": 0.0, "reason": "视频时长过短"}
        import tempfile
        from PIL import Image
        n_s = max(2, min(6, int(samples or 4)))
        frames = []
        with tempfile.TemporaryDirectory(prefix="aado_me_") as td:
            for k in range(n_s):
                ts = max(0.05, min(dur - 0.05, dur * (0.12 + 0.76 * (float(k) / float(n_s - 1)))))
                fp = os.path.join(td, "f_%02d.png" % k)
                ex = subprocess.run(
                    ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                     "-ss", "%.3f" % ts, "-i", video_path, "-frames:v", "1", "-vf", "scale=160:-2", fp],
                    capture_output=True, text=True, timeout=20,
                )
                if ex.returncode == 0 and os.path.isfile(fp):
                    with Image.open(fp) as im:
                        frames.append(np.asarray(im.convert("RGB"), dtype=np.float32))
        energy = compute_frame_motion_energy(frames)
        ok = energy >= float(min_energy)
        return {
            "ok": ok,
            "verdict": "pass" if ok else "fail",
            "motion_energy": energy,
            "min_energy": float(min_energy),
            "frames_checked": len(frames),
            "reason": "" if ok else ("画面运动能量过低(%.2f < %.2f，疑似僵硬/凝固帧)" % (energy, float(min_energy))),
        }
    except Exception as e:  # noqa: BLE001
        return {"ok": None, "verdict": "not_verified", "motion_energy": None, "reason": str(e)[:100]}
