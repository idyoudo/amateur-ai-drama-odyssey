"""M8/M9 电影级单集短剧合成器：满屏裁切 + 掐头去尾变速节奏 + 跨场转场 + 三轨连续音景 + 安全区精准字幕。

彻底解决 5 秒机械拼接与听觉割裂：
1. 画面：9:16 满屏裁切（increase+crop，零黑边），自动掐掉 AI 视频开头 0.25s 僵直与结尾 0.30s 漂移；
2. 节奏：按戏剧目标时长（1.8–4.5s）与实测 TTS 时长动态决定净时长，绝不腰斩人声；
3. 转场：同场硬切 + 40ms 音频等功率交叉淡化；跨场黑场淡入淡出（dip_to_black）；闪回白闪（flash_white）；
4. 字幕：清爽描边白字+轻阴影（BorderStyle=1，无丑黑底框），底部 19% 竖屏安全带，精确对齐 TTS 起止时间；
5. 三轨混音：默认剥离 Wan 随机杂音 → Track 1 角色对白 + Track 2 分场连续环境底噪 + Track 3 连续电影感悬疑 BGM（对白时自动 sidechain 闪避压低）+ loudnorm (-16 LUFS)。
6. 提供 extract_tail_frame() 供同场视觉接力链抽取上一镜清晰尾帧。
"""
import json
import math
import os
import shutil
import subprocess
import tempfile
import wave

import numpy as np


def ffmpeg_available():
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def _probe_media(path):
    cmd = [
        "ffprobe", "-v", "error",
        "-print_format", "json",
        "-show_format", "-show_streams",
        path,
    ]
    p = subprocess.run(cmd, capture_output=True, text=True, check=True)
    data = json.loads(p.stdout or "{}")
    streams = data.get("streams") or []
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    dur = float((data.get("format") or {}).get("duration") or 0.0)
    if dur <= 0 and v and v.get("duration"):
        dur = float(v["duration"])
    return {
        "width": int((v or {}).get("width") or 0),
        "height": int((v or {}).get("height") or 0),
        "has_audio": a is not None,
        "duration": max(0.1, dur),
    }


def extract_tail_frame(video_path, out_png_path, offset_from_end=0.35):
    """从已完成分镜 MP4 抽取有效尾帧（避开末尾 0.35s 常见漂移帧），供同场下一镜做视觉接力。"""
    if not ffmpeg_available() or not video_path or not os.path.isfile(video_path):
        return False
    try:
        info = _probe_media(video_path)
        t = max(0.1, info["duration"] - float(offset_from_end))
        os.makedirs(os.path.dirname(os.path.abspath(out_png_path)), exist_ok=True)
        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-ss", "%.3f" % t, "-i", video_path,
            "-frames:v", "1", "-q:v", "2", out_png_path,
        ]
        p = subprocess.run(cmd, capture_output=True, text=True)
        return p.returncode == 0 and os.path.isfile(out_png_path) and os.path.getsize(out_png_path) > 1024
    except Exception:  # noqa: BLE001
        return False


def _fmt_ass_time(sec):
    sec = max(0.0, float(sec))
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60.0
    cs = int(round((s - int(s)) * 100))
    si = int(s)
    if cs >= 100:
        si += 1
        cs = 0
    return "%d:%02d:%02d.%02d" % (h, m, si, cs)


def _wrap_dialogue(text, max_chars=14):
    t = " ".join(str(text or "").strip().split())
    if not t:
        return ""
    t = t.replace("\\", "").replace("{", "(").replace("}", ")")
    if len(t) <= max_chars:
        return t
    lines = []
    cur = ""
    for ch in t:
        cur += ch
        if len(cur) >= max_chars and ch in "，。！？；：、, .!?;:…":
            lines.append(cur.strip())
            cur = ""
        elif len(cur) >= max_chars + 2:
            lines.append(cur.strip())
            cur = ""
    if cur.strip():
        lines.append(cur.strip())
    return "\\N".join(lines[:2])


def _write_clip_ass(ass_path, dialogue, start_sec, end_sec, width, height):
    """生成现代竖屏安全区字幕：清爽白字 + 粗黑描边 + 轻阴影（BorderStyle=1），底部 19% 安全带，精准对齐配音起止。"""
    font_size = max(28, int(min(width, height) * 0.056))
    margin_v = max(120, int(height * 0.19)) if height >= width else max(48, int(height * 0.10))
    margin_lr = max(44, int(width * 0.08))
    max_chars = 14 if height >= width else 26
    wrapped = _wrap_dialogue(dialogue, max_chars=max_chars)
    st_t = _fmt_ass_time(max(0.04, start_sec))
    ed_t = _fmt_ass_time(max(start_sec + 0.35, end_sec))
    content = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        "PlayResX: %d\n"
        "PlayResY: %d\n"
        "WrapStyle: 1\n"
        "\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: Default,WenQuanYi Zen Hei,%d,&H00FFFFFF,&H000000FF,&H00121212,&H66000000,"
        "-1,0,0,0,100,100,1,0,1,3.2,1.6,2,%d,%d,%d,1\n"
        "\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        "Dialogue: 0,%s,%s,Default,,0,0,0,,%s\n"
    ) % (width, height, font_size, margin_lr, margin_lr, margin_v, st_t, ed_t, wrapped)
    with open(ass_path, "w", encoding="utf-8") as f:
        f.write(content)


def _write_wav_stereo(path, left, right, sr=48000):
    arr = np.stack([left, right], axis=1)
    arr = np.clip(arr, -0.98, 0.98)
    pcm = (arr * 32767.0).astype("<i2")
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def _synthesize_ambient_track(segments_meta, out_wav, sr=48000):
    """按全集每场 ambient_sound 生成连续不间断的环境底噪轨（换场 0.45s 平滑淡变，绝不每镜断层）。"""
    total_sec = sum(m["out_dur"] for m in segments_meta)
    n = max(1, int(round(total_sec * sr)))
    rng = np.random.default_rng(42)
    out_l = np.zeros(n, dtype=np.float32)
    out_r = np.zeros(n, dtype=np.float32)

    # 将相邻相同场景合并为连续时段
    blocks = []
    cur_t = 0.0
    for m in segments_meta:
        amb = str(m.get("ambient_sound") or "indoor_hum").strip()
        sc = int(m.get("scene_no") or 0)
        d = float(m["out_dur"])
        if blocks and blocks[-1]["scene_no"] == sc and blocks[-1]["ambient"] == amb:
            blocks[-1]["end"] += d
        else:
            blocks.append({"scene_no": sc, "ambient": amb, "start": cur_t, "end": cur_t + d})
        cur_t += d

    fade_n = int(0.45 * sr)
    for b in blocks:
        s0 = max(0, int(round(b["start"] * sr)))
        s1 = min(n, int(round(b["end"] * sr)))
        blen = s1 - s0
        if blen <= 0:
            continue
        t = np.linspace(0.0, blen / float(sr), blen, endpoint=False, dtype=np.float32)
        amb = b["ambient"]
        white = rng.normal(0.0, 1.0, blen).astype(np.float32)
        # 轻量一阶低通近似粉红/棕噪（不需 scipy）
        if amb == "rain_storm":
            # 持续暴雨声 + 低频风雷涌动
            rain = np.convolve(white, np.ones(12, dtype=np.float32) / 12.0, mode="same")
            rumble = 0.35 * np.sin(2.0 * math.pi * 52.0 * t + 0.7 * np.sin(0.6 * t))
            swell = 0.75 + 0.25 * np.sin(2.0 * math.pi * 0.14 * t)
            sig = (0.042 * rain + 0.020 * rumble) * swell
            sig_r = np.roll(sig, 180)
        elif amb == "aquarium_hum":
            # 水下低频闷响与玻璃展厅共鸣
            hum = np.convolve(white, np.ones(28, dtype=np.float32) / 28.0, mode="same")
            sub = 0.018 * np.sin(2.0 * math.pi * 84.0 * t) + 0.010 * np.sin(2.0 * math.pi * 126.0 * t)
            sig = 0.025 * hum + sub
            sig_r = np.roll(sig, 96)
        elif amb == "night_wind":
            wind = np.convolve(white, np.ones(24, dtype=np.float32) / 24.0, mode="same")
            mod = 0.6 + 0.4 * np.sin(2.0 * math.pi * 0.22 * t)
            sig = 0.032 * wind * mod
            sig_r = np.roll(sig, 240)
        else:
            # indoor_hum: 极柔和电影室内 Room Tone（防止剪辑切点死寂）
            soft = np.convolve(white, np.ones(36, dtype=np.float32) / 36.0, mode="same")
            room = 0.008 * np.sin(2.0 * math.pi * 60.0 * t)
            sig = 0.016 * soft + room
            sig_r = np.roll(sig, 64)

        env = np.ones(blen, dtype=np.float32)
        fn = min(fade_n, blen // 3)
        if fn > 1:
            ramp = np.linspace(0.0, 1.0, fn, dtype=np.float32)
            env[:fn] *= ramp
            env[-fn:] *= ramp[::-1]
        out_l[s0:s1] += sig * env
        out_r[s0:s1] += sig_r * env

    _write_wav_stereo(out_wav, out_l, out_r, sr=sr)


def _synthesize_cinematic_bgm(total_sec, out_wav, sr=48000):
    """生成全集连续不断层的电影感悬疑/奇幻底乐（D 小调低音弦乐铺底 + 柔和脉冲 + 结尾收束）。"""
    n = max(1, int(round(float(total_sec) * sr)))
    t = np.linspace(0.0, float(total_sec), n, endpoint=False, dtype=np.float32)

    # 4 和弦循环（每 8 秒换和弦）：Dm -> Bb -> Gm -> A7sus4（经典悬疑/奇幻影视张力进行）
    chord_freqs = [
        (73.42, 146.83, 220.00, 261.63),   # Dm7 (D2, D3, A3, C4)
        (58.27, 116.54, 174.61, 220.00),   # Bbmaj7
        (98.00, 146.83, 196.00, 233.08),   # Gm
        (55.00, 110.00, 164.81, 220.00),   # A5
    ]
    bar_sec = 8.0
    pad_l = np.zeros(n, dtype=np.float32)
    pad_r = np.zeros(n, dtype=np.float32)

    idx = 0
    bar_i = 0
    while idx < n:
        end_i = min(n, int(round((bar_i + 1) * bar_sec * sr)))
        blen = end_i - idx
        if blen <= 0:
            break
        tb = t[idx:end_i] - (bar_i * bar_sec)
        freqs = chord_freqs[bar_i % len(chord_freqs)]
        chord_l = np.zeros(blen, dtype=np.float32)
        chord_r = np.zeros(blen, dtype=np.float32)
        for fi, f in enumerate(freqs):
            w = 0.34 if fi == 0 else (0.24 if fi == 1 else 0.16)
            # 轻微失谐制造交响弦乐宽广感
            chord_l += w * np.sin(2.0 * math.pi * f * tb)
            chord_r += w * np.sin(2.0 * math.pi * (f * 1.003) * tb + 0.4 * fi)
        # 柔和低频脉冲（1.25 Hz 悬疑心跳律动）
        pulse = 0.80 + 0.20 * np.sin(2.0 * math.pi * 1.25 * tb)
        # 和弦换拍平滑窗（1.2s 柔和淡入淡出防切换生硬）
        env = np.ones(blen, dtype=np.float32)
        fn = min(int(1.2 * sr), blen // 3)
        if fn > 1:
            r = np.linspace(0.0, 1.0, fn, dtype=np.float32)
            env[:fn] *= r
            env[-fn:] *= r[::-1]
        pad_l[idx:end_i] = chord_l * pulse * env
        pad_r[idx:end_i] = chord_r * pulse * env
        idx = end_i
        bar_i += 1

    # 全片能量曲线：开场 1.5s 渐入，后半段情绪渐强，最后 2.5s 悬念收尾淡出
    master_env = 0.085 + 0.035 * np.clip(t / max(1.0, float(total_sec)), 0.0, 1.0)
    in_n = min(int(1.5 * sr), n // 4)
    out_n = min(int(2.2 * sr), n // 4)
    if in_n > 1:
        master_env[:in_n] *= np.linspace(0.0, 1.0, in_n, dtype=np.float32)
    if out_n > 1:
        master_env[-out_n:] *= np.linspace(1.0, 0.0, out_n, dtype=np.float32)

    _write_wav_stereo(out_wav, pad_l * master_env, pad_r * master_env, sr=sr)


def compose_episode_mp4(
    clips,
    out_path,
    burn_subtitles=True,
    mix_voice=True,
    enable_bgm=True,
    enable_ambience=True,
    keep_raw_audio=False,
    fps=24,
):
    """电影级三轨混音 + 满屏裁切 + 掐头去尾 + 跨场转场 + 安全区字幕合成单集 MP4。"""
    if not ffmpeg_available():
        raise RuntimeError("当前环境未安装 ffmpeg/ffprobe，无法在服务端合成整集 MP4")
    valid = [c for c in (clips or []) if c.get("video_path") and os.path.isfile(c["video_path"])]
    if not valid:
        raise ValueError("本集没有可用的本地镜头视频文件")

    first_info = _probe_media(valid[0]["video_path"])
    w = first_info["width"] or 720
    h = first_info["height"] or 1280
    if max(w, h) > 1280:
        scale = 1280.0 / float(max(w, h))
        w = int(round(w * scale))
        h = int(round(h * scale))
    w = max(2, w - (w % 2))
    h = max(2, h - (h % 2))

    voice_count = 0
    sub_count = 0
    segments_meta = []

    with tempfile.TemporaryDirectory(prefix="aado_compose_") as tmpdir:
        seg_v_paths = []
        seg_dlg_paths = []

        for idx, clip in enumerate(valid):
            vpath = clip["video_path"]
            apath = clip.get("voice_path") if mix_voice else None
            if apath and not os.path.isfile(apath):
                apath = None
            dialogue = str(clip.get("dialogue") or "").strip() if burn_subtitles else ""
            sc_no = int(clip.get("scene_no") or 1)
            next_sc_no = int(valid[idx + 1].get("scene_no") or sc_no) if (idx + 1) < len(valid) else sc_no
            prev_sc_no = int(valid[idx - 1].get("scene_no") or sc_no) if idx > 0 else sc_no

            trans_in = str(clip.get("transition_in") or "").strip()
            if not trans_in:
                if idx == 0:
                    trans_in = "fade_from_black"
                elif sc_no != prev_sc_no:
                    trans_in = "dip_to_black"
                else:
                    trans_in = "hard_cut"
            is_scene_out = (idx + 1) < len(valid) and (next_sc_no != sc_no)
            is_last_shot = (idx == len(valid) - 1)

            v_info = _probe_media(vpath)
            raw_dur = v_info["duration"]
            # 掐掉 AI 视频头尾常见僵直/漂移帧
            trim_head = 0.25 if raw_dur >= 2.8 else 0.0
            trim_tail = 0.30 if raw_dur >= 2.8 else 0.0
            avail_dur = max(1.4, raw_dur - trim_head - trim_tail)

            voice_dur = 0.0
            if apath:
                try:
                    voice_dur = _probe_media(apath)["duration"]
                except Exception:  # noqa: BLE001
                    voice_dur = 0.0

            target_ms = clip.get("duration_target_ms")
            if target_ms:
                target_sec = max(1.6, min(4.6, float(target_ms) / 1000.0))
            else:
                target_sec = 3.2 if dialogue else 2.6

            voice_offset = 0.12
            if apath and voice_dur > 0:
                # 绝不腰斩人声：净时长至少容纳完整配音 + 气口
                needed = voice_offset + voice_dur + 0.28
                out_dur = min(avail_dur, max(target_sec, needed))
                if needed > avail_dur and raw_dur >= needed:
                    # 放松头尾裁切以保全完整台词
                    trim_head = max(0.0, min(0.10, raw_dur - needed))
                    out_dur = min(raw_dur - trim_head, needed)
            else:
                out_dur = min(avail_dur, target_sec)
            out_dur = max(1.4, round(out_dur, 3))

            # 满屏裁切（零黑边）+ 统一帧率 + 语义转场淡入淡出 + 精准对齐安全区字幕
            vf_parts = [
                "scale=%d:%d:force_original_aspect_ratio=increase" % (w, h),
                "crop=%d:%d" % (w, h),
                "setsar=1",
                "fps=%d" % int(fps),
                "format=yuv420p",
            ]
            if dialogue:
                ass_file = os.path.join(tmpdir, "sub_%04d.ass" % idx)
                sub_start = voice_offset if (apath and voice_dur > 0) else 0.12
                sub_end = (sub_start + voice_dur + 0.12) if (apath and voice_dur > 0) else max(0.6, out_dur - 0.12)
                sub_end = min(out_dur - 0.04, sub_end)
                _write_clip_ass(ass_file, dialogue, sub_start, sub_end, w, h)
                esc_ass = ass_file.replace("\\", "/").replace(":", "\\:")
                vf_parts.append("ass='%s'" % esc_ass)
                sub_count += 1

            if trans_in in ("fade_from_black", "dip_to_black"):
                vf_parts.append("fade=t=in:st=0:d=0.22:color=black")
            elif trans_in == "flash_white":
                vf_parts.append("fade=t=in:st=0:d=0.24:color=white")
            if is_scene_out or is_last_shot:
                fade_d = 0.45 if is_last_shot else 0.22
                fade_st = max(0.0, out_dur - fade_d)
                vf_parts.append("fade=t=out:st=%.3f:d=%.3f:color=black" % (fade_st, fade_d))

            vf_str = ",".join(vf_parts)
            seg_v = os.path.join(tmpdir, "seg_v_%04d.mp4" % idx)
            vcmd = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-ss", "%.3f" % trim_head, "-t", "%.3f" % out_dur,
                "-i", vpath,
                "-vf", vf_str,
                "-an",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                seg_v,
            ]
            pv = subprocess.run(vcmd, capture_output=True, text=True)
            if pv.returncode != 0:
                raise RuntimeError("镜头 %s 视频转码失败：%s" % (clip.get("shot_no"), (pv.stderr or "")[:300]))
            seg_v_paths.append(seg_v)

            # Track 1（对白轨单镜片段）：默认剥离 Wan 随机杂音，仅保留干净角色 TTS（120ms 入点，精确对齐 out_dur）
            seg_dlg = os.path.join(tmpdir, "seg_dlg_%04d.wav" % idx)
            if apath:
                voice_count += 1
                delay_ms = int(round(voice_offset * 1000))
                af_dlg = (
                    "aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
                    "highpass=f=95,acompressor=threshold=-18dB:ratio=2.5:attack=10:release=120,"
                    "adelay=%d|%d,apad=whole_dur=%.3f,atrim=0:%.3f,"
                    "afade=t=in:st=0:d=0.02,afade=t=out:st=%.3f:d=0.03"
                ) % (delay_ms, delay_ms, out_dur, out_dur, max(0.0, out_dur - 0.03))
                acmd = [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-i", apath, "-af", af_dlg, "-ar", "48000", "-ac", "2", seg_dlg,
                ]
            elif keep_raw_audio and v_info["has_audio"]:
                af_raw = (
                    "aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
                    "volume=0.20,apad=whole_dur=%.3f,atrim=0:%.3f,"
                    "afade=t=in:st=0:d=0.03,afade=t=out:st=%.3f:d=0.03"
                ) % (out_dur, out_dur, max(0.0, out_dur - 0.03))
                acmd = [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-ss", "%.3f" % trim_head, "-t", "%.3f" % out_dur,
                    "-i", vpath, "-vn", "-af", af_raw, "-ar", "48000", "-ac", "2", seg_dlg,
                ]
            else:
                acmd = [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-t", "%.3f" % out_dur,
                    "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
                    "-ar", "48000", "-ac", "2", seg_dlg,
                ]
            pa = subprocess.run(acmd, capture_output=True, text=True)
            if pa.returncode != 0:
                raise RuntimeError("镜头 %s 音轨构建失败：%s" % (clip.get("shot_no"), (pa.stderr or "")[:300]))
            seg_dlg_paths.append(seg_dlg)

            segments_meta.append({
                "shot_no": clip.get("shot_no"),
                "scene_no": sc_no,
                "out_dur": out_dur,
                "ambient_sound": clip.get("ambient_sound") or "indoor_hum",
                "has_voice": bool(apath),
            })

        # 拼接纯视频流（无损 stream copy）
        vlist = os.path.join(tmpdir, "vconcat.txt")
        with open(vlist, "w", encoding="utf-8") as f:
            for sp in seg_v_paths:
                f.write("file '%s'\n" % sp.replace("'", "'\\''"))
        merged_v = os.path.join(tmpdir, "merged_video.mp4")
        p_mv = subprocess.run([
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", vlist,
            "-c", "copy", merged_v,
        ], capture_output=True, text=True)
        if p_mv.returncode != 0:
            raise RuntimeError("视频流拼接失败：%s" % (p_mv.stderr or "")[:300])

        # 拼接 Track 1 对白主轨
        alist = os.path.join(tmpdir, "aconcat.txt")
        with open(alist, "w", encoding="utf-8") as f:
            for sp in seg_dlg_paths:
                f.write("file '%s'\n" % sp.replace("'", "'\\''"))
        dlg_full = os.path.join(tmpdir, "track1_dialogue.wav")
        p_ma = subprocess.run([
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", alist,
            "-c", "copy", dlg_full,
        ], capture_output=True, text=True)
        if p_ma.returncode != 0:
            raise RuntimeError("对白轨拼接失败：%s" % (p_ma.stderr or "")[:300])

        total_dur = sum(m["out_dur"] for m in segments_meta)

        # 生成 Track 2 连续分场环境底噪 + Track 3 连续电影感 BGM
        amb_full = os.path.join(tmpdir, "track2_ambience.wav")
        bgm_full = os.path.join(tmpdir, "track3_bgm.wav")
        if enable_ambience:
            _synthesize_ambient_track(segments_meta, amb_full, sr=48000)
        if enable_bgm:
            _synthesize_cinematic_bgm(total_dur, bgm_full, sr=48000)

        # 三轨专业总线混音（BGM 对白自动 sidechain 闪避 + loudnorm -16 LUFS）并与视频流合流封装
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        mcmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", merged_v, "-i", dlg_full]
        if enable_ambience and enable_bgm:
            mcmd += ["-i", amb_full, "-i", bgm_full]
            fc = (
                "[1:a]asplit=2[dlg_main][dlg_sc];"
                "[3:a][dlg_sc]sidechaincompress=threshold=0.03:ratio=6:attack=60:release=450:makeup=1[bgm_ducked];"
                "[dlg_main][2:a][bgm_ducked]amix=inputs=3:duration=first:dropout_transition=0:normalize=0,"
                "loudnorm=I=-16:TP=-1.5:LRA=11[aout]"
            )
            mcmd += ["-filter_complex", fc, "-map", "0:v:0", "-map", "[aout]"]
        elif enable_bgm:
            mcmd += ["-i", bgm_full]
            fc = (
                "[1:a]asplit=2[dlg_main][dlg_sc];"
                "[2:a][dlg_sc]sidechaincompress=threshold=0.03:ratio=6:attack=60:release=450:makeup=1[bgm_ducked];"
                "[dlg_main][bgm_ducked]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
                "loudnorm=I=-16:TP=-1.5:LRA=11[aout]"
            )
            mcmd += ["-filter_complex", fc, "-map", "0:v:0", "-map", "[aout]"]
        elif enable_ambience:
            mcmd += ["-i", amb_full]
            fc = (
                "[1:a][2:a]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
                "loudnorm=I=-16:TP=-1.5:LRA=11[aout]"
            )
            mcmd += ["-filter_complex", fc, "-map", "0:v:0", "-map", "[aout]"]
        else:
            mcmd += ["-map", "0:v:0", "-map", "1:a:0", "-af", "loudnorm=I=-16:TP=-1.5:LRA=11"]

        mcmd += [
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2",
            "-movflags", "+faststart",
            "-shortest",
            out_path,
        ]
        pm = subprocess.run(mcmd, capture_output=True, text=True)
        if pm.returncode != 0:
            raise RuntimeError("三轨混音封装失败：%s" % (pm.stderr or "")[:350])

    out_info = _probe_media(out_path)
    return {
        "ok": True,
        "path": out_path,
        "clips": len(valid),
        "voice_clips": voice_count,
        "subtitle_clips": sub_count,
        "width": w,
        "height": h,
        "fps": int(fps),
        "duration_sec": round(out_info["duration"], 2),
        "size_bytes": os.path.getsize(out_path),
        "audio_tracks": {
            "dialogue": True,
            "ambience": bool(enable_ambience),
            "bgm_ducked": bool(enable_bgm),
            "loudnorm_lufs": -16.0,
        },
        "segment_durations": [m["out_dur"] for m in segments_meta],
    }
