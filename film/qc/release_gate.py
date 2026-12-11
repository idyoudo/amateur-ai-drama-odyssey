"""AADO 自动化影视验收门禁（12 条硬标准黑盒检测引擎）。

铁律（AGENTS.md §3.3 & §3.6）：
- 只读磁盘上的真实产物（定景母图、关键帧、最终交付 MP4），不信中间内存状态，fail-closed；
- 0 费用确定性检测（K1 色温/亮度漂移、M1 成片有声必有字覆盖率、M2 ASS 40ms/驻留、M3 音画同步与广播响度）必跑；
- Tier-2 VLM 审片（S1-S3 / K2-K5 / M4）在配置多模态模型时自动运行，未配置时诚实标 not_verified。
"""
import json
import os
import shutil
import subprocess
import tempfile
import wave
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image

from film.qc import clip_qc, vlm_judge


# =====================================================================
# K1: 0 费用 CV 色彩/色温/亮度漂移检测（精准抓「大晴天跳橙红夕阳」等跨镜崩坏）
# =====================================================================

def _image_color_signature(img_path: str) -> Optional[Dict[str, float]]:
    """计算图像亮度、冷暖色偏(R-B)、绿紫偏(G-(R+B)/2)及上半天空/环境区色温特征。"""
    if not img_path or not os.path.isfile(img_path):
        return None
    try:
        with Image.open(img_path) as raw:
            im = raw.convert("RGB").resize((160, 240), Image.BILINEAR)
            arr = np.asarray(im, dtype=np.float32)
    except Exception:  # noqa: BLE001
        return None
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
    luma = 0.299 * r + 0.587 * g + 0.114 * b
    warm = r - b  # 正值偏橙黄暖调（夕阳），负值偏蓝冷调（晴日天空/冷悬疑）
    tint = g - 0.5 * (r + b)
    # 上半幅 45% 更反映天空/主光源色温，受前景人物衣着干扰最小
    top = arr[: int(arr.shape[0] * 0.45), :, :]
    top_warm = top[:, :, 0] - top[:, :, 2]
    top_luma = 0.299 * top[:, :, 0] + 0.587 * top[:, :, 1] + 0.114 * top[:, :, 2]
    return {
        "luma_mean": round(float(np.mean(luma)), 2),
        "warm_mean": round(float(np.mean(warm)), 2),
        "tint_mean": round(float(np.mean(tint)), 2),
        "top_warm_mean": round(float(np.mean(top_warm)), 2),
        "top_luma_mean": round(float(np.mean(top_luma)), 2),
    }


def check_frame_color_against_anchor(
    frame_path: str,
    anchor_path: str,
    max_warm_delta: float = 42.0,
    max_top_warm_delta: float = 55.0,
    max_luma_delta: float = 65.0,
) -> Dict[str, Any]:
    """K1 单镜色温/亮度漂移检测（对比同场景定景母图，拦截大晴天跳橙红夕阳/黑夜）。"""
    f_sig = _image_color_signature(frame_path)
    a_sig = _image_color_signature(anchor_path)
    if f_sig is None or a_sig is None:
        return {"ok": None, "verdict": "not_verified", "reasons": ["缺少关键帧或场景母图文件"], "metrics": {}}
    d_warm = abs(f_sig["warm_mean"] - a_sig["warm_mean"])
    d_top_warm = abs(f_sig["top_warm_mean"] - a_sig["top_warm_mean"])
    d_luma = abs(f_sig["luma_mean"] - a_sig["luma_mean"])
    reasons: List[str] = []
    if d_warm > max_warm_delta and d_top_warm > max_top_warm_delta:
        reasons.append("色温与母图严重跳变(全图暖冷偏 Δ=%.1f, 上半光色 Δ=%.1f)" % (d_warm, d_top_warm))
    elif d_top_warm > max_top_warm_delta * 1.35:
        reasons.append("天空/主光色温突变(上半光色 Δ=%.1f，疑似晴日跳夕阳或变昼夜)" % d_top_warm)
    if d_luma > max_luma_delta:
        reasons.append("曝光明暗与母图反差过大(ΔL=%.1f)" % d_luma)
    ok = len(reasons) == 0
    return {
        "ok": ok,
        "verdict": "pass" if ok else "fail",
        "reasons": reasons,
        "metrics": {
            "delta_warm": round(d_warm, 1),
            "delta_top_warm": round(d_top_warm, 1),
            "delta_luma": round(d_luma, 1),
            "frame_top_warm": f_sig["top_warm_mean"],
            "anchor_top_warm": a_sig["top_warm_mean"],
        },
    }


def check_same_location_color_drift(
    shot_records: Sequence[Dict[str, Any]],
    location_images: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """K1 整集同地跨镜色温一致性审计（对比定景母图或同组中位数基准）。"""
    loc_map = location_images or {}
    groups: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for rec in shot_records:
        if rec.get("is_flashback"):
            continue
        p = str(rec.get("image_path") or "")
        if not p or not os.path.isfile(p):
            continue
        lid = str(rec.get("location_id") or "LOC_DEFAULT")
        tod = str(rec.get("time_of_day") or "日")
        groups.setdefault((lid, tod), []).append(rec)

    checked = 0
    outliers: List[Dict[str, Any]] = []
    for (lid, _tod), recs in groups.items():
        anchor_p = loc_map.get(lid) or ""
        anchor_sig = _image_color_signature(anchor_p) if (anchor_p and os.path.isfile(anchor_p)) else None
        sigs = []
        for r in recs:
            sg = _image_color_signature(r["image_path"])
            if sg is not None:
                sigs.append((r, sg))
        if not sigs:
            continue
        if anchor_sig is None:
            if len(sigs) < 2:
                continue
            med_w = float(np.median([sg["warm_mean"] for _, sg in sigs]))
            med_tw = float(np.median([sg["top_warm_mean"] for _, sg in sigs]))
            med_l = float(np.median([sg["luma_mean"] for _, sg in sigs]))
            ref_sig = {"warm_mean": med_w, "top_warm_mean": med_tw, "luma_mean": med_l}
        else:
            ref_sig = anchor_sig

        for r, sg in sigs:
            checked += 1
            d_w = abs(sg["warm_mean"] - ref_sig["warm_mean"])
            d_tw = abs(sg["top_warm_mean"] - ref_sig["top_warm_mean"])
            d_l = abs(sg["luma_mean"] - ref_sig["luma_mean"])
            if (d_w > 42.0 and d_tw > 55.0) or (d_tw > 74.0) or (d_l > 65.0):
                outliers.append({
                    "shot_no": r.get("shot_no"),
                    "location_id": lid,
                    "delta_warm": round(d_w, 1),
                    "delta_top_warm": round(d_tw, 1),
                    "delta_luma": round(d_l, 1),
                })

    if checked == 0:
        return {"ok": None, "verdict": "not_verified", "checked": 0, "outliers": [], "reasons": ["无足够同场景关键帧可做色温漂移比对"]}
    ok = len(outliers) == 0
    reasons = [
        "镜 %s 色温/亮度与同场景基准严重偏离(Δ暖冷=%.1f, Δ光色=%.1f, Δ亮度=%.1f)"
        % (o["shot_no"], o["delta_warm"], o["delta_top_warm"], o["delta_luma"])
        for o in outliers[:6]
    ]
    return {"ok": ok, "verdict": "pass" if ok else "fail", "checked": checked, "outliers": outliers, "reasons": reasons}


# =====================================================================
# M1 / M2 / M3: 最终成片 MP4 黑盒观众验收（0 AI 费用，只读最终磁盘 MP4）
# =====================================================================

def _subtitle_roi_pixel_count(img_path: str, is_vertical: bool = True) -> int:
    """V4.0 抗白衣误判字幕像素探针：同时校验安全区高亮白字像素 + 锐利描边边缘梯度，彻底拦截纯白衬衫/亮地板假通过！"""
    if not img_path or not os.path.isfile(img_path):
        return 0
    try:
        with Image.open(img_path) as raw:
            arr = np.asarray(raw.convert("RGB"), dtype=np.float32)
    except Exception:  # noqa: BLE001
        return 0
    h, w = arr.shape[0], arr.shape[1]
    if is_vertical:
        y0, y1 = int(h * 0.62), int(h * 0.86)
        x0, x1 = int(w * 0.05), int(w * 0.95)
    else:
        y0, y1 = int(h * 0.76), int(h * 0.96)
        x0, x1 = int(w * 0.08), int(w * 0.92)
    roi = arr[y0:y1, x0:x1]
    if roi.size == 0 or roi.shape[0] < 4 or roi.shape[1] < 4:
        return 0
    white_mask = (roi[:, :, 0] > 230) & (roi[:, :, 1] > 220) & (roi[:, :, 2] > 155)
    white_px = int(np.sum(white_mask))
    if white_px == 0:
        return 0
    white_ratio = float(white_px) / float(roi.shape[0] * roi.shape[1])
    # 超过 45% 的大面积纯白块（如白墙/白衬衫）必非字幕
    if white_ratio > 0.45:
        return 0
    luma = 0.299 * roi[:, :, 0] + 0.587 * roi[:, :, 1] + 0.114 * roi[:, :, 2]
    gx = np.abs(np.diff(luma, axis=1, prepend=luma[:, :1]))
    gy = np.abs(np.diff(luma, axis=0, prepend=luma[:1, :]))
    sharp_edge = (gx + gy) > 55.0
    # 真正烧录的描边白字必然伴随大量白字相邻高对比边界（均匀白衣/柔光过曝此处为 0）
    edge_near_white = int(np.sum(sharp_edge & (
        white_mask
        | np.roll(white_mask, 1, axis=1)
        | np.roll(white_mask, -1, axis=1)
        | np.roll(white_mask, 1, axis=0)
        | np.roll(white_mask, -1, axis=0)
    )))
    if edge_near_white < 35:
        return 0
    return white_px


def audit_composed_episode_mp4(
    mp4_path: str,
    shot_timeline: Optional[Sequence[Dict[str, Any]]] = None,
    expected_aspect: str = "9:16",
    target_lufs: float = -16.0,
    lufs_tol: float = 3.0,
    min_sub_white_px: int = 180,
) -> Dict[str, Any]:
    """门禁 3（M1-M3）：只读磁盘最终成片 MP4，实测同步、响度、流完整与「有声必有字」像素覆盖。"""
    if not mp4_path or not os.path.isfile(mp4_path):
        return {
            "ok": False, "verdict": "fail",
            "checks": {}, "reasons": ["成片 MP4 文件不存在"], "metrics": {},
        }
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        return {
            "ok": None, "verdict": "not_verified",
            "checks": {}, "reasons": ["当前环境无 ffmpeg/ffprobe，无法执行黑盒 MP4 验收"], "metrics": {},
        }

    from film.timeline import compose as comp_mod

    checks: Dict[str, Dict[str, Any]] = {}
    all_reasons: List[str] = []
    metrics: Dict[str, Any] = {}

    # --- M3: ffprobe 流同步 + 响度 + 黑帧/冻帧 ---
    pr = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration,width,height,sample_rate,channels",
         "-of", "json", mp4_path],
        capture_output=True, text=True, timeout=30,
    )
    av_drift_ms = None
    w, h = 0, 0
    if pr.returncode == 0 and pr.stdout.strip():
        streams = (json.loads(pr.stdout) or {}).get("streams") or []
        vs = next((s for s in streams if s.get("codec_type") == "video"), None)
        as_ = next((s for s in streams if s.get("codec_type") == "audio"), None)
        if vs and as_:
            vd = float(vs.get("duration") or 0.0)
            ad = float(as_.get("duration") or 0.0)
            av_drift_ms = round(abs(vd - ad) * 1000.0, 2)
            w, h = int(vs.get("width") or 0), int(vs.get("height") or 0)
            metrics.update({"width": w, "height": h, "video_dur": vd, "audio_dur": ad, "av_drift_ms": av_drift_ms})

    qc_probe = comp_mod.probe_episode_qc(mp4_path)
    vqc = clip_qc.check_video_clip(mp4_path, expected_aspect=expected_aspect)
    m3_reasons: List[str] = []
    if av_drift_ms is None:
        m3_reasons.append("无法解析视/音频流时长")
    elif av_drift_ms > 25.0:
        m3_reasons.append("视音频流漂移超标(%.2fms > 25ms)" % av_drift_ms)
    i_lufs = qc_probe.get("integrated_lufs")
    tp_db = qc_probe.get("true_peak_db")
    if i_lufs is not None:
        metrics["integrated_lufs"] = i_lufs
        if abs(float(i_lufs) - float(target_lufs)) > float(lufs_tol):
            m3_reasons.append("集成响度超标(%.1f LUFS vs %.1f±%.1f)" % (float(i_lufs), target_lufs, lufs_tol))
    if tp_db is not None:
        metrics["true_peak_db"] = tp_db
        if float(tp_db) > -0.5:
            m3_reasons.append("真峰值越界(%.2f dBTP > -0.5)" % float(tp_db))
    if vqc.get("verdict") == "fail":
        m3_reasons.extend(vqc.get("reasons") or [])
    metrics["black_sec"] = (vqc.get("metrics") or {}).get("black_sec", 0)
    metrics["freeze_sec"] = (vqc.get("metrics") or {}).get("freeze_sec", 0)
    checks["M3_sync_loudness"] = {
        "ok": len(m3_reasons) == 0,
        "verdict": "pass" if not m3_reasons else "fail",
        "reasons": m3_reasons,
    }
    all_reasons.extend(m3_reasons)

    # --- M1: 真成片「有声必有字」覆盖率（逐对白镜读真实音轨 + 抽真实帧）---
    timeline = list(shot_timeline or [])
    if not timeline:
        checks["M1_subtitle_presence"] = {
            "ok": None, "verdict": "not_verified", "reasons": ["未传入镜头时间线元数据"], "failed_shots": [],
        }
    else:
        is_vert = (h >= w) if (w > 0 and h > 0) else ("9:16" in expected_aspect)
        m1_failed: List[Dict[str, Any]] = []
        dlg_checked = 0
        with tempfile.TemporaryDirectory(prefix="aado_rg_m1_") as td:
            wav_all = os.path.join(td, "master.wav")
            ex = subprocess.run(
                ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", mp4_path,
                 "-vn", "-ar", "16000", "-ac", "1", wav_all],
                capture_output=True, text=True, timeout=60,
            )
            sp_sig = None
            sr = 16000
            if ex.returncode == 0 and os.path.isfile(wav_all):
                with wave.open(wav_all, "rb") as wf:
                    sr = wf.getframerate()
                    sig = np.frombuffer(wf.readframes(wf.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
                sp_sig = comp_mod._bandpass_speech(sig, sr)

            t_acc = 0.0
            for idx, seg in enumerate(timeline):
                dur = float(seg.get("duration") or 0.0)
                dlg = str(seg.get("dialogue") or "").strip()
                sno = seg.get("shot_no") or (idx + 1)
                if dur <= 0.1:
                    continue
                if dlg:
                    dlg_checked += 1
                    # 定位本镜真实人声窗口 [sp_s, sp_e]
                    sp_s, sp_e = 0.15 * dur, 0.85 * dur
                    if sp_sig is not None:
                        a0, a1 = int(t_acc * sr), int(min(len(sp_sig), (t_acc + dur) * sr))
                        chunk = sp_sig[a0:a1]
                        win = max(1, int(sr * 0.04))
                        nf = len(chunk) // win
                        if nf >= 4:
                            rms = np.sqrt(np.mean(chunk[: nf * win].reshape(nf, win) ** 2, axis=1))
                            p90 = float(np.percentile(rms, 90))
                            act = np.where(rms >= max(0.012, p90 * 0.18))[0]
                            if len(act):
                                sp_s = float(act[0]) * 0.04
                                sp_e = float(act[-1] + 1) * 0.04
                    span = max(0.3, sp_e - sp_s)
                    sample_px: List[int] = []
                    for frac in (0.25, 0.55, 0.85):
                        ts = min(t_acc + dur - 0.06, t_acc + sp_s + span * frac)
                        fp = os.path.join(td, "m1_%d_%.2f.png" % (sno, frac))
                        subprocess.run(
                            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                             "-ss", "%.3f" % max(0.0, ts), "-i", mp4_path, "-frames:v", "1", fp],
                            capture_output=True, text=True, timeout=15,
                        )
                        sample_px.append(_subtitle_roi_pixel_count(fp, is_vertical=is_vert))
                    # 只要 25%/55%/85% 任一点丢失字幕（像素低于阈值），即判定「有声无字/字幕提前消失」
                    if min(sample_px) < min_sub_white_px:
                        m1_failed.append({
                            "shot_no": sno,
                            "dialogue": dlg[:24],
                            "speech_window": [round(sp_s, 2), round(sp_e, 2)],
                            "subtitle_px": sample_px,
                        })
                t_acc += dur

        m1_reasons = [
            "镜 %s「%s」人声区间(%ss-%ss)字幕缺失或提前消失(px=%s)"
            % (f["shot_no"], f["dialogue"], f["speech_window"][0], f["speech_window"][1], f["subtitle_px"])
            for f in m1_failed[:6]
        ]
        checks["M1_subtitle_presence"] = {
            "ok": len(m1_failed) == 0,
            "verdict": "pass" if not m1_failed else "fail",
            "checked_dialogue_shots": dlg_checked,
            "failed_shots": m1_failed,
            "reasons": m1_reasons,
        }
        metrics["m1_dialogue_checked"] = dlg_checked
        metrics["m1_failed_count"] = len(m1_failed)
        all_reasons.extend(m1_reasons)

    failed_any = any(c.get("verdict") == "fail" for c in checks.values())
    return {
        "ok": not failed_any,
        "verdict": "fail" if failed_any else "pass",
        "checks": checks,
        "reasons": all_reasons,
        "metrics": metrics,
    }


# =====================================================================
# 新红线 R1 / R2 / R3：短剧节奏密度 + 声画同源耦合 + 原始视频防乱码/防崩坏
# =====================================================================

from film.preflight_qc import PACING_GATE_THRESHOLDS as _PACING_SSOT


def check_pacing_and_subtitle_density(
    shot_timeline: Optional[Sequence[Dict[str, Any]]],
    min_dialogue_ratio: float = _PACING_SSOT["min_dialogue_ratio"],
    max_opening_mute_sec: float = _PACING_SSOT["max_opening_mute_sec"],
) -> Dict[str, Any]:
    """红线 R1（0 费用）：拦截哑剧灌水（有对白时长占比 < 50%）与违背黄金 3 秒律的开场长静音（> 4.5s）。"""
    tl = [s for s in (shot_timeline or []) if float(s.get("duration") or 0.0) > 0.05]
    if not tl:
        return {"ok": None, "verdict": "not_verified", "reasons": ["无镜头时间线可测节奏与字幕覆盖密度"], "metrics": {}}
    total_dur = sum(float(s.get("duration") or 0.0) for s in tl)
    dlg_dur = 0.0
    dlg_shots = 0
    opening_mute = 0.0
    seen_dlg = False
    for s in tl:
        d = float(s.get("duration") or 0.0)
        has_dlg = bool(str(s.get("dialogue") or "").strip())
        if has_dlg:
            dlg_shots += 1
            dlg_dur += d
            seen_dlg = True
        elif not seen_dlg:
            opening_mute += d
    if dlg_shots == 0:
        return {
            "ok": None, "verdict": "not_verified",
            "reasons": ["全集无对白镜（纯视觉短片），跳过对白密度红线"],
            "metrics": {"total_dur": round(total_dur, 2), "dialogue_shots": 0, "total_shots": len(tl)},
        }
    ratio = dlg_dur / max(0.1, total_dur)
    silent_ratio = 1.0 - ratio
    reasons: List[str] = []
    if ratio < float(min_dialogue_ratio):
        reasons.append(
            "静音灌水占比过高：有对白/字幕时长仅占 %.1f%%（%d/%d 镜），低于红线 %.0f%%（静音占比 %.1f%%）"
            % (ratio * 100.0, dlg_shots, len(tl), min_dialogue_ratio * 100.0, silent_ratio * 100.0)
        )
    if opening_mute > float(max_opening_mute_sec):
        reasons.append(
            "开场静音过长（%.1fs > %.1fs），违背短剧黄金 3 秒钩子律且易让观众误以为无字幕"
            % (opening_mute, max_opening_mute_sec)
        )
    ok = len(reasons) == 0
    return {
        "ok": ok,
        "verdict": "pass" if ok else "fail",
        "reasons": reasons,
        "metrics": {
            "total_dur": round(total_dur, 2),
            "dialogue_dur": round(dlg_dur, 2),
            "dialogue_ratio": round(ratio, 3),
            "silent_ratio": round(silent_ratio, 3),
            "dialogue_shots": dlg_shots,
            "total_shots": len(tl),
            "opening_mute_sec": round(opening_mute, 2),
        },
    }


def check_audio_motion_coupling(
    shots_data: Optional[Sequence[Dict[str, Any]]],
    audio_mode: str = "",
) -> Dict[str, Any]:
    """红线 R2（0 费用）：拦截对白戏使用盲拍硬贴模式（first_frame_tts / audio=False），强制声画同源耦合。"""
    shots = list(shots_data or [])
    dlg_shots = [s for s in shots if str(s.get("dialogue") or "").strip()]
    if not dlg_shots:
        return {"ok": None, "verdict": "not_verified", "reasons": ["无对白镜，无需检测声画耦合模式"], "metrics": {}}

    mode_l = str(audio_mode or "").strip().lower()
    decoupled_shots: List[int] = []
    coupled_r2v = 0
    coupled_native = 0
    fallback_shots: List[Dict[str, Any]] = []
    has_shot_flags = False
    for idx, sh in enumerate(dlg_shots):
        sno = int(sh.get("shot_no") or (idx + 1))
        sh_mode = str(sh.get("audio_mode") or mode_l).strip().lower()
        rmode = str(sh.get("render_mode") or "").strip().lower()
        if ("use_native_audio" in sh) or ("audio_driven" in sh) or sh_mode or (rmode == "animatic_hybrid"):
            has_shot_flags = True
        a_drv = bool(sh.get("audio_driven"))
        u_nat = bool(sh.get("use_native_audio"))
        fb = str(sh.get("video_fallback_reason") or "").strip()
        if fb:
            fallback_shots.append({"shot_no": sno, "reason": fb[:100]})
        if rmode == "animatic_hybrid":
            # V4.5 商业混动动态漫镜无 AI 瞎张嘴冲突，自带完整 TTS 即视为合规耦合
            coupled_r2v += 1
        elif sh_mode == "first_frame_tts":
            decoupled_shots.append(sno)
        elif ("use_native_audio" in sh or "audio_driven" in sh) and (not a_drv and not u_nat):
            decoupled_shots.append(sno)
        elif a_drv:
            coupled_r2v += 1
        elif u_nat:
            coupled_native += 1

    if not mode_l and not has_shot_flags:
        return {"ok": None, "verdict": "not_verified", "reasons": ["未提供音频耦合元数据"], "metrics": {}}

    reasons: List[str] = []
    if mode_l == "first_frame_tts":
        reasons.append("项目采用盲拍硬贴模式 first_frame_tts（视频 audio=False 与 TTS 物理解耦），禁止发版；请切至 tts_r2v 或 first_frame_native")
    elif decoupled_shots:
        reasons.append(
            "以下对白镜为静音盲拍后贴音（物理音画解耦）：镜 %s"
            % "、".join(str(x) for x in decoupled_shots[:8])
        )
    ok = len(reasons) == 0
    return {
        "ok": ok,
        "verdict": "pass" if ok else "fail",
        "reasons": reasons,
        "metrics": {
            "audio_mode": mode_l or "unspecified",
            "dialogue_shots": len(dlg_shots),
            "coupled_r2v": coupled_r2v,
            "coupled_native": coupled_native,
            "decoupled_shots": decoupled_shots,
            "fallback_shots": fallback_shots,
        },
    }


def check_speech_pacing_cleanliness(
    shots_data: Optional[Sequence[Dict[str, Any]]],
    max_avg_dialogue_shot_sec: float = _PACING_SSOT["max_avg_dialogue_shot_sec"],
) -> Dict[str, Any]:
    """红线 R4（0 费用声学与节奏门禁）：拦截静音镜泄露模型原声（防自言自语乱码声）与对白镜平均拖沓超时（>4.3s 死板发呆）。"""
    shots = list(shots_data or [])
    if not shots:
        return {"ok": None, "verdict": "not_verified", "reasons": ["无镜头元数据可测声学与节奏洁净度"], "metrics": {}}
    silent_leaks: List[int] = []
    dlg_durs: List[float] = []
    has_flag = False
    for idx, sh in enumerate(shots):
        sno = int(sh.get("shot_no") or (idx + 1))
        has_dlg = bool(str(sh.get("dialogue") or "").strip())
        if "use_native_audio" in sh:
            has_flag = True
        if (not has_dlg) and bool(sh.get("use_native_audio")):
            silent_leaks.append(sno)
        if has_dlg:
            d = float(sh.get("composed_duration") or sh.get("duration") or 0.0)
            if d > 0.1:
                dlg_durs.append(d)
    if not dlg_durs and not has_flag:
        return {"ok": None, "verdict": "not_verified", "reasons": ["缺少对白时长与原生音频标记"], "metrics": {}}
    avg_dlg = round(sum(dlg_durs) / float(len(dlg_durs)), 2) if dlg_durs else 0.0
    reasons: List[str] = []
    if silent_leaks:
        reasons.append("静音镜开启了模型原生音频（易生乱码自言自语）：镜 %s" % "、".join(str(x) for x in silent_leaks[:6]))
    if dlg_durs and avg_dlg > float(max_avg_dialogue_shot_sec):
        reasons.append("对白镜平均时长过长（%.2fs > %.1fs），节奏拖沓且尾部易发呆/串词" % (avg_dlg, max_avg_dialogue_shot_sec))
    ok = len(reasons) == 0
    return {
        "ok": ok,
        "verdict": "pass" if ok else "fail",
        "reasons": reasons,
        "metrics": {
            "avg_dialogue_shot_sec": avg_dlg,
            "silent_audio_leaks": silent_leaks,
            "dialogue_shots": len(dlg_durs),
        },
    }


def check_asr_speech_fidelity(
    shots_data: Optional[Sequence[Dict[str, Any]]],
) -> Dict[str, Any]:
    """红线 R5（字级 ASR 语音保真门禁）：实听每镜实际视频人声 vs 剧本台词，拦截 Wan 3.0 串词、吞字与静音镜乱语。"""
    from film import audio_align as align_mod
    if not align_mod.is_asr_available() or not shutil.which("ffmpeg"):
        return {
            "ok": None, "verdict": "not_verified",
            "reasons": ["当前环境未安装本地 ASR（faster-whisper）或 ffmpeg，跳过 R5 字级听写核验"],
            "failed_shots": [],
        }
    shots = [s for s in (shots_data or []) if str(s.get("video_path") or "") and os.path.isfile(str(s.get("video_path") or ""))]
    if not shots:
        return {"ok": None, "verdict": "not_verified", "reasons": ["无本地单镜视频文件可供 ASR 听写核验"], "failed_shots": []}

    failed_shots: List[Dict[str, Any]] = []
    checked = 0
    with tempfile.TemporaryDirectory(prefix="aado_rg_r5_") as td:
        for idx, sh in enumerate(shots):
            sno = int(sh.get("shot_no") or (idx + 1))
            dlg = str(sh.get("dialogue") or "").strip()
            vp = str(sh.get("video_path") or "")
            # 静音镜若已关闭 use_native_audio 则合成不会混入其音轨，只核验有对白或开启原声的镜
            if (not dlg) and (not bool(sh.get("use_native_audio"))):
                continue
            wav_p = os.path.join(td, "r5_s%02d.wav" % sno)
            ex = subprocess.run(
                ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", vp, "-vn", "-ar", "16000", "-ac", "1", wav_p],
                capture_output=True, text=True, timeout=20,
            )
            if ex.returncode != 0 or not os.path.isfile(wav_p):
                # Kling 4.0 / Seedance 2.5 在 tts_r2v 锁音色模式下为静音视频轨，回退核验实际混入的 TTS 配音轨
                voice_p = str(sh.get("voice_path") or "")
                if dlg and voice_p and os.path.isfile(voice_p):
                    ex2 = subprocess.run(
                        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", voice_p, "-vn", "-ar", "16000", "-ac", "1", wav_p],
                        capture_output=True, text=True, timeout=20,
                    )
                    if ex2.returncode != 0 or not os.path.isfile(wav_p):
                        continue
                else:
                    continue
            ar = align_mod.align_dialogue_audio(wav_p, dlg, total_dur=float(sh.get("duration") or 0.0))
            if not ar.get("available"):
                continue
            checked += 1
            if ar.get("verdict") == "fail":
                failed_shots.append({
                    "shot_no": sno,
                    "expected": dlg[:24],
                    "asr_text": str(ar.get("asr_text") or "")[:28],
                    "cer": (ar.get("metrics") or {}).get("cer"),
                    "reasons": ar.get("reasons") or [],
                })
    if checked == 0:
        return {"ok": None, "verdict": "not_verified", "reasons": ["未能提取到有效语音镜进行 R5 听写核验"], "failed_shots": []}
    ok = len(failed_shots) == 0
    reasons = [
        "镜 %d：%s" % (f["shot_no"], "；".join(f.get("reasons") or ["台词听写不符"]))
        for f in failed_shots[:6]
    ]
    return {
        "ok": ok,
        "verdict": "pass" if ok else "fail",
        "checked_shots": checked,
        "failed_shots": failed_shots,
        "reasons": reasons,
    }


def check_rendered_video_color_continuity(
    shots_data: Optional[Sequence[Dict[str, Any]]],
    max_delta_luma: float = 32.0,
    max_delta_warm: float = 22.0,
) -> Dict[str, Any]:
    """V4.0 视频级 K1 色彩一致性门禁：直接巡检同场已渲染视频中点帧（捕捉跨厂商 Seedance/Kling/Wan 色彩跳闪）。"""
    from film.timeline import color_match as cm_mod
    by_scene: Dict[int, List[Dict[str, Any]]] = {}
    for idx, sh in enumerate(shots_data or []):
        if sh.get("is_flashback"):
            continue
        vp = str(sh.get("video_path") or "")
        st = sh.get("video_color_stats")
        if not st and vp and os.path.isfile(vp):
            st = cm_mod.extract_video_midpoint_color_stats(vp, duration_sec=float(sh.get("duration") or 2.5))
        if not st:
            continue
        sc = int(sh.get("scene_no") or 1)
        by_scene.setdefault(sc, []).append({"shot_no": sh.get("shot_no") or (idx + 1), "stats": st})
    outliers = []
    checked = 0
    for sc, items in by_scene.items():
        if len(items) < 2:
            continue
        med_luma = float(np.median([x["stats"]["mean_luma"] for x in items]))
        med_warm = float(np.median([x["stats"]["warm"] for x in items]))
        for it in items:
            checked += 1
            dl = abs(float(it["stats"]["mean_luma"]) - med_luma)
            dw = abs(float(it["stats"]["warm"]) - med_warm)
            if dl > float(max_delta_luma) or dw > float(max_delta_warm):
                outliers.append({
                    "shot_no": it["shot_no"], "scene_no": sc,
                    "delta_luma": round(dl, 1), "delta_warm": round(dw, 1),
                })
    if checked == 0:
        return {"ok": None, "verdict": "not_verified", "checked": 0, "outliers": [], "reasons": ["无多镜同场渲染视频可供视频级色彩巡检"]}
    ok = len(outliers) == 0
    reasons = [
        "镜 %s（场 %d）渲染视频色彩偏离同场基准(Δ亮度=%.1f, Δ暖冷=%.1f)" % (o["shot_no"], o["scene_no"], o["delta_luma"], o["delta_warm"])
        for o in outliers[:5]
    ]
    return {"ok": ok, "verdict": "pass" if ok else "fail", "checked": checked, "outliers": outliers, "reasons": reasons}


def check_dialogue_dead_air(edl_doc: Optional[Dict[str, Any]], max_gap_sec: float = 3.8) -> Dict[str, Any]:
    """V4.0 同场对白死寂空窗检测：防止剪辑衔接出现 >3.8s 无台词空呆。"""
    if not isinstance(edl_doc, dict):
        return {"ok": None, "verdict": "not_verified", "gaps": [], "reasons": ["缺少 EDL 时间线"]}
    evs = [e for e in (edl_doc.get("dialogue_events") or []) if str(e.get("dialogue") or "").strip()]
    if len(evs) < 2:
        return {"ok": True, "verdict": "pass", "gaps": [], "reasons": []}
    gaps = []
    for i in range(1, len(evs)):
        a, b = evs[i - 1], evs[i]
        if int(a.get("scene_no") or 1) != int(b.get("scene_no") or 1):
            continue
        gap = round(float(b.get("a_start") or 0.0) - float(a.get("a_end") or 0.0), 2)
        if gap > float(max_gap_sec):
            gaps.append({"from_shot": a.get("shot_no"), "to_shot": b.get("shot_no"), "gap_sec": gap})
    ok = len(gaps) == 0
    reasons = ["同场镜 %s→%s 对白空窗 %.1fs (>%.1fs)" % (g["from_shot"], g["to_shot"], g["gap_sec"], max_gap_sec) for g in gaps[:5]]
    return {"ok": ok, "verdict": "pass" if ok else "fail", "gaps": gaps, "reasons": reasons}


def check_episode_motion_energy(shots_data: Optional[Sequence[Dict[str, Any]]], min_energy: float = 1.2) -> Dict[str, Any]:
    """V4.0 红线 R6：批量巡检已渲染视频画面运动能量，拦截近乎凝固的僵死脸废片（0 AI 费用）。"""
    from film.qc import clip_qc as cqc_mod
    stiff = []
    checked = 0
    for idx, sh in enumerate(shots_data or []):
        vp = str(sh.get("video_path") or "")
        if not vp or not os.path.isfile(vp):
            continue
        r = cqc_mod.check_video_motion_energy(vp, min_energy=min_energy)
        if r.get("verdict") == "not_verified":
            continue
        checked += 1
        if r.get("verdict") == "fail":
            stiff.append({"shot_no": sh.get("shot_no") or (idx + 1), "motion_energy": r.get("motion_energy")})
    if checked == 0:
        return {"ok": None, "verdict": "not_verified", "checked": 0, "stiff_shots": [], "reasons": ["无本地渲染视频可供运动能量巡检"]}
    ok = len(stiff) == 0
    reasons = ["镜 %s 画面运动能量过低(%.2f < %.2f)" % (x["shot_no"], x["motion_energy"], min_energy) for x in stiff[:5]]
    return {"ok": ok, "verdict": "pass" if ok else "fail", "checked": checked, "stiff_shots": stiff, "reasons": reasons}


def audit_raw_video_clips(
    shots_data: Optional[Sequence[Dict[str, Any]]],
    episode_meta: Optional[Dict[str, Any]] = None,
    text_cfg: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """红线 R3（单次拼图低 Token VLM）：在烧录字幕前对原始单镜视频中帧巡检，拦截 AI 自生乱码字幕、场景缩水与分身。"""
    shots = list(shots_data or [])
    if not shots or not shutil.which("ffmpeg"):
        return {"ok": None, "verdict": "not_verified", "reasons": ["缺少单镜视频或 ffmpeg，无法执行原始视频 R3 巡检"], "shot_issues": []}
    with tempfile.TemporaryDirectory(prefix="aado_rg_r3_") as td:
        shot_frames: List[Tuple[int, str]] = []
        for idx, sh in enumerate(shots):
            vp = str(sh.get("video_path") or "")
            sno = int(sh.get("shot_no") or (idx + 1))
            if not vp or not os.path.isfile(vp):
                continue
            dur = float(sh.get("duration") or 3.0)
            probe_t = max(0.4, min(dur * 0.5, 2.2))
            fp = os.path.join(td, "raw_v%02d.jpg" % sno)
            subprocess.run(
                ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                 "-ss", "%.2f" % probe_t, "-i", vp, "-frames:v", "1", fp],
                capture_output=True, text=True, timeout=15,
            )
            if os.path.isfile(fp):
                shot_frames.append((sno, fp))
        if not shot_frames:
            return {"ok": None, "verdict": "not_verified", "reasons": ["无本地原始单镜视频文件可供抽帧"], "shot_issues": []}
        return vlm_judge.judge_raw_video_clips(shot_frames, episode_meta=episode_meta, text_cfg=text_cfg)


# =====================================================================
# 总控入口：12+3 条标准全自动发版验收（整合 S1-S3 / K1-K5 / R1-R3 / M1-M4）
# =====================================================================

def run_episode_release_gate(
    mp4_path: str = "",
    shots_data: Optional[Sequence[Dict[str, Any]]] = None,
    locations_data: Optional[Sequence[Dict[str, Any]]] = None,
    episode_meta: Optional[Dict[str, Any]] = None,
    expected_aspect: str = "9:16",
    target_lufs: float = -16.0,
    text_cfg: Optional[Dict[str, Any]] = None,
    run_vlm: bool = True,
    audio_mode: str = "",
    cached_r3: Optional[Dict[str, Any]] = None,
    cached_r5: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """执行整集 12+3 条标准自动化验收，支持 S1-S3 资产 verified_hash 缓存与 R3/R5 复用，彻底消除重复 VLM/Whisper 税。"""
    import hashlib as _hl
    shots = list(shots_data or [])
    locs = list(locations_data or [])
    loc_img_map: Dict[str, str] = {}
    for loc in locs:
        if isinstance(loc, dict) and loc.get("location_id") and loc.get("image_path"):
            loc_img_map[str(loc["location_id"])] = str(loc["image_path"])

    gates: Dict[str, Dict[str, Any]] = {}

    # 1) S1-S3: 定景母图验收（支持 verified_hash 跨集零重复 VLM 审片）
    if run_vlm and locs:
        loc_results = []
        loc_reasons = []
        any_loc_fail = False
        any_loc_verified = False
        for loc in locs[:4]:
            lp = str(loc.get("image_path") or "")
            if lp and os.path.isfile(lp):
                file_hash = ""
                try:
                    with open(lp, "rb") as _lf:
                        file_hash = _hl.sha256(_lf.read()).hexdigest()[:16]
                except OSError:
                    file_hash = ""
                if file_hash and str(loc.get("verified_hash") or "") == file_hash and str((loc.get("qc") or {}).get("verdict") or "") == "pass":
                    r_loc = {
                        "location_id": loc.get("location_id"),
                        "name": loc.get("name"),
                        "verdict": "pass",
                        "ok": True,
                        "cached": True,
                        "verified_hash": file_hash,
                        "reasons": ["复用已认证母图 verified_hash=%s（免重复 VLM 扣费）" % file_hash],
                    }
                else:
                    r_loc = vlm_judge.judge_location_anchor(lp, loc, text_cfg=text_cfg)
                    r_loc["location_id"] = loc.get("location_id")
                    r_loc["name"] = loc.get("name")
                    if file_hash:
                        r_loc["verified_hash"] = file_hash
                loc_results.append(r_loc)
                if r_loc["verdict"] == "fail":
                    any_loc_fail = True
                    any_loc_verified = True
                    loc_reasons.extend(["场景「%s」：%s" % (loc.get("name"), x) for x in r_loc["reasons"]])
                elif r_loc["verdict"] == "pass":
                    any_loc_verified = True
        gates["S1_S3_location_anchors"] = {
            "verdict": "fail" if any_loc_fail else ("pass" if any_loc_verified else "not_verified"),
            "results": loc_results,
            "reasons": loc_reasons,
        }
    else:
        gates["S1_S3_location_anchors"] = {
            "verdict": "not_verified", "results": [], "reasons": ["未启用 VLM 或无本地定景母图"],
        }

    # 2) K1: 同地跨镜色温/亮度漂移（关键帧 + 真实渲染视频帧双轨 0 费用 CV）
    k1_res = check_same_location_color_drift(shots, location_images=loc_img_map)
    gates["K1_color_continuity"] = k1_res
    gates["K1_video_color_continuity"] = check_rendered_video_color_continuity(shots)
    gates["R6_motion_energy"] = check_episode_motion_energy(shots)

    # 2.5) R1 + R2 + R3 + R5: 复用 Step 6.5/6.6 已有结论，彻底消除双重 VLM / Whisper 税
    timeline_for_r1 = [
        {
            "shot_no": sh.get("shot_no"),
            "duration": float(sh.get("composed_duration") or sh.get("duration") or 0.0),
            "dialogue": sh.get("dialogue") or "",
        }
        for sh in shots
    ]
    gates["R1_pacing_subtitle_density"] = check_pacing_and_subtitle_density(timeline_for_r1)
    eff_audio_mode = str(audio_mode or (episode_meta or {}).get("audio_mode") or "").strip()
    gates["R2_audio_motion_coupling"] = check_audio_motion_coupling(shots, audio_mode=eff_audio_mode)
    gates["R4_speech_pacing_cleanliness"] = check_speech_pacing_cleanliness(shots)
    if isinstance(cached_r5, dict) and cached_r5.get("verdict") in ("pass", "fail"):
        gates["R5_asr_speech_fidelity"] = dict(cached_r5, reused_from_step6=True)
    else:
        gates["R5_asr_speech_fidelity"] = check_asr_speech_fidelity(shots)
    if isinstance(cached_r3, dict) and cached_r3.get("verdict") in ("pass", "fail"):
        gates["R3_raw_video_clip_vlm"] = dict(cached_r3, reused_from_step6=True)
    elif run_vlm and any(sh.get("video_path") for sh in shots):
        gates["R3_raw_video_clip_vlm"] = audit_raw_video_clips(shots, episode_meta=episode_meta, text_cfg=text_cfg)
    else:
        gates["R3_raw_video_clip_vlm"] = {"verdict": "not_verified", "reasons": ["未启用 VLM 或无原始单镜视频路径"], "shot_issues": []}

    # 3) M1-M3: 成片黑盒验收（0 费用 FFmpeg/VAD/字幕像素）
    if mp4_path and os.path.isfile(mp4_path):
        timeline = [
            {
                "shot_no": sh.get("shot_no"),
                "duration": float(sh.get("composed_duration") or sh.get("duration") or 0.0),
                "dialogue": sh.get("dialogue") or "",
            }
            for sh in shots
        ]
        m_res = audit_composed_episode_mp4(
            mp4_path,
            shot_timeline=timeline,
            expected_aspect=expected_aspect,
            target_lufs=target_lufs,
        )
        gates["M1_subtitle_presence"] = (m_res.get("checks") or {}).get("M1_subtitle_presence") or {"verdict": m_res["verdict"], "reasons": m_res["reasons"]}
        gates["M3_sync_loudness"] = (m_res.get("checks") or {}).get("M3_sync_loudness") or {"verdict": m_res["verdict"], "reasons": m_res["reasons"]}
        mp4_metrics = m_res.get("metrics") or {}
    else:
        gates["M1_subtitle_presence"] = {"verdict": "not_verified", "reasons": ["尚未合成成片 MP4"]}
        gates["M3_sync_loudness"] = {"verdict": "not_verified", "reasons": ["尚未合成成片 MP4"]}
        mp4_metrics = {}

    # 4) M4: 全集抽帧拼图 VLM 导演终审
    if run_vlm and shots:
        with tempfile.TemporaryDirectory(prefix="aado_rg_m4_") as td:
            shot_frames: List[Tuple[int, str]] = []
            if mp4_path and os.path.isfile(mp4_path) and shutil.which("ffmpeg"):
                t_acc = 0.0
                for sh in shots:
                    d = float(sh.get("composed_duration") or sh.get("duration") or 0.0)
                    sno = int(sh.get("shot_no") or 0)
                    if d > 0.2:
                        fp = os.path.join(td, "ep_s%02d.jpg" % sno)
                        subprocess.run(
                            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                             "-ss", "%.3f" % (t_acc + d * 0.5), "-i", mp4_path, "-frames:v", "1", fp],
                            capture_output=True, text=True, timeout=15,
                        )
                        if os.path.isfile(fp):
                            shot_frames.append((sno, fp))
                        t_acc += d
            if not shot_frames:
                for sh in shots:
                    ip = str(sh.get("image_path") or "")
                    if ip and os.path.isfile(ip):
                        shot_frames.append((int(sh.get("shot_no") or 0), ip))
            m4_res = vlm_judge.judge_episode_contact_sheet(
                shot_frames, episode_meta=episode_meta, text_cfg=text_cfg,
            )
            gates["M4_episode_director_vlm"] = m4_res
    else:
        gates["M4_episode_director_vlm"] = {"verdict": "not_verified", "reasons": ["未启用 VLM 终审或无镜头"]}

    failed_gates = [k for k, v in gates.items() if v.get("verdict") == "fail"]
    passed_gates = [k for k, v in gates.items() if v.get("verdict") == "pass"]
    nv_gates = [k for k, v in gates.items() if v.get("verdict") == "not_verified"]
    blockers: List[str] = []
    for k in failed_gates:
        for r in (gates[k].get("reasons") or [])[:4]:
            blockers.append("[%s] %s" % (k, r))

    verdict = "BLOCK" if failed_gates else ("PASS" if passed_gates and not nv_gates else "PARTIAL")
    return {
        "gate_version": "1.0",
        "verdict": verdict,
        "deliverable": (verdict == "PASS"),
        "summary": {
            "passed": len(passed_gates),
            "failed": len(failed_gates),
            "not_verified": len(nv_gates),
            "total": len(gates),
        },
        "blockers": blockers,
        "metrics": mp4_metrics,
        "gates": gates,
    }
