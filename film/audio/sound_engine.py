"""V4.0 Wave 1A 商业短剧音频、Foley 音效与情绪表演混音引擎（纯 Python/NumPy/FFmpeg，零额外付费 API）。

核心升级（根治 D2 玩具正弦波/白噪音音频 + D4 压平情绪与干涩录音棚割裂）：
1. 优先加载免版权真实商业音频素材库（`AADO_AUDIO_BANK_DIR` 或 `assets/audio/{bgm,ambience,sfx}`）；
2. 无外置素材时启用多层电影感声学合成兜底：
   - BGM：双失谐温暖大提琴低频垫底 + 四声部弦乐铺底 + 真实读取 `pulse_hz`/`pulse_depth` 的电影脉动脉冲 + 情绪高潮渐强；
   - 环境音：真实 1/f 粉红噪音 & 1/f² 布朗噪音谱整形（彻底淘汰刺耳白噪音均值滤波）+ 立体声微风/流水/蝉鸣/雨滴/纯净室内房噪；
   - SFX/Foley：12 类商业短剧音效（含水花飞溅、耳光、重低音冲击、推镜 Whoosh、悬念心跳、法槌木击、闪回叮声、悬念尾音）；
3. 情绪分级人声动态均衡（`level_dialogue_wav_by_emotion`）：耳语 `0.085` / 常规 `0.135` / 紧张 `0.155` / 怒吼 `0.215` + 软饱和防削波，保留 ≥6 dB 真实表演张力；
4. 场景声学空间与人声临场 EQ（`build_dialogue_space_filter`）：按室内小空间/大厅/户外开阔地自动加轻度早期反射与 3.2kHz 清晰度激励，消除人声“贴在玻璃外”的割裂感。
"""
import math
import os
import wave

import numpy as np

# 情绪分级人声目标 RMS（保留怒吼 vs 耳语 ≥6 dB 表演张力，绝不一刀切压平至 0.14）
EMOTION_RMS_TARGETS = {
    "whisper": 0.085,
    "calm": 0.135,
    "tense": 0.155,
    "shout": 0.215,
}

_WHISPER_KEYWORDS = ("耳语", "低声", "悄悄", "呢喃", "轻声", "哽咽", "虚弱", "哭泣", "颤抖", "whisper", "soft")
_SHOUT_KEYWORDS = ("怒吼", "大喊", "咆哮", "尖叫", "震惊", "崩溃", "激动", "爆发", "拍案", "狂喜", "嘶吼", "shout", "scream", "rage")
_TENSE_KEYWORDS = ("紧张", "冷笑", "质疑", "压迫", "威逼", "质问", "焦急", "警惕", "愤怒", "生气", "tense", "angry", "cold")

# 电影感多情绪和弦与节奏配置（真正使用 pulse_hz 与 pulse_depth）
CINEMATIC_MOOD_BANKS = {
    "mystery_tension": {
        "chords": [
            (110.0, 130.81, 164.81, 220.0),   # Am
            (87.31, 130.81, 164.81, 207.65),  # Fmaj7/b6 tension
            (98.0, 123.47, 146.83, 196.0),    # G
            (82.41, 123.47, 155.56, 196.0),   # E7
        ],
        "pulse_hz": 1.6,
        "pulse_depth": 0.28,
        "gain": 0.082,
        "style": "pulse_dark",
    },
    "confrontation_high": {
        "chords": [
            (98.0, 116.54, 146.83, 196.0),    # Gm
            (77.78, 116.54, 155.56, 196.0),   # Eb
            (87.31, 103.83, 130.81, 174.61),  # Fm
            (73.42, 110.0, 146.83, 185.0),    # D7
        ],
        "pulse_hz": 2.4,
        "pulse_depth": 0.42,
        "gain": 0.095,
        "style": "ostinato_drive",
    },
    "humiliation_cold": {
        "chords": [
            (110.0, 130.81, 164.81, 246.94),  # Am9
            (98.0, 123.47, 164.81, 220.0),    # G6
            (87.31, 110.0, 130.81, 196.0),    # Fadd9
            (82.41, 110.0, 130.81, 164.81),   # Esus4
        ],
        "pulse_hz": 0.85,
        "pulse_depth": 0.16,
        "gain": 0.072,
        "style": "cold_pad",
    },
    "payoff_rise": {
        "chords": [
            (130.81, 164.81, 196.0, 261.63),  # C
            (98.0, 146.83, 196.0, 246.94),    # G
            (110.0, 164.81, 220.0, 261.63),   # Am
            (87.31, 130.81, 174.61, 220.0),   # F
        ],
        "pulse_hz": 2.0,
        "pulse_depth": 0.32,
        "gain": 0.090,
        "style": "soaring_strings",
    },
    "warm_memory": {
        "chords": [
            (130.81, 164.81, 196.0, 246.94),  # Cmaj7
            (110.0, 130.81, 164.81, 246.94),  # Am9
            (87.31, 130.81, 164.81, 220.0),   # Fmaj7
            (98.0, 146.83, 196.0, 220.0),     # G6
        ],
        "pulse_hz": 1.1,
        "pulse_depth": 0.18,
        "gain": 0.078,
        "style": "warm_acoustic",
    },
}

_MOOD_ALIASES = {
    "conflict_hype": "confrontation_high",
    "emotional_tear": "warm_memory",
    "fantasy_epic": "payoff_rise",
    "romantic_pull": "warm_memory",
    "suspense": "mystery_tension",
    "healing": "warm_memory",
    "climax": "payoff_rise",
}

SUPPORTED_SFX_CUES = (
    "impact_boom",
    "riser_drop",
    "cliff_sting",
    "slap_hit",
    "water_splash",
    "whoosh_cut",
    "heartbeat",
    "gavel_strike",
    "door_close",
    "glass_clink",
    "camera_flash",
    "footstep",
)


def resolve_audio_bank_dir():
    """查找本地免版权音频素材库目录（支持环境变量 AADO_AUDIO_BANK_DIR 或仓库内 assets/audio）。"""
    env_d = str(os.environ.get("AADO_AUDIO_BANK_DIR") or "").strip()
    if env_d and os.path.isdir(env_d):
        return env_d
    repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    cand = os.path.join(repo_root, "assets", "audio")
    return cand if os.path.isdir(cand) else ""


def _load_stem_wav(path, sr=48000):
    """读取本地 WAV 素材为 float32 立体声数组（若存在且采样率匹配则直接加载）。"""
    if not path or not os.path.isfile(path):
        return None
    try:
        with wave.open(path, "rb") as wf:
            ch = wf.getnchannels()
            sw = wf.getsampwidth()
            fs = wf.getframerate()
            nf = wf.getnframes()
            raw = wf.readframes(nf)
        if sw != 2 or nf < 64:
            return None
        arr = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
        arr = arr.reshape(-1, ch) if ch > 1 else np.column_stack([arr, arr])
        if arr.shape[1] > 2:
            arr = arr[:, :2]
        if fs != sr:
            new_n = max(2, int(round(arr.shape[0] * float(sr) / float(fs))))
            x_old = np.linspace(0.0, 1.0, arr.shape[0], endpoint=False)
            x_new = np.linspace(0.0, 1.0, new_n, endpoint=False)
            arr = np.column_stack([
                np.interp(x_new, x_old, arr[:, 0]),
                np.interp(x_new, x_old, arr[:, 1]),
            ]).astype(np.float32)
        return arr
    except Exception:  # noqa: BLE001
        return None


def _write_stereo_wav(path, left, right, sr=48000):
    n = min(len(left), len(right))
    stereo = np.nan_to_num(
        np.column_stack([
            np.tanh(left[:n] * 1.05) * 0.94,
            np.tanh(right[:n] * 1.05) * 0.94,
        ]),
        nan=0.0, posinf=0.98, neginf=-0.98,
    )
    pcm = (np.clip(stereo, -0.98, 0.98) * 32767.0).astype("<i2")
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def _shaped_noise(rng, n, exponent=1.0, sr=48000, low_hz=40.0, high_hz=12000.0):
    """通过 FFT 频率整形生成真实 1/f 粉红噪音（exponent=1.0）或 1/f² 布朗噪音（exponent=2.0）。"""
    if n <= 8:
        return np.zeros(max(1, n), dtype=np.float32)
    white = rng.normal(0.0, 1.0, n).astype(np.float32)
    spec = np.fft.rfft(white)
    freqs = np.fft.rfftfreq(n, d=1.0 / float(sr))
    scale = np.zeros_like(freqs, dtype=np.float32)
    mask = (freqs >= float(low_hz)) & (freqs <= float(high_hz))
    scale[mask] = 1.0 / np.power(np.maximum(freqs[mask], 1.0), float(exponent) * 0.5)
    out = np.fft.irfft(spec * scale, n=n).astype(np.float32)
    peak = float(np.max(np.abs(out))) + 1e-6
    return out / peak


def classify_dialogue_emotion(emotion="", dialogue="", vocal_delivery=""):
    """根据情绪标签、演戏指令与台词标点判断表演动态层级（whisper / calm / tense / shout）。"""
    joined = "%s %s" % (str(emotion or ""), str(vocal_delivery or ""))
    jl = joined.lower()
    dlg = str(dialogue or "")
    if any(k in jl for k in _WHISPER_KEYWORDS):
        return "whisper"
    if any(k in jl for k in _SHOUT_KEYWORDS) or dlg.count("！") >= 2 or "？！" in dlg:
        return "shout"
    if any(k in jl for k in _TENSE_KEYWORDS) or "！" in dlg or "？" in dlg:
        return "tense"
    return "calm"


def level_dialogue_wav_by_emotion(wav_path, emotion="", dialogue="", vocal_delivery="", target_rms=None):
    """V4.0 情绪分级人声动态均衡（带软饱和限幅，保留怒吼 vs 耳语 ≥6 dB 真实表演张力）。

    返回实际应用的 (tier, target_rms, applied_gain)。
    """
    tier = classify_dialogue_emotion(emotion=emotion, dialogue=dialogue, vocal_delivery=vocal_delivery)
    tgt = float(target_rms) if target_rms is not None else float(EMOTION_RMS_TARGETS.get(tier, 0.135))
    try:
        with wave.open(wav_path, "rb") as wf:
            sr = wf.getframerate()
            ch = wf.getnchannels()
            n_fr = wf.getnframes()
            raw = np.frombuffer(wf.readframes(n_fr), dtype="<i2").astype(np.float32) / 32768.0
        if len(raw) < 128:
            return tier, tgt, 1.0
        arr = raw.reshape(-1, ch) if ch > 1 else raw.reshape(-1, 1)
        mono = arr.mean(axis=1)
        win = max(1, int(sr * 0.02))
        nf = len(mono) // win
        if nf < 2:
            return tier, tgt, 1.0
        rms = np.sqrt(np.mean(mono[: nf * win].reshape(nf, win) ** 2, axis=1))
        p90 = float(np.percentile(rms, 90))
        if p90 < 0.006:
            return tier, tgt, 1.0
        active = rms[rms >= p90 * 0.35]
        active_rms = float(np.mean(active)) if len(active) else p90
        if active_rms < 0.006:
            return tier, tgt, 1.0
        gain = max(0.35, min(2.60, tgt / active_rms))
        # 软饱和防硬削波（告别 np.clip 硬削波失真）
        scaled = arr * gain
        peak = float(np.max(np.abs(scaled)))
        if peak > 0.90:
            scaled = np.tanh(scaled / 0.96) * 0.95
        pcm = (np.clip(scaled, -0.98, 0.98) * 32767.0).astype("<i2")
        with wave.open(wav_path, "wb") as wf:
            wf.setnchannels(ch)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(pcm.tobytes())
        return tier, tgt, round(gain, 4)
    except Exception:  # noqa: BLE001
        return tier, tgt, 1.0


def build_dialogue_space_filter(ambient_sound="indoor_hum", emotion_tier="calm"):
    """V4.0 场景声学空间与人声临场感 FFmpeg 滤镜链（让 TTS 融入画面而非干贴在玻璃外）。"""
    amb = str(ambient_sound or "indoor_hum").strip().lower()
    # 90Hz 低切去喷麦 + 3.2kHz 轻度清晰度激励 + 情绪感知压缩比（怒吼留动态、耳语轻托底）
    comp_ratio = "1.8" if emotion_tier == "shout" else ("2.4" if emotion_tier == "whisper" else "2.1")
    base = (
        "highpass=f=90,"
        "equalizer=f=3200:width_type=o:width=1.2:g=1.8,"
        "acompressor=threshold=-19dB:ratio=%s:attack=12:release=130"
    ) % comp_ratio
    if any(k in amb for k in ("hall", "auction", "church", "court", "大厅", "拍卖")):
        space = "aecho=0.88:0.86:38|74:0.18|0.09"
    elif any(k in amb for k in ("river", "outdoor", "nature", "forest", "park", "street", "city", "rain")):
        space = "aecho=0.92:0.90:24:0.06"
    else:
        space = "aecho=0.90:0.88:16|32:0.11|0.05"
    return base + "," + space


def _loop_stem_to_length(stem, n_samples):
    if stem is None or stem.shape[0] < 64:
        return None
    reps = int(math.ceil(float(n_samples) / float(stem.shape[0])))
    tiled = np.tile(stem, (max(1, reps), 1))[:n_samples]
    return tiled


def synthesize_cinematic_ambience(segments_meta, out_wav, sr=48000):
    """V4.0 广播级连续环境底噪：优先加载真实录音素材，否则采用 1/f 粉红 & 1/f² 布朗噪音谱整形（零白噪音刺耳嘶嘶声）。"""
    total_dur = sum(float(m.get("out_dur") or 0.0) for m in (segments_meta or []))
    total_n = max(sr, int(round(total_dur * sr)))
    left = np.zeros(total_n, dtype=np.float32)
    right = np.zeros(total_n, dtype=np.float32)
    rng = np.random.default_rng(20260401)
    bank_dir = resolve_audio_bank_dir()

    # 按相邻同场合并区间，避免镜间环境音跳断
    spans = []
    cur_t = 0.0
    for m in (segments_meta or []):
        d = float(m.get("out_dur") or 0.0)
        amb = str(m.get("ambient_sound") or "indoor_hum").strip().lower()
        sc = int(m.get("scene_no") or 1)
        if spans and spans[-1]["scene_no"] == sc and spans[-1]["amb"] == amb:
            spans[-1]["end"] = cur_t + d
        else:
            spans.append({"scene_no": sc, "amb": amb, "start": cur_t, "end": cur_t + d})
        cur_t += d

    for sp in spans:
        i0 = max(0, int(round(sp["start"] * sr)))
        i1 = min(total_n, int(round(sp["end"] * sr)))
        n = i1 - i0
        if n < 32:
            continue
        amb = sp["amb"]
        stem = None
        if bank_dir:
            for cand_name in (amb + ".wav", amb.split("_")[0] + ".wav"):
                stem = _load_stem_wav(os.path.join(bank_dir, "ambience", cand_name), sr=sr)
                if stem is not None:
                    break
        if stem is not None:
            tiled = _loop_stem_to_length(stem, n) * 0.14
            seg_l, seg_r = tiled[:, 0], tiled[:, 1]
        else:
            t = np.arange(n, dtype=np.float32) / float(sr)
            if any(k in amb for k in ("river", "cicada", "nature", "outdoor", "forest")):
                brook_l = _shaped_noise(rng, n, exponent=1.9, sr=sr, low_hz=90.0, high_hz=1400.0) * 0.032
                brook_r = _shaped_noise(rng, n, exponent=1.9, sr=sr, low_hz=90.0, high_hz=1400.0) * 0.032
                breeze = 0.72 + 0.28 * np.sin(2.0 * np.pi * 0.16 * t + 0.4)
                # 轻柔远景蝉鸣带通纹理（4.3k–5.1kHz 极低电平，不刺耳）
                cicada_env = (0.5 + 0.5 * np.sin(2.0 * np.pi * 0.45 * t)) * 0.0045
                cicada = _shaped_noise(rng, n, exponent=0.2, sr=sr, low_hz=4300.0, high_hz=5200.0) * cicada_env
                seg_l = brook_l * breeze + cicada
                seg_r = brook_r * (1.44 - breeze) + cicada * 0.85
            elif "rain" in amb:
                rain_l = _shaped_noise(rng, n, exponent=1.1, sr=sr, low_hz=220.0, high_hz=7200.0) * 0.042
                rain_r = _shaped_noise(rng, n, exponent=1.1, sr=sr, low_hz=220.0, high_hz=7200.0) * 0.042
                rumble = _shaped_noise(rng, n, exponent=2.2, sr=sr, low_hz=45.0, high_hz=180.0) * 0.018
                seg_l = rain_l + rumble
                seg_r = rain_r + rumble * 0.92
            elif any(k in amb for k in ("city", "street", "traffic", "crowd", "hall", "auction")):
                murmur_l = _shaped_noise(rng, n, exponent=1.4, sr=sr, low_hz=120.0, high_hz=1200.0) * 0.028
                murmur_r = _shaped_noise(rng, n, exponent=1.4, sr=sr, low_hz=120.0, high_hz=1200.0) * 0.028
                air = _shaped_noise(rng, n, exponent=1.0, sr=sr, low_hz=180.0, high_hz=3200.0) * 0.008
                seg_l = murmur_l + air
                seg_r = murmur_r + air * 0.9
            else:
                # 温暖干净的室内房噪（纯粉红噪音，零 60Hz 交流嗡声）
                seg_l = _shaped_noise(rng, n, exponent=1.25, sr=sr, low_hz=90.0, high_hz=2600.0) * 0.016
                seg_r = _shaped_noise(rng, n, exponent=1.25, sr=sr, low_hz=90.0, high_hz=2600.0) * 0.016

        fade = min(int(sr * 0.35), n // 3)
        if fade > 8:
            ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
            seg_l[:fade] *= ramp
            seg_r[:fade] *= ramp
            seg_l[-fade:] *= ramp[::-1]
            seg_r[-fade:] *= ramp[::-1]
        left[i0:i1] += seg_l
        right[i0:i1] += seg_r

    _write_stereo_wav(out_wav, left, right, sr=sr)
    return out_wav


def synthesize_cinematic_bgm(segments_meta, out_wav, sr=48000):
    """V4.0 电影感多声部配乐：优先加载真实免版权 BGM 音轨，否则合成温暖大提琴低频+失谐弦乐铺底+脉冲低鼓（告别电子琴正弦波）。"""
    total_dur = sum(float(m.get("out_dur") or 0.0) for m in (segments_meta or []))
    total_n = max(sr, int(round(total_dur * sr)))
    left = np.zeros(total_n, dtype=np.float32)
    right = np.zeros(total_n, dtype=np.float32)
    bank_dir = resolve_audio_bank_dir()

    spans = []
    cur_t = 0.0
    for m in (segments_meta or []):
        d = float(m.get("out_dur") or 0.0)
        raw_mood = str(m.get("bgm_mood") or "mystery_tension").strip().lower()
        mood = _MOOD_ALIASES.get(raw_mood, raw_mood)
        if mood not in CINEMATIC_MOOD_BANKS:
            mood = "mystery_tension"
        if spans and spans[-1]["mood"] == mood:
            spans[-1]["end"] = cur_t + d
        else:
            spans.append({"mood": mood, "start": cur_t, "end": cur_t + d})
        cur_t += d

    for sp in spans:
        i0 = max(0, int(round(sp["start"] * sr)))
        i1 = min(total_n, int(round(sp["end"] * sr)))
        n = i1 - i0
        if n < 64:
            continue
        mood = sp["mood"]
        cfg = CINEMATIC_MOOD_BANKS[mood]
        stem = _load_stem_wav(os.path.join(bank_dir, "bgm", mood + ".wav"), sr=sr) if bank_dir else None
        if stem is not None:
            tiled = _loop_stem_to_length(stem, n) * float(cfg["gain"]) * 2.2
            seg_l, seg_r = tiled[:, 0], tiled[:, 1]
        else:
            t = np.arange(n, dtype=np.float32) / float(sr)
            bar_sec = 4.0
            chords = cfg["chords"]
            seg_l = np.zeros(n, dtype=np.float32)
            seg_r = np.zeros(n, dtype=np.float32)
            n_bars = max(1, int(math.ceil((n / float(sr)) / bar_sec)))
            for b in range(n_bars):
                b0 = int(round(b * bar_sec * sr))
                b1 = min(n, int(round((b + 1) * bar_sec * sr)))
                bn = b1 - b0
                if bn < 32:
                    continue
                bt = np.arange(bn, dtype=np.float32) / float(sr)
                chord = chords[b % len(chords)]
                # 1) 温暖大提琴低频垫底（基频+轻二谐波，平滑包络无生硬起音）
                root = float(chord[0])
                atk = np.minimum(1.0, bt / 0.45)
                rel = np.minimum(1.0, (bt[-1] - bt + 1e-4) / 0.55)
                pad_env = np.minimum(atk, rel)
                cello = (
                    0.55 * np.sin(2.0 * np.pi * root * bt)
                    + 0.22 * np.sin(2.0 * np.pi * (root * 2.0) * bt + 0.3)
                    + 0.08 * np.sin(2.0 * np.pi * (root * 3.0) * bt)
                ) * pad_env
                # 2) 立体声失谐弦乐合唱铺底（±0.45% 失谐制造电影宽广声场）
                str_l = np.zeros(bn, dtype=np.float32)
                str_r = np.zeros(bn, dtype=np.float32)
                for idx_v, freq in enumerate(chord[1:]):
                    f0 = float(freq) * 2.0
                    det = 1.0 + (0.0042 if idx_v % 2 == 0 else -0.0038)
                    vib = 0.002 * np.sin(2.0 * np.pi * (4.6 + idx_v * 0.4) * bt)
                    vl = np.sin(2.0 * np.pi * f0 * (1.0 + vib) * bt + idx_v)
                    vr = np.sin(2.0 * np.pi * (f0 * det) * (1.0 - vib) * bt + idx_v * 1.7)
                    str_l += vl * 0.22
                    str_r += vr * 0.22
                str_l *= pad_env
                str_r *= pad_env
                # 3) 真正读取 pulse_hz / pulse_depth 驱动电影心跳脉冲与节奏张力
                phz = float(cfg["pulse_hz"])
                pdep = float(cfg["pulse_depth"])
                pulse = 1.0 - pdep * (0.5 - 0.5 * np.cos(2.0 * np.pi * phz * bt))
                # 在高冲突/悬疑段落加低频电影太鼓脉动
                perc = np.zeros(bn, dtype=np.float32)
                if cfg["style"] in ("ostinato_drive", "pulse_dark"):
                    step_s = 1.0 / max(0.8, phz)
                    k = 0
                    while k * step_s < (bn / float(sr)):
                        p0 = int(round(k * step_s * sr))
                        pn = min(bn - p0, int(sr * 0.22))
                        if pn > 16:
                            pt = np.arange(pn, dtype=np.float32) / float(sr)
                            pf = 78.0 * np.exp(-pt * 14.0) + 38.0
                            perc[p0:p0 + pn] += np.sin(2.0 * np.pi * pf * pt) * np.exp(-pt * 16.0) * 0.26
                        k += 1
                seg_l[b0:b1] += (cello * 0.55 + str_l * 0.55) * pulse + perc
                seg_r[b0:b1] += (cello * 0.55 + str_r * 0.55) * pulse + perc

            # 全局自然渐强（尾段 15% 略抬升情绪张力）+ 场间平滑淡入淡出
            swell = 0.92 + 0.16 * np.linspace(0.0, 1.0, n, dtype=np.float32)
            seg_l *= float(cfg["gain"]) * swell
            seg_r *= float(cfg["gain"]) * swell

        fade = min(int(sr * 0.65), n // 3)
        if fade > 16:
            ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
            seg_l[:fade] *= ramp
            seg_r[:fade] *= ramp
            seg_l[-fade:] *= ramp[::-1]
            seg_r[-fade:] *= ramp[::-1]
        left[i0:i1] += seg_l
        right[i0:i1] += seg_r

    _write_stereo_wav(out_wav, left, right, sr=sr)
    return out_wav


def _build_sfx_sample(cue, rng, sr=48000):
    """生成 12 类商业短剧 Foley 与转场音效样本（返回 (left, right) float32 数组）。"""
    c = str(cue or "").strip().lower()
    if c == "impact_boom":
        n = int(sr * 0.85)
        t = np.arange(n, dtype=np.float32) / float(sr)
        f = 92.0 * np.exp(-t * 6.5) + 32.0
        sub = np.sin(2.0 * np.pi * f * t) * np.exp(-t * 4.2) * 0.42
        hit = _shaped_noise(rng, n, exponent=1.2, sr=sr, low_hz=120.0, high_hz=2400.0) * np.exp(-t * 14.0) * 0.22
        return sub + hit, sub + hit * 0.9
    if c == "riser_drop":
        n = int(sr * 1.1)
        t = np.arange(n, dtype=np.float32) / float(sr)
        rise_n = int(n * 0.72)
        rt = t[:rise_n]
        env_r = np.power(rt / max(1e-4, rt[-1]), 2.0)
        riser = _shaped_noise(rng, rise_n, exponent=0.8, sr=sr, low_hz=260.0, high_hz=5600.0) * env_r * 0.26
        out_l = np.zeros(n, dtype=np.float32)
        out_r = np.zeros(n, dtype=np.float32)
        out_l[:rise_n] = riser
        out_r[:rise_n] = riser * 0.92
        d0 = int(n * 0.78)
        dt = np.arange(n - d0, dtype=np.float32) / float(sr)
        drop = np.sin(2.0 * np.pi * (82.0 * np.exp(-dt * 9.0) + 34.0) * dt) * np.exp(-dt * 7.0) * 0.40
        out_l[d0:] += drop
        out_r[d0:] += drop
        return out_l, out_r
    if c == "cliff_sting":
        n = int(sr * 1.25)
        t = np.arange(n, dtype=np.float32) / float(sr)
        body = (
            0.38 * np.sin(2.0 * np.pi * 65.41 * t)
            + 0.24 * np.sin(2.0 * np.pi * 98.0 * t)
            + 0.14 * np.sin(2.0 * np.pi * 293.66 * t)
        ) * np.exp(-t * 2.6)
        shimmer = _shaped_noise(rng, n, exponent=0.5, sr=sr, low_hz=2200.0, high_hz=6800.0) * np.exp(-t * 5.0) * 0.14
        return body + shimmer, body * 0.95 + shimmer * 1.05
    if c == "slap_hit":
        n = int(sr * 0.32)
        t = np.arange(n, dtype=np.float32) / float(sr)
        snap = _shaped_noise(rng, n, exponent=0.3, sr=sr, low_hz=1200.0, high_hz=6200.0) * np.exp(-t * 36.0) * 0.44
        thud = np.sin(2.0 * np.pi * 165.0 * t) * np.exp(-t * 24.0) * 0.26
        return snap + thud, snap * 0.94 + thud
    if c == "water_splash":
        n = int(sr * 0.95)
        t = np.arange(n, dtype=np.float32) / float(sr)
        plunge = np.sin(2.0 * np.pi * (140.0 * np.exp(-t * 10.0) + 55.0) * t) * np.exp(-t * 9.0) * 0.22
        spray_l = _shaped_noise(rng, n, exponent=0.7, sr=sr, low_hz=450.0, high_hz=6400.0) * np.exp(-t * 4.2) * 0.28
        spray_r = _shaped_noise(rng, n, exponent=0.7, sr=sr, low_hz=450.0, high_hz=6400.0) * np.exp(-t * 4.5) * 0.28
        return plunge + spray_l, plunge + spray_r
    if c == "whoosh_cut":
        n = int(sr * 0.36)
        t = np.arange(n, dtype=np.float32) / float(sr)
        env = np.maximum(0.0, np.sin(np.pi * t / max(1e-4, t[-1]))) ** 1.6
        pan_l = np.linspace(1.0, 0.35, n, dtype=np.float32)
        pan_r = np.linspace(0.35, 1.0, n, dtype=np.float32)
        wind = _shaped_noise(rng, n, exponent=1.1, sr=sr, low_hz=220.0, high_hz=3600.0) * env * 0.26
        return wind * pan_l, wind * pan_r
    if c == "heartbeat":
        n = int(sr * 0.9)
        t = np.arange(n, dtype=np.float32) / float(sr)
        lub = np.sin(2.0 * np.pi * 56.0 * t) * np.exp(-t * 18.0) * 0.36
        dub = np.zeros(n, dtype=np.float32)
        d0 = int(sr * 0.24)
        dt = np.arange(n - d0, dtype=np.float32) / float(sr)
        dub[d0:] = np.sin(2.0 * np.pi * 46.0 * dt) * np.exp(-dt * 20.0) * 0.28
        return lub + dub, lub + dub
    if c in ("gavel_strike", "door_close"):
        n = int(sr * 0.42)
        t = np.arange(n, dtype=np.float32) / float(sr)
        wood = (
            0.30 * np.sin(2.0 * np.pi * 360.0 * t) * np.exp(-t * 28.0)
            + 0.22 * np.sin(2.0 * np.pi * 120.0 * t) * np.exp(-t * 16.0)
        )
        crack = _shaped_noise(rng, n, exponent=0.9, sr=sr, low_hz=300.0, high_hz=3200.0) * np.exp(-t * 26.0) * 0.24
        return wood + crack, wood + crack * 0.92
    if c in ("glass_clink", "camera_flash"):
        n = int(sr * 0.45)
        t = np.arange(n, dtype=np.float32) / float(sr)
        ring = (
            0.20 * np.sin(2.0 * np.pi * 2840.0 * t)
            + 0.14 * np.sin(2.0 * np.pi * 4190.0 * t)
        ) * np.exp(-t * 11.0)
        return ring, ring * 0.96
    # footstep / generic soft foley
    n = int(sr * 0.22)
    t = np.arange(n, dtype=np.float32) / float(sr)
    step = _shaped_noise(rng, n, exponent=1.6, sr=sr, low_hz=80.0, high_hz=1200.0) * np.exp(-t * 28.0) * 0.22
    return step, step * 0.95


def synthesize_cinematic_sfx(segments_meta, out_wav, sr=48000):
    """V4.0 精准 Foley/SFX 轨道合成器：优先读取外置 WAV 音效，否则使用 12 类商业级合成音效，返回命中事件数。"""
    total_dur = sum(float(m.get("out_dur") or 0.0) for m in (segments_meta or []))
    total_n = max(sr, int(round(total_dur * sr)))
    left = np.zeros(total_n, dtype=np.float32)
    right = np.zeros(total_n, dtype=np.float32)
    rng = np.random.default_rng(20260402)
    bank_dir = resolve_audio_bank_dir()
    hits = 0

    cur_t = 0.0
    for idx, m in enumerate(segments_meta or []):
        d = float(m.get("out_dur") or 0.0)
        cue = str(m.get("sfx_cue") or "none").strip().lower()
        # 若有悬念尾镜但未填 sfx_cue，自动在最后 0.6s 触发 cliff_sting
        if cue in ("", "none") and bool(m.get("is_cliffhanger")):
            cue = "cliff_sting"
        # 跨场转场若未填音效且为非首镜，加极轻的 whoosh_cut 增加丝滑呼吸感
        if cue in ("", "none") and idx > 0 and int(m.get("scene_no") or 1) != int(segments_meta[idx - 1].get("scene_no") or 1):
            cue = "whoosh_cut"
        if cue and cue != "none":
            stem = _load_stem_wav(os.path.join(bank_dir, "sfx", cue + ".wav"), sr=sr) if bank_dir else None
            if stem is not None:
                sl, sr_arr = stem[:, 0] * 0.55, stem[:, 1] * 0.55
            else:
                sl, sr_arr = _build_sfx_sample(cue, rng, sr=sr)
            if m.get("sfx_offset_ratio") is not None:
                offset_sec = max(0.0, min(max(0.0, d - 0.12), d * float(m.get("sfx_offset_ratio"))))
            elif cue == "cliff_sting":
                offset_sec = max(0.0, d - 0.55)
            elif cue in ("slap_hit", "gavel_strike", "water_splash", "impact_boom", "glass_clink"):
                # 动作冲击类拟音落在镜头动作高潮位（约 28% 处，最高 0.65s），不再死锁 0.04s 与动作脱节
                offset_sec = min(0.65, max(0.08, d * 0.28))
            else:
                offset_sec = 0.03
            i0 = max(0, int(round((cur_t + offset_sec) * sr)))
            i1 = min(total_n, i0 + len(sl))
            ln = i1 - i0
            if ln > 16:
                fade_e = min(int(sr * 0.015), ln // 4)
                el = sl[:ln].copy()
                er = sr_arr[:ln].copy()
                if fade_e > 4:
                    rmp = np.linspace(0.0, 1.0, fade_e, dtype=np.float32)
                    el[:fade_e] *= rmp
                    er[:fade_e] *= rmp
                    el[-fade_e:] *= rmp[::-1]
                    er[-fade_e:] *= rmp[::-1]
                left[i0:i1] += el
                right[i0:i1] += er
                hits += 1
        cur_t += d

    if hits > 0:
        _write_stereo_wav(out_wav, left, right, sr=sr)
    return hits
