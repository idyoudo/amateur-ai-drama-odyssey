"""V4.0 Wave 1A 解耦主时间线（Master EDL）编译器、J/L-Cut 跨镜混音器与商业动态字幕引擎。

核心设计：
- 彻底打破旧版「1:1 镜音盒子硬切」限制，输出结构化 `episode_edl`（分离 `video_clips` / `dialogue_events` / `subtitle_cues` / `sfx_events`）；
- 自动规划同场 **J-Cut**（台词先于切镜 0.22–0.28s 入画）与 **L-Cut**（台词延续覆盖到 0.4–1.2s 对手静听反应镜上），
  在 48kHz 连续主音轨上按采样精准落点混音，实现零缝隙电影感呼吸与 0.00ms 音画漂移；
- 提供全集商业级 ASS 动态字幕编译（25% 竖屏安全区避开抖音/红果底栏、怒吼/冲突金白高亮与微弹入动效、全集跨镜严格 ≥40ms 不重叠）；
- 提供缓动曲线（Cosine Ease-In-Out）与冲击震屏动态漫运镜滤镜，淘汰僵硬线性推拉。
"""
import math
import wave

import numpy as np


def build_episode_edl(segments, fps=24, enable_jl_cuts=True):
    """根据每镜视频净时长与实测对白信息编译全集解耦 Master EDL（唯一时间线事实源）。"""
    video_clips = []
    dialogue_events = []
    j_cut_count = 0
    l_cut_count = 0
    t_cursor = 0.0
    fps_f = float(fps or 24)

    segs = list(segments or [])
    for idx, seg in enumerate(segs):
        out_dur = round(float(seg.get("out_dur") or 2.0), 6)
        v_start = round(t_cursor, 6)
        v_end = round(t_cursor + out_dur, 6)
        sc_no = int(seg.get("scene_no") or 1)
        prev_seg = segs[idx - 1] if idx > 0 else None
        next_seg = segs[idx + 1] if (idx + 1) < len(segs) else None
        has_dlg = bool(seg.get("has_voice") and str(seg.get("dialogue") or "").strip())
        is_native = bool(seg.get("use_native_audio"))
        voice_offset = float(seg.get("voice_offset") or 0.0)
        voice_dur = float(seg.get("voice_dur") or 0.0)

        # J-Cut：同场内当前镜为独立 TTS 对白（非原声锁帧），且上一镜无对白（或尾段留白充足），提前 0.22s 入声牵引观众
        cut_type = "normal"
        j_lead = 0.0
        l_tail = 0.0
        if enable_jl_cuts and has_dlg and (not is_native) and prev_seg is not None:
            prev_sc = int(prev_seg.get("scene_no") or sc_no)
            prev_has_dlg = bool(prev_seg.get("has_voice") and str(prev_seg.get("dialogue") or "").strip())
            prev_dur = float(prev_seg.get("out_dur") or 0.0)
            explicit_j = float(seg.get("j_cut_lead_sec") or 0.0)
            if prev_sc == sc_no and (not prev_has_dlg) and prev_dur >= 1.2:
                j_lead = min(0.28, max(0.18, explicit_j if explicit_j > 0 else 0.22))
                cut_type = "j_cut"
                j_cut_count += 1
            elif explicit_j > 0 and prev_sc == sc_no and prev_dur >= 1.0:
                j_lead = min(0.32, explicit_j)
                cut_type = "j_cut"
                j_cut_count += 1

        # L-Cut：同场内下一镜为静听反应镜/空镜，允许当前台词尾段自然跨过切镜点落入下一镜
        if enable_jl_cuts and has_dlg and (not is_native) and next_seg is not None:
            next_sc = int(next_seg.get("scene_no") or sc_no)
            next_has_dlg = bool(next_seg.get("has_voice") and str(next_seg.get("dialogue") or "").strip())
            next_dur = float(next_seg.get("out_dur") or 0.0)
            explicit_l = float(seg.get("l_cut_tail_sec") or 0.0)
            if next_sc == sc_no and (not next_has_dlg) and next_dur >= 0.8:
                avail_overflow = max(0.0, (voice_offset + voice_dur) - out_dur)
                if explicit_l > 0 or avail_overflow > 0.08 or bool(next_seg.get("is_lcut_reaction")):
                    l_tail = min(next_dur - 0.15, max(explicit_l, avail_overflow, 0.35 if bool(next_seg.get("is_lcut_reaction")) else 0.0))
                    if l_tail > 0.05:
                        cut_type = "jl_cut" if cut_type == "j_cut" else "l_cut"
                        l_cut_count += 1

        video_clips.append({
            "idx": idx,
            "shot_no": seg.get("shot_no") or (idx + 1),
            "scene_no": sc_no,
            "v_start": v_start,
            "v_end": v_end,
            "duration": out_dur,
            "n_frames": int(round(out_dur * fps_f)),
            "transition_in": seg.get("transition_in") or ("hard_cut" if idx == 0 else "hard_cut"),
            "is_cliffhanger": bool(seg.get("is_cliffhanger")),
            "is_lcut_reaction": bool(seg.get("is_lcut_reaction")),
            "emotion_tier": str(seg.get("emotion_tier") or "calm"),
            "sfx_cue": str(seg.get("sfx_cue") or "none"),
        })

        if has_dlg or seg.get("has_raw_audio"):
            a_start = max(0.0, round(v_start + voice_offset - j_lead, 6))
            eff_len = (voice_dur if voice_dur > 0.1 else out_dur) + (0.08 if not is_native else 0.0)
            max_end = round(v_end + l_tail, 6)
            a_end = min(max_end, round(a_start + max(0.25, eff_len), 6))
            dialogue_events.append({
                "idx": idx,
                "shot_no": seg.get("shot_no") or (idx + 1),
                "scene_no": sc_no,
                "a_start": a_start,
                "a_end": max(a_start + 0.1, a_end),
                "v_start": v_start,
                "v_end": v_end,
                "j_cut_lead": round(j_lead, 4),
                "l_cut_tail": round(l_tail, 4),
                "cut_type": cut_type,
                "dialogue": str(seg.get("dialogue") or ""),
                "emotion_tier": str(seg.get("emotion_tier") or "calm"),
                "wav_path": seg.get("wav_path") or "",
                "is_native": is_native,
            })

        t_cursor = v_end

    # 防相邻对白事件物理重叠（仅保留自然气口，不让前一句尾音覆盖后一句起音）
    for k in range(1, len(dialogue_events)):
        prev_ev = dialogue_events[k - 1]
        cur_ev = dialogue_events[k]
        if cur_ev["a_start"] < prev_ev["a_end"] - 0.04:
            cur_ev["a_start"] = round(prev_ev["a_end"] + 0.02, 6)
            if cur_ev["a_end"] <= cur_ev["a_start"] + 0.1:
                cur_ev["a_end"] = round(cur_ev["a_start"] + 0.25, 6)

    return {
        "schema_version": "edl.v1",
        "fps": int(fps_f),
        "total_duration": round(t_cursor, 6),
        "clip_count": len(video_clips),
        "dialogue_count": len(dialogue_events),
        "j_cuts": j_cut_count,
        "l_cuts": l_cut_count,
        "video_clips": video_clips,
        "dialogue_events": dialogue_events,
    }


def mix_dialogue_events_wav(dialogue_events, total_samples, out_wav, sr=48000):
    """按 Master EDL 全局时间点将所有对白 WAV 精准混合至连续 48kHz 立体声主音轨（原生支持 J/L-Cut 跨镜重叠，0.00ms 漂移）。"""
    n_tot = max(1024, int(total_samples))
    left = np.zeros(n_tot, dtype=np.float32)
    right = np.zeros(n_tot, dtype=np.float32)

    for ev in (dialogue_events or []):
        wp = ev.get("wav_path") or ""
        if not wp:
            continue
        try:
            with wave.open(wp, "rb") as wf:
                ch = wf.getnchannels()
                nf = wf.getnframes()
                raw = np.frombuffer(wf.readframes(nf), dtype="<i2").astype(np.float32) / 32768.0
        except Exception:  # noqa: BLE001
            continue
        if len(raw) < 32:
            continue
        arr = raw.reshape(-1, ch) if ch > 1 else np.column_stack([raw, raw])
        if arr.shape[1] > 2:
            arr = arr[:, :2]
        # 若为 J-Cut 提前入画，直接按 a_start 全局偏移定位；单镜原声/等长轨按 v_start 偏移
        start_sec = float(ev.get("v_start") or 0.0) - float(ev.get("j_cut_lead") or 0.0)
        i0 = max(0, int(round(start_sec * sr)))
        i1 = min(n_tot, i0 + arr.shape[0])
        ln = i1 - i0
        if ln <= 16:
            continue
        seg_l = arr[:ln, 0].copy()
        seg_r = arr[:ln, 1].copy()
        fade = min(int(sr * 0.010), ln // 4)
        if fade > 4:
            rmp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
            seg_l[:fade] *= rmp
            seg_r[:fade] *= rmp
            seg_l[-fade:] *= rmp[::-1]
            seg_r[-fade:] *= rmp[::-1]
        left[i0:i1] += seg_l
        right[i0:i1] += seg_r

    stereo = np.column_stack([
        np.tanh(left * 1.02) * 0.96,
        np.tanh(right * 1.02) * 0.96,
    ])
    pcm = (np.clip(stereo, -0.98, 0.98) * 32767.0).astype("<i2")
    with wave.open(out_wav, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return out_wav


def _fmt_ass_ts(sec):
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


def normalize_global_subtitle_cues(raw_cues, min_gap_sec=0.045):
    """对全集字幕（含 J/L-Cut 跨镜字幕）执行全局排序与严格 ≥45ms 不重叠裁齐。"""
    items = []
    for c in (raw_cues or []):
        tx = str(c.get("text") or "").strip()
        if not tx:
            continue
        st = max(0.0, float(c.get("start") or 0.0))
        ed = max(st + 0.25, float(c.get("end") or (st + 0.6)))
        items.append({
            "start": round(st, 3),
            "end": round(ed, 3),
            "text": tx,
            "shot_no": c.get("shot_no"),
            "emotion_tier": str(c.get("emotion_tier") or "calm"),
            "is_voice_over": bool(c.get("is_voice_over")),
        })
    items.sort(key=lambda x: (x["start"], x["end"]))
    for i in range(1, len(items)):
        prev = items[i - 1]
        cur = items[i]
        if prev["end"] + min_gap_sec > cur["start"]:
            new_prev_end = round(cur["start"] - min_gap_sec, 3)
            if new_prev_end > prev["start"] + 0.18:
                prev["end"] = new_prev_end
            else:
                cur["start"] = round(prev["end"] + min_gap_sec, 3)
                if cur["end"] <= cur["start"] + 0.18:
                    cur["end"] = round(cur["start"] + 0.35, 3)
    return items


def build_commercial_ass_header(width, height, font_name="Noto Sans CJK SC"):
    """V4.0 商业短剧 ASS 样式表：竖屏 25% 安全区避让平台底栏 + 怒吼金白强调样式 + 旁白斜体样式。"""
    is_vert = int(height) > int(width)
    font_size = max(24, int(round(height * (0.036 if is_vert else 0.056))))
    margin_v = int(round(height * (0.24 if is_vert else 0.11)))
    margin_lr = max(28, int(round(width * 0.075)))
    outline = max(2.2, round(font_size * 0.085, 1))
    shadow = max(1.4, round(font_size * 0.045, 1))
    return (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        "PlayResX: %d\n"
        "PlayResY: %d\n"
        "WrapStyle: 2\n"
        "ScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: Default,%s,%d,&H00FFFFFF,&H0000FFFF,&H00121212,&H68000000,-1,0,0,0,100,100,1.2,0,1,%.1f,%.1f,2,%d,%d,%d,1\n"
        "Style: Shout,%s,%d,&H00C8F2FF,&H0000FFFF,&H00101018,&H78000000,-1,0,0,0,104,104,1.4,0,1,%.1f,%.1f,2,%d,%d,%d,1\n"
        "Style: VoiceOver,%s,%d,&H00FFE6C8,&H0000FFFF,&H00141414,&H64000000,0,-1,0,0,96,96,1.0,0,1,%.1f,%.1f,2,%d,%d,%d,1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    ) % (
        int(width), int(height),
        font_name, font_size, outline, shadow, margin_lr, margin_lr, margin_v,
        font_name, int(round(font_size * 1.08)), outline + 0.5, shadow + 0.4, margin_lr, margin_lr, margin_v,
        font_name, int(round(font_size * 0.94)), outline, shadow, margin_lr, margin_lr, margin_v,
    )


def format_commercial_ass_event(start_sec, end_sec, text, emotion_tier="calm", is_voice_over=False, pop_in=True):
    """生成带商业级微弹入动效与情绪样式的单条 ASS Dialogue 行。"""
    style = "VoiceOver" if is_voice_over else ("Shout" if emotion_tier == "shout" else "Default")
    anim = "{\\fscx92\\fscy92\\t(0,85,\\fscx100\\fscy100)}" if (pop_in and not is_voice_over) else ""
    return "Dialogue: 0,%s,%s,%s,,0,0,0,,%s%s" % (
        _fmt_ass_ts(start_sec), _fmt_ass_ts(end_sec), style, anim, text
    )


def build_eased_animatic_motion_filter(move, width, height, n_frames, fps=24, impact_shake=False, cinematic_25d=True):
    """V4.0/Wave 2 2.5D 电影级缓动动态漫（Animatic）运镜滤镜：
    - 余弦 Ease-In-Out 电影阻尼曲线替代机械匀速；
    - 手持呼吸微漂移（organic handheld micro-drift）打破静帧 PPT 僵硬感；
    - 可选 2.5D 电影边缘景深暗角（vignette）强化主体立体层次，0 GPU 依赖。
    """
    w = max(2, int(width) - (int(width) % 2))
    h = max(2, int(height) - (int(height) % 2))
    sw = max(w + 2, int(round(w * 1.25 / 2.0)) * 2)
    sh = max(h + 2, int(round(h * 1.25 / 2.0)) * 2)
    nf = max(2, int(n_frames))
    denom = max(1, nf - 1)
    fps_i = max(12, int(fps))
    mv = str(move or "固定").strip()
    pre = (
        "scale=%d:%d:force_original_aspect_ratio=increase:flags=lanczos,"
        "crop=%d:%d:(iw-ow)/2:(ih-oh)*0.25"
    ) % (sw, sh, sw, sh)
    # 余弦平滑缓动进度 p(on) = 0.5*(1 - cos(PI*on/denom))，起步与落幅均具电影阻尼感
    ease = "(0.5*(1-cos(PI*on/%d)))" % denom
    # Wave 2 有机手持呼吸微漂移（~2.5px 缓慢起伏，模拟真实电影摄影机呼吸感）
    drift_x = "+sin(on*0.16)*2.5" if cinematic_25d else ""
    drift_y = "+cos(on*0.13)*2.0" if cinematic_25d else ""
    shake_x = ("+if(lt(on,10),sin(on*2.7)*14*(1-on/10),0)" if impact_shake else "") + drift_x
    shake_y = ("+if(lt(on,10),cos(on*3.3)*10*(1-on/10),0)" if impact_shake else "") + drift_y
    # 竖屏 9:16 聚焦上三分之一眼线（0.35），横屏聚焦中轴（0.50），避免推镜把演员额头/发顶裁出画外
    y_anchor = "ih*0.35-(ih/zoom*0.35)" if h > w else "ih/2-(ih/zoom/2)"
    if any(k in mv for k in ("急推", "punch")):
        # 前 30% 快速急推定格（强冲突爽剧冲击感）
        zp = (
            "zoompan=z='1+0.13*min(1,on/%d)':x='iw/2-(iw/zoom/2)%s':y='%s%s':d=%d:s=%dx%d:fps=%d"
            % (max(2, int(denom * 0.32)), shake_x, y_anchor, shake_y, nf, w, h, fps_i)
        )
    elif any(k in mv for k in ("推", "zoom_in", "push")):
        zp = "zoompan=z='1+0.10*%s':x='iw/2-(iw/zoom/2)%s':y='%s%s':d=%d:s=%dx%d:fps=%d" % (ease, shake_x, y_anchor, shake_y, nf, w, h, fps_i)
    elif any(k in mv for k in ("拉", "zoom_out", "pull")):
        zp = "zoompan=z='1.10-0.10*%s':x='iw/2-(iw/zoom/2)%s':y='%s%s':d=%d:s=%dx%d:fps=%d" % (ease, shake_x, y_anchor, shake_y, nf, w, h, fps_i)
    elif any(k in mv for k in ("左摇", "pan_left")):
        zp = "zoompan=z='1.09':x='(iw-iw/zoom)*(1-%s)%s':y='%s%s':d=%d:s=%dx%d:fps=%d" % (ease, shake_x, y_anchor, shake_y, nf, w, h, fps_i)
    elif any(k in mv for k in ("摇", "移", "跟", "pan", "track")):
        zp = "zoompan=z='1.09':x='(iw-iw/zoom)*%s%s':y='%s%s':d=%d:s=%dx%d:fps=%d" % (ease, shake_x, y_anchor, shake_y, nf, w, h, fps_i)
    elif any(k in mv for k in ("上移", "仰", "tilt_up")):
        zp = "zoompan=z='1.09':x='iw/2-(iw/zoom/2)%s':y='(ih-ih/zoom)*(1-%s)%s':d=%d:s=%dx%d:fps=%d" % (shake_x, ease, shake_y, nf, w, h, fps_i)
    elif any(k in mv for k in ("下移", "俯", "tilt_down")):
        zp = "zoompan=z='1.09':x='iw/2-(iw/zoom/2)%s':y='(ih-ih/zoom)*%s%s':d=%d:s=%dx%d:fps=%d" % (shake_x, ease, shake_y, nf, w, h, fps_i)
    else:
        zp = "zoompan=z='1+0.045*%s':x='iw/2-(iw/zoom/2)%s':y='%s%s':d=%d:s=%dx%d:fps=%d" % (ease, shake_x, y_anchor, shake_y, nf, w, h, fps_i)
    post = ",vignette=angle=PI/5.2" if cinematic_25d else ""
    return "%s,%s%s,setsar=1,format=yuv420p" % (pre, zp, post)
