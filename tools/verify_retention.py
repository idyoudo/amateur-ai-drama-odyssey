#!/usr/bin/env python3
"""顶流商业短剧引擎独立复测（留存评分 + 前缀缓存不变性 + 五维光影零冲突 + 四轨音频/SFX 合成）。"""
import json
import os
import sys
import tempfile
import wave

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from film import director_storyboard, preflight_qc
from film.script import generate as script_gen, retention
from film.timeline import compose

_total = [0]
_failed = []


def check(name, cond):
    _total[0] += 1
    if not cond:
        _failed.append(name)


# ---------------- 1. 商业留存评分器（正样本 + 负样本变异） ----------------
good_ol = {
    "form": "short_drama",
    "opening_hook": "暴雨夜，林沉当众被扯碎录取通知书，残片却燃起幽蓝电弧",
    "ending_cliffhanger": "黑衣会长亮出十年前失踪案铁证，枪口直指林沉眉心！",
    "scenes": [
        {
            "number": 1, "beat_role": "hook_0_3s", "location_id": "LOC_01", "location": "德思礼客厅",
            "time_of_day": "夜", "weather": "暴雨", "bgm_mood": "confrontation_high", "sfx_cue": "impact_boom",
            "power_shift": "反派极度羞辱→主角眼底冷光觉醒",
            "info_gap": "被撕毁的密信竟自动浮现金色纹路",
            "event": "暴雨砸窗，弗农当众撕碎录取密信，林沉猛然抬头。",
            "goal": "抢回密信", "conflict": "弗农死死按住碎纸机开关", "result": "纸屑在半空凝滞冒出电弧！",
            "characters": ["林沉", "弗农"],
            "dialogue_turns": [
                {"speaker": "弗农", "line": "野种也配进顶级学院？我撕了！", "emotion": "暴怒"},
                {"speaker": "林沉", "line": "你碰坏的东西，赔不起。", "emotion": "冷笑"},
                {"speaker": "弗农", "line": "反了天了！今晚给我滚出去！", "emotion": "狰狞"},
            ],
        },
        {
            "number": 2, "beat_role": "pressure_build", "location_id": "LOC_02", "location": "地下储藏室",
            "time_of_day": "夜", "weather": "暴雨", "bgm_mood": "humiliation_cold", "sfx_cue": "none",
            "power_shift": "林沉被锁暗室→触发隐藏通讯器",
            "info_gap": "储藏室暗格里藏着母亲失踪前的密钥",
            "event": "林沉被反锁在窄暗储藏室，却摸出地板下的黑曜石徽章。",
            "goal": "破解暗格", "conflict": "门外传来铁锁落栓与嘲笑声", "result": "徽章突然投射出倒计时全息坐标",
            "characters": ["林沉", "达力"],
            "dialogue_turns": [
                {"speaker": "达力", "line": "里面黑不黑啊？废物！", "emotion": "嘲弄"},
                {"speaker": "林沉", "line": "数到三，你们家的电闸会炸。", "emotion": "冷静"},
            ],
        },
        {
            "number": 3, "beat_role": "reversal_1", "location_id": "LOC_01", "location": "德思礼客厅",
            "time_of_day": "夜", "weather": "暴雨", "bgm_mood": "payoff_rise", "sfx_cue": "riser_drop",
            "power_shift": "全屋断电反杀→神秘人破门压制弗农",
            "info_gap": "破门而来的巨汉竟对林沉单膝行礼",
            "event": "整栋别墅电闸爆裂，防盗门轰然飞进客厅，黑风衣使者踏雨而入。",
            "goal": "接回少主", "conflict": "弗农抄起猎枪阻拦", "result": "枪管被单手折弯成废铁！",
            "characters": ["林沉", "弗农", "海格"],
            "dialogue_turns": [
                {"speaker": "弗农", "line": "滚出去！我已经报警了！", "emotion": "惊恐"},
                {"speaker": "海格", "line": "谁敢拦学院第一顺位继承人？", "emotion": "威严"},
                {"speaker": "林沉", "line": "现在，轮到我算账了。", "emotion": "凌厉"},
            ],
        },
        {
            "number": 4, "beat_role": "cliffhanger_freeze", "location_id": "LOC_03", "location": "雨夜街口",
            "time_of_day": "夜", "weather": "暴雨", "bgm_mood": "mystery_tension", "sfx_cue": "cliff_sting",
            "power_shift": "刚脱险→更大幕后黑手现身狙击",
            "info_gap": "红色激光瞄准点落在林沉额头，暗处传来熟悉声音",
            "event": "林沉刚迈出院门，三道红点锁定他的眉心，黑车缓缓降下车窗。",
            "goal": "看清幕后主使", "conflict": "车内人亮出十年前车祸现场照片", "result": "竟是本该死去十年的亲生父亲！",
            "characters": ["林沉", "神秘会长"],
            "dialogue_turns": [
                {"speaker": "神秘会长", "line": "十年前没杀干净，今晚补上。", "emotion": "阴冷"},
                {"speaker": "林沉", "line": "那张脸……你不是早就死了吗？！", "emotion": "震惊"},
            ],
        },
    ],
}

rep_good = retention.score_short_drama(good_ol)
check("S/A 顶流正样本高分通过", rep_good["ok"] is True and rep_good["total_score"] >= 75)
check("五维度齐全", set(rep_good["dimensions"].keys()) == {"hook_power", "conflict_density", "dialogue_sharpness", "emotional_arc", "cliffhanger_pull"})

bad_ol = {
    "form": "short_drama",
    "opening_hook": "清晨阳光洒在桌上",
    "ending_cliffhanger": "大家各自回家睡觉了",
    "scenes": [
        {
            "number": 1, "location": "客厅", "event": "大家安静吃早餐聊天气", "goal": "吃饭", "conflict": "", "result": "吃完了",
            "characters": ["甲"],
            "dialogue_turns": [{"speaker": "甲", "line": "今天天气真的非常好啊我想起小时候我们一起在公园里散步的美好时光真是让人感慨万千", "emotion": "平静"}],
        },
        {
            "number": 2, "location": "公园", "event": "甲在公园散步看花", "goal": "散步", "conflict": "", "result": "回家",
            "characters": ["甲"],
            "dialogue_turns": [{"speaker": "甲", "line": "花开了真好看", "emotion": "平静"}],
        },
    ],
}
rep_bad = retention.score_short_drama(bad_ol)
check("平淡负样本 fail-closed 拦截", rep_bad["passed"] is False and rep_bad["total"] < 72)
check("负样本生成定向返工指令", bool(retention.build_repair_instruction(rep_bad)))

# ---------------- 2. Qwen 前缀缓存字节恒定校验 ----------------
sys_ep1, usr_ep1 = script_gen.build_script_messages(
    "测试故事核", mode="short_drama", genre="悬疑", formula="强钩子反转",
    characters=["林沉", "弗农"], memory_context="第1集原著", episode=1)
sys_ep480, usr_ep480 = script_gen.build_script_messages(
    "测试故事核", mode="short_drama", genre="悬疑", formula="强钩子反转",
    characters=["林沉", "弗农", "新角色A", "新角色B"], memory_context="第480集原著", episode=480)
check("Qwen Prefix Cache: Ep1 与 Ep480 system_prompt 字节完全一致", sys_ep1 == sys_ep480)
check("动态角色与记忆下沉至 user_prompt", ("新角色A" in usr_ep480) and ("新角色A" not in sys_ep480))

# ---------------- 3. 五维光影零 Q2 冲突 + M5.3-F06 体积介质锁 + 黄金3s & 断章 ----------------
for mood in director_storyboard.LIGHTING_COLOR_SCRIPTS:
    ls_clear = director_storyboard.resolve_lighting_script(mood, tod="日", weather="晴", loc_name="办公室", loc_lighting="体积光穿透")
    check("M5.3-F06 晴天禁体积光(%s)" % mood, "体积光" not in ls_clear["prompt_clause"])
    buckets = preflight_qc._detect_style_buckets(ls_clear["prompt_clause"])
    check("光影词零 Q2 画风桶冲突(%s)" % mood, len(buckets) == 0)

ls_rain = director_storyboard.resolve_lighting_script("mystery_tension", tod="夜", weather="暴雨", loc_name="雨巷")
check("暴雨介质允许空气光束层次", ls_rain["has_volumetric_media"] is True)

shots, meta = director_storyboard.generate_continuous_storyboard(
    good_ol["scenes"],
    visual_constitution={"style_key": "guoman_3d", "anti_celebrity": True},
    characters=["林沉", "弗农", "达力", "海格", "神秘会长"],
    aspect="9:16",
)
check("生成连贯分镜数量合理", len(shots) >= 12)
s1_cont = shots[0]["continuity"]
slast_cont = shots[-1]["continuity"]
check("首镜黄金3秒硬切开炸", s1_cont["transition_in"] == "hard_cut" and s1_cont["duration_target_ms"] <= 3000)
check("首镜携带 impact_boom SFX", s1_cont["sfx_cue"] == "impact_boom" and s1_cont["is_hook"] is True)
check("尾镜强断章特写 + cliff_sting", shots[-1]["size"] in ("CU", "ECU") and slast_cont["sfx_cue"] == "cliff_sting" and slast_cont["is_cliffhanger"] is True)
check("全部镜头带 lighting_script 与 grade_preset", all(s["continuity"].get("grade_preset") in compose.COLOR_GRADE_PRESETS for s in shots))

# ---------------- 4. 四轨音频（5 情绪 BGM + city_street 底噪 + Track 4 SFX）确定性合成 ----------------
with tempfile.TemporaryDirectory(prefix="aado_ret_test_") as td:
    segs = [
        {"scene_no": 1, "out_dur": 2.6, "ambient_sound": "rain_storm", "bgm_mood": "confrontation_high", "sfx_cue": "impact_boom"},
        {"scene_no": 2, "out_dur": 2.4, "ambient_sound": "city_street", "bgm_mood": "humiliation_cold", "sfx_cue": "slap_hit"},
        {"scene_no": 3, "out_dur": 2.8, "ambient_sound": "indoor_hum", "bgm_mood": "payoff_rise", "sfx_cue": "riser_drop"},
        {"scene_no": 4, "out_dur": 2.5, "ambient_sound": "night_wind", "bgm_mood": "mystery_tension", "sfx_cue": "cliff_sting"},
        {"scene_no": 5, "out_dur": 2.2, "ambient_sound": "aquarium_hum", "bgm_mood": "warm_memory", "sfx_cue": "none"},
    ]
    amb_w = os.path.join(td, "amb.wav")
    bgm_w = os.path.join(td, "bgm.wav")
    sfx_w = os.path.join(td, "sfx.wav")
    compose._synthesize_ambient_track(segs, amb_w)
    compose._synthesize_mood_bgm(segs, bgm_w)
    sfx_cnt = compose._synthesize_sfx_track(segs, sfx_w)
    check("Track 4 SFX 触发 4 类音效", sfx_cnt == 4)
    for label, p in (("amb", amb_w), ("bgm", bgm_w), ("sfx", sfx_w)):
        with wave.open(p, "rb") as wf:
            raw = np.frombuffer(wf.readframes(wf.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
            rms = float(np.sqrt(np.mean(raw ** 2)))
            check("%s WAV 48kHz立体声且有有效能量" % label, wf.getframerate() == 48000 and wf.getnchannels() == 2 and rms > 0.002)

total = _total[0]
passed = total - len(_failed)
print(json.dumps({"module": "commercial-retention-craft", "total": total, "pass": passed, "fail": len(_failed)}, ensure_ascii=False))
if _failed:
    for f in _failed:
        print("  - %s" % f, file=sys.stderr)
    sys.exit(1)
print("PASS", total)
sys.exit(0)
