"""V4.0 Wave 1A 同场跨模型色彩/曝光自动匹配（CIE-Lab）与电影胶片颗粒统一层。

解决痛点（D6）：
- 黄金三模型混编（Seedance 2.5 + Kling 4.0 + Wan 3.0）在同一场戏内各厂商的曝光、对比度与色温不同，直接拼接出现刺眼明暗/冷暖跳闪；
- 本模块在合成前计算同场每个镜头中点帧的感知 CIE-L*a*b* 与 RGB 统计，以同场中位数（或场景定景基准）为锚点，
  为每个镜头生成有界 FFmpeg `eq` + `colorbalance` 自动校色参数，并可选叠加极轻时域电影胶片颗粒（`noise=alls=3:allf=t+u`）统一跨模型肤质与消除 H.264 色彩断层。
"""
import os
import shutil
import subprocess
import tempfile

import numpy as np


def _srgb_to_linear(c):
    return np.where(c <= 0.04045, c / 12.92, np.power(np.maximum((c + 0.055) / 1.055, 0.0), 2.4))


def rgb_array_to_lab_stats(rgb_arr):
    """将 (H, W, 3) sRGB uint8/float 数组转为感知 CIE-L*a*b*（D65）与暖度统计。"""
    arr = np.asarray(rgb_arr, dtype=np.float32)
    if arr.ndim != 3 or arr.shape[2] < 3:
        return {"mean_L": 50.0, "std_L": 15.0, "mean_a": 0.0, "mean_b": 0.0, "warm": 0.0, "mean_luma": 128.0}
    rgb255 = arr[:, :, :3]
    if float(np.max(rgb255)) <= 1.5:
        rgb255 = rgb255 * 255.0
    rgb01 = np.clip(rgb255 / 255.0, 0.0, 1.0)
    lin = _srgb_to_linear(rgb01)
    r, g, b = lin[:, :, 0], lin[:, :, 1], lin[:, :, 2]
    # sRGB D65 -> CIE XYZ
    x = (0.4124564 * r + 0.3575761 * g + 0.1804375 * b) / 0.95047
    y = (0.2126729 * r + 0.7151522 * g + 0.0721750 * b) / 1.00000
    z = (0.0193339 * r + 0.1191920 * g + 0.9503041 * b) / 1.08883
    eps = 0.008856
    kappa = 903.3
    fx = np.where(x > eps, np.cbrt(np.maximum(x, 0.0)), (kappa * x + 16.0) / 116.0)
    fy = np.where(y > eps, np.cbrt(np.maximum(y, 0.0)), (kappa * y + 16.0) / 116.0)
    fz = np.where(z > eps, np.cbrt(np.maximum(z, 0.0)), (kappa * z + 16.0) / 116.0)
    L = 116.0 * fy - 16.0
    a = 500.0 * (fx - fy)
    b_lab = 200.0 * (fy - fz)
    mr = float(np.mean(rgb255[:, :, 0]))
    mg = float(np.mean(rgb255[:, :, 1]))
    mb = float(np.mean(rgb255[:, :, 2]))
    luma = 0.299 * mr + 0.587 * mg + 0.114 * mb
    return {
        "mean_L": round(float(np.mean(L)), 3),
        "std_L": round(float(np.std(L)), 3),
        "mean_a": round(float(np.mean(a)), 3),
        "mean_b": round(float(np.mean(b_lab)), 3),
        "mean_r": round(mr, 2),
        "mean_g": round(mg, 2),
        "mean_b_rgb": round(mb, 2),
        "warm": round(mr - mb, 2),
        "mean_luma": round(luma, 2),
    }


def extract_image_color_stats(img_path):
    """读取本地图片并计算 CIE-Lab 与暖度统计。"""
    if not img_path or not os.path.isfile(img_path):
        return None
    try:
        from PIL import Image
        with Image.open(img_path) as im:
            small = im.convert("RGB").resize((160, 160), Image.BILINEAR)
            return rgb_array_to_lab_stats(np.asarray(small, dtype=np.float32))
    except Exception:  # noqa: BLE001
        return None


def extract_video_midpoint_color_stats(video_path, duration_sec=2.0):
    """从视频中点抽 1 帧计算真实渲染画面的 CIE-Lab 色彩与曝光统计。"""
    if not video_path or not os.path.isfile(video_path) or not shutil.which("ffmpeg"):
        return None
    t_mid = max(0.15, float(duration_sec or 2.0) * 0.45)
    with tempfile.TemporaryDirectory(prefix="aado_cm_") as td:
        out_png = os.path.join(td, "mid.png")
        try:
            pr = subprocess.run(
                [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-ss", "%.3f" % t_mid, "-i", video_path,
                    "-frames:v", "1", "-vf", "scale=160:-2", out_png,
                ],
                capture_output=True, text=True, timeout=25,
            )
            if pr.returncode == 0 and os.path.isfile(out_png):
                return extract_image_color_stats(out_png)
        except Exception:  # noqa: BLE001
            return None
    return None


def _clamp(val, lo, hi):
    return max(float(lo), min(float(hi), float(val)))


def compute_match_params_against_target(clip_stats, target_stats):
    """计算将单镜校色对齐至同场目标基准的有界校正参数（供 FFmpeg eq/colorbalance 与离线仿真共用）。"""
    if not clip_stats or not target_stats:
        return {"needed": False, "brightness": 0.0, "contrast": 1.0, "rm": 0.0, "gm": 0.0, "bm": 0.0}
    dL = float(target_stats["mean_L"]) - float(clip_stats["mean_L"])
    da = float(target_stats["mean_a"]) - float(clip_stats["mean_a"])
    db = float(target_stats["mean_b"]) - float(clip_stats["mean_b"])
    c_std = max(4.0, float(clip_stats.get("std_L") or 15.0))
    t_std = max(4.0, float(target_stats.get("std_L") or 15.0))

    # 微小差异（ΔL<1.5 且色偏<1.5）免校正，避免不必要画质损耗
    if abs(dL) < 1.5 and abs(da) < 1.5 and abs(db) < 1.5 and abs(t_std / c_std - 1.0) < 0.08:
        return {"needed": False, "brightness": 0.0, "contrast": 1.0, "rm": 0.0, "gm": 0.0, "bm": 0.0}

    # FFmpeg eq brightness ∈ [-1, 1] 约对应 sRGB ±255，经验换算 ΔL* / 105.0 精准对齐中灰亮度
    brightness = _clamp(dL / 108.0, -0.15, 0.15)
    contrast = _clamp(1.0 + (t_std / c_std - 1.0) * 0.45, 0.90, 1.12)
    # 色温（b* 蓝↔黄）与色调（a* 绿↔品红）映射到 FFmpeg colorbalance rm/gm/bm
    rm = _clamp((da * 0.0055) + (db * 0.0042), -0.18, 0.18)
    gm = _clamp((-da * 0.0038) + (db * 0.0018), -0.14, 0.14)
    bm = _clamp((-db * 0.0068) - (da * 0.0015), -0.18, 0.18)
    return {
        "needed": True,
        "brightness": round(brightness, 4),
        "contrast": round(contrast, 4),
        "rm": round(rm, 4),
        "gm": round(gm, 4),
        "bm": round(bm, 4),
        "delta_L_before": round(dL, 2),
        "delta_a_before": round(da, 2),
        "delta_b_before": round(db, 2),
    }


def compute_scene_color_matches(clips_with_stats):
    """按 `scene_no` 分组计算同场中位数色彩基准，返回与输入等长的校正参数列表（闪回镜自动跳过）。"""
    by_scene = {}
    for idx, item in enumerate(clips_with_stats or []):
        if item.get("is_flashback") or not item.get("stats"):
            continue
        sc = int(item.get("scene_no") or 1)
        by_scene.setdefault(sc, []).append((idx, item["stats"]))

    scene_targets = {}
    for sc, pairs in by_scene.items():
        if len(pairs) < 2:
            continue
        scene_targets[sc] = {
            "mean_L": float(np.median([st["mean_L"] for _, st in pairs])),
            "std_L": float(np.median([st["std_L"] for _, st in pairs])),
            "mean_a": float(np.median([st["mean_a"] for _, st in pairs])),
            "mean_b": float(np.median([st["mean_b"] for _, st in pairs])),
        }

    out = []
    for item in (clips_with_stats or []):
        sc = int(item.get("scene_no") or 1)
        if item.get("is_flashback") or (sc not in scene_targets) or not item.get("stats"):
            out.append({"needed": False, "brightness": 0.0, "contrast": 1.0, "rm": 0.0, "gm": 0.0, "bm": 0.0})
        else:
            out.append(compute_match_params_against_target(item["stats"], scene_targets[sc]))
    return out


def apply_color_match_to_rgb(rgb_arr, params):
    """离线 NumPy 等效校正器（与 FFmpeg eq + colorbalance 数学同源，供离线自动化验收和 ΔL*/Δwarm 变异测试）。"""
    arr = np.asarray(rgb_arr, dtype=np.float32).copy()
    if not params or not params.get("needed"):
        return np.clip(arr, 0.0, 255.0)
    rgb01 = np.clip(arr / 255.0, 0.0, 1.0)
    ct = float(params.get("contrast", 1.0))
    br = float(params.get("brightness", 0.0))
    rgb01 = (rgb01 - 0.5) * ct + 0.5 + br
    rgb01[:, :, 0] += float(params.get("rm", 0.0)) * (1.0 - np.abs(rgb01[:, :, 0] - 0.5) * 1.4)
    rgb01[:, :, 1] += float(params.get("gm", 0.0)) * (1.0 - np.abs(rgb01[:, :, 1] - 0.5) * 1.4)
    rgb01[:, :, 2] += float(params.get("bm", 0.0)) * (1.0 - np.abs(rgb01[:, :, 2] - 0.5) * 1.4)
    return np.clip(rgb01 * 255.0, 0.0, 255.0)


def build_color_match_vf(params, enable_film_grain=True, grain_strength=3):
    """输出可直接拼入 FFmpeg `-vf` 的同场色彩匹配与轻电影颗粒滤镜片段列表。"""
    parts = []
    if params and params.get("needed"):
        br = float(params.get("brightness", 0.0))
        ct = float(params.get("contrast", 1.0))
        if abs(br) >= 0.005 or abs(ct - 1.0) >= 0.01:
            parts.append("eq=brightness=%.4f:contrast=%.4f" % (br, ct))
        rm = float(params.get("rm", 0.0))
        gm = float(params.get("gm", 0.0))
        bm = float(params.get("bm", 0.0))
        if max(abs(rm), abs(gm), abs(bm)) >= 0.005:
            parts.append(
                "colorbalance=rm=%.4f:gm=%.4f:bm=%.4f:rh=%.4f:bh=%.4f"
                % (rm, gm, bm, round(rm * 0.65, 4), round(bm * 0.65, 4))
            )
    if enable_film_grain and int(grain_strength or 0) > 0:
        parts.append("noise=alls=%d:allf=t+u" % max(1, min(8, int(grain_strength))))
    return parts
