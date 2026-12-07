"""M9 单集短剧成片合成器：将分镜 MP4 + 独立配音 + 中文台词字幕合成为单文件 MP4。

依赖系统 `ffmpeg` 与 `ffprobe`（生产容器已内置 ffmpeg + fonts-noto-cjk）。
所有临时文件一律写入系统临时目录（`tempfile.TemporaryDirectory()`），严禁写入仓库目录。
"""
import json
import os
import shutil
import subprocess
import tempfile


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


def _wrap_dialogue(text, max_chars=16):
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
        if len(cur) >= max_chars and ch in "，。！？；：、, .!?;:":
            lines.append(cur.strip())
            cur = ""
        elif len(cur) >= max_chars + 3:
            lines.append(cur.strip())
            cur = ""
    if cur.strip():
        lines.append(cur.strip())
    return "\\N".join(lines[:3])


def _write_clip_ass(ass_path, dialogue, duration, width, height):
    font_size = max(24, int(min(width, height) * 0.052))
    margin_v = max(48, int(height * 0.085))
    margin_lr = max(28, int(width * 0.06))
    max_chars = 16 if height >= width else 28
    wrapped = _wrap_dialogue(dialogue, max_chars=max_chars)
    end_t = _fmt_ass_time(max(0.4, duration - 0.08))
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
        "Style: Default,WenQuanYi Zen Hei,%d,&H00FFFFFF,&H000000FF,&H00101010,&H88000000,"
        "-1,0,0,0,100,100,1,0,3,8,0,2,%d,%d,%d,1\n"
        "\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        "Dialogue: 0,0:00:00.08,%s,Default,,0,0,0,,%s\n"
    ) % (width, height, font_size, margin_lr, margin_lr, margin_v, end_t, wrapped)
    with open(ass_path, "w", encoding="utf-8") as f:
        f.write(content)


def compose_episode_mp4(clips, out_path, burn_subtitles=True, mix_voice=True, fps=24):
    """按顺序将单集所有镜头 MP4 规范化、叠加配音与中文字幕并拼接为单一成片 MP4。

    clips: list of dicts with keys:
      - shot_no: int
      - video_path: str (must exist)
      - voice_path: Optional[str]
      - dialogue: Optional[str]
    """
    if not ffmpeg_available():
        raise RuntimeError("当前环境未安装 ffmpeg/ffprobe，无法在服务端合成整集 MP4")
    valid = [c for c in (clips or []) if c.get("video_path") and os.path.isfile(c["video_path"])]
    if not valid:
        raise ValueError("本集没有可用的本地镜头视频文件")

    first_info = _probe_media(valid[0]["video_path"])
    w = first_info["width"] or 720
    h = first_info["height"] or 1280
    # H.264 yuv420p 要求宽高均为偶数，且限制最大边 1280 兼顾画质与合成速度
    if max(w, h) > 1280:
        scale = 1280.0 / float(max(w, h))
        w = int(round(w * scale))
        h = int(round(h * scale))
    w = max(2, w - (w % 2))
    h = max(2, h - (h % 2))

    total_dur = 0.0
    voice_count = 0
    sub_count = 0

    with tempfile.TemporaryDirectory(prefix="aado_compose_") as tmpdir:
        seg_paths = []
        for idx, clip in enumerate(valid):
            vpath = clip["video_path"]
            apath = clip.get("voice_path") if mix_voice else None
            if apath and not os.path.isfile(apath):
                apath = None
            dialogue = str(clip.get("dialogue") or "").strip() if burn_subtitles else ""
            info = _probe_media(vpath)
            dur = info["duration"]
            total_dur += dur

            vf_parts = [
                "scale=%d:%d:force_original_aspect_ratio=decrease" % (w, h),
                "pad=%d:%d:(ow-iw)/2:(oh-ih)/2:black" % (w, h),
                "setsar=1",
                "fps=%d" % int(fps),
                "format=yuv420p",
            ]
            if dialogue:
                ass_file = os.path.join(tmpdir, "sub_%04d.ass" % idx)
                _write_clip_ass(ass_file, dialogue, dur, w, h)
                esc_ass = ass_file.replace("\\", "/").replace(":", "\\:")
                vf_parts.append("ass='%s'" % esc_ass)
                sub_count += 1

            vf_str = ",".join(vf_parts)
            seg_out = os.path.join(tmpdir, "seg_%04d.mp4" % idx)
            cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", vpath]

            if apath:
                voice_count += 1
                cmd += ["-i", apath]
                if info["has_audio"]:
                    fc = (
                        "[0:v:0]%s[vout];"
                        "[0:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
                        "volume=0.22[a0];"
                        "[1:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
                        "volume=1.15,apad=whole_dur=%.3f,atrim=0:%.3f[a1];"
                        "[a0][a1]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[aout]"
                    ) % (vf_str, dur, dur)
                else:
                    fc = (
                        "[0:v:0]%s[vout];"
                        "[1:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
                        "volume=1.15,apad=whole_dur=%.3f,atrim=0:%.3f[aout]"
                    ) % (vf_str, dur, dur)
                cmd += [
                    "-filter_complex", fc,
                    "-map", "[vout]", "-map", "[aout]",
                ]
            elif info["has_audio"]:
                cmd += [
                    "-vf", vf_str,
                    "-map", "0:v:0", "-map", "0:a:0",
                    "-af", "aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo",
                ]
            else:
                cmd += [
                    "-f", "lavfi", "-t", "%.3f" % dur, "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
                    "-vf", vf_str,
                    "-map", "0:v:0", "-map", "1:a:0",
                ]

            cmd += [
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
                "-shortest",
                seg_out,
            ]
            p = subprocess.run(cmd, capture_output=True, text=True)
            if p.returncode != 0:
                raise RuntimeError("镜头 %s 转码失败：%s" % (clip.get("shot_no"), (p.stderr or "")[:300]))
            seg_paths.append(seg_out)

        list_file = os.path.join(tmpdir, "concat.txt")
        with open(list_file, "w", encoding="utf-8") as f:
            for sp in seg_paths:
                f.write("file '%s'\n" % sp.replace("'", "'\\''"))

        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        ccmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", list_file,
            "-c", "copy", "-movflags", "+faststart",
            out_path,
        ]
        cp = subprocess.run(ccmd, capture_output=True, text=True)
        if cp.returncode != 0:
            raise RuntimeError("成片拼接失败：%s" % (cp.stderr or "")[:300])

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
    }
