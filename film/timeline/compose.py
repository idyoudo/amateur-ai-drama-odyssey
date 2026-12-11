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

# 电影感轻量调色预设（仅用 ffmpeg 原生 eq + colorbalance，放在字幕与转场淡入淡出之前）
COLOR_GRADE_PRESETS = {
    "mystery_teal": "eq=contrast=1.06:saturation=0.92:brightness=-0.02,colorbalance=bs=0.05:bm=0.03:rs=-0.03",
    "confrontation_crush": "eq=contrast=1.12:saturation=1.06:brightness=-0.01,colorbalance=rs=0.04:rh=0.03:bs=-0.03",
    "humiliation_bleach": "eq=contrast=1.08:saturation=0.78:brightness=-0.03,colorbalance=bs=0.04:gs=0.02:rs=-0.02",
    "payoff_gold": "eq=contrast=1.07:saturation=1.10:brightness=0.01,colorbalance=rh=0.05:gh=0.02:bs=-0.02",
    "warm_amber": "eq=contrast=1.02:saturation=0.96:brightness=0.02,colorbalance=rs=0.04:gs=0.02:bs=-0.05",
    "flashback_desat": "eq=contrast=0.96:saturation=0.58:brightness=0.03,colorbalance=rs=0.05:gs=0.03:bs=-0.06",
}


def ffmpeg_available():
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def _probe_media(path):
    cmd = [
        "ffprobe", "-v", "error",
        "-print_format", "json",
        "-show_format", "-show_streams",
        path,
    ]
    p = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=30)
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


def extract_tail_frame(video_path, out_png_path, offset_from_end=0.35, sample_offsets=(0.50, 0.32, 0.15)):
    """从已完成分镜 MP4 抽取有效尾帧（在片尾 [-0.50s, -0.15s] 采样 3 帧选拉普拉斯最清晰帧），供同场下一镜做视觉接力。"""
    if not ffmpeg_available() or not video_path or not os.path.isfile(video_path):
        return False
    try:
        import tempfile as _tf_tail
        from film.qc import clip_qc as _clip_tail
        info = _probe_media(video_path)
        dur = float(info.get("duration") or 0.0)
        os.makedirs(os.path.dirname(os.path.abspath(out_png_path)), exist_ok=True)
        offsets = list(sample_offsets or [offset_from_end])
        if dur < 0.8:
            offsets = [min(float(offset_from_end), max(0.05, dur * 0.25))]
        cands = []
        with _tf_tail.TemporaryDirectory(prefix="aado_tail_") as td:
            for idx, off in enumerate(offsets):
                t = max(0.05, dur - float(off))
                cand_p = os.path.join(td, "tail_%d.png" % idx)
                cmd = [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-ss", "%.3f" % t, "-i", video_path,
                    "-frames:v", "1", "-q:v", "2", cand_p,
                ]
                p = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
                if p.returncode == 0 and os.path.isfile(cand_p) and os.path.getsize(cand_p) > 1024:
                    cands.append(cand_p)
            if not cands:
                return False
            picked = _clip_tail.pick_sharpest_frame(cands)
            win_p = picked.get("best_path") or cands[0]
            shutil.copyfile(win_p, out_png_path)
            return os.path.isfile(out_png_path) and os.path.getsize(out_png_path) > 1024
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


_KINSOKU_NO_START = set("，。！？；：、,.!?;:）】》」』”’…")
_CJK_FONT_CACHE = None


def _detect_cjk_font():
    """通过 fc-list 探测已安装的中文字体，避免硬编码单字体缺失导致方块字。"""
    global _CJK_FONT_CACHE
    if _CJK_FONT_CACHE:
        return _CJK_FONT_CACHE
    preferred = ("Noto Sans CJK SC", "WenQuanYi Zen Hei", "Source Han Sans CN", "PingFang SC", "Microsoft YaHei")
    if shutil.which("fc-list"):
        try:
            pr = subprocess.run(["fc-list", ":lang=zh", "family"], capture_output=True, text=True, timeout=10)
            avail = pr.stdout or ""
            for fn in preferred:
                if fn in avail:
                    _CJK_FONT_CACHE = fn
                    return fn
        except Exception:  # noqa: BLE001
            pass
    _CJK_FONT_CACHE = "WenQuanYi Zen Hei"
    return _CJK_FONT_CACHE


def _wrap_dialogue(text, max_chars=14):
    """均衡双行换行 + 中文避头点（严禁第二行行首出现孤立标点）。"""
    t = " ".join(str(text or "").strip().split())
    if not t:
        return ""
    t = t.replace("\\", "").replace("{", "(").replace("}", ")")
    if len(t) <= max_chars:
        return t
    mid = len(t) // 2
    best_split = -1
    best_dist = 999
    for i, ch in enumerate(t):
        if ch in "，。！？；：、, .!?;:…" and 2 <= i < len(t) - 2:
            d = abs((i + 1) - mid)
            if d < best_dist and (i + 1) <= max_chars + 2 and (len(t) - i - 1) <= max_chars + 2:
                best_dist = d
                best_split = i + 1
    if best_split > 0:
        l1, l2 = t[:best_split].strip(), t[best_split:].strip()
    else:
        cut = min(max_chars, max(2, mid))
        while cut < len(t) - 1 and t[cut] in _KINSOKU_NO_START:
            cut += 1
        l1, l2 = t[:cut].strip(), t[cut:].strip()
    while l2 and l2[0] in _KINSOKU_NO_START:
        l1 += l2[0]
        l2 = l2[1:].strip()
    return ("%s\\N%s" % (l1, l2)) if l2 else l1


def _split_dialogue_clauses(text, max_chars=13):
    """按口语停顿标点切分为短剧节拍分句：强句末标点必拆，超长分句再按逗号细分，配合 WAV 停顿精准卡点。"""
    import re as _re
    t = " ".join(str(text or "").strip().split())
    if not t:
        return []
    t = t.replace("\\", "").replace("{", "(").replace("}", ")")
    parts = [p.strip() for p in _re.split(r"(?<=[！？。；…!?])", t) if p.strip()]
    expanded = []
    for p in parts:
        if len(p) > max_chars + 2:
            sub_p = [sp.strip() for sp in _re.split(r"(?<=[，,、])", p) if sp.strip()]
            cur = ""
            for sp in sub_p:
                if cur and len(cur) + len(sp) <= max_chars:
                    cur += sp
                else:
                    if cur:
                        expanded.append(cur)
                    cur = sp
            if cur:
                expanded.append(cur)
        else:
            expanded.append(p)
    if len(expanded) >= 2 and all(len(p) >= 2 for p in expanded):
        merged = expanded
    elif len(t) <= max_chars:
        return [t]
    else:
        sub_all = [p.strip() for p in _re.split(r"(?<=[，,、])", t) if p.strip()]
        merged = []
        for p in sub_all:
            if merged and len(merged[-1]) + len(p) <= max_chars:
                merged[-1] += p
            else:
                merged.append(p)
    # 避免把 <=3 字的极短叹词（如「嘿！」「啊？」「嗯。」）拆成一闪而过的孤立碎卡
    compact = []
    for seg in (merged if merged else [t]):
        if compact and len(compact[-1]) <= 3 and len(compact[-1]) + len(seg) <= max_chars + 4:
            compact[-1] = compact[-1] + seg
        elif compact and len(seg) <= 3 and len(compact[-1]) + len(seg) <= max_chars + 4:
            compact[-1] = compact[-1] + seg
        else:
            compact.append(seg)

    # 对无标点超长分句做等长安全切分，避免单卡字幕爆行或挤压超出安全区
    chunked = []
    for seg in compact:
        if len(seg) > max_chars + 3:
            n_parts = max(2, min(4, int((len(seg) + max_chars - 1) // max_chars)))
            step = int((len(seg) + n_parts - 1) // n_parts)
            for k in range(0, len(seg), step):
                piece = seg[k:k + step].strip()
                if piece:
                    chunked.append(piece)
        else:
            chunked.append(seg)
    if len(chunked) > 4:
        chunked = chunked[:3] + ["".join(chunked[3:])]
    return chunked if chunked else [t]


def _bandpass_speech(mono, sr):
    """纯 NumPy 零相位 150–3400Hz 语音频带带通滤波，过滤 50/60/80Hz 嗡声与低频风噪，完整保留男女声基频与共振峰。"""
    if len(mono) < 64 or sr <= 0:
        return mono
    n_fft = len(mono)
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / float(sr))
    spec = np.fft.rfft(mono)
    mask = (freqs >= 150.0) & (freqs <= 3400.0)
    return np.fft.irfft(spec * mask, n=n_fft).astype(np.float32)


def _detect_speech_islands(wav_path, fallback_start, fallback_end):
    """从 48kHz 对白 WAV 的 300–3400Hz 语音频带实测人声起止与真实停顿谷值，返回 (sp_start, sp_end, pauses)。"""
    try:
        with wave.open(wav_path, "rb") as wf:
            sr = wf.getframerate()
            ch = wf.getnchannels()
            raw = np.frombuffer(wf.readframes(wf.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
        if ch > 1:
            raw = raw.reshape(-1, ch).mean(axis=1)
        speech_sig = _bandpass_speech(raw, sr)
        win = max(1, int(sr * 0.02))
        n_frames = len(speech_sig) // win
        if n_frames < 3:
            return fallback_start, fallback_end, []
        frames = speech_sig[: n_frames * win].reshape(n_frames, win)
        rms = np.sqrt(np.mean(frames ** 2, axis=1))
        ref_level = float(np.percentile(rms, 90)) if len(rms) else 0.0
        if ref_level < 0.006:
            return fallback_start, fallback_end, []
        edge_thr = max(0.004, ref_level * 0.08)
        thr = max(0.006, ref_level * 0.16)
        active = np.where(rms >= edge_thr)[0]
        if not len(active):
            return fallback_start, fallback_end, []
        first_i, last_i = int(active[0]), int(active[-1])
        st = max(0.01, float(first_i) * 0.02 - 0.04)
        ed = min(float(len(speech_sig)) / float(sr) - 0.02, float(last_i + 1) * 0.02 + 0.10)
        if ed - st < 0.30:
            return fallback_start, fallback_end, []

        pauses = []
        i = first_i + 2
        while i < last_i - 2:
            if rms[i] < thr:
                j = i
                while j < last_i - 1 and rms[j] < thr:
                    j += 1
                run_len = j - i
                if run_len >= 4:
                    mid_t = ((i + j) * 0.5) * 0.02
                    depth = float(run_len) * 0.02 / max(1e-4, float(np.mean(rms[i:j])) + 0.002)
                    pauses.append((mid_t, depth, float(i) * 0.02, float(j) * 0.02))
                i = j
            else:
                i += 1
        return round(st, 3), round(ed, 3), pauses
    except Exception:  # noqa: BLE001
        return fallback_start, fallback_end, []


def _detect_speech_bounds(wav_path, fallback_start, fallback_end):
    """兼容接口：返回实测人声起止毫秒 (start_sec, end_sec)。"""
    st, ed, _ = _detect_speech_islands(wav_path, fallback_start, fallback_end)
    return st, ed


def _write_clip_ass(ass_path, dialogue, start_sec, end_sec, width, height, pauses=None, is_voice_over=False, asr_words=None, max_end=None, emotion_tier="calm", pop_in=True):
    """生成商业短剧级竖屏安全区真同步分句字幕：优先字级 ASR 强制对齐（±30ms），否则语音频带停顿对齐；严格 >=40ms 零重叠且不越界。"""
    font_name = _detect_cjk_font()
    font_size = max(34, int(min(width, height) * 0.068))
    # 竖屏提升至 24% 安全带，避开抖音/红果/番茄底部作者栏与进度条
    margin_v = max(140, int(height * 0.24)) if height >= width else max(48, int(height * 0.10))
    margin_lr = max(40, int(width * 0.07))
    max_chars = 13 if height >= width else 24
    clauses = _split_dialogue_clauses(dialogue, max_chars=max_chars)
    st_f = max(0.01, float(start_sec))
    ed_f = max(st_f + 0.35, float(end_sec))
    cap_f = float(max_end) if (max_end is not None and float(max_end) > 0.2) else ed_f
    ed_f = min(cap_f, ed_f)
    total_span = ed_f - st_f
    gap = 0.04
    while len(clauses) > 1 and total_span < len(clauses) * 0.38 + (len(clauses) - 1) * gap:
        clauses = ["".join(clauses)]

    style_name = "VoiceOver" if is_voice_over else ("Shout" if emotion_tier == "shout" else "Default")
    pop_tag = "{\\fscx92\\fscy92\\t(0,85,\\fscx100\\fscy100)}" if (pop_in and not is_voice_over) else ""
    events = []
    if asr_words and len(asr_words) >= 2:
        from film import audio_align as _aalign
        mapped = _aalign.map_clauses_to_asr_words(clauses, asr_words, st_f, ed_f, gap=gap, max_end=cap_f)
        for c_st, c_ed, cl in mapped:
            wrapped = _wrap_dialogue(cl, max_chars=max_chars + 1)
            events.append("Dialogue: 0,%s,%s,%s,,0,0,0,,%s%s" % (_fmt_ass_time(c_st), _fmt_ass_time(c_ed), style_name, pop_tag, wrapped))
    else:
        weights = [max(2, len(c)) for c in clauses]
        w_sum = float(sum(weights) or 1)
        min_seg = 0.30

        split_pts = []
        avail_pauses = list(pauses or [])
        acc_w = 0.0
        prev_t = st_f
        for ci in range(len(clauses) - 1):
            rem = len(clauses) - 1 - ci
            lo = prev_t + min_seg + gap
            hi = ed_f - rem * (min_seg + gap)
            acc_w += weights[ci]
            ideal_t = st_f + total_span * (acc_w / w_sum)
            best_p = None
            best_score = -1.0
            for p in avail_pauses:
                pt = float(p[0])
                if pt <= lo or pt >= hi:
                    continue
                dist = abs(pt - ideal_t)
                if dist <= max(0.55, total_span * 0.26):
                    score = float(p[1]) / (0.15 + dist)
                    if score > best_score:
                        best_score = score
                        best_p = pt
            chosen = best_p if best_p is not None else ideal_t
            chosen = max(lo, min(hi, chosen)) if hi > lo else (lo + hi) * 0.5
            split_pts.append(chosen)
            prev_t = chosen

        bounds = [st_f] + split_pts + [ed_f]
        for ci, cl in enumerate(clauses):
            c_st = bounds[ci] + (gap * 0.5 if ci > 0 else 0.0)
            c_ed = bounds[ci + 1] - (gap * 0.5 if ci < len(clauses) - 1 else 0.0)
            if c_ed <= c_st + 0.08:
                c_ed = c_st + 0.08
            wrapped = _wrap_dialogue(cl, max_chars=max_chars + 1)
            events.append("Dialogue: 0,%s,%s,%s,,0,0,0,,%s%s" % (_fmt_ass_time(c_st), _fmt_ass_time(c_ed), style_name, pop_tag, wrapped))

    content = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        "PlayResX: %d\n"
        "PlayResY: %d\n"
        "WrapStyle: 2\n"
        "\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: Default,%s,%d,&H00FFFFFF,&H000000FF,&H000D0D0D,&H80000000,"
        "-1,0,0,0,100,100,1,0,1,4.2,2.4,2,%d,%d,%d,1\n"
        "Style: Shout,%s,%d,&H00C8F2FF,&H000000FF,&H000D0D0D,&H88000000,"
        "-1,0,0,0,104,104,1.2,0,1,4.6,2.8,2,%d,%d,%d,1\n"
        "Style: VoiceOver,%s,%d,&H00B8EEFF,&H000000FF,&H000D0D0D,&H80000000,"
        "0,-1,0,0,100,100,1,0,1,3.6,2.0,2,%d,%d,%d,1\n"
        "\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        "%s\n"
    ) % (
        width, height,
        font_name, font_size, margin_lr, margin_lr, margin_v,
        font_name, int(round(font_size * 1.06)), margin_lr, margin_lr, margin_v,
        font_name, max(26, font_size - 2), margin_lr, margin_lr, margin_v,
        "\n".join(events),
    )
    with open(ass_path, "w", encoding="utf-8") as f:
        f.write(content)
    return content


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
    for bi, b in enumerate(blocks):
        ov = fade_n // 2
        s0 = max(0, int(round(b["start"] * sr)) - (ov if bi > 0 else 0))
        s1 = min(n, int(round(b["end"] * sr)) + (ov if bi < len(blocks) - 1 else 0))
        blen = s1 - s0
        if blen <= 0:
            continue
        t = np.linspace(0.0, blen / float(sr), blen, endpoint=False, dtype=np.float32)
        amb = b["ambient"]
        white_l = rng.normal(0.0, 1.0, blen).astype(np.float32)
        white_r = rng.normal(0.0, 1.0, blen).astype(np.float32)
        if amb == "rain_storm":
            k12 = np.ones(12, dtype=np.float32) / 12.0
            rumble = 0.020 * np.sin(2.0 * math.pi * 52.0 * t + 0.7 * np.sin(0.6 * t))
            swell = 0.75 + 0.25 * np.sin(2.0 * math.pi * 0.14 * t)
            sig_l = (0.042 * np.convolve(white_l, k12, mode="same") + rumble) * swell
            sig_r = (0.042 * np.convolve(white_r, k12, mode="same") + rumble) * swell
        elif amb == "aquarium_hum":
            k28 = np.ones(28, dtype=np.float32) / 28.0
            sub = 0.014 * np.sin(2.0 * math.pi * 84.0 * t) + 0.008 * np.sin(2.0 * math.pi * 126.0 * t)
            sig_l = 0.024 * np.convolve(white_l, k28, mode="same") + sub
            sig_r = 0.024 * np.convolve(white_r, k28, mode="same") + sub
        elif amb == "night_wind":
            k24 = np.ones(24, dtype=np.float32) / 24.0
            mod = 0.6 + 0.4 * np.sin(2.0 * math.pi * 0.22 * t)
            sig_l = 0.030 * np.convolve(white_l, k24, mode="same") * mod
            sig_r = 0.030 * np.convolve(white_r, k24, mode="same") * mod
        elif amb == "city_street":
            k20 = np.ones(20, dtype=np.float32) / 20.0
            rumble = 0.014 * np.sin(2.0 * math.pi * 68.0 * t + 0.5 * np.sin(0.35 * t))
            swell = 0.72 + 0.28 * np.sin(2.0 * math.pi * 0.18 * t)
            sig_l = (0.024 * np.convolve(white_l, k20, mode="same") + rumble) * swell
            sig_r = (0.024 * np.convolve(white_r, k20, mode="same") + rumble) * swell
        elif amb in ("river_cicada", "nature", "outdoor", "forest", "river"):
            k14 = np.ones(14, dtype=np.float32) / 14.0
            k36 = np.ones(36, dtype=np.float32) / 36.0
            mod = 0.70 + 0.30 * np.sin(2.0 * math.pi * 0.16 * t)
            sig_l = (0.018 * np.convolve(white_l, k14, mode="same") + 0.014 * np.convolve(white_l, k36, mode="same")) * mod
            sig_r = (0.018 * np.convolve(white_r, k14, mode="same") + 0.014 * np.convolve(white_r, k36, mode="same")) * mod
        else:
            # indoor_hum: 纯净室内空气底噪（彻底删除 60Hz 工频电流嗡声与 np.roll 梳状滤波！）
            k36 = np.ones(36, dtype=np.float32) / 36.0
            k64 = np.ones(64, dtype=np.float32) / 64.0
            sig_l = 0.014 * np.convolve(white_l, k36, mode="same") + 0.008 * np.convolve(white_l, k64, mode="same")
            sig_r = 0.014 * np.convolve(white_r, k36, mode="same") + 0.008 * np.convolve(white_r, k64, mode="same")

        env = np.ones(blen, dtype=np.float32)
        fn = min(fade_n, blen // 3)
        if fn > 1:
            theta = np.linspace(0.0, math.pi * 0.5, fn, dtype=np.float32)
            env[:fn] *= np.sin(theta)
            env[-fn:] *= np.cos(theta)
        out_l[s0:s1] += sig_l * env
        out_r[s0:s1] += sig_r * env

    _write_wav_stereo(out_wav, out_l, out_r, sr=sr)


_MOOD_CHORD_BANKS = {
    "mystery_tension": {
        "chords": [
            (73.42, 146.83, 220.00, 261.63),   # Dm7
            (58.27, 116.54, 174.61, 220.00),   # Bbmaj7
            (98.00, 146.83, 196.00, 233.08),   # Gm
            (55.00, 110.00, 164.81, 220.00),   # A5
        ],
        "pulse_hz": 1.25,
        "pulse_depth": 0.22,
        "bar_sec": 6.0,
        "gain": 0.095,
    },
    "confrontation_high": {
        "chords": [
            (82.41, 164.81, 246.94, 293.66),   # Em7
            (87.31, 174.61, 261.63, 329.63),   # Fmaj7
            (73.42, 146.83, 220.00, 261.63),   # Dm7
            (61.74, 123.47, 185.00, 246.94),   # B5
        ],
        "pulse_hz": 2.60,
        "pulse_depth": 0.34,
        "bar_sec": 4.0,
        "gain": 0.115,
    },
    "humiliation_cold": {
        "chords": [
            (65.41, 130.81, 196.00, 233.08),   # Cm7
            (51.91, 103.83, 155.56, 196.00),   # Abmaj7
            (58.27, 116.54, 174.61, 207.65),   # Bb
            (49.00, 98.00, 146.83, 196.00),    # G5
        ],
        "pulse_hz": 0.45,
        "pulse_depth": 0.16,
        "bar_sec": 8.0,
        "gain": 0.078,
    },
    "payoff_rise": {
        "chords": [
            (65.41, 130.81, 196.00, 261.63),   # C
            (98.00, 146.83, 196.00, 246.94),   # G
            (55.00, 110.00, 164.81, 220.00),   # Am
            (87.31, 130.81, 174.61, 220.00),   # F
        ],
        "pulse_hz": 2.00,
        "pulse_depth": 0.28,
        "bar_sec": 4.0,
        "gain": 0.110,
    },
    "warm_memory": {
        "chords": [
            (87.31, 174.61, 220.00, 261.63),   # Fmaj7
            (73.42, 146.83, 220.00, 261.63),   # Dm7
            (58.27, 116.54, 174.61, 220.00),   # Bbmaj7
            (65.41, 130.81, 196.00, 233.08),   # C7
        ],
        "pulse_hz": 0.60,
        "pulse_depth": 0.12,
        "bar_sec": 8.0,
        "gain": 0.082,
    },
}


def _synthesize_mood_bgm(segments_meta, out_wav, sr=48000):
    """按全集每场 bgm_mood 生成 5 情绪动态配乐轨（相邻同情绪自动合并，切换 0.8s 平滑交叉淡化，riser_drop 前自动制造 0.18s 静音跌落）。"""
    total_sec = sum(float(m["out_dur"]) for m in segments_meta)
    n = max(1, int(round(total_sec * sr)))
    out_l = np.zeros(n, dtype=np.float32)
    out_r = np.zeros(n, dtype=np.float32)

    blocks = []
    cur_t = 0.0
    _MOOD_ALIASES = {
        "conflict_hype": "confrontation_high",
        "emotional_tear": "warm_memory",
        "fantasy_epic": "payoff_rise",
        "mystery_cinematic": "mystery_tension",
    }
    for m in segments_meta:
        raw_mood = str(m.get("bgm_mood") or "mystery_tension").strip()
        mood = _MOOD_ALIASES.get(raw_mood, raw_mood)
        if mood not in _MOOD_CHORD_BANKS:
            mood = "mystery_tension"
        d = float(m["out_dur"])
        if blocks and blocks[-1]["mood"] == mood:
            blocks[-1]["end"] += d
        else:
            blocks.append({"mood": mood, "start": cur_t, "end": cur_t + d})
        cur_t += d

    xfade_n = int(0.8 * sr)
    for bi_m, b in enumerate(blocks):
        ov = xfade_n // 2
        s0 = max(0, int(round(b["start"] * sr)) - (ov if bi_m > 0 else 0))
        s1 = min(n, int(round(b["end"] * sr)) + (ov if bi_m < len(blocks) - 1 else 0))
        blen = s1 - s0
        if blen <= 0:
            continue
        spec = _MOOD_CHORD_BANKS[b["mood"]]
        bar_sec = spec["bar_sec"]
        chords = spec["chords"]
        pad_l = np.zeros(blen, dtype=np.float32)
        pad_r = np.zeros(blen, dtype=np.float32)

        bar_samples = max(sr, int(round(bar_sec * sr)))
        bar_ov = min(int(0.8 * sr), bar_samples // 3)
        bar_i = 0
        pos = 0
        while pos < blen:
            seg_s = max(0, pos - (bar_ov // 2 if bar_i > 0 else 0))
            seg_e = min(blen, pos + bar_samples + (bar_ov // 2))
            clen = seg_e - seg_s
            if clen <= 0:
                break
            tb = np.linspace(0.0, clen / float(sr), clen, endpoint=False, dtype=np.float32)
            freqs = chords[bar_i % len(chords)]
            # 钢琴/拨弦式自然 ADSR 音符琶音 + 极轻暖和弦踏板延音（告别单调嗡鸣且跨小节零静音断层）
            cl = np.zeros(clen, dtype=np.float32)
            cr = np.zeros(clen, dtype=np.float32)
            note_step = max(0.38, min(0.75, bar_sec / 6.0))
            n_notes = max(2, int(round((clen / float(sr)) / note_step)))
            # 轻柔钢琴延音踏板底床（高频泛音轻柔呼吸，绝非单频低频嗡声）
            pedal = (
                0.14 * np.sin(2.0 * math.pi * freqs[1] * tb)
                + 0.11 * np.sin(2.0 * math.pi * freqs[2] * tb + 0.5)
                + 0.08 * np.sin(2.0 * math.pi * freqs[3] * tb + 1.1)
            )
            cl += pedal
            cr += pedal * 0.96
            for ni in range(n_notes):
                f_note = freqs[ni % len(freqs)] * (2.0 if (ni % 4 == 3) else 1.0)
                st_i = int(round(ni * note_step * sr))
                nt_len = min(clen - st_i, int(round(note_step * 2.1 * sr)))
                if nt_len <= 16:
                    continue
                tn = np.linspace(0.0, nt_len / float(sr), nt_len, endpoint=False, dtype=np.float32)
                atk = np.minimum(1.0, tn / 0.018)
                dec = np.exp(-2.1 * tn)
                env_n = atk * dec
                wave_n = (
                    0.56 * np.sin(2.0 * math.pi * f_note * tn)
                    + 0.24 * np.sin(2.0 * math.pi * (f_note * 2.0) * tn) * np.exp(-2.0 * tn)
                    + 0.10 * np.sin(2.0 * math.pi * (f_note * 3.0) * tn) * np.exp(-3.5 * tn)
                ) * env_n * 0.52
                pan_l = 0.62 if (ni % 2 == 0) else 0.42
                pan_r = 0.42 if (ni % 2 == 0) else 0.62
                cl[st_i:st_i + nt_len] += wave_n * pan_l
                cr[st_i:st_i + nt_len] += wave_n * pan_r
            cenv = np.ones(clen, dtype=np.float32)
            fn = min(bar_ov, clen // 3)
            if fn > 1:
                th = np.linspace(0.0, math.pi * 0.5, fn, dtype=np.float32)
                if bar_i > 0:
                    cenv[:fn] *= np.sin(th)
                if seg_e < blen:
                    cenv[-fn:] *= np.cos(th)
            pad_l[seg_s:seg_e] += cl * cenv
            pad_r[seg_s:seg_e] += cr * cenv
            pos += bar_samples
            bar_i += 1

        benv = np.full(blen, spec["gain"], dtype=np.float32)
        fn_b = min(xfade_n, blen // 3)
        if fn_b > 1:
            th_b = np.linspace(0.0, math.pi * 0.5, fn_b, dtype=np.float32)
            benv[:fn_b] *= np.sin(th_b)
            benv[-fn_b:] *= np.cos(th_b)
        out_l[s0:s1] += pad_l * benv
        out_r[s0:s1] += pad_r * benv

    # 在 riser_drop 反转点前制造 0.18s 平滑戏剧静音跌落（15ms 斜坡消除数字爆音）
    cur_t = 0.0
    ramp_n = int(0.015 * sr)
    for m in segments_meta:
        d = float(m["out_dur"])
        if str(m.get("sfx_cue") or "") == "riser_drop":
            drop_end = min(n, int(round((cur_t + max(0.3, d - 0.12)) * sr)))
            drop_start = max(0, drop_end - int(0.18 * sr))
            dlen = drop_end - drop_start
            if dlen > 4:
                duck = np.full(dlen, 0.08, dtype=np.float32)
                rn = min(ramp_n, dlen // 3)
                if rn > 1:
                    duck[:rn] = np.linspace(1.0, 0.08, rn, dtype=np.float32)
                    duck[-rn:] = np.linspace(0.08, 1.0, rn, dtype=np.float32)
                out_l[drop_start:drop_end] *= duck
                out_r[drop_start:drop_end] *= duck
        cur_t += d

    # 集首快起（0.25s 适配黄金3秒）+ 集尾干净收尾
    in_n = min(int(0.25 * sr), n // 6)
    out_n = min(int(0.65 * sr), n // 6)
    if in_n > 1:
        r_in = np.linspace(0.0, 1.0, in_n, dtype=np.float32)
        out_l[:in_n] *= r_in
        out_r[:in_n] *= r_in
    if out_n > 1:
        r_out = np.linspace(1.0, 0.0, out_n, dtype=np.float32)
        out_l[-out_n:] *= r_out
        out_r[-out_n:] *= r_out

    _write_wav_stereo(out_wav, out_l, out_r, sr=sr)


def _synthesize_sfx_track(segments_meta, out_wav, sr=48000):
    """Track 4 商业短剧戏剧音效轨（impact_boom / riser_drop / cliff_sting / slap_hit，纯 NumPy 确定性合成）。"""
    total_sec = sum(float(m["out_dur"]) for m in segments_meta)
    n = max(1, int(round(total_sec * sr)))
    rng = np.random.default_rng(108)
    out_l = np.zeros(n, dtype=np.float32)
    out_r = np.zeros(n, dtype=np.float32)

    cur_t = 0.0
    sfx_count = 0
    for m in segments_meta:
        d = float(m["out_dur"])
        cue = str(m.get("sfx_cue") or "none").strip()
        if cue == "impact_boom":
            # 黄金3秒/强冲突低频重击（95Hz→34Hz pitch drop + 瞬态冲击）
            dur = min(0.85, d)
            s0 = int(round(cur_t * sr))
            k = min(n - s0, int(round(dur * sr)))
            if k > 16:
                tt = np.linspace(0.0, k / float(sr), k, endpoint=False, dtype=np.float32)
                phase = 2.0 * math.pi * (34.0 * tt + (61.0 / 4.5) * (1.0 - np.exp(-4.5 * tt)))
                sub = np.sin(phase) * np.exp(-3.4 * tt)
                hit = rng.normal(0.0, 1.0, k).astype(np.float32) * np.exp(-26.0 * tt)
                sig = 0.42 * sub + 0.16 * hit
                out_l[s0:s0 + k] += sig
                out_r[s0:s0 + k] += sig * 0.96
                sfx_count += 1
        elif cue == "riser_drop":
            dur = min(1.0, max(0.35, d - 0.25))
            s0 = int(round((cur_t + max(0.0, d - dur - 0.22)) * sr))
            k = min(n - s0, int(round(dur * sr)))
            if k > 16 and s0 >= 0:
                tt = np.linspace(0.0, k / float(sr), k, endpoint=False, dtype=np.float32)
                prog = tt / max(0.1, dur)
                freq = 160.0 + 480.0 * (prog ** 2)
                sweep = np.sin(2.0 * math.pi * np.cumsum(freq) / float(sr))
                k8 = np.ones(8, dtype=np.float32) / 8.0
                noise_l = np.convolve(rng.normal(0.0, 1.0, k).astype(np.float32), k8, mode="same")
                noise_r = np.convolve(rng.normal(0.0, 1.0, k).astype(np.float32), k8, mode="same")
                env = (prog ** 1.6) * 0.22
                rn = min(int(0.015 * sr), k // 4)
                if rn > 1:
                    env[-rn:] *= np.linspace(1.0, 0.0, rn, dtype=np.float32)
                out_l[s0:s0 + k] += (0.65 * sweep + 0.35 * noise_l) * env
                out_r[s0:s0 + k] += (0.65 * sweep + 0.35 * noise_r) * env
                sfx_count += 1
        elif cue == "cliff_sting":
            dur = min(0.95, d)
            s0 = max(0, int(round((cur_t + max(0.0, d - dur)) * sr)))
            k = min(n - s0, int(round(dur * sr)))
            if k > 16:
                tt = np.linspace(0.0, k / float(sr), k, endpoint=False, dtype=np.float32)
                low = np.sin(2.0 * math.pi * 55.0 * tt) + 0.6 * np.sin(2.0 * math.pi * 110.0 * tt)
                ring = np.sin(2.0 * math.pi * 659.25 * tt) * np.exp(-3.2 * tt)
                env = np.exp(-2.6 * tt)
                an = min(int(0.010 * sr), k // 6)
                if an > 1:
                    env[:an] *= np.linspace(0.0, 1.0, an, dtype=np.float32)
                    env[-an:] *= np.linspace(1.0, 0.0, an, dtype=np.float32)
                sig = (0.28 * low + 0.12 * ring) * env
                out_l[s0:s0 + k] += sig
                out_r[s0:s0 + k] += (0.28 * low + 0.12 * np.sin(2.0 * math.pi * 663.0 * tt) * np.exp(-3.2 * tt)) * env
                sfx_count += 1
        elif cue == "slap_hit":
            # 打脸/动作瞬态爆发
            dur = min(0.24, d)
            s0 = int(round((cur_t + min(0.25, d * 0.25)) * sr))
            k = min(n - s0, int(round(dur * sr)))
            if k > 16 and s0 >= 0:
                tt = np.linspace(0.0, k / float(sr), k, endpoint=False, dtype=np.float32)
                crack = rng.normal(0.0, 1.0, k).astype(np.float32) * np.exp(-38.0 * tt)
                thud = np.sin(2.0 * math.pi * 68.0 * tt) * np.exp(-16.0 * tt)
                sig = 0.34 * crack + 0.28 * thud
                out_l[s0:s0 + k] += sig
                out_r[s0:s0 + k] += sig
                sfx_count += 1
        cur_t += d

    _write_wav_stereo(out_wav, out_l, out_r, sr=sr)
    return sfx_count


def _synthesize_cinematic_bgm(total_sec, out_wav, sr=48000):
    """兼容旧接口的单情绪连续电影感 BGM 合成器。"""
    _synthesize_mood_bgm([{"out_dur": float(total_sec), "bgm_mood": "mystery_tension", "sfx_cue": "none"}], out_wav, sr=sr)


def compute_clip_retiming(
    raw_dur,
    trim_head,
    avail_dur,
    target_sec,
    voice_dur=0.0,
    voice_offset=0.06,
    is_audio_driven=False,
    use_native_audio=False,
    dialogue="",
):
    """计算防腰斩的镜头时长与弹性变速比 (out_dur, trim_head, video_pts_scale, audio_tempo)。"""
    v_scale = 1.0
    a_tempo = 1.0
    if use_native_audio:
        if dialogue and voice_dur > 0:
            out_dur = min(avail_dur, max(target_sec, voice_dur + 0.45))
        else:
            out_dur = min(avail_dur, max(target_sec, 4.2) if dialogue else target_sec)
        return out_dur, trim_head, v_scale, a_tempo
    if voice_dur > 0:
        needed = voice_offset + voice_dur + 0.12
        if needed <= avail_dur:
            # 对白镜紧跟说完后的 0.32s 气口切镜，避免人说完后字幕消失还要空呆 1 秒
            tight_dur = max(1.8, min(target_sec, needed + 0.32))
            out_dur = max(tight_dur, needed)
            return min(avail_dur, out_dur), trim_head, v_scale, a_tempo
        new_head = 0.0 if is_audio_driven else max(0.0, min(0.06, raw_dur - needed))
        max_raw_span = max(1.4, raw_dur - new_head)
        if needed <= max_raw_span:
            return needed, new_head, 1.0, 1.0
        stretch_cap = max_raw_span * 1.22
        if needed <= stretch_cap:
            v_scale = round(needed / max_raw_span, 4)
            return needed, new_head, v_scale, 1.0
        v_scale = 1.22
        a_tempo = round(min(1.15, max(1.0, voice_dur / max(0.5, stretch_cap - voice_offset - 0.12))), 4)
        return stretch_cap, new_head, v_scale, a_tempo
    return min(avail_dur, target_sec), trim_head, 1.0, 1.0


def _level_dialogue_wav(wav_path, target_rms=0.14):
    """单镜人声有效电平拉齐（E4：有界静态增益 ±7dB，消灭跨角色/跨镜音量忽大忽小）。"""
    try:
        with wave.open(wav_path, "rb") as wf:
            sr = wf.getframerate()
            ch = wf.getnchannels()
            n_fr = wf.getnframes()
            raw = np.frombuffer(wf.readframes(n_fr), dtype="<i2").astype(np.float32) / 32768.0
        if len(raw) < 128:
            return
        arr = raw.reshape(-1, ch) if ch > 1 else raw.reshape(-1, 1)
        mono = arr.mean(axis=1)
        sp = _bandpass_speech(mono, sr)
        win = max(1, int(sr * 0.02))
        nf = len(sp) // win
        if nf < 2:
            return
        rms = np.sqrt(np.mean(sp[: nf * win].reshape(nf, win) ** 2, axis=1))
        p90 = float(np.percentile(rms, 90))
        if p90 < 0.008:
            return
        active_rms = float(np.mean(rms[rms >= p90 * 0.35])) if np.any(rms >= p90 * 0.35) else p90
        if active_rms < 0.008:
            return
        gain = max(0.45, min(2.25, float(target_rms) / active_rms))
        if abs(gain - 1.0) < 0.06:
            return
        arr = np.clip(arr * gain, -0.96, 0.96)
        pcm = (arr * 32767.0).astype("<i2")
        with wave.open(wav_path, "wb") as wf:
            wf.setnchannels(ch)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(pcm.tobytes())
    except Exception:  # noqa: BLE001
        pass


def compose_episode_mp4(
    clips,
    out_path,
    burn_subtitles=True,
    mix_voice=True,
    enable_bgm=True,
    enable_ambience=True,
    enable_sfx=True,
    enable_color_grade=True,
    keep_raw_audio=False,
    fps=24,
    target_width=None,
    target_height=None,
    target_lufs=-16.0,
    crf=17,
    preset="medium",
    enable_unsharp=True,
    enable_color_match=True,
    enable_film_grain=True,
    enable_jl_cuts=True,
    enable_kinetic_fx=True,
    export_stems_dir=None,
    clean_feed_path=None,
):
    """V4.5 商业混动无缝合成器：原生支持 I2V 真视频与 1080P 关键帧缓动动态漫同轨混剪，
    统一经解耦 EDL 四轨混音 + 情绪动态人声与空间混响 + 同场 CIE-Lab 校色/胶片颗粒 + J/L-Cut 交付。
    """
    import re as _re_sub
    from concurrent.futures import ThreadPoolExecutor
    from film.audio import sound_engine as _snd
    from film.timeline import color_match as _cm, edl as _edl
    if not ffmpeg_available():
        raise RuntimeError("当前环境未安装 ffmpeg/ffprobe，无法在服务端合成整集 MP4")

    raw_valid = [
        c for c in (clips or [])
        if (c.get("video_path") and os.path.isfile(c["video_path"]))
        or (c.get("image_path") and os.path.isfile(c["image_path"]))
    ]
    if not raw_valid:
        raise ValueError("本集没有可用的本地镜头视频或关键帧图片文件")

    if target_width and target_height:
        w, h = int(target_width), int(target_height)
    else:
        first_v = next((c["video_path"] for c in raw_valid if c.get("video_path") and os.path.isfile(c["video_path"])), None)
        if first_v:
            first_info = _probe_media(first_v)
            w = first_info["width"] or 720
            h = first_info["height"] or 1280
        else:
            w, h = 1080, 1920
        if max(w, h) > 1280 and first_v:
            scale = 1280.0 / float(max(w, h))
            w = int(round(w * scale))
            h = int(round(h * scale))
    w = max(2, w - (w % 2))
    h = max(2, h - (h % 2))
    fps_i = max(12, int(fps or 24))
    lufs_i = max(-24.0, min(-14.0, float(target_lufs if target_lufs is not None else -16.0)))

    voice_count = 0
    sub_count = 0
    asr_aligned_clips = 0
    sub_audit_failed = []
    segments_meta = []
    global_sub_cues = []
    global_t_acc = 0.0
    hybrid_i2v_clips = 0
    hybrid_animatic_clips = 0

    with tempfile.TemporaryDirectory(prefix="aado_compose_") as tmpdir:
        # V4.5 商业混动无缝预处理：对缺少真视频（或显式 render_mode='animatic_hybrid'）的镜头并发渲染 1080P 余弦缓动微动底片
        def _prep_hybrid_clip(item):
            idx_h, c_in = item
            has_vid = bool(c_in.get("video_path") and os.path.isfile(c_in["video_path"]))
            force_anim = (str(c_in.get("render_mode") or "") == "animatic_hybrid")
            if has_vid and not force_anim:
                return idx_h, dict(c_in), "i2v"
            img_p = c_in.get("image_path")
            if not (img_p and os.path.isfile(img_p)):
                return idx_h, dict(c_in), "i2v"
            ap_h = c_in.get("voice_path") if mix_voice else None
            vd_h = 0.0
            if ap_h and os.path.isfile(ap_h):
                try:
                    vd_h = float(_probe_media(ap_h).get("duration") or 0.0)
                except Exception:  # noqa: BLE001
                    vd_h = 0.0
            t_ms = c_in.get("duration_target_ms")
            if vd_h > 0.25:
                cd_h = max(2.1, min(7.8, vd_h + 0.50))
            elif t_ms:
                cd_h = max(1.8, min(5.0, float(t_ms) / 1000.0))
            else:
                cd_h = 3.0 if str(c_in.get("dialogue") or "").strip() else 2.2
            nf_h = max(int(round(1.6 * float(fps_i))), int(round(cd_h * float(fps_i))))
            cd_exact = round(float(nf_h) / float(fps_i), 4)
            seg_anim = os.path.join(tmpdir, "hybrid_anim_%04d.mp4" % idx_h)
            want_shake = bool(enable_kinetic_fx and (
                str(c_in.get("sfx_cue") or "") in ("impact_boom", "slap_hit", "riser_drop")
                or bool(c_in.get("is_kinetic"))
            ))
            vf_anim = build_animatic_motion_filter(c_in.get("move"), w, h, nf_h, fps=fps_i, impact_shake=want_shake)
            cmd_a = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", img_p,
                "-vf", vf_anim,
                "-frames:v", str(nf_h),
                "-an",
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "15",
                "-pix_fmt", "yuv420p", "-video_track_timescale", "24000",
                seg_anim,
            ]
            pr_a = subprocess.run(cmd_a, capture_output=True, text=True, timeout=120)
            if pr_a.returncode != 0:
                raise RuntimeError("混动动态漫镜头 %s 渲染失败：%s" % (c_in.get("shot_no") or (idx_h + 1), (pr_a.stderr or "")[:240]))
            mc = dict(c_in)
            mc["video_path"] = seg_anim
            mc["audio_driven"] = True
            mc["use_native_audio"] = False
            mc["duration_target_ms"] = int(round(cd_exact * 1000))
            mc["render_mode"] = "animatic_hybrid"
            return idx_h, mc, "animatic"

        need_anim_cnt = sum(
            1 for c in raw_valid
            if (str(c.get("render_mode") or "") == "animatic_hybrid")
            or not (c.get("video_path") and os.path.isfile(c["video_path"]))
        )
        if need_anim_cnt > 0:
            with ThreadPoolExecutor(max_workers=min(4, max(1, need_anim_cnt))) as ex_h:
                prepped = list(ex_h.map(_prep_hybrid_clip, enumerate(raw_valid)))
            valid = []
            for _, mc, kind_m in sorted(prepped, key=lambda x: x[0]):
                valid.append(mc)
                if kind_m == "animatic":
                    hybrid_animatic_clips += 1
                else:
                    hybrid_i2v_clips += 1
        else:
            valid = [dict(c) for c in raw_valid]
            hybrid_i2v_clips = len(valid)

        # V4.0 Wave 1A：预计算同场跨模型（含 I2V 与混动动态漫之间！）CIE-Lab 色彩/曝光匹配参数，彻底消除切镜跳闪
        color_match_list = []
        color_matched_clips = 0
        if enable_color_match and len(valid) >= 2:
            stats_in = []
            for c in valid:
                v_st = None
                try:
                    _pi = _probe_media(c["video_path"])
                    v_st = _cm.extract_video_midpoint_color_stats(c["video_path"], duration_sec=_pi.get("duration") or 2.0)
                except Exception:  # noqa: BLE001
                    v_st = None
                stats_in.append({
                    "scene_no": int(c.get("scene_no") or 1),
                    "is_flashback": bool(c.get("is_flashback")),
                    "stats": v_st,
                })
            color_match_list = _cm.compute_scene_color_matches(stats_in)
            color_matched_clips = sum(1 for x in color_match_list if x.get("needed"))
        else:
            color_match_list = [{"needed": False} for _ in valid]

        seg_v_paths = []
        seg_dlg_paths = []
        per_seg_local_cues = {}
        has_any_sub = bool(burn_subtitles and any(str(c.get("dialogue") or "").strip() for c in valid))

        for idx, clip in enumerate(valid):
            vpath = clip["video_path"]
            apath = clip.get("voice_path") if mix_voice else None
            if apath and not os.path.isfile(apath):
                apath = None
            dialogue = str(clip.get("dialogue") or "").strip() if burn_subtitles else ""
            sc_no = int(clip.get("scene_no") or 1)
            next_sc_no = int(valid[idx + 1].get("scene_no") or sc_no) if (idx + 1) < len(valid) else sc_no
            prev_sc_no = int(valid[idx - 1].get("scene_no") or sc_no) if idx > 0 else sc_no

            # V4.0 0–3s 黄金钩子：首镜默认硬切冷开场（绝不浪费 0.22s 黑场淡入！）
            trans_in = str(clip.get("transition_in") or "").strip()
            if not trans_in:
                if idx == 0:
                    trans_in = "hard_cut"
                elif sc_no != prev_sc_no:
                    trans_in = "dip_to_black"
                else:
                    trans_in = "hard_cut"
            is_scene_out = (idx + 1) < len(valid) and (next_sc_no != sc_no)
            is_last_shot = (idx == len(valid) - 1)
            is_cliff_freeze = bool(is_last_shot and clip.get("is_cliffhanger"))
            cliff_freeze_sec = 0.45 if is_cliff_freeze else 0.0
            emotion_tier = _snd.classify_dialogue_emotion(
                emotion=str(clip.get("emotion") or ""),
                dialogue=dialogue,
                vocal_delivery=str(clip.get("vocal_delivery") or ""),
            )
            amb_key = str(clip.get("ambient_sound") or "indoor_hum")

            v_info = _probe_media(vpath)
            raw_dur = v_info["duration"]
            is_audio_driven = bool(clip.get("audio_driven"))
            use_native_audio = bool(clip.get("use_native_audio"))
            is_hybrid_anim = (str(clip.get("render_mode") or "") == "animatic_hybrid")
            if is_hybrid_anim:
                # 混动动态漫底片无 AI 尾帧飘移，保留完整余弦缓出阻尼帧
                trim_head = 0.0
                trim_tail = 0.0
            elif is_audio_driven or use_native_audio:
                trim_head = 0.0
                trim_tail = 0.12 if raw_dur >= 3.2 else 0.0
            else:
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
                target_sec = max(1.6, min(4.8, float(target_ms) / 1000.0))
            else:
                target_sec = 3.2 if dialogue else 2.6

            voice_offset = 0.0 if (is_audio_driven or use_native_audio) else 0.06
            # 静音镜严禁混入视频模型原生音轨（彻底根除 Wan 3.0 静音镜自言自语乱码声！）
            eff_use_native = bool(use_native_audio and v_info["has_audio"] and dialogue)
            tts_ref_dur = voice_dur
            if eff_use_native:
                probe_wav = os.path.join(tmpdir, "nat_probe_%04d.wav" % idx)
                p_pr = subprocess.run(
                    ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", vpath,
                     "-vn", "-ar", "16000", "-ac", "1", probe_wav],
                    capture_output=True, text=True, timeout=60,
                )
                if p_pr.returncode == 0 and os.path.isfile(probe_wav):
                    nat_st, nat_ed, _ = _detect_speech_islands(probe_wav, 0.06, avail_dur)
                    if nat_ed > 0.6:
                        voice_dur = nat_ed
                        if tts_ref_dur > 0.4 and nat_ed > (nat_st + tts_ref_dur + 1.25):
                            voice_dur = min(nat_ed, nat_st + tts_ref_dur + 0.95)

            out_dur, trim_head, v_pts_scale, a_tempo = compute_clip_retiming(
                raw_dur=raw_dur, trim_head=trim_head, avail_dur=avail_dur,
                target_sec=target_sec, voice_dur=voice_dur, voice_offset=voice_offset,
                is_audio_driven=is_audio_driven, use_native_audio=eff_use_native,
                dialogue=dialogue,
            )
            base_frames = max(int(round(1.4 * float(fps_i))), int(round(out_dur * float(fps_i))))
            freeze_frames = int(round(cliff_freeze_sec * float(fps_i))) if is_cliff_freeze else 0
            n_frames = base_frames + freeze_frames
            base_dur = round(float(base_frames) / float(fps_i), 6)
            out_dur = round(float(n_frames) / float(fps_i), 6)
            n_samples = int(round(float(n_frames) * 48000.0 / float(fps_i)))

            seg_dlg = os.path.join(tmpdir, "seg_dlg_%04d.wav" % idx)
            space_flt = _snd.build_dialogue_space_filter(ambient_sound=amb_key, emotion_tier=emotion_tier)
            if eff_use_native:
                voice_count += 1
                af_nat = (
                    "atrim=start=%.6f:duration=%.6f,asetpts=PTS-STARTPTS,"
                    "aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
                    "%s,apad=whole_len=%d,atrim=end_sample=%d,"
                    "afade=t=in:st=0:d=0.008,afade=t=out:st=%.4f:d=0.008"
                ) % (trim_head, base_dur, space_flt, n_samples, n_samples, max(0.0, out_dur - 0.008))
                acmd = [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-i", vpath, "-vn", "-af", af_nat, "-ar", "48000", "-ac", "2", seg_dlg,
                ]
            elif apath and dialogue:
                voice_count += 1
                delay_ms = int(round(voice_offset * 1000))
                tempo_flt = ("atempo=%.4f," % a_tempo) if abs(a_tempo - 1.0) >= 0.01 else ""
                # L-Cut 真音频余韵：若配音尾部超出单镜视频时长，保留最多 1.2s 自然余韵供 Master EDL 跨入下一反应镜，绝不硬砍！
                eff_v_tail = (voice_offset + (voice_dur / max(0.5, a_tempo)) + 0.12) if voice_dur > 0.1 else out_dur
                dlg_out_dur = min(out_dur + 1.2, max(out_dur, eff_v_tail))
                n_dlg_samples = int(round(dlg_out_dur * 48000.0))
                af_dlg = (
                    "aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
                    "%s%s,adelay=%d|%d,apad=whole_len=%d,atrim=end_sample=%d,"
                    "afade=t=in:st=0:d=0.008,afade=t=out:st=%.4f:d=0.008"
                ) % (tempo_flt, space_flt, delay_ms, delay_ms, n_dlg_samples, n_dlg_samples, max(0.0, dlg_out_dur - 0.008))
                acmd = [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-i", apath, "-af", af_dlg, "-ar", "48000", "-ac", "2", seg_dlg,
                ]
            elif keep_raw_audio and v_info["has_audio"]:
                af_raw = (
                    "atrim=start=%.6f:duration=%.6f,asetpts=PTS-STARTPTS,"
                    "aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
                    "volume=0.20,apad=whole_len=%d,atrim=end_sample=%d,"
                    "afade=t=in:st=0:d=0.012,afade=t=out:st=%.4f:d=0.012"
                ) % (trim_head, base_dur, n_samples, n_samples, max(0.0, out_dur - 0.012))
                acmd = [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-i", vpath, "-vn", "-af", af_raw, "-ar", "48000", "-ac", "2", seg_dlg,
                ]
            else:
                acmd = [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000",
                    "-af", "atrim=end_sample=%d" % n_samples,
                    "-ar", "48000", "-ac", "2", seg_dlg,
                ]
            pa = subprocess.run(acmd, capture_output=True, text=True, timeout=120)
            if pa.returncode != 0:
                raise RuntimeError("镜头 %s 音轨构建失败：%s" % (clip.get("shot_no"), (pa.stderr or "")[:300]))
            if apath or (use_native_audio and v_info["has_audio"] and dialogue):
                # V4.0 情绪分级人声动态均衡（保留耳语 vs 怒吼 ≥6dB 张力，绝不统一压平至 0.14）
                _snd.level_dialogue_wav_by_emotion(
                    seg_dlg, emotion=str(clip.get("emotion") or ""),
                    dialogue=dialogue, vocal_delivery=str(clip.get("vocal_delivery") or ""),
                )
            seg_dlg_paths.append(seg_dlg)

            src_trim_dur = base_dur / max(1.0, float(v_pts_scale))
            pts_expr = "(PTS-STARTPTS)*%.5f" % v_pts_scale if abs(v_pts_scale - 1.0) >= 0.005 else "PTS-STARTPTS"
            sfx_key = str(clip.get("sfx_cue") or "none").strip().lower()
            # 混动动态漫已在 _prep_hybrid_clip 烘焙过一次震屏，主循环禁用重复震屏防眩晕
            do_shake = bool(enable_kinetic_fx and sfx_key in ("slap_hit", "impact_boom") and not is_hybrid_anim)
            vf_parts = [
                "trim=start=%.6f:duration=%.6f" % (trim_head, src_trim_dur),
                "setpts=%s" % pts_expr,
                "fps=%d" % fps_i,
            ]
            if do_shake:
                vf_parts.append("scale=%d:%d:force_original_aspect_ratio=increase:flags=lanczos" % (w + 24, h + 24))
                vf_parts.append(
                    "crop=%d:%d:'(iw-ow)/2+if(lt(t,0.28),sin(t*55)*10*(1-t/0.28),0)':'(ih-oh)*0.25+if(lt(t,0.28),cos(t*68)*8*(1-t/0.28),0)'"
                    % (w, h)
                )
            else:
                vf_parts.append("scale=%d:%d:force_original_aspect_ratio=increase:flags=lanczos" % (w, h))
                vf_parts.append("crop=%d:%d:(iw-ow)/2:(ih-oh)*0.25" % (w, h))
            # 光学质感弥合：保持 1080P 动态漫母图原锐清晰（移除 gblur 降质），仅对 720P→1080P 超分 I2V 做针对性锐化 + 共享胶片颗粒向上对齐
            if (not is_hybrid_anim) and enable_unsharp:
                is_upscaled_i2v = (int(v_info.get("width") or 0) > 0 and int(v_info.get("width") or 0) < w)
                vf_parts.append("unsharp=5:5:0.55:3:3:0.0" if is_upscaled_i2v else "unsharp=3:3:0.35:3:3:0.0")
            vf_parts.append("setsar=1")
            # V4.0 同场跨模型 CIE-Lab 校色 + 统一电影胶片颗粒（置于字幕与淡入淡出之前）
            cm_params = color_match_list[idx] if idx < len(color_match_list) else None
            eff_grain = 4 if (hybrid_i2v_clips > 0 and hybrid_animatic_clips > 0) else 3
            cm_vf = _cm.build_color_match_vf(cm_params, enable_film_grain=bool(enable_film_grain), grain_strength=eff_grain)
            if cm_vf:
                vf_parts.extend(cm_vf)
            if enable_color_grade:
                g_key = "flashback_desat" if clip.get("is_flashback") else str(clip.get("grade_preset") or "").strip()
                if g_key in COLOR_GRADE_PRESETS:
                    vf_parts.append(COLOR_GRADE_PRESETS[g_key])
            if is_cliff_freeze and cliff_freeze_sec > 0.05:
                vf_parts.append("tpad=stop_mode=clone:stop_duration=%.3f" % cliff_freeze_sec)
            vf_parts.append("format=yuv420p")
            if dialogue:
                ass_file = os.path.join(tmpdir, "sub_%04d.ass" % idx)
                fb_start = voice_offset if (apath and voice_dur > 0) else 0.06
                eff_vdur = (voice_dur / max(0.5, a_tempo)) if voice_dur > 0 else 0.0
                fb_end = min(out_dur - 0.04, (fb_start + eff_vdur) if (apath and eff_vdur > 0) else max(0.8, out_dur - 0.08))
                pauses = []
                asr_words = None
                if eff_use_native or (apath and dialogue):
                    vad_st, vad_ed, vad_pauses = _detect_speech_islands(seg_dlg, fb_start, fb_end)
                    try:
                        from film import audio_align as _aalign_c
                        if _aalign_c.is_asr_available():
                            asr_res = _aalign_c.align_dialogue_audio(seg_dlg, dialogue, total_dur=out_dur)
                            asr_recall = float(((asr_res.get("metrics") or {}).get("recall")) or 0.0)
                            if asr_res.get("available") and asr_res.get("words") and asr_recall >= 0.55:
                                asr_words = asr_res["words"]
                                asr_st = float(asr_res["speech_start"])
                                sub_start = max(0.01, asr_st if asr_recall >= 0.70 else min(asr_st, vad_st + 0.15))
                                sub_end = min(out_dur - 0.04, max(float(asr_res["speech_end"]) + 0.30, fb_end + 0.18, vad_ed + 0.18, sub_start + 0.55))
                                asr_aligned_clips += 1
                    except Exception:  # noqa: BLE001
                        asr_words = None
                    if not asr_words:
                        sub_start, sub_end, pauses = vad_st, vad_ed, vad_pauses
                        sub_end = min(out_dur - 0.04, max(sub_end + 0.35, fb_end + 0.18, sub_start + 0.65))
                else:
                    sub_start, sub_end = fb_start, min(out_dur - 0.04, fb_end + 0.25)
                ass_txt = _write_clip_ass(
                    ass_file, dialogue, sub_start, sub_end, w, h,
                    pauses=pauses, is_voice_over=bool(clip.get("voice_over")),
                    asr_words=asr_words, max_end=max(0.25, out_dur + 0.8),
                    emotion_tier=emotion_tier, pop_in=True,
                )
                from film.qc import clip_qc as _cqc
                if not _cqc.check_ass_non_overlap(ass_txt, min_gap_sec=0.04)["ok"]:
                    sub_audit_failed.append(clip.get("shot_no") or (idx + 1))
                # Wave 0 Master EDL 零错位字幕：单镜阶段不再提前硬烧 ass=，改收集本镜相对时间轴后按 EDL 精确对齐 J/L-Cut 统一烧录
                sub_count += 1
                seg_cues = []
                for _ev_line in ass_txt.splitlines():
                    if _ev_line.startswith("Dialogue:"):
                        _ev_parts = _ev_line.split(",", 9)
                        if len(_ev_parts) >= 10:
                            def _parse_ass_ts(ts_str):
                                _hm = str(ts_str or "").strip().split(":")
                                if len(_hm) == 3:
                                    return float(_hm[0]) * 3600.0 + float(_hm[1]) * 60.0 + float(_hm[2])
                                return 0.0
                            _l_st = _parse_ass_ts(_ev_parts[1])
                            _l_ed = _parse_ass_ts(_ev_parts[2])
                            _c_tx = _re_sub.sub(r"\{[^}]*\}", "", _ev_parts[9]).strip()
                            if _c_tx and _l_ed > _l_st:
                                seg_cues.append({
                                    "local_start": _l_st,
                                    "local_end": _l_ed,
                                    "text": _c_tx,
                                    "shot_no": clip.get("shot_no") or (idx + 1),
                                    "emotion_tier": emotion_tier,
                                    "is_voice_over": bool(clip.get("voice_over")),
                                })
                per_seg_local_cues[idx] = seg_cues

            if trans_in in ("fade_from_black", "dip_to_black"):
                vf_parts.append("fade=t=in:st=0:d=0.22:color=black")
            elif trans_in == "flash_white":
                vf_parts.append("fade=t=in:st=0:d=0.24:color=white")
            if is_scene_out or is_last_shot:
                fade_d = (0.08 if is_cliff_freeze else 0.30) if is_last_shot else 0.20
                fade_st = max(0.0, out_dur - fade_d)
                vf_parts.append("fade=t=out:st=%.4f:d=%.4f:color=black" % (fade_st, fade_d))

            vf_str = ",".join(vf_parts)
            seg_v = os.path.join(tmpdir, "seg_v_%04d.mp4" % idx)
            seg_preset = "veryfast" if has_any_sub else str(preset or "medium")
            seg_crf = 15 if has_any_sub else int(crf if crf is not None else 17)
            vcmd = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", vpath,
                "-vf", vf_str,
                "-frames:v", str(n_frames),
                "-an",
                "-c:v", "libx264", "-preset", seg_preset, "-crf", str(seg_crf),
                "-bf", "0", "-pix_fmt", "yuv420p", "-video_track_timescale", "24000",
                seg_v,
            ]
            pv = subprocess.run(vcmd, capture_output=True, text=True, timeout=120)
            if pv.returncode != 0:
                raise RuntimeError("镜头 %s 视频转码失败：%s" % (clip.get("shot_no"), (pv.stderr or "")[:300]))
            seg_v_paths.append(seg_v)

            segments_meta.append({
                "shot_no": clip.get("shot_no"),
                "scene_no": sc_no,
                "out_dur": out_dur,
                "ambient_sound": amb_key,
                "bgm_mood": clip.get("bgm_mood") or "mystery_tension",
                "sfx_cue": clip.get("sfx_cue") or "none",
                "is_cliffhanger": is_cliff_freeze,
                "is_lcut_reaction": bool(clip.get("is_lcut_reaction")),
                "j_cut_lead_sec": float(clip.get("j_cut_lead_sec") or 0.0),
                "l_cut_tail_sec": float(clip.get("l_cut_tail_sec") or 0.0),
                "transition_in": trans_in,
                "dialogue": dialogue,
                "emotion_tier": emotion_tier,
                "voice_offset": voice_offset,
                "voice_dur": voice_dur,
                "use_native_audio": eff_use_native,
                "has_raw_audio": bool(keep_raw_audio and v_info["has_audio"]),
                "has_voice": bool(apath or eff_use_native),
                "wav_path": seg_dlg,
            })
            global_t_acc += out_dur

        vlist = os.path.join(tmpdir, "vconcat.txt")
        with open(vlist, "w", encoding="utf-8") as f:
            for sp in seg_v_paths:
                f.write("file '%s'\n" % sp.replace("'", "'\\''"))
        merged_v = os.path.join(tmpdir, "merged_video.mp4")
        p_mv = subprocess.run([
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", vlist,
            "-c", "copy", merged_v,
        ], capture_output=True, text=True, timeout=180)
        if p_mv.returncode != 0:
            raise RuntimeError("视频流拼接失败：%s" % (p_mv.stderr or "")[:300])

        total_dur = sum(m["out_dur"] for m in segments_meta)
        probed_v_dur = float((_probe_media(merged_v) or {}).get("duration") or 0.0)
        mux_dur = probed_v_dur if probed_v_dur > 0.5 else total_dur
        total_samples = int(round(mux_dur * 48000.0))

        # V4.0 Wave 1A 解耦 Master EDL 连续对白轨混音（原生支持 J/L-Cut 跨镜音频流动，0.00ms 漂移）
        edl_doc = _edl.build_episode_edl(segments_meta, fps=int(fps), enable_jl_cuts=bool(enable_jl_cuts))
        dlg_full = os.path.join(tmpdir, "track1_dialogue.wav")
        _edl.mix_dialogue_events_wav(edl_doc["dialogue_events"], total_samples, dlg_full, sr=48000)

        amb_full = os.path.join(tmpdir, "track2_ambience.wav")
        bgm_full = os.path.join(tmpdir, "track3_bgm.wav")
        sfx_full = os.path.join(tmpdir, "track4_sfx.wav")
        sfx_count = 0
        if enable_ambience:
            _snd.synthesize_cinematic_ambience(segments_meta, amb_full, sr=48000)
        if enable_bgm:
            _snd.synthesize_cinematic_bgm(segments_meta, bgm_full, sr=48000)
        if enable_sfx:
            sfx_count = _snd.synthesize_cinematic_sfx(segments_meta, sfx_full, sr=48000)

        # Wave 0 Master EDL 全局字幕对齐：按每条对白事件的真实落点 (v_start - j_cut_lead) 精确平移字幕，彻底消灭 J-Cut 220-280ms 音字错位，并启用唯一商业 ASS 编译器
        ev_by_idx = {ev["idx"]: ev for ev in (edl_doc.get("dialogue_events") or [])}
        vc_by_idx = {vc["idx"]: vc for vc in (edl_doc.get("video_clips") or [])}
        raw_global_cues = []
        for s_idx in sorted(per_seg_local_cues.keys()):
            ev_m = ev_by_idx.get(s_idx)
            vc_m = vc_by_idx.get(s_idx)
            anchor_t = (
                float(ev_m.get("v_start") or 0.0) - float(ev_m.get("j_cut_lead") or 0.0)
                if ev_m is not None
                else float((vc_m or {}).get("v_start") or 0.0)
            )
            for lc in per_seg_local_cues[s_idx]:
                g_st = max(0.0, round(anchor_t + float(lc["local_start"]), 3))
                g_ed = min(mux_dur - 0.02, round(anchor_t + float(lc["local_end"]), 3))
                if g_ed <= g_st + 0.05:
                    g_ed = min(mux_dur, g_st + 0.18)
                raw_global_cues.append({
                    "start": g_st,
                    "end": g_ed,
                    "text": lc["text"].replace("\\N", " ").strip(),
                    "ass_text": lc["text"],
                    "shot_no": lc["shot_no"],
                    "emotion_tier": lc["emotion_tier"],
                    "is_voice_over": lc["is_voice_over"],
                })
        global_sub_cues = _edl.normalize_global_subtitle_cues(raw_global_cues, min_gap_sec=0.045)
        edl_doc["subtitle_cues"] = global_sub_cues

        master_ass_path = ""
        if global_sub_cues:
            master_ass_path = os.path.join(tmpdir, "master.ass")
            ass_lines = [_edl.build_commercial_ass_header(w, h, font_name=_detect_cjk_font())]
            for gc in global_sub_cues:
                ass_lines.append(
                    _edl.format_commercial_ass_event(
                        gc["start"], gc["end"],
                        gc.get("ass_text") or gc["text"],
                        emotion_tier=gc.get("emotion_tier") or "calm",
                        is_voice_over=bool(gc.get("is_voice_over")),
                        pop_in=True,
                    )
                )
            with open(master_ass_path, "w", encoding="utf-8") as mf:
                mf.write("\n".join(ass_lines) + "\n")

        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        mcmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", merged_v, "-i", dlg_full]
        idx_map = {}
        next_in = 2
        if enable_ambience:
            mcmd += ["-i", amb_full]
            idx_map["amb"] = next_in
            next_in += 1
        if enable_bgm:
            mcmd += ["-i", bgm_full]
            idx_map["bgm"] = next_in
            next_in += 1
        if enable_sfx and sfx_count > 0:
            mcmd += ["-i", sfx_full]
            idx_map["sfx"] = next_in
            next_in += 1

        # Wave 1 标准二遍线性 EBU R128 loudnorm（保留 6-8dB 耳语 vs 怒吼表演动态，消除单遍 AGC 泵浦）
        loud_filter = "loudnorm=I=%.1f:TP=-1.5:LRA=11" % lufs_i
        try:
            p_meas = subprocess.run([
                "ffmpeg", "-hide_banner", "-i", dlg_full,
                "-af", "loudnorm=I=%.1f:TP=-1.5:LRA=11:print_format=json" % lufs_i,
                "-f", "null", "-",
            ], capture_output=True, text=True, timeout=60)
            if p_meas.returncode == 0 and p_meas.stderr:
                jm = _re_sub.search(r"\{[^{}]*\"input_i\"[^{}]*\}", p_meas.stderr, flags=_re_sub.S)
                if jm:
                    ld = json.loads(jm.group(0))
                    if ld.get("input_i") not in (None, "-inf", "inf"):
                        loud_filter = (
                            "loudnorm=I=%.1f:TP=-1.5:LRA=11:linear=true:"
                            "measured_I=%s:measured_LRA=%s:measured_TP=%s:measured_thresh=%s:offset=%s"
                            % (
                                lufs_i,
                                ld["input_i"],
                                ld.get("input_lra", "7.0"),
                                ld.get("input_tp", "-2.0"),
                                ld.get("input_thresh", "-26.0"),
                                ld.get("target_offset", "0.0"),
                            )
                        )
        except Exception:  # noqa: BLE001
            pass

        # loudnorm 内部会升采样到 192kHz，必须先 aresample=48000 再按 48kHz 采样截齐（补偿 AAC 1024-sample priming 帧），最后砖墙限幅压在 -2.8dBFS 防 AAC 真峰值越界
        loud_chain = (
            "%s,"
            "aresample=48000,atrim=end_sample=%d,asetpts=PTS-STARTPTS,"
            "alimiter=limit=0.72:attack=2:release=40:level=disabled"
        ) % (loud_filter, max(1024, total_samples - 1024))
        esc_master_ass = master_ass_path.replace("\\", "/").replace(":", "\\:") if master_ass_path else ""
        if idx_map:
            fc_parts = []
            if esc_master_ass:
                fc_parts.append("[0:v]ass='%s'[vout]" % esc_master_ass)
            mix_labels = []
            if "bgm" in idx_map:
                fc_parts.append("[1:a]asplit=2[dlg_main][dlg_sc_raw]")
                fc_parts.append("[dlg_sc_raw]highpass=f=250,lowpass=f=3200[dlg_sc]")
                fc_parts.append(
                    "[%d:a][dlg_sc]sidechaincompress=threshold=0.035:ratio=2.8:attack=15:release=320:makeup=1[bgm_ducked]"
                    % idx_map["bgm"]
                )
                mix_labels.append("[dlg_main]")
                mix_labels.append("[bgm_ducked]")
            else:
                mix_labels.append("[1:a]")
            if "amb" in idx_map:
                mix_labels.append("[%d:a]" % idx_map["amb"])
            if "sfx" in idx_map:
                mix_labels.append("[%d:a]" % idx_map["sfx"])
            fc_parts.append(
                "%samix=inputs=%d:duration=first:dropout_transition=0:normalize=0,%s[aout]"
                % ("".join(mix_labels), len(mix_labels), loud_chain)
            )
            mcmd += ["-filter_complex", ";".join(fc_parts), "-map", "[vout]" if esc_master_ass else "0:v:0", "-map", "[aout]"]
        else:
            if esc_master_ass:
                mcmd += ["-vf", "ass='%s'" % esc_master_ass]
            mcmd += ["-map", "0:v:0", "-map", "1:a:0", "-af", loud_chain]

        if esc_master_ass:
            mcmd += [
                "-c:v", "libx264", "-preset", str(preset or "medium"),
                "-crf", str(int(crf if crf is not None else 17)),
                "-bf", "0", "-pix_fmt", "yuv420p",
            ]
        else:
            mcmd += ["-c:v", "copy"]
        mcmd += [
            "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2",
            "-movflags", "+faststart",
            "-t", "%.4f" % mux_dur,
            out_path,
        ]
        pm = subprocess.run(mcmd, capture_output=True, text=True, timeout=300)
        if pm.returncode != 0:
            raise RuntimeError("四轨混音封装失败：%s" % (pm.stderr or "")[:350])

        # Wave 2 商业交付闭环：导出 4 轨独立 48kHz WAV Stems + Clean Feed 无字幕纯净母版（-c:v copy <0.3s）
        exported_stems = {}
        if export_stems_dir:
            import shutil as _sh_st
            os.makedirs(export_stems_dir, exist_ok=True)
            stem_candidates = [
                ("dialogue", dlg_full),
                ("ambience", amb_full if enable_ambience else ""),
                ("bgm", bgm_full if enable_bgm else ""),
                ("sfx", sfx_full if (enable_sfx and sfx_count > 0) else ""),
            ]
            for skey, ssrc in stem_candidates:
                if ssrc and os.path.isfile(ssrc) and os.path.getsize(ssrc) > 44:
                    sdst = os.path.join(export_stems_dir, "%s.wav" % skey)
                    try:
                        _sh_st.copy2(ssrc, sdst)
                        exported_stems[skey] = sdst
                    except OSError:
                        pass

        exported_clean_feed = ""
        if clean_feed_path:
            if not esc_master_ass:
                import shutil as _sh_cf
                try:
                    _sh_cf.copy2(out_path, clean_feed_path)
                    exported_clean_feed = clean_feed_path
                except OSError:
                    pass
            else:
                try:
                    cf_cmd = [
                        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                        "-i", video_only, "-i", out_path,
                        "-map", "0:v:0", "-map", "1:a:0",
                        "-c:v", "copy", "-c:a", "copy",
                        "-movflags", "+faststart", "-t", "%.4f" % mux_dur,
                        clean_feed_path,
                    ]
                    pcf = subprocess.run(cf_cmd, capture_output=True, text=True, timeout=90)
                    if pcf.returncode == 0 and os.path.isfile(clean_feed_path) and os.path.getsize(clean_feed_path) > 1024:
                        exported_clean_feed = clean_feed_path
                except Exception:  # noqa: BLE001
                    pass

    out_info = _probe_media(out_path)
    return {
        "ok": True,
        "path": out_path,
        "clean_feed_path": exported_clean_feed,
        "stems": exported_stems,
        "clips": len(valid),
        "hybrid_i2v_clips": hybrid_i2v_clips,
        "hybrid_animatic_clips": hybrid_animatic_clips,
        "voice_clips": voice_count,
        "subtitle_clips": sub_count,
        "asr_aligned_clips": asr_aligned_clips,
        "subtitle_audit_ok": (len(sub_audit_failed) == 0),
        "subtitle_audit_failed": sub_audit_failed,
        "width": w,
        "height": h,
        "fps": int(fps),
        "duration_sec": round(out_info["duration"], 2),
        "size_bytes": os.path.getsize(out_path),
        "audio_tracks": {
            "dialogue": True,
            "ambience": bool(enable_ambience),
            "bgm_ducked": bool(enable_bgm),
            "sfx_cues": sfx_count,
            "color_grade": bool(enable_color_grade),
            "color_matched_clips": color_matched_clips,
            "film_grain": bool(enable_film_grain),
            "j_cuts": edl_doc["j_cuts"],
            "l_cuts": edl_doc["l_cuts"],
            "loudnorm_lufs": lufs_i,
        },
        "segment_durations": [m["out_dur"] for m in segments_meta],
        "subtitle_cues": global_sub_cues,
        "edl": {
            "schema_version": edl_doc["schema_version"],
            "fps": edl_doc["fps"],
            "total_duration": edl_doc["total_duration"],
            "j_cuts": edl_doc["j_cuts"],
            "l_cuts": edl_doc["l_cuts"],
            "video_clips": edl_doc["video_clips"],
            "dialogue_events": [
                {k: v for k, v in ev.items() if k != "wav_path"}
                for ev in edl_doc["dialogue_events"]
            ],
        },
    }


def build_animatic_motion_filter(move, width, height, n_frames, fps=24, impact_shake=False):
    """V4.0 缓动曲线动态漫运镜滤镜（委托 film.timeline.edl 余弦 Ease-In-Out + 冲击震屏）。"""
    from film.timeline import edl as _edl
    return _edl.build_eased_animatic_motion_filter(
        move, width, height, n_frames, fps=fps, impact_shake=impact_shake
    )


def compose_animatic_mp4(
    clips,
    out_path,
    burn_subtitles=True,
    mix_voice=True,
    enable_bgm=True,
    enable_ambience=True,
    enable_sfx=True,
    enable_color_grade=True,
    fps=24,
    target_width=1080,
    target_height=1920,
    target_lufs=-16.0,
    crf=18,
    preset="medium",
    enable_unsharp=True,
):
    """V3.0 Gate 2 零视频费动态漫（Animatic）合成器。

    不消耗任何视频大模型 Token：将静态关键帧按镜头 `move` 并发转为 24fps 平滑推拉微动 MP4，
    然后复用 `compose_episode_mp4` 的全部四轨混音、词级 ASR 字幕、声画对齐与响度限幅链路。
    """
    from concurrent.futures import ThreadPoolExecutor
    if not ffmpeg_available():
        raise RuntimeError("当前环境未安装 ffmpeg/ffprobe，无法生成动态漫预演 MP4")
    valid = [
        c for c in (clips or [])
        if (c.get("image_path") and os.path.isfile(c["image_path"]))
        or (c.get("video_path") and os.path.isfile(c["video_path"]))
    ]
    if not valid:
        raise ValueError("本集没有可用的本地关键帧图片文件，无法生成动态漫预演")

    w = max(2, int(target_width or 1080))
    h = max(2, int(target_height or 1920))
    w -= w % 2
    h -= h % 2
    fps_i = max(12, int(fps or 24))

    with tempfile.TemporaryDirectory(prefix="aado_animatic_") as tmpdir:
        def _render_one(item):
            idx, clip = item
            img_path = clip.get("image_path")
            vpath_existing = clip.get("video_path")
            apath = clip.get("voice_path") if mix_voice else None
            if apath and not os.path.isfile(apath):
                apath = None

            voice_dur = 0.0
            if apath:
                try:
                    voice_dur = _probe_media(apath)["duration"]
                except Exception:  # noqa: BLE001
                    voice_dur = 0.0

            target_ms = clip.get("duration_target_ms")
            if voice_dur > 0.25:
                clip_dur = max(2.2, min(7.8, voice_dur + 0.55))
            elif target_ms:
                clip_dur = max(1.8, min(5.0, float(target_ms) / 1000.0))
            else:
                clip_dur = 3.2 if str(clip.get("dialogue") or "").strip() else 2.4

            n_frames = max(int(round(1.6 * float(fps_i))), int(round(clip_dur * float(fps_i))))
            clip_dur_exact = round(float(n_frames) / float(fps_i), 4)

            if img_path and os.path.isfile(img_path):
                seg_mp4 = os.path.join(tmpdir, "anim_%04d.mp4" % idx)
                vf = build_animatic_motion_filter(clip.get("move"), w, h, n_frames, fps=fps_i)
                # 单图直入 zoompan（不加 -loop 1，避免 scale 重复跑 N 帧），中间件用 ultrafast 极大提速
                cmd = [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-i", img_path,
                    "-vf", vf,
                    "-frames:v", str(n_frames),
                    "-an",
                    "-c:v", "libx264", "-preset", "ultrafast", "-crf", "15",
                    "-pix_fmt", "yuv420p", "-video_track_timescale", "24000",
                    seg_mp4,
                ]
                pr = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
                if pr.returncode != 0:
                    raise RuntimeError("动态漫镜头 %s 推拉渲染失败：%s" % (clip.get("shot_no") or (idx + 1), (pr.stderr or "")[:260]))
                mc = dict(clip)
                mc["video_path"] = seg_mp4
                mc["audio_driven"] = True
                mc["use_native_audio"] = False
                mc["duration_target_ms"] = int(round(clip_dur_exact * 1000))
                return idx, mc
            if vpath_existing and os.path.isfile(vpath_existing):
                return idx, dict(clip)
            return idx, None

        workers = min(4, max(1, len(valid)))
        with ThreadPoolExecutor(max_workers=workers) as ex:
            rendered = list(ex.map(_render_one, enumerate(valid)))
        motion_clips = [mc for _, mc in sorted(rendered, key=lambda x: x[0]) if mc is not None]

        res = compose_episode_mp4(
            motion_clips,
            out_path,
            burn_subtitles=burn_subtitles,
            mix_voice=mix_voice,
            enable_bgm=enable_bgm,
            enable_ambience=enable_ambience,
            enable_sfx=enable_sfx,
            enable_color_grade=enable_color_grade,
            keep_raw_audio=False,
            fps=fps_i,
            target_width=w,
            target_height=h,
            target_lufs=target_lufs,
            crf=crf,
            preset=preset,
            enable_unsharp=enable_unsharp,
        )
        res["mode"] = "animatic_preview"
        res["video_tokens_used"] = 0
        res["animatic_clips"] = len(motion_clips)
        return res


def probe_episode_qc(mp4_path: str) -> dict:
    """实测成片 MP4 的真实物理指标（ffprobe 容器/流参数 + ffmpeg ebur128 响度与峰值），严禁手抄或伪造。"""
    import re as _re
    if not mp4_path or not os.path.exists(mp4_path):
        return {"available": False, "reason": "成片文件不存在"}
    if not shutil.which("ffprobe") or not shutil.which("ffmpeg"):
        return {"available": False, "reason": "当前宿主环境未安装 ffprobe/ffmpeg，无法实测媒体指标"}
    out = {"available": True, "path": mp4_path, "size_bytes": os.path.getsize(mp4_path)}
    try:
        pr = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries",
             "stream=codec_type,codec_name,width,height,r_frame_rate,sample_rate,channels",
             "-show_entries", "format=duration,size", "-of", "json", mp4_path],
            capture_output=True, text=True, timeout=30,
        )
        if pr.returncode == 0 and pr.stdout.strip():
            d = json.loads(pr.stdout)
            fmt_d = d.get("format") or {}
            out["duration_sec"] = round(float(fmt_d.get("duration") or 0.0), 2)
            for st in (d.get("streams") or []):
                ct = st.get("codec_type")
                if ct == "video" and "video_codec" not in out:
                    out["video_codec"] = str(st.get("codec_name") or "")
                    out["width"] = int(st.get("width") or 0)
                    out["height"] = int(st.get("height") or 0)
                    fr = str(st.get("r_frame_rate") or "0/1")
                    if "/" in fr:
                        num, den = fr.split("/", 1)
                        out["fps"] = round(float(num) / max(1.0, float(den)), 2)
                    else:
                        out["fps"] = round(float(fr or 0.0), 2)
                elif ct == "audio" and "audio_codec" not in out:
                    out["audio_codec"] = str(st.get("codec_name") or "")
                    out["sample_rate"] = int(st.get("sample_rate") or 0)
                    out["channels"] = int(st.get("channels") or 0)
    except Exception as _pe:  # noqa: BLE001
        out["ffprobe_error"] = str(_pe)[:120]

    try:
        er = subprocess.run(
            ["ffmpeg", "-hide_banner", "-nostats", "-i", mp4_path, "-af", "ebur128=peak=true", "-f", "null", "-"],
            capture_output=True, text=True, timeout=90,
        )
        stderr_txt = er.stderr or ""
        summ_idx = stderr_txt.rfind("Summary:")
        tail = stderr_txt[summ_idx:] if summ_idx >= 0 else stderr_txt[-1200:]
        m_i = _re.search(r"I:\s*([-+]?\d+(?:\.\d+)?)\s*LUFS", tail)
        m_lra = _re.search(r"LRA:\s*([-+]?\d+(?:\.\d+)?)\s*LU", tail)
        m_pk = _re.search(r"Peak:\s*([-+]?\d+(?:\.\d+)?)\s*dB(?:FS|TP)", tail)
        if m_i:
            out["integrated_lufs"] = float(m_i.group(1))
        if m_lra:
            out["lra_lu"] = float(m_lra.group(1))
        if m_pk:
            out["true_peak_db"] = float(m_pk.group(1))
    except Exception as _ee:  # noqa: BLE001
        out["ebur128_error"] = str(_ee)[:120]
    return out
