#!/usr/bin/env python3
"""生成零版权、物理建模母带级短剧商业音频素材库 assets/audio/{bgm,ambience,sfx}（确定性可复现）。

设计目标：
- BGM：Karplus-Strong 物理拨弦钢琴/吉他分解和弦 + 弓弦暖铺底 + 低频脉冲（告别单薄正弦电子琴）；
- Ambience：真 1/f 粉红/布朗谱整形 + 立体声微风/水波/雨滴/城市夜底噪；
- SFX：12 类独立瞬态 Foley 音效（快门机械双咔嗒 vs 玻璃非谐振叮声、耳光瞬态+体腔低频、水花多泡炸裂等）。
运维人员可随时用商用授权 WAV 替换同名文件实现零代码升级。
"""
import math
import os
import wave
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BANK = os.path.join(ROOT, "assets", "audio")
SR = 24000  # 24kHz 16-bit stereo (~3MB 总库体积)，sound_engine._load_stem_wav 自动无损插值至 48kHz


def _save_wav(path, left, right, sr=SR):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    n = min(len(left), len(right))
    stereo = np.nan_to_num(
        np.column_stack([np.tanh(left[:n] * 1.05) * 0.92, np.tanh(right[:n] * 1.05) * 0.92]),
        nan=0.0, posinf=0.95, neginf=-0.95,
    )
    pcm = (np.clip(stereo, -0.96, 0.96) * 32767.0).astype("<i2")
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def _karplus_pluck(freq, dur_sec, rng, brightness=0.48, decay=0.996, sr=SR):
    """Karplus-Strong 物理拨弦/钢琴瞬态起音合成器（带真实阻尼衰减与泛音质感）。"""
    n = max(64, int(round(dur_sec * sr)))
    period = max(2, int(round(sr / max(30.0, float(freq)))))
    buf = (rng.uniform(-1.0, 1.0, period) * 0.85).astype(np.float32)
    # 柔和初始激发防刺耳高频
    buf = 0.5 * buf + 0.5 * np.roll(buf, 1)
    out = np.zeros(n, dtype=np.float32)
    p = 0
    for i in range(n):
        nxt = (p + 1) % period
        val = decay * (brightness * buf[p] + (1.0 - brightness) * buf[nxt])
        out[i] = buf[p]
        buf[p] = val
        p = nxt
    env = np.minimum(1.0, np.arange(n, dtype=np.float32) / max(1.0, sr * 0.008))
    tail = np.linspace(1.0, 0.0, min(n, int(sr * 0.08)), dtype=np.float32)
    env[-len(tail):] *= tail
    return out * env


def _pink_noise(n, rng):
    w = rng.standard_normal(n).astype(np.float32)
    spec = np.fft.rfft(w)
    freqs = np.fft.rfftfreq(n, d=1.0 / SR)
    spec *= 1.0 / np.maximum(1.0, np.sqrt(freqs / 40.0 + 1.0))
    spec[0] = 0.0
    out = np.fft.irfft(spec, n=n).astype(np.float32)
    pk = float(np.max(np.abs(out))) or 1.0
    return out / pk


def _build_bgm_stem(name, chords, bpm, style, rng, bars=4):
    beat_sec = 60.0 / float(bpm)
    bar_sec = beat_sec * 4.0
    total_sec = bar_sec * bars
    n = int(round(total_sec * SR))
    t = np.arange(n, dtype=np.float32) / float(SR)
    L = np.zeros(n, dtype=np.float32)
    R = np.zeros(n, dtype=np.float32)

    for b in range(bars):
        ch = chords[b % len(chords)]
        i0 = int(round(b * bar_sec * SR))
        i1 = min(n, int(round((b + 1) * bar_sec * SR)))
        ln = i1 - i0
        tb = np.arange(ln, dtype=np.float32) / float(SR)
        # 1) 温暖大提琴/弦乐四声部立体声铺底（自然弓起音）
        atk = np.minimum(1.0, tb / 0.35)
        rel = np.minimum(1.0, (bar_sec - tb) / 0.25)
        pad_env = np.clip(atk * rel, 0.0, 1.0)
        pad_l = np.zeros(ln, dtype=np.float32)
        pad_r = np.zeros(ln, dtype=np.float32)
        for k, f0 in enumerate(ch):
            det = 1.0 + (0.0022 if k % 2 == 0 else -0.0022)
            vib = 1.0 + 0.0025 * np.sin(2.0 * math.pi * 4.6 * tb + k)
            s1 = np.sin(2.0 * math.pi * f0 * vib * tb) + 0.28 * np.sin(2.0 * math.pi * f0 * 2.0 * tb)
            s2 = np.sin(2.0 * math.pi * f0 * det * tb + 0.4) + 0.22 * np.sin(2.0 * math.pi * f0 * 2.0 * det * tb)
            w_pan = 0.35 if k % 2 == 0 else 0.65
            amp = 0.22 if k == 0 else 0.13
            pad_l += amp * (1.0 - w_pan) * s1
            pad_r += amp * w_pan * s2
        L[i0:i1] += pad_l * pad_env * 0.65
        R[i0:i1] += pad_r * pad_env * 0.65

        # 2) Karplus-Strong 物理钢琴/吉他分解旋律与低音脉冲
        subdivs = 8 if style in ("ostinato_drive", "soaring_strings") else 4
        step_sec = bar_sec / float(subdivs)
        arp_seq = [0, 2, 1, 3, 2, 3, 1, 2]
        for s_idx in range(subdivs):
            nf = ch[arp_seq[s_idx % len(arp_seq)]] * (2.0 if style in ("warm_acoustic", "cold_pad") else 1.0)
            pk = _karplus_pluck(nf, min(step_sec * 1.8, 1.4), rng,
                                brightness=0.52 if style == "warm_acoustic" else 0.38,
                                decay=0.9965 if style != "ostinato_drive" else 0.992)
            p0 = i0 + int(round(s_idx * step_sec * SR))
            p1 = min(n, p0 + len(pk))
            plen = p1 - p0
            if plen > 16:
                pan = 0.32 + 0.36 * ((s_idx % 3) / 2.0)
                L[p0:p1] += pk[:plen] * (1.0 - pan) * 0.48
                R[p0:p1] += pk[:plen] * pan * 0.48

        # 3) 电影悬疑/爽剧低频太鼓脉动（非纯静音电子风）
        if style in ("pulse_dark", "ostinato_drive", "soaring_strings"):
            kicks = 4 if style == "ostinato_drive" else 2
            for ki in range(kicks):
                k0 = i0 + int(round(ki * (bar_sec / kicks) * SR))
                kd = int(SR * 0.28)
                k1 = min(n, k0 + kd)
                klen = k1 - k0
                if klen > 32:
                    tk = np.arange(klen, dtype=np.float32) / float(SR)
                    f_sw = 92.0 * np.exp(-tk * 14.0) + 46.0
                    kick = np.sin(2.0 * math.pi * np.cumsum(f_sw) / SR) * np.exp(-tk * 10.5) * 0.38
                    L[k0:k1] += kick
                    R[k0:k1] += kick

    # 简单循环平滑尾接
    xf = int(SR * 0.06)
    ramp = np.linspace(0.0, 1.0, xf, dtype=np.float32)
    L[:xf] *= ramp
    R[:xf] *= ramp
    L[-xf:] *= ramp[::-1]
    R[-xf:] *= ramp[::-1]
    _save_wav(os.path.join(BANK, "bgm", name + ".wav"), L, R)


def _build_ambience_stems(rng):
    dur = 6.0
    n = int(round(dur * SR))
    t = np.arange(n, dtype=np.float32) / float(SR)
    specs = {
        "outdoor_river": (0.20, 0.35, True),
        "rain_night": (0.26, 0.25, False),
        "urban_night": (0.14, 0.12, False),
        "indoor_quiet": (0.05, 0.08, False),
        "hall_crowd": (0.16, 0.22, False),
    }
    for name, (lvl, mod_hz, add_birds) in specs.items():
        pl = _pink_noise(n, rng)
        pr = _pink_noise(n, rng)
        sw = 0.78 + 0.22 * np.sin(2.0 * math.pi * mod_hz * t)
        L = pl * lvl * sw
        R = pr * lvl * (0.78 + 0.22 * np.cos(2.0 * math.pi * mod_hz * t))
        if add_birds:
            # 轻柔自然风声与远处微弱鸟鸣/虫鸣点缀
            for bt in (1.1, 3.6):
                b0 = int(bt * SR)
                bl = int(0.18 * SR)
                tb = np.arange(bl, dtype=np.float32) / SR
                chirp = np.sin(2.0 * math.pi * (3100.0 + 450.0 * np.sin(22.0 * tb)) * tb) * np.sin(math.pi * tb / 0.18) ** 2 * 0.035
                L[b0:b0 + bl] += chirp * 0.4
                R[b0:b0 + bl] += chirp * 0.8
        _save_wav(os.path.join(BANK, "ambience", name + ".wav"), L, R)


def _build_sfx_stems(rng):
    def _mk(dur_s):
        n = max(64, int(round(dur_s * SR)))
        return n, np.arange(n, dtype=np.float32) / float(SR)

    # 1. impact_boom: 电影次低频冲击 + 瞬态木击
    n, t = _mk(0.95)
    sub = np.sin(2.0 * math.pi * np.cumsum(98.0 * np.exp(-t * 9.0) + 34.0) / SR) * np.exp(-t * 4.2) * 0.85
    hit = _pink_noise(n, rng) * np.exp(-t * 28.0) * 0.45
    _save_wav(os.path.join(BANK, "sfx", "impact_boom.wav"), sub + hit, sub + hit * 0.9)

    # 2. slap_hit: 脆裂耳光瞬态 + 低频掌肉共鸣
    n, t = _mk(0.42)
    crack = rng.standard_normal(n).astype(np.float32) * np.exp(-t * 42.0) * 0.72
    thump = np.sin(2.0 * math.pi * 145.0 * t) * np.exp(-t * 24.0) * 0.55
    _save_wav(os.path.join(BANK, "sfx", "slap_hit.wav"), crack + thump, crack * 0.92 + thump)

    # 3. camera_flash: 独立机械快门双咔嗒（彻底与玻璃叮声区分！）
    n, t = _mk(0.35)
    c1 = rng.standard_normal(n).astype(np.float32) * np.exp(-((t - 0.02) / 0.008) ** 2) * 0.75
    c2 = rng.standard_normal(n).astype(np.float32) * np.exp(-((t - 0.095) / 0.009) ** 2) * 0.65
    whine = np.sin(2.0 * math.pi * 5200.0 * t) * np.exp(-t * 16.0) * 0.08
    _save_wav(os.path.join(BANK, "sfx", "camera_flash.wav"), c1 + c2 + whine, c1 * 0.9 + c2 + whine)

    # 4. glass_clink: 非谐玻璃晶振泛音
    n, t = _mk(0.65)
    g = (
        0.50 * np.sin(2.0 * math.pi * 2680.0 * t) * np.exp(-t * 9.5)
        + 0.35 * np.sin(2.0 * math.pi * 4120.0 * t) * np.exp(-t * 13.0)
        + 0.20 * np.sin(2.0 * math.pi * 6310.0 * t) * np.exp(-t * 18.0)
    )
    _save_wav(os.path.join(BANK, "sfx", "glass_clink.wav"), g, g * 0.94)

    # 5. water_splash: 多气泡跃水飞溅
    n, t = _mk(0.85)
    nz = _pink_noise(n, rng)
    env = np.minimum(1.0, t / 0.03) * np.exp(-t * 4.5)
    bub = np.zeros(n, dtype=np.float32)
    for bt, bf in ((0.04, 620.0), (0.11, 880.0), (0.19, 540.0), (0.28, 1050.0)):
        bub += np.sin(2.0 * math.pi * bf * np.exp((t - bt) * 3.0) * np.maximum(0.0, t - bt)) * np.exp(-((t - bt) / 0.025) ** 2) * 0.16
    _save_wav(os.path.join(BANK, "sfx", "water_splash.wav"), nz * env * 0.72 + bub, _pink_noise(n, rng) * env * 0.72 + bub * 0.85)

    # 6. whoosh_cut: 丝滑推镜气流
    n, t = _mk(0.45)
    env = np.sin(math.pi * t / 0.45) ** 1.6
    wl = _pink_noise(n, rng) * env * 0.42
    wr = _pink_noise(n, rng) * env * 0.42
    _save_wav(os.path.join(BANK, "sfx", "whoosh_cut.wav"), wl, wr)

    # 7. cliff_sting: 强悬念结尾冲击低音 + 不协和金属泛音
    n, t = _mk(0.90)
    st = (
        0.65 * np.sin(2.0 * math.pi * 55.0 * t) * np.exp(-t * 2.8)
        + 0.35 * np.sin(2.0 * math.pi * 116.54 * t) * np.exp(-t * 3.6)
        + 0.22 * np.sin(2.0 * math.pi * 311.13 * t) * np.exp(-t * 4.8)
    )
    _save_wav(os.path.join(BANK, "sfx", "cliff_sting.wav"), st, st * 0.96)

    # 8. riser_drop / heartbeat / gavel_strike / door_close / footstep
    n, t = _mk(1.1)
    riser = _pink_noise(n, rng) * (t / 1.1) ** 2 * 0.55 + np.sin(2.0 * math.pi * np.cumsum(90.0 + 360.0 * (t / 1.1) ** 2) / SR) * (t / 1.1) * 0.35
    _save_wav(os.path.join(BANK, "sfx", "riser_drop.wav"), riser, riser)

    n, t = _mk(0.80)
    hb = (
        np.sin(2.0 * math.pi * 58.0 * t) * np.exp(-((t - 0.09) / 0.055) ** 2) * 0.78
        + np.sin(2.0 * math.pi * 52.0 * t) * np.exp(-((t - 0.32) / 0.065) ** 2) * 0.62
    )
    _save_wav(os.path.join(BANK, "sfx", "heartbeat.wav"), hb, hb)

    n, t = _mk(0.45)
    gv = np.sin(2.0 * math.pi * 195.0 * t) * np.exp(-t * 22.0) * 0.70 + _pink_noise(n, rng) * np.exp(-t * 38.0) * 0.45
    _save_wav(os.path.join(BANK, "sfx", "gavel_strike.wav"), gv, gv * 0.95)

    n, t = _mk(0.50)
    dc = np.sin(2.0 * math.pi * 92.0 * t) * np.exp(-t * 16.0) * 0.72 + _pink_noise(n, rng) * np.exp(-t * 24.0) * 0.38
    _save_wav(os.path.join(BANK, "sfx", "door_close.wav"), dc, dc * 0.92)

    n, t = _mk(0.32)
    fs = _pink_noise(n, rng) * np.exp(-t * 32.0) * 0.45 + np.sin(2.0 * math.pi * 120.0 * t) * np.exp(-t * 26.0) * 0.30
    _save_wav(os.path.join(BANK, "sfx", "footstep.wav"), fs, fs)


def main():
    rng = np.random.default_rng(20261211)
    bgm_specs = [
        ("mystery_tension", [(110.0, 130.81, 164.81, 220.0), (87.31, 130.81, 164.81, 207.65), (98.0, 123.47, 146.83, 196.0), (82.41, 123.47, 155.56, 196.0)], 92, "pulse_dark"),
        ("confrontation_high", [(98.0, 116.54, 146.83, 196.0), (77.78, 116.54, 155.56, 196.0), (87.31, 103.83, 130.81, 174.61), (73.42, 110.0, 146.83, 185.0)], 118, "ostinato_drive"),
        ("humiliation_cold", [(110.0, 130.81, 164.81, 246.94), (98.0, 123.47, 164.81, 220.0), (87.31, 110.0, 130.81, 196.0), (82.41, 110.0, 130.81, 164.81)], 74, "cold_pad"),
        ("payoff_rise", [(130.81, 164.81, 196.0, 261.63), (98.0, 146.83, 196.0, 246.94), (110.0, 164.81, 220.0, 261.63), (87.31, 130.81, 174.61, 220.0)], 112, "soaring_strings"),
        ("warm_memory", [(130.81, 164.81, 196.0, 246.94), (110.0, 130.81, 164.81, 246.94), (87.31, 130.81, 164.81, 220.0), (98.0, 146.83, 196.0, 220.0)], 84, "warm_acoustic"),
    ]
    for name, chords, bpm, style in bgm_specs:
        _build_bgm_stem(name, chords, bpm, style, rng, bars=4)
    _build_ambience_stems(rng)
    _build_sfx_stems(rng)
    readme = os.path.join(BANK, "README.md")
    with open(readme, "w", encoding="utf-8") as f:
        f.write(
            "# AADO Commercial Audio Stem Bank\n\n"
            "零版权物理建模母带音频素材库（由 `tools/build_audio_bank.py` 确定性生成），"
            "由 `film/audio/sound_engine.py` 自动加载。\n\n"
            "- `bgm/`: `mystery_tension`, `confrontation_high`, `humiliation_cold`, `payoff_rise`, `warm_memory`\n"
            "- `ambience/`: `outdoor_river`, `rain_night`, `urban_night`, `indoor_quiet`, `hall_crowd`\n"
            "- `sfx/`: 12 类商业短剧 Foley 音效\n\n"
            "支持零代码替换为自有商用授权 WAV（保持同名即可，或通过环境变量 `AADO_AUDIO_BANK_DIR` 指向外部曲库目录）。\n"
        )
    tot = 0
    cnt = 0
    for dp, _, fns in os.walk(BANK):
        for fn in fns:
            if fn.endswith(".wav"):
                cnt += 1
                tot += os.path.getsize(os.path.join(dp, fn))
    print("Audio bank built: %d WAV stems, %.2f MB -> %s" % (cnt, tot / (1024 * 1024), BANK))


if __name__ == "__main__":
    main()
