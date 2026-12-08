#!/usr/bin/env python3
"""P0 音画表演合一与真同步字幕独立复测（0 付费调用）。"""
import json
import math
import os
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from film import acting, director_storyboard, preflight_qc
from film.timeline import compose

_total = [0]
_failed = []


def check(name, cond, detail=""):
    _total[0] += 1
    if not cond:
        _failed.append("%s (%s)" % (name, detail) if detail else name)


# 1. 多角色音色差异化防撞音（彻底解决 10 角色挤在 2 音色念书稿）
cast = [
    {"name": "林沉", "archetype": "11岁少年主角", "appearance": "清瘦黑发男孩"},
    {"name": "弗农", "archetype": "暴躁发福中年男反派", "appearance": "严厉中年男性"},
    {"name": "佩妮", "archetype": "尖酸中年女性", "appearance": "瘦削中年女"},
    {"name": "海格", "archetype": "粗犷豪爽巨人管理员", "appearance": "魁梧大汉"},
    {"name": "赫敏", "archetype": "聪明少女", "appearance": "灵动女孩"},
    {"name": "邓布利多", "archetype": "神秘低沉教授长者", "appearance": "白须导师"},
]
used = []
assigned = {}
for c in cast:
    v = acting.pick_distinct_voice(c, used_voices=used)
    used.append(v)
    assigned[c["name"]] = v
check("6 名不同原型角色全部分配互不重复的真实音色", len(set(assigned.values())) == 6, str(assigned))
check("少年角色分配少年音 longjielidou", assigned["林沉"] == "longjielidou", assigned["林沉"])
check("巨人/大汉分配粗犷男声 longlaotie", assigned["海格"] == "longlaotie", assigned["海格"])

# 2. 情感演戏控制编译（CosyVoice v2/v3 官方 instruction 严格句式 + rate）
e_angry = acting.resolve_vocal_acting(emotion="暴怒", dialogue="滚出去！！", vocal_delivery="拍桌怒吼")
check("暴怒映射官方 angry 句式且加速", e_angry["instruction"] == "你说话的情感是angry。" or "angry。" in e_angry["instruction"], str(e_angry))
check("暴怒语速 > 1.05", e_angry["rate"] > 1.05, str(e_angry))

e_sad = acting.resolve_vocal_acting(emotion="哽咽", dialogue="我没碰它……")
check("哽咽映射官方 sad 句式且放缓", "sad。" in e_sad["instruction"] and e_sad["rate"] < 0.96, str(e_sad))

# 3. 演戏级动态视频提示词编译（不再把静态生图词发给视频模型）
vp_audio = acting.compile_performance_video_prompt(
    "高精 3D 国漫电影 CG 质感渲染。中近景。场景：客厅。",
    dialogue="电信诈骗！立刻断网！", speaker="弗农", emotion="暴怒",
    physical_beat="一把拍碎桌面，俯身逼近少年", vocal_delivery="咆哮怒吼",
    characters=["弗农", "林沉"], audio_driven=True,
)
check("音频驱动视频提示词含口型/肢体互动/对手反应", all(k in vp_audio for k in ("对口型", "拍碎桌面", "对手角色", "严禁人物闭嘴发呆")))

# 4. 书稿朗诵腔检测 + Q7 门禁阻断
check("书稿旁白腔精准命中阻断", acting.detect_book_reading_dialogue("此时此刻，他心里暗想在这个神秘的世界里命运的齿轮开始转动") is not None)
check("短剧口语交锋放行", acting.detect_book_reading_dialogue("你碎得掉纸，碎不掉我额头这道疤。") is None)

# 4b. 成年大叔的 flaw_contrast 提到「小孩」绝不被误判为男童音（真实线上 6 号项目实测防回归）
uncle_v = acting.pick_distinct_voice({
    "name": "张叔",
    "archetype": "嘴上嫌弃心里疼娃的镇上钓鱼老炮",
    "appearance": "四十五岁中年男人，国字脸络腮胡茬，皮肤黝黑",
    "flaw_contrast": "全套碳素装备空军一上午，被竹竿小孩碾压；嘴硬心软",
}, used_voices=["longjielidou"])
check("45岁大叔即使flaw_contrast含小孩也必选大叔音而非男童音", uncle_v == "longlaotie", "got=" + str(uncle_v))

qc_bad = preflight_qc.run_preflight_qc(
    project_meta={"visual_constitution": {"style_key": "guoman_3d", "anti_celebrity": True}},
    characters=[{"name": "林沉", "voice_key": "longjielidou", "source_meta": {"portrait_url": "/media/image/a.png"}}],
    shots=[{"id": 1, "shot_no": 1, "scene_no": 1, "size": "MCU", "move": "推", "characters": ["林沉"],
      "dialogue": "此时此刻，他心里明白，命运的齿轮已经悄然转动了。",
      "prompt": "高精 3D 国漫电影 CG 质感渲染。中近景。客厅。",
      "continuity": {"location": "客厅", "day_night": "夜", "speaker": "林沉"}}],
    action="video",
)
check("Q7 门禁拦截书稿朗诵腔对白", qc_bad["ok"] is False and any(b["code"] == "Q7_BOOK_READING_DIALOGUE" for b in qc_bad["blockers"]))

# 5. RMS 真实人声边界检测 + 分句真同步 ASS 字幕
with tempfile.TemporaryDirectory(prefix="aado_act_test_") as td:
    sr = 48000
    n = int(3.0 * sr)
    sig = np.zeros(n, dtype=np.float32)
    # 模拟前导静音 0.50s，人声在 [0.50s, 2.10s]，尾静音 [2.10s, 3.00s]
    s0, s1 = int(0.50 * sr), int(2.10 * sr)
    t = np.linspace(0.0, (s1 - s0) / float(sr), s1 - s0, endpoint=False, dtype=np.float32)
    sig[s0:s1] = 0.35 * np.sin(2.0 * math.pi * 240.0 * t)
    wav_p = os.path.join(td, "speech.wav")
    compose._write_wav_stereo(wav_p, sig, sig, sr=sr)
    st, ed = compose._detect_speech_bounds(wav_p, 0.06, 2.90)
    check("RMS 精准捕获真实人声起点（~0.47s 而非硬编码 0.06s）", 0.40 <= st <= 0.55, "st=%.3f" % st)
    check("RMS 精准捕获真实人声终点（~2.16s）", 2.05 <= ed <= 2.25, "ed=%.3f" % ed)

    ass_p = os.path.join(td, "sub.ass")
    compose._write_clip_ass(ass_p, "电信诈骗！这屋里不许出现没来头的东西！", st, ed, 720, 1280)
    ass_txt = open(ass_p, encoding="utf-8").read()
    dlg_lines = [ln for ln in ass_txt.splitlines() if ln.startswith("Dialogue:")]
    check("多句台词自动拆分为分句真同步 ASS 事件", len(dlg_lines) == 2, "lines=%d" % len(dlg_lines))

    # 5b. WAV 语音岛停顿谷值吸附验证（非对称两句停顿：第一句 0.20-0.80s，真实停顿 0.80-1.30s，第二句 1.30-2.50s）
    sig2 = np.zeros(int(3.0 * sr), dtype=np.float32)
    a0, a1 = int(0.20 * sr), int(0.80 * sr)
    b0, b1 = int(1.30 * sr), int(2.50 * sr)
    sig2[a0:a1] = 0.35 * np.sin(2.0 * math.pi * 220.0 * np.linspace(0, 0.60, a1 - a0, endpoint=False, dtype=np.float32))
    sig2[b0:b1] = 0.35 * np.sin(2.0 * math.pi * 260.0 * np.linspace(0, 1.20, b1 - b0, endpoint=False, dtype=np.float32))
    wav_p2 = os.path.join(td, "two_islands.wav")
    compose._write_wav_stereo(wav_p2, sig2, sig2, sr=sr)
    st2, ed2, pauses2 = compose._detect_speech_islands(wav_p2, 0.05, 2.90)
    check("WAV 静音谷值精准捕获双句真实停顿（~1.05s）", len(pauses2) >= 1 and 0.90 <= pauses2[0][0] <= 1.20, str(pauses2))
    ass_p2 = os.path.join(td, "sub_island.ass")
    compose._write_clip_ass(ass_p2, "救命啊！水里有怪兽快跑呀！", st2, ed2, 720, 1280, pauses=pauses2)
    dlg2 = [ln for ln in open(ass_p2, encoding="utf-8").read().splitlines() if ln.startswith("Dialogue:")]
    # 解析第一句结束时间，应吸附到停顿中点 ~1.03s 附近
    c1_end_str = dlg2[0].split(",")[2]
    c1_sec = float(c1_end_str.split(":")[2])
    check("双句 ASS 切分点精准吸附到真实语音停顿谷值", 0.88 <= c1_sec <= 1.18, "c1_end=%.2f (%s)" % (c1_sec, dlg2))

# 5c. 日间同场景光影锁（不同情绪下绝不把午后蓝天跳成粉红夕阳）
l_cold = director_storyboard.resolve_lighting_script("humiliation_cold", tod="午后", weather="晴")
l_warm = director_storyboard.resolve_lighting_script("warm_memory", tod="午后", weather="晴")
check("日间同场景跨情绪锁死同一太阳方向与 5400K 自然日光",
      l_cold["clock"] == l_warm["clock"] and "5400K" in l_cold["key_cct"] and l_cold["key_cct"] == l_warm["key_cct"],
      str((l_cold["key_cct"], l_warm["key_cct"])))

# 6. 分镜引擎默认产出 video_prompt（含说话表演指令）
shots, _ = director_storyboard.generate_continuous_storyboard(
    [{"number": 1, "location_id": "LOC_01", "location": "客厅", "time_of_day": "夜", "weather": "暴雨",
      "event": "暴雨夜冲突", "conflict": "撕信", "result": "电弧乍现", "characters": ["林沉", "弗农"],
      "dialogue_turns": [{"speaker": "弗农", "line": "滚出去！", "emotion": "暴怒",
                          "vocal_delivery": "拍案怒吼", "physical_beat": "猛拍桌子指着大门"}]}],
    visual_constitution={"style_key": "guoman_3d", "anti_celebrity": True},
    characters=["林沉", "弗农"],
)
dlg_sh = next(s for s in shots if s.get("dialogue"))
check("导演分镜自动编译说话表演 video_prompt", "猛拍桌子指着大门" in (dlg_sh["continuity"].get("video_prompt") or ""))
check("说话表演 video_prompt 嵌入原话中文台词供 Wan 3.0 原生发声", "滚出去！" in (dlg_sh["continuity"].get("video_prompt") or ""))

# 7. Qwen-Audio-3.0 实测兼容音色映射 + 儿童高音域防老气变调 + 画面无字幕护栏 + 动作桥接
check(
    "qwen-audio-3.0 少年音色映射到高音域女声底音 longanlingxin（防成年男声老气）",
    acting.resolve_compatible_voice("longjielidou", "qwen-audio-3.0-tts-plus") == "longanlingxin",
)
check(
    "qwen-audio-3.0 少年音色启用 +13.5% 声学提调",
    abs(acting.get_voice_pitch_ratio("longjielidou", "qwen-audio-3.0-tts-plus") - 1.135) < 0.005,
)
check(
    "qwen-audio-3.0 大叔音色映射到实测可用沉稳男声 longanzhi",
    acting.resolve_compatible_voice("longlaotie", "qwen-audio-3.0-tts-plus") == "longanzhi",
)
boy_act = acting.resolve_vocal_acting(emotion="惊喜", dialogue="救命啊！水里有怪兽！", voice_key="longjielidou")
check("Freestyle 指令融合8岁小男孩童声人设与情绪", "小男孩童声" in boy_act["instruction"] and "surprised" in boy_act["instruction"], boy_act["instruction"])

vp_bridge = acting.compile_performance_video_prompt(
    "高精 3D 国漫电影 CG 质感渲染。中近景。村口柳树河岸。",
    dialogue="救命啊！水里有怪兽！", speaker="林小天", emotion="惊恐",
    physical_beat="双脚猛蹬草地后仰，死死拽住弯成弓形的竹竿",
    characters=["林小天"], prev_state="浮漂猛然沉入水底", end_state="竹竿剧烈抖动水花四溅",
    speaker_timbre=acting.get_speaker_vocal_timbre("longjielidou"), native_speech=True,
)
check("视频提示词注入禁止画面生成字幕护栏", "严禁在画面中生成任何中英文字幕" in vp_bridge)
check("视频提示词注入前后镜动作衔接桥接", "浮漂猛然沉入水底" in vp_bridge and "竹竿剧烈抖动水花四溅" in vp_bridge)
check("视频提示词注入8岁小男孩声线提示", "8岁天真活泼小男孩" in vp_bridge)

total = _total[0]
passed = total - len(_failed)
print(json.dumps({"module": "p0-audio-visual-acting-unity", "total": total, "pass": passed, "fail": len(_failed)}, ensure_ascii=False))
if _failed:
    for f in _failed:
        print("  - %s" % f, file=sys.stderr)
    sys.exit(1)
print("PASS", total)
sys.exit(0)
