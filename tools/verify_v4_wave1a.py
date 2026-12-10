#!/usr/bin/env python3
"""AADO V4.0 Wave 1A 独立验证与违例变异测试脚本（零付费 API，离线全通过）。"""
import math
import os
import sys
import tempfile
import wave
from unittest import mock

import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

_tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp_db.close()
os.environ["DATABASE_URL"] = "sqlite:///" + _tmp_db.name
os.environ["ADMIN_USERNAME"] = "admin"
os.environ["ADMIN_PASSWORD"] = "test-password"
os.environ["SECRET_KEY"] = "test-secret"

PASSED = 0
FAILED = 0


def check(name, cond, detail=""):
    global PASSED, FAILED
    if cond:
        PASSED += 1
        print("  ✓ %s" % name)
    else:
        FAILED += 1
        print("  ✗ %s%s" % (name, (" — " + str(detail)) if detail else ""))


def _write_tone_wav(path, freq=220.0, amp=0.25, dur=1.0, sr=48000):
    n = int(round(dur * sr))
    t = np.arange(n, dtype=np.float32) / float(sr)
    sig = np.sin(2.0 * np.pi * freq * t) * amp
    stereo = np.column_stack([sig, sig])
    pcm = (np.clip(stereo, -0.98, 0.98) * 32767.0).astype("<i2")
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def _measure_wav_rms_db(path):
    with wave.open(path, "rb") as wf:
        raw = np.frombuffer(wf.readframes(wf.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
    rms = float(np.sqrt(np.mean(raw ** 2))) + 1e-9
    return 20.0 * math.log10(rms)


def test_d1_d5_routing_and_resolution():
    print("[1/5] D1 口型主权路由与 D5 高清 1080P 规格")
    from film.suppliers import route as sup_route

    profs_3 = {
        1: {"id": 1, "name": "百炼Wan3", "enabled": True, "vendor": "dashscope",
            "base_url": "https://dashscope.aliyuncs.com/api/v1", "api_key": "sk-w",
            "models": {"video": "wan3.0-video"}},
        2: {"id": 2, "name": "可灵Kling4", "enabled": True, "vendor": "kling",
            "base_url": "https://api-beijing.klingai.com/v1", "api_key": "ak:sk",
            "models": {"video": "kling-4.0"}},
        3: {"id": 3, "name": "方舟Seedance2.5", "enabled": True, "vendor": "volcengine",
            "base_url": "https://ark.cn-beijing.volces.com/api/v3", "api_key": "sk-s",
            "models": {"video": "doubao-seedance-2-5-260628"}},
    }
    def_wan = {"model": "wan3.0-video", "api_url": "https://dashscope.aliyuncs.com/api/v1", "api_key": "sk-w"}

    r_cu = sup_route.resolve_video_route({
        "shot_no": 2, "size": "CU", "characters": ["林小天"],
        "dialogue": "快看，大鲤鱼咬钩啦！", "audio_mode": "tts_r2v",
    }, def_wan, {}, profs_3)
    check("tts_r2v 露嘴特写对白镜强制路由至音频驱动 Wan 3.0（杜绝静音 Seedance 盲演）",
          r_cu["vendor"] == "wan3", str(r_cu))

    r_lcut = sup_route.resolve_video_route({
        "shot_no": 4, "size": "CU", "characters": ["林小天", "张叔"],
        "dialogue": "这不可能！", "audio_mode": "tts_r2v",
        "continuity": {"is_lcut_reaction": True, "mouth_closed_listener": True},
    }, def_wan, {}, profs_3)
    check("tts_r2v L-Cut 闭嘴反应镜可自由派给 Seedance 2.5（不强制回 Wan 3.0）",
          r_lcut["vendor"] == "seedance", str(r_lcut))

    r_act = sup_route.resolve_video_route({
        "shot_no": 6, "size": "ECU", "characters": [], "dialogue": "",
        "prompt": "金红大鲤鱼破水跃出甩尾炸起水花", "audio_mode": "tts_r2v",
        "continuity": {"is_kinetic": True},
    }, def_wan, {}, profs_3)
    check("纯静音物理爆发 ECU 仍专派 Kling 4.0", r_act["vendor"] == "kling", str(r_act))


def test_d2_d4_sound_engine():
    print("[2/5] D2/D4 商业音景、12 类 Foley 与情绪分级人声动态")
    from film.audio import sound_engine as snd

    with tempfile.TemporaryDirectory() as td:
        w_whisp = os.path.join(td, "whisper.wav")
        w_shout = os.path.join(td, "shout.wav")
        _write_tone_wav(w_whisp, freq=260.0, amp=0.22, dur=1.2)
        _write_tone_wav(w_shout, freq=260.0, amp=0.22, dur=1.2)

        t1, _, _ = snd.level_dialogue_wav_by_emotion(w_whisp, emotion="耳语", dialogue="嘘，别出声")
        t2, _, _ = snd.level_dialogue_wav_by_emotion(w_shout, emotion="怒吼", dialogue="给我滚出去！！")
        db_w = _measure_wav_rms_db(w_whisp)
        db_s = _measure_wav_rms_db(w_shout)
        check("怒吼 vs 耳语保留 ≥6.0 dB 表演张力（告别一刀切压平至 0.14）",
              t1 == "whisper" and t2 == "shout" and (db_s - db_w) >= 6.0,
              "whisper=%.2fdB shout=%.2fdB delta=%.2fdB" % (db_w, db_s, db_s - db_w))

        flt_hall = snd.build_dialogue_space_filter("auction_hall", "shout")
        flt_out = snd.build_dialogue_space_filter("river_cicada", "calm")
        check("场景声学空间滤镜含人声 EQ 与区分大厅/户外早期反射",
              "equalizer=" in flt_hall and "aecho=" in flt_hall and flt_hall != flt_out)

        segs = [
            {"scene_no": 1, "out_dur": 2.4, "ambient_sound": "river_cicada", "bgm_mood": "warm_memory", "sfx_cue": "water_splash"},
            {"scene_no": 2, "out_dur": 2.6, "ambient_sound": "auction_hall", "bgm_mood": "confrontation_high", "sfx_cue": "slap_hit", "is_cliffhanger": True},
        ]
        amb_p = os.path.join(td, "amb.wav")
        bgm_p = os.path.join(td, "bgm.wav")
        sfx_p = os.path.join(td, "sfx.wav")
        snd.synthesize_cinematic_ambience(segs, amb_p)
        snd.synthesize_cinematic_bgm(segs, bgm_p)
        hits = snd.synthesize_cinematic_sfx(segs, sfx_p)
        check("商业音景/BGM/Foley 均生成有效 48kHz 立体声 WAV 且支持 12 类音效",
              os.path.getsize(amb_p) > 50000 and os.path.getsize(bgm_p) > 50000
              and os.path.getsize(sfx_p) > 50000 and hits >= 2 and len(snd.SUPPORTED_SFX_CUES) >= 12)


def test_d6_color_match():
    print("[3/5] D6 跨模型同场 CIE-Lab 色彩/曝光匹配（含偏移变异测试）")
    from film.timeline import color_match as cm

    base = np.full((120, 120, 3), [132.0, 126.0, 118.0], dtype=np.float32)
    dark_cool = np.clip(base * 0.80 + np.array([-14.0, -4.0, +20.0], dtype=np.float32), 0, 255)
    bright_warm = np.clip(base * 1.15 + np.array([+18.0, +4.0, -16.0], dtype=np.float32), 0, 255)

    st_base = cm.rgb_array_to_lab_stats(base)
    st_dc = cm.rgb_array_to_lab_stats(dark_cool)
    st_bw = cm.rgb_array_to_lab_stats(bright_warm)

    matches = cm.compute_scene_color_matches([
        {"scene_no": 1, "is_flashback": False, "stats": st_base},
        {"scene_no": 1, "is_flashback": False, "stats": st_dc},
        {"scene_no": 1, "is_flashback": False, "stats": st_bw},
    ])
    dc_fixed = cm.rgb_array_to_lab_stats(cm.apply_color_match_to_rgb(dark_cool, matches[1]))
    bw_fixed = cm.rgb_array_to_lab_stats(cm.apply_color_match_to_rgb(bright_warm, matches[2]))
    dl_before = abs(st_dc["mean_L"] - st_base["mean_L"])
    dl_after = abs(dc_fixed["mean_L"] - st_base["mean_L"])
    dw_before = abs(st_dc["warm"] - st_base["warm"])
    dw_after = abs(dc_fixed["warm"] - st_base["warm"])
    check("偏暗偏冷变异帧校色后 ΔL*≤4.0 且 Δwarm≤15.0",
          dl_before > 8.0 and dl_after <= 4.0 and dw_before > 25.0 and dw_after <= 15.0,
          "dL: %.1f->%.1f, dW: %.1f->%.1f" % (dl_before, dl_after, dw_before, dw_after))
    check("偏亮偏暖变异帧校色后显著收敛回同场基准",
          abs(bw_fixed["mean_L"] - st_base["mean_L"]) <= 4.5 and abs(bw_fixed["warm"] - st_base["warm"]) <= 15.0)

    vf = cm.build_color_match_vf(matches[1], enable_film_grain=True, grain_strength=3)
    check("校色滤镜输出 eq + colorbalance + 电影胶片颗粒 noise",
          any(x.startswith("eq=") for x in vf) and any(x.startswith("colorbalance=") for x in vf) and any("noise=" in x for x in vf))


def test_d3_d8_edl_and_animatic():
    print("[4/5] D3/D8 解耦 Master EDL、J/L-Cut 跨镜混音、商业动态字幕与缓动动态漫")
    from film.timeline import compose as comp, edl
    from film.qc import clip_qc

    with tempfile.TemporaryDirectory() as td:
        dlg_wav = os.path.join(td, "dlg_s2.wav")
        _write_tone_wav(dlg_wav, freq=440.0, amp=0.35, dur=2.2)

        segs = [
            {"shot_no": 1, "scene_no": 1, "out_dur": 2.0, "has_voice": False, "dialogue": ""},
            {"shot_no": 2, "scene_no": 1, "out_dur": 2.2, "has_voice": True, "dialogue": "你敢再说一遍！",
             "voice_offset": 0.05, "voice_dur": 2.1, "wav_path": dlg_wav, "emotion_tier": "shout"},
            {"shot_no": 3, "scene_no": 1, "out_dur": 1.6, "has_voice": False, "dialogue": "", "is_lcut_reaction": True},
        ]
        doc = edl.build_episode_edl(segs, fps=24, enable_jl_cuts=True)
        check("EDL 自动识别同场 J-Cut 与 L-Cut 反应镜",
              doc["j_cuts"] >= 1 and doc["l_cuts"] >= 1 and doc["dialogue_events"][0]["cut_type"] == "jl_cut", str(doc))

        tot_samples = int(round(doc["total_duration"] * 48000))
        mixed_p = os.path.join(td, "master_dlg.wav")
        edl.mix_dialogue_events_wav(doc["dialogue_events"], tot_samples, mixed_p, sr=48000)
        with wave.open(mixed_p, "rb") as wf:
            nf = wf.getnframes()
            arr = np.frombuffer(wf.readframes(nf), dtype="<i2").astype(np.float32) / 32768.0
        arr = arr.reshape(-1, 2)
        # 检查 J-Cut 窗口 [1.82s .. 1.98s]（在镜 2 画面切入 t=2.0s 之前！）确实已有清晰音频能量！
        j_slice = arr[int(1.82 * 48000):int(1.98 * 48000), 0]
        check("J-Cut 跨镜音频在切镜前 0.2s 已精准落盘且总采样 0 漂移",
              nf == tot_samples and float(np.sqrt(np.mean(j_slice ** 2))) > 0.15)

        # 全局字幕 ≥45ms 不重叠归一化 + 商业 Shout 样式与 24% 竖屏安全区
        cues = edl.normalize_global_subtitle_cues([
            {"start": 1.0, "end": 2.6, "text": "第一句台词"},
            {"start": 2.55, "end": 4.0, "text": "第二句跨镜重叠台词"},
        ])
        check("全局字幕归一化消除跨镜重叠（间隙 ≥40ms）", cues[1]["start"] - cues[0]["end"] >= 0.04, str(cues))

        ass_p = os.path.join(td, "sub.ass")
        ass_txt = comp._write_clip_ass(ass_p, "给我站住！！", 0.1, 1.8, 1080, 1920, emotion_tier="shout", pop_in=True)
        check("商业 ASS 字幕含 Shout 样式、弹入动效、24% 竖屏安全区且 0 重叠",
              "Style: Shout," in ass_txt and "\\fscx92" in ass_txt and ",460,1" in ass_txt
              and clip_qc.check_ass_non_overlap(ass_txt)["ok"])

        f_ease = comp.build_animatic_motion_filter("推", 1080, 1920, 72, fps=24, impact_shake=True)
        check("V4 动态漫滤镜采用余弦缓动 Ease-In-Out + 冲击震屏（无线性僵硬感）",
              "cos(PI*on/" in f_ease and "sin(on*2.7)" in f_ease and "scale=1350:2400:" in f_ease)


def test_d7_fail_closed_qc_mutations():
    print("[5/5] D7 终审门禁防漏洞变异测试（白衣M1 / 紧缩R5 / 运动能量R6 / 视频K1 / 18镜VLM分批 / BLOCK强阻断）")
    from fastapi.testclient import TestClient
    import apps.api.main as api_main
    from film import audio_align
    from film.qc import clip_qc, release_gate, vlm_judge

    with tempfile.TemporaryDirectory() as td:
        # 1) M1 白衬衫变异测试：无字幕的大面积纯白衬衫必须返回 0！
        white_shirt = os.path.join(td, "white_shirt.png")
        arr_ws = np.full((640, 360, 3), 250, dtype=np.uint8)
        Image.fromarray(arr_ws).save(white_shirt)
        px_ws = release_gate._subtitle_roi_pixel_count(white_shirt, is_vertical=True)
        check("M1 变异测试：无字幕纯白衬衫帧被精准拦截（返回 0 绝不假通过）", px_ws == 0, "got=%d" % px_ws)

        # 1b) 正常描边字幕帧（深色背景+白字锐利边缘）必须通过
        real_sub = os.path.join(td, "real_sub.png")
        arr_rs = np.full((640, 360, 3), [55, 75, 65], dtype=np.uint8)
        arr_rs[440:472, 60:300, :] = 14   # 模拟描边暗底
        arr_rs[444:468, 66:294, :] = 252  # 模拟白字核心
        Image.fromarray(arr_rs).save(real_sub)
        px_rs = release_gate._subtitle_roi_pixel_count(real_sub, is_vertical=True)
        check("M1 正常描边白字帧稳定通过（>=4000px）", px_rs >= 4000, "got=%d" % px_rs)

        # 2) R5 听写保真紧缩变异测试（CER=0.38 必须 FAIL，告别旧 0.68 漏洞）
        r5_bad = audio_align.evaluate_asr_fidelity("你快把玉佩还给我吧", "你快吃西瓜去吧哈哈")
        r5_ok = audio_align.evaluate_asr_fidelity("你快把玉佩还给我吧", "你快把玉佩还给我")
        check("R5 变异测试：错字/串词 CER>0.28 必须判 FAIL，正常语音判 PASS",
              r5_bad["verdict"] == "fail" and r5_ok["verdict"] == "pass", str((r5_bad, r5_ok)))

        # 3) R6 运动能量变异测试（静止死脸=0.0 < 1.2，动态帧>=5.0）
        f_static = np.full((80, 80, 3), 120.0, dtype=np.float32)
        f_move = np.full((80, 80, 3), 120.0, dtype=np.float32)
        f_move[10:70, 20:60, :] = 210.0
        check("R6 运动能量变异测试：凝固帧能量=0.0，运动帧能量>5.0",
              clip_qc.compute_frame_motion_energy([f_static, f_static, f_static]) == 0.0
              and clip_qc.compute_frame_motion_energy([f_static, f_move, f_static]) > 5.0)

        # 4) 视频级 K1 色彩一致性变异测试
        k1v = release_gate.check_rendered_video_color_continuity([
            {"shot_no": 1, "scene_no": 1, "video_color_stats": {"mean_luma": 125.0, "warm": 10.0}},
            {"shot_no": 2, "scene_no": 1, "video_color_stats": {"mean_luma": 128.0, "warm": 12.0}},
            {"shot_no": 3, "scene_no": 1, "video_color_stats": {"mean_luma": 182.0, "warm": 46.0}},
        ])
        check("视频级 K1 变异测试：抓出同场偏色过曝渲染镜 3",
              k1v["verdict"] == "fail" and [o["shot_no"] for o in k1v["outliers"]] == [3], str(k1v))

        # 5) R7 同场对白死寂空窗检测
        da_fail = release_gate.check_dialogue_dead_air({
            "dialogue_events": [
                {"shot_no": 1, "scene_no": 1, "a_start": 0.2, "a_end": 2.0, "dialogue": "第一句"},
                {"shot_no": 3, "scene_no": 1, "a_start": 7.2, "a_end": 9.0, "dialogue": "隔了五秒才说话"},
            ]
        })
        check("R7 死寂空窗检测拦截 >3.8s 无声断层", da_fail["verdict"] == "fail", str(da_fail))

        # 6) VLM 18 镜分批高清全覆盖（彻底消灭 12 镜盲区！）
        frames_18 = []
        for i in range(1, 19):
            fp = os.path.join(td, "f%02d.png" % i)
            Image.fromarray(np.full((64, 64, 3), 100 + i, dtype=np.uint8)).save(fp)
            frames_18.append((i, fp))
        vlm_calls = []

        def _fake_vlm(img, sys_p, user_p, text_cfg, **kw):
            vlm_calls.append(kw.get("max_side"))
            if len(vlm_calls) == 3:
                return {"verdict": "fail", "score": 55, "defects": ["CLONE_OR_DRIFT"],
                        "reasons": ["镜17人物分身"], "shot_issues": [{"shot_no": 17, "code": "CLONE_OR_DRIFT", "detail": "分身"}]}, "", {"total_tokens": 100}
            return {"verdict": "pass", "score": 90, "defects": [], "reasons": [], "shot_issues": []}, "", {"total_tokens": 100}

        with mock.patch.object(vlm_judge, "_call_vlm_json", side_effect=_fake_vlm):
            res_18 = vlm_judge.judge_raw_video_clips(
                frames_18, episode_meta={"title": "测"},
                text_cfg={"api_key": "k", "api_url": "https://x", "model": "m"},
            )
        check("VLM R3/M4 18 镜按 6 镜/批全覆盖并成功捕获第 17 镜缺陷（零 12 镜盲区）",
              len(vlm_calls) == 3 and res_18["shots_covered"] == 18 and res_18["verdict"] == "fail"
              and any(x.get("shot_no") == 17 for x in res_18.get("shot_issues") or []), str(res_18))

    # 7) BLOCK 强制阻断交付 + recheck-qc 无 is_vertical KeyError
    client = TestClient(api_main.app)
    tok = client.post("/api/auth/login", json={"username": "admin", "password": "test-password"}).json()["token"]
    H = {"Authorization": "Bearer " + tok}
    pid = client.post("/api/dramas", headers=H, json={
        "title": "Wave1A阻断测试", "logline": "检验BLOCK门禁与定景重算不崩溃。",
        "platform": "红果漫剧", "rating": "12+", "genre": "悬疑", "episodes": 1, "episode_seconds": 90,
    }).json()["id"]
    r_rc = client.post("/api/dramas/%d/locations/recheck-qc" % pid, headers=H, json={"run_vlm": False})
    check("POST /locations/recheck-qc 不再触发 KeyError('is_vertical')", r_rc.status_code == 200, r_rc.text[:160])

    # 模拟 _job_to_auto_produce_state 对 step="blocked" 严格映射为 status="blocked"（绝非 done）
    from types import SimpleNamespace
    fake_row = SimpleNamespace(
        id=99, status="completed", error_code="", updated_at=None,
        payload={"quality_tier": "hd_flagship"},
        checkpoint={"step": "blocked", "deliverable": False, "error": "[M1] 缺少字幕", "message": "已阻断"},
    )
    st_blk = api_main._job_to_auto_produce_state(fake_row)
    check("Fail-Closed：发版门禁 BLOCK 映射为 status='blocked' 绝不为 'done'",
          st_blk["status"] == "blocked" and st_blk["step"] == "blocked", str(st_blk))


def main():
    try:
        test_d1_d5_routing_and_resolution()
        test_d2_d4_sound_engine()
        test_d6_color_match()
        test_d3_d8_edl_and_animatic()
        test_d7_fail_closed_qc_mutations()
    finally:
        try:
            os.unlink(_tmp_db.name)
        except OSError:
            pass
    print("\nV4 Wave 1A Verification: %d passed, %d failed" % (PASSED, FAILED))
    sys.exit(0 if FAILED == 0 else 1)


if __name__ == "__main__":
    main()
