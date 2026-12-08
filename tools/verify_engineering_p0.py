#!/usr/bin/env python3
"""AADO P0 工程硬伤综合验证与变异测试套件（覆盖 E1/E2/E4/E5/E6/E8 + E3/E7 低成本 P0 覆盖）。

纯本地离线运行（0 付费 API 调用），包含正向验收 + 负样本变异测试 + AST 静态护栏。
"""
import ast
import json
import os
import sys
import tempfile
import time
import wave
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_failed = []
_total = [0]


def check(name, cond, detail=""):
    _total[0] += 1
    if not cond:
        _failed.append("%s%s" % (name, (" -> " + str(detail)) if detail else ""))


def _write_wav(path, samples_mono, sr=16000):
    arr = np.clip(samples_mono, -1.0, 1.0)
    pcm = (arr * 32767.0).astype("<i2")
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def _make_textured_img(path, w, h, dark_suspense=False):
    rng = np.random.RandomState(42)
    yy, xx = np.mgrid[0:h, 0:w]
    if dark_suspense:
        # 暗调悬疑：均亮 ~28，但局部台灯高光 ~165 且纹理丰富（绝不应被误杀）
        base = 22.0 + 10.0 * np.sin(xx / 18.0) * np.cos(yy / 22.0)
        lamp = 140.0 * np.exp(-(((xx - w * 0.5) ** 2 + (yy - h * 0.35) ** 2) / (2.0 * (w * 0.14) ** 2)))
        noise = rng.normal(0, 8.0, size=(h, w))
        g = np.clip(base + lamp + noise, 0, 255).astype(np.uint8)
        rgb = np.stack([g, np.clip(g * 0.9, 0, 255).astype(np.uint8), np.clip(g * 0.8, 0, 255).astype(np.uint8)], axis=-1)
    else:
        base = 110.0 + 45.0 * np.sin(xx / 14.0) + 35.0 * np.cos(yy / 19.0) + rng.normal(0, 15.0, size=(h, w))
        g = np.clip(base, 0, 255).astype(np.uint8)
        rgb = np.stack([g, np.clip(g * 0.95, 0, 255).astype(np.uint8), np.clip(g * 0.85, 0, 255).astype(np.uint8)], axis=-1)
    Image.fromarray(rgb).save(path)


# =====================================================================
# 1. E1 + E6 + E7 静态 AST 与代码纯净度护栏
# =====================================================================
api_src = (ROOT / "apps" / "api" / "main.py").read_text(encoding="utf-8")
compose_src = (ROOT / "film" / "timeline" / "compose.py").read_text(encoding="utf-8")
acting_src = (ROOT / "film" / "acting.py").read_text(encoding="utf-8")

check("E1: apps/api/main.py 彻底清除硬编码河面/水沟串场文本",
      ("宽阔水面" not in api_src) and ("窄水沟" not in api_src))
check("E4: film/acting.py 彻底清除硬编码哈利波特人名",
      ("哈利" not in acting_src) and ("弗农" not in acting_src) and ("海格" not in acting_src))
check("E6: apps/api/main.py 彻底清除 randint 伪造候选评分",
      "randint" not in api_src)
compose_tree = ast.parse(compose_src)
has_np_roll_call = any(
    isinstance(n, ast.Attribute) and n.attr == "roll"
    for n in ast.walk(compose_tree)
)
check("E7: film/timeline/compose.py 彻底清除 -shortest 与 np.roll 梳状滤波调用",
      ('"-shortest"' not in compose_src) and (not has_np_roll_call))
check("E7: compose.py loudnorm 后若用 atrim=end_sample 必须先 aresample=48000 防 192kHz 截断 75% 音频",
      "aresample=48000,atrim=end_sample=" in compose_src)


def _check_all_subprocess_run_have_timeout(src_text, label):
    tree = ast.parse(src_text)
    missing = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            fn = node.func
            is_sub_run = (
                isinstance(fn, ast.Attribute)
                and fn.attr == "run"
                and isinstance(fn.value, ast.Name)
                and fn.value.id == "subprocess"
            )
            if is_sub_run:
                kw_names = {kw.arg for kw in node.keywords if kw.arg}
                if "timeout" not in kw_names:
                    missing.append(node.lineno)
    check("E7: %s 所有 subprocess.run 均显式设置 timeout" % label, len(missing) == 0, str(missing))


_check_all_subprocess_run_have_timeout(compose_src, "compose.py")
_check_all_subprocess_run_have_timeout(acting_src, "acting.py")


# =====================================================================
# 2. E1: 适配器契约 + 严格持久化 + Preflight 样式桶与单字防误配
# =====================================================================
from film.suppliers import adapters as sup_ad
from film.storage import media_cache
from film import preflight_qc


class _FakeResp:
    def __init__(self, status_code=200, json_data=None, content=b"FAKE_MP3_BYTES_1234567890", text=""):
        self.status_code = status_code
        self._json = json_data if json_data is not None else {}
        self.content = content
        self.text = text or json.dumps(self._json)

    def json(self):
        return self._json


# OpenAICompatTTS 返回真实 audio_bytes 并传 voice/speed
captured_tts = {}
def _fake_tts_post(url, headers=None, json=None, timeout=None):
    captured_tts["url"] = url
    captured_tts["json"] = json
    return _FakeResp(200, content=b"ID3" + b"\x00" * 512)

with mock.patch("httpx.post", side_effect=_fake_tts_post):
    oai_tts = sup_ad.OpenAICompatTTS("https://api.example.com/v1", "sk-test", "tts-1")
    res_tts = oai_tts.submit({"prompt": "你好世界", "voice": "nova", "rate": 1.15})
    check("E1: OpenAICompatTTS 返回非空 audio_bytes 且传 voice/speed",
          len(res_tts.get("audio_bytes") or b"") >= 500
          and captured_tts["json"].get("voice") == "nova"
          and abs(float(captured_tts["json"].get("speed", 0)) - 1.15) < 0.01,
          str(captured_tts))

# DashScopeImageProvider / DashScopeVideoProvider 透传 negative_prompt
captured_img = {}
def _fake_ds_img_post(url, headers=None, json=None, timeout=None):
    captured_img["json"] = json
    return _FakeResp(200, json_data={
        "output": {"choices": [{"message": {"content": [{"image": "https://oss.example.com/a.png"}]}}]}
    })

with mock.patch("httpx.post", side_effect=_fake_ds_img_post):
    ds_img = sup_ad.DashScopeImageProvider("https://dashscope.aliyuncs.com", "sk-test", "wan2.7-image-pro")
    ds_img.submit({"prompt": "test", "negative_prompt": "多余人物, 字幕", "size": "1080*1920"})
    check("E2: DashScopeImageProvider 透传 negative_prompt",
          captured_img["json"].get("parameters", {}).get("negative_prompt") == "多余人物, 字幕",
          str(captured_img))

# Kling 绝不把 refs[1] 误当 image_tail；仅显式 last_frame_url 才设置 image_tail
captured_kling = []
def _fake_kling_post(url, headers=None, json=None, timeout=None):
    captured_kling.append(json)
    return _FakeResp(200, json_data={"data": {"task_id": "kling-1"}})

with mock.patch("httpx.post", side_effect=_fake_kling_post):
    kling = sup_ad.KlingVideoProvider("https://api.klingai.com", "sk-k", "kling-v2-6")
    kling.submit({"prompt": "walk", "reference_images": ["https://a/1.png", "https://a/2.png"], "ratio": "9:16"})
    kling.submit({"prompt": "walk", "reference_images": ["https://a/1.png"], "last_frame_url": "https://a/end.png", "ratio": "9:16"})
    kling.submit({"prompt": "walk", "reference_images": [], "ratio": "9:16"})
    check("E1: Kling 不再把第2张参考图误作尾帧且支持显式 last_frame_url 与 T2V ratio->aspect_ratio",
          ("image_tail" not in captured_kling[0])
          and captured_kling[1].get("image_tail") == "https://a/end.png"
          and captured_kling[2].get("aspect_ratio") == "9:16",
          str(captured_kling))

# Veo 挂首帧参考图且透传 ratio->aspectRatio
captured_veo = {}
def _fake_veo_post(url, headers=None, json=None, timeout=None):
    captured_veo["json"] = json
    return _FakeResp(200, json_data={"name": "operations/veo-1"})

with mock.patch("httpx.post", side_effect=_fake_veo_post):
    veo = sup_ad.GoogleVeoProvider("https://generativelanguage.googleapis.com", "sk-g", "veo-3.1")
    veo.submit({"prompt": "rain", "reference_images": ["https://a/frame1.png"], "ratio": "9:16"})
    inst0 = (captured_veo["json"].get("instances") or [{}])[0]
    check("E1: Veo 透传首帧 image.uri 与 aspectRatio",
          inst0.get("image", {}).get("uri") == "https://a/frame1.png"
          and captured_veo["json"].get("parameters", {}).get("aspectRatio") == "9:16",
          str(captured_veo))

# persist_remote_media(strict=True) 下载失败时 fail-closed 抛异常
with mock.patch("httpx.get", side_effect=RuntimeError("network down")):
    raised_strict = False
    try:
        media_cache.persist_remote_media("https://oss.example.com/expired.png", retries=1, strict=True)
    except RuntimeError:
        raised_strict = True
    check("E1: persist_remote_media(strict=True) 失败抛异常绝不静默返回会过期外链", raised_strict)

# E1/E8: 429 指数退避重试恢复
rl_calls = [0]
def _flaky_429():
    rl_calls[0] += 1
    if rl_calls[0] == 1:
        raise sup_ad.ProviderError("HTTP 429 Too Many Requests", status_code=429)
    return {"ok": True}

with mock.patch("time.sleep", return_value=None) as mock_sleep:
    out_rl = sup_ad._with_retry(_flaky_429, retries=2, base_delay=0.5)
    check("E8: _with_retry 命中 429 走更长冷却退避并成功恢复",
          out_rl.get("ok") is True and mock_sleep.call_count == 1 and mock_sleep.call_args[0][0] >= 2.0,
          str(mock_sleep.call_args))

# E1: preflight_qc photoreal 样式桶与单字防误配
check("E1: preflight_qc STYLE_BUCKETS['photoreal'] 覆盖「电影质感写实光影」",
      "电影质感写实光影" in preflight_qc.STYLE_BUCKETS.get("photoreal", ()))
check("E1: _match_char_name 拦截单字误匹配（「我」不匹配「我们村长」）",
      preflight_qc._match_char_name("我", ["我们村长", "陈默"]) == ""
      and preflight_qc._match_char_name("陈默", ["我们村长", "陈默"]) == "陈默")

# M2 实盘闭环回归：LLM 返回 dialogue:[{character,line,tone}] 绝不 stringify 成字典字符串，且自动收割角色与户外河畔音景
from film.script import generate as _sgen
_raw_alt_script = json.dumps({
    "scenes": [
        {"number": 1, "location_id": "LOC_01", "location": "村口大河老柳树下", "event": "小天拿竹竿来钓鱼",
         "dialogue": [{"character": "张叔", "line": "拿馒头渣钓鱼啊？", "tone": "笑着打趣"},
                      {"character": "林小天", "line": "吹吹风就行！", "tone": "轻松"}]},
        {"number": 2, "location_id": "LOC_01", "location": "村口大河老柳树下", "event": "大鲤鱼上钩拉扯",
         "dialogue": [{"character": "林小天", "line": "救命啊水里有怪兽！", "tone": "惊呼"}]},
        {"number": 3, "location_id": "LOC_01", "location": "村口大河老柳树下", "event": "合影后放生大鱼",
         "dialogue": [{"character": "林小天", "line": "帮我放回去吧。", "tone": "温柔"}]},
    ]
}, ensure_ascii=False)
_ol_alt = _sgen._parse_llm_outline(_raw_alt_script, episode=1, mode="short_drama")
check("M2: 兼容 dialogue 列表键与 character/tone 别名，绝不把字典串写进台词且自动提取角色与河畔音景",
      _ol_alt is not None
      and len(_ol_alt["scenes"][0].get("dialogue_turns") or []) == 2
      and not str(_ol_alt["scenes"][0].get("dialogue_sample") or "").startswith("[{")
      and _ol_alt["scenes"][0].get("ambient_sound") == "river_cicada"
      and "林小天" in (_ol_alt["scenes"][0].get("characters") or []),
      str(_ol_alt["scenes"][0] if _ol_alt else None))


# =====================================================================
# 3. E2 + E3: director_storyboard 内/外景打光、同地调色锁、道具视线、JSON 容错重试
# =====================================================================
from film import director_storyboard as dir_sb

scenes_e2 = [
    {"number": 1, "location_id": "LOC_01", "location": "审讯室（内景）", "time_of_day": "日", "weather": "阴",
     "event": "审讯对峙", "characters": ["陈默", "林岚"], "dialogue": [{"speaker": "陈默", "line": "录音带在哪？"}],
     "props_state": "桌上蓝色档案袋未开封"},
    {"number": 2, "location_id": "LOC_01", "location": "审讯室（内景）", "time_of_day": "日", "weather": "阴",
     "event": "反杀翻供", "characters": ["陈默", "林岚"], "dialogue": [{"speaker": "林岚", "line": "你根本没听完。"}],
     "props_state": "蓝色档案袋已摊开"},
]
bibles_e2 = {
    "陈默": {"visual": {"appearance": "30岁青年男", "costume": "深灰夹克", "signature_prop": "旧款便携录音机"}},
    "林岚": {"visual": {"appearance": "28岁干练女", "costume": "米白风衣", "signature_prop": "银色打火机"}},
}
shots_e2, _meta_e2 = dir_sb.generate_continuous_storyboard(
    scenes_e2,
    visual_constitution={"style_key": "photoreal"},
    character_bibles=bibles_e2,
    text_adapter=None,
)
s1_shots = [x for x in shots_e2 if x.get("scene_no") == 1]
s2_shots = [x for x in shots_e2 if x.get("scene_no") == 2]
p1_all = " ".join(x.get("prompt", "") for x in s1_shots)
check("E2: 室内日戏绝不强行注入室外晴朗日光",
      ("室外晴朗日光" not in p1_all) and ("室内" in p1_all), p1_all[:180])
check("E2: 同地同时段跨场锁定一致 grade_preset",
      bool(s1_shots) and bool(s2_shots)
      and (s1_shots[0].get("continuity", {}).get("grade_preset") == s2_shots[0].get("continuity", {}).get("grade_preset")),
      "%s vs %s" % (s1_shots[0].get("continuity", {}).get("grade_preset") if s1_shots else None,
                    s2_shots[0].get("continuity", {}).get("grade_preset") if s2_shots else None))
check("E2: 道具连续性（signature_prop / props_state）与 180° 视线注入提示词",
      ("旧款便携录音机" in p1_all or "蓝色档案袋" in p1_all) and ("视线" in p1_all), p1_all[:220])

# E3: LLM 返回一次坏 JSON 后自动纠错重试 1 次并成功，且 max_tokens=3200
class _FlakyLLM:
    def __init__(self):
        self.calls = []

    def submit(self, payload):
        self.calls.append(payload)
        if len(self.calls) == 1:
            return {"text": "```json\n{broken json"}
        return {"text": json.dumps({"shots": [
            {"size": "MS", "angle": "eye_level", "move": "固定",
             "characters": ["陈默", "林岚"], "speaker": "", "dialogue": "",
             "prev_state": "审讯室门关上", "visual_action": "陈默坐到桌前展开蓝色档案袋", "end_state": "档案袋摊开"},
            {"size": "MCU", "angle": "eye_level", "move": "固定",
             "characters": ["陈默", "林岚"], "speaker": "陈默", "dialogue": "录音带在哪",
             "prev_state": "档案袋摊开", "visual_action": "陈默按住桌上录音机逼视对方", "end_state": "林岚冷笑抬眼"},
        ]}, ensure_ascii=False)}

flaky_llm = _FlakyLLM()
from film import safety as _safety_m
llm_out, _lu, _lms = dir_sb._llm_scene_shots(
    scenes_e2[0],
    scene_idx=0,
    start_shot_no=1,
    prev_scene_end="",
    loc_meta={"location_id": "LOC_01", "name": "审讯室（内景）"},
    all_chars=["陈默", "林岚"],
    bibles=bibles_e2,
    style_preset=_safety_m.get_style_preset("photoreal"),
    text_adapter=flaky_llm,
    aspect="9:16",
)
check("E3: _llm_scene_shots 坏 JSON 重试 1 次成功且 max_tokens>=3200",
      llm_out is not None and len(llm_out) == 2 and len(flaky_llm.calls) == 2
      and int(flaky_llm.calls[0].get("max_tokens", 0)) >= 3200,
      str(flaky_llm.calls))


# =====================================================================
# 4. E4: 语音/选角/文本清洗/动作提示词
# =====================================================================
from film import acting as acting_mod

tts_clean, sub_clean, cues_clean = acting_mod.normalize_tts_text("林小满：（低声颤抖）你别过来！")
check("E4: normalize_tts_text 剥离说话人前缀与舞台括号指令不念出声",
      tts_clean == "你别过来！" and "低声颤抖" in cues_clean and "林小满" not in tts_clean,
      "%r | %r | %r" % (tts_clean, sub_clean, cues_clean))

vk_girl = acting_mod.pick_distinct_voice({"name": "苏小暖", "archetype": "高中女生", "appearance": "16岁少女，马尾辫"})
vk_boy = acting_mod.pick_distinct_voice({"name": "林小满", "archetype": "8岁小男孩", "appearance": "农村男童"})
vk_dad = acting_mod.pick_distinct_voice({"name": "张建国", "archetype": "男，45岁，为了给女儿治病的父亲"})
by_gender = {g: {v["voice_key"] for v in acting_mod.VOICE_ARCHETYPE_POOL if v["gender"] == g} for g in ("boy", "female", "male")}
check("E4: 16岁少女配女声、8岁男童配童声、含关系词「女儿」的45岁父亲配男声",
      vk_girl in by_gender["female"]
      and vk_boy in by_gender["boy"]
      and vk_dad in by_gender["male"],
      "girl=%s boy=%s dad=%s" % (vk_girl, vk_boy, vk_dad))

act_neg = acting_mod.resolve_vocal_acting(emotion="温柔", dialogue="别发火，也别哭，慢慢说")
check("E4: resolve_vocal_acting 尊重显式情绪并忽略否定词「别发火」",
      act_neg["emotion_code"] == "happy" and "柔和" in act_neg["visual_acting_cue"] and act_neg["rate"] < 1.0,
      str(act_neg))

vp_fixed = acting_mod.compile_performance_video_prompt(
    "高精 3D 国漫电影 CG 质感渲染，全新原创虚构东亚角色五官建模，非真人摄影，绝无任何真实明星或知名影视演员肖像特征。中近景，过肩镜头，固定运镜，林小满站在木桥边死死拉住弯成满弓的竹竿",
    dialogue="那条大鱼又来了",
    speaker="林小满",
    move="固定",
    target_sec=4.0,
    compact_i2v=True,
)
check("E4: compile_performance_video_prompt(compact_i2v) 剥离静态画风样板废话、保留真实动作并尊重固定机位",
      ("固定机位" in vp_fixed)
      and ("高精 3D 国漫电影" not in vp_fixed)
      and ("竹竿" in vp_fixed)
      and ("缓缓推进" not in vp_fixed),
      "len=%d | %s" % (len(vp_fixed), vp_fixed))

# 第一性原理回归：角色圣经缺失时自动从原著语境区分 8 岁男童 vs 45 岁大叔，绝不撞成同款米色卫衣双胞胎
from film.casting import character as _m3ch
_ctx_bf = "七月晴朗午后，八岁的林小天扛着细竹竿走到河边，树荫下镇上的张叔早已支起遮阳伞。"
_b_kid = _m3ch.build_character_bible("林小天", context_text=_ctx_bf, slot_index=0)
_b_unc = _m3ch.build_character_bible("张叔", context_text=_ctx_bf, slot_index=1)
check("M3: 角色圣经自动推断 8岁男童 vs 45岁大叔且服装完全差异化（根治双胞胎撞脸）",
      ("8岁" in _b_kid["visual"]["appearance"])
      and ("45岁" in _b_unc["visual"]["appearance"])
      and (_b_kid["visual"]["costume"] != _b_unc["visual"]["costume"]),
      "kid=%s | unc=%s" % (_b_kid["visual"]["costume"], _b_unc["visual"]["costume"]))

# 第一性原理回归：同地多场不再机械插入多余无台词 WS/CU 导致 60% 哑巴镜
_same_loc_scenes = [
    {"number": 1, "location_id": "LOC_01", "location": "大河岸边", "event": "小天扛竹竿到河边", "characters": ["林小天"], "dialogue_turns": []},
    {"number": 2, "location_id": "LOC_01", "location": "大河岸边", "event": "张叔打趣小天", "characters": ["张叔", "林小天"],
     "dialogue_turns": [{"speaker": "张叔", "line": "拿馒头渣钓鱼啊？"}, {"speaker": "林小天", "line": "吹吹风就行！"}], "result": "结果"},
    {"number": 3, "location_id": "LOC_01", "location": "大河岸边", "event": "大鱼咬钩", "characters": ["林小天", "张叔"],
     "dialogue_turns": [{"speaker": "林小天", "line": "救命啊！水里有怪兽！"}, {"speaker": "张叔", "line": "别硬拽往后靠！"}], "result": "结果"},
]
_dense_shots, _ = dir_sb.generate_continuous_storyboard(_same_loc_scenes, visual_constitution={"style_key": "guoman_3d"}, text_adapter=None)
_dlg_ratio = sum(1 for x in _dense_shots if (x.get("dialogue") or "").strip()) / float(len(_dense_shots) or 1)
check("M4: 同地多场消除机械冗余哑巴空镜，对白/字幕覆盖率 >= 65%",
      len(_dense_shots) <= 7 and _dlg_ratio >= 0.65,
      "shots=%d dlg_ratio=%.2f" % (len(_dense_shots), _dlg_ratio))


# =====================================================================
# 5. E5 + E7: 字幕排版/零重叠/带通 VAD/防腰斩变速 + 无嗡声/无爆音/无断层 DSP
# =====================================================================
from film.timeline import compose as compose_mod
from film.qc import clip_qc

wrapped = compose_mod._wrap_dialogue("我知道你昨晚去了哪里，但现在不能说！", max_chars=12)
w_lines = wrapped.split("\\N")
check("E5: _wrap_dialogue 平衡双行且避头尾标点(kinsoku)",
      len(w_lines) == 2 and w_lines[1][0] not in "，。！？；：、）】》」",
      repr(wrapped))

clauses = compose_mod._split_dialogue_clauses("这是一句非常非常长而且没有任何标点符号用来测试智能切分的台词对白内容", max_chars=13)
check("E5: _split_dialogue_clauses 切分超长无标点台词",
      len(clauses) >= 3 and all(len(c) <= 16 for c in clauses),
      str(clauses))
clauses_short_interj = compose_mod._split_dialogue_clauses("啊？这么大的鱼，够炖一大锅呢！", max_chars=13)
check("E5: 极短叹词(<=3字)与下句合并显示不闪烁碎卡",
      len(clauses_short_interj) == 1 and "啊？" in clauses_short_interj[0],
      str(clauses_short_interj))
check("E2: 开场首镜(scene_idx=0)采用 WS 广角全景建立空间不裁人",
      bool(s1_shots) and s1_shots[0].get("size") == "WS",
      str(s1_shots[0].get("size") if s1_shots else None))

with tempfile.TemporaryDirectory(prefix="aado_p0_test_") as td:
    # ASS 字幕格式与 40ms 零重叠审计
    ass_p = os.path.join(td, "sub.ass")
    ass_txt = compose_mod._write_clip_ass(
        ass_p,
        "你别跑，把东西还给我！快站住！",
        0.0, 3.0, 720, 1280,
        is_voice_over=True,
    )
    ass_qc = clip_qc.check_ass_non_overlap(ass_txt, min_gap_sec=0.04)
    check("E5: _write_clip_ass 含 WrapStyle: 2、22%安全区、VoiceOver 样式且通过 40ms 零重叠审计",
          ("WrapStyle: 2" in ass_txt)
          and ("VoiceOver" in ass_txt)
          and ass_qc["ok"] is True,
          str(ass_qc))

    # 负样本变异测试：故意制造重叠 ASS，验证 check_ass_non_overlap 拦截
    bad_ass = (
        "[Events]\n"
        "Dialogue: 0,0:00:00.00,0:00:01.50,Default,,0,0,0,,第一句\n"
        "Dialogue: 0,0:00:01.40,0:00:02.50,Default,,0,0,0,,重叠句\n"
    )
    bad_ass_qc = clip_qc.check_ass_non_overlap(bad_ass, min_gap_sec=0.04)
    check("E6 变异: 重叠 ASS 字幕被 check_ass_non_overlap 精准拦截",
          bad_ass_qc["ok"] is False and bad_ass_qc["verdict"] == "fail",
          str(bad_ass_qc))

    # 带通 VAD 抗 80Hz 低频轰鸣测试：全程 80Hz 噪声 + 1.0..2.2s 1kHz 语音频段信号
    sr_v = 16000
    t_v = np.arange(int(sr_v * 3.0)) / float(sr_v)
    rumble = 0.25 * np.sin(2 * np.pi * 80.0 * t_v)
    speech = np.zeros_like(t_v)
    mask_sp = (t_v >= 1.0) & (t_v <= 2.2)
    speech[mask_sp] = 0.20 * np.sin(2 * np.pi * 1000.0 * t_v[mask_sp])
    vad_wav = os.path.join(td, "vad.wav")
    _write_wav(vad_wav, rumble + speech, sr=sr_v)
    sp_s, sp_e, _pauses = compose_mod._detect_speech_islands(vad_wav, 0.0, 3.0)
    check("E5: 300-3400Hz 带通 VAD 在 80Hz 强轰鸣下精准定位 1.0~2.2s 人声岛",
          0.80 <= sp_s <= 1.15 and 2.05 <= sp_e <= 2.40,
          "sp_s=%.3f sp_e=%.3f pauses=%s" % (sp_s, sp_e, _pauses))

    # 防腰斩变速护栏：5.0s 视频配 5.4s 台词，允许适度慢放视频(<=1.22x) + 微提速音频(<=1.15x)，绝不腰斩
    out_d, new_h, v_sc, a_tp = compose_mod.compute_clip_retiming(
        raw_dur=5.0, trim_head=0.18, avail_dur=4.4, target_sec=3.5, voice_dur=5.4
    )
    check("E5: compute_clip_retiming 完整保住 5.4s 台词不腰斩且速度受限于 1.22x/1.15x",
          out_d >= 5.3 and v_sc <= 1.225 and a_tp <= 1.155,
          "out=%.3f head=%.3f v_sc=%.3f a_tp=%.3f" % (out_d, new_h, v_sc, a_tp))

    # E7: DSP 环境音无 60Hz 交流嗡声 & 单声道折叠不抵消
    amb_wav = os.path.join(td, "amb.wav")
    compose_mod._synthesize_ambient_track(
        [{"out_dur": 3.0, "start": 0.0, "ambient_sound": "indoor_hum"}], amb_wav, sr=48000
    )
    with wave.open(amb_wav, "rb") as wf:
        raw_a = np.frombuffer(wf.readframes(wf.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
    st_a = raw_a.reshape(-1, 2)
    mono_sum = 0.5 * (st_a[:, 0] + st_a[:, 1])
    rms_l = float(np.sqrt(np.mean(st_a[:, 0] ** 2))) + 1e-9
    rms_m = float(np.sqrt(np.mean(mono_sum ** 2)))
    spec_a = np.abs(np.fft.rfft(mono_sum))
    freqs_a = np.fft.rfftfreq(len(mono_sum), d=1.0 / 48000.0)
    p60 = float(np.max(spec_a[(freqs_a >= 58) & (freqs_a <= 62)]))
    p200 = float(np.mean(spec_a[(freqs_a >= 150) & (freqs_a <= 300)])) + 1e-9
    check("E7: 环境音无 60Hz 交流嗡声尖峰且单声道折叠无相消",
          (rms_m / rms_l) >= 0.68 and (p60 / p200) < 8.0,
          "mono_ratio=%.3f p60/p200=%.2f" % (rms_m / rms_l, p60 / p200))

    # E7: BGM 跨和弦/情绪切换无 1.6s 静音断层
    bgm_wav = os.path.join(td, "bgm.wav")
    compose_mod._synthesize_mood_bgm(
        [{"out_dur": 5.0, "start": 0.0, "bgm_mood": "mystery_tension"}, {"out_dur": 5.0, "start": 5.0, "bgm_mood": "warm_heal"}],
        bgm_wav, sr=48000,
    )
    with wave.open(bgm_wav, "rb") as wf:
        raw_b = np.frombuffer(wf.readframes(wf.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
    st_b = raw_b.reshape(-1, 2)[:, 0]
    win_b = int(48000 * 0.5)
    mid_rms = [float(np.sqrt(np.mean(st_b[i:i + win_b] ** 2))) for i in range(win_b, len(st_b) - 2 * win_b, win_b)]
    check("E7: BGM 跨和弦与情绪切换无静音断层",
          len(mid_rms) >= 8 and min(mid_rms) > 0.004,
          "min_rms=%.5f" % (min(mid_rms) if mid_rms else 0.0))

    # E7: SFX riser_drop & cliff_sting 边缘平滑无瞬时满幅爆音
    sfx_wav = os.path.join(td, "sfx.wav")
    compose_mod._synthesize_sfx_track(
        [{"out_dur": 3.0, "start": 0.0, "sfx_cue": "riser_drop", "is_cliffhanger": True}], sfx_wav, sr=48000
    )
    with wave.open(sfx_wav, "rb") as wf:
        raw_s = np.frombuffer(wf.readframes(wf.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
    st_s = raw_s.reshape(-1, 2)[:, 0]
    max_step = float(np.max(np.abs(np.diff(st_s))))
    check("E7: SFX riser_drop/cliff_sting 采样差分无满幅爆音阶跃",
          max_step < 0.35, "max_step=%.4f" % max_step)

    # =====================================================================
    # 6. E6: Tier-1 clip_qc 正/负样本变异测试（含暗调悬疑防误杀）
    # =====================================================================
    img_good = os.path.join(td, "good_916.png")
    img_dark = os.path.join(td, "dark_suspense_916.png")
    img_black = os.path.join(td, "black_916.png")
    img_flat = os.path.join(td, "flat_916.png")
    img_wide = os.path.join(td, "wide_169.png")
    _make_textured_img(img_good, 540, 960, dark_suspense=False)
    _make_textured_img(img_dark, 540, 960, dark_suspense=True)
    Image.new("RGB", (540, 960), (2, 2, 2)).save(img_black)
    Image.new("RGB", (540, 960), (120, 120, 120)).save(img_flat)
    _make_textured_img(img_wide, 960, 540, dark_suspense=False)

    q_good = clip_qc.check_keyframe_image(img_good, expected_aspect="9:16")
    q_dark = clip_qc.check_keyframe_image(img_dark, expected_aspect="9:16")
    q_black = clip_qc.check_keyframe_image(img_black, expected_aspect="9:16")
    q_flat = clip_qc.check_keyframe_image(img_flat, expected_aspect="9:16")
    q_wide = clip_qc.check_keyframe_image(img_wide, expected_aspect="9:16")
    sc_good = clip_qc.score_keyframe_candidate(img_good, expected_aspect="9:16")
    sc_flat = clip_qc.score_keyframe_candidate(img_flat, expected_aspect="9:16")

    check("E6: clip_qc 放行正常 9:16 与暗调悬疑 9:16（不误杀悬疑夜景）",
          q_good["ok"] is True and q_dark["ok"] is True,
          "good=%s dark=%s" % (q_good, q_dark))
    check("E6 变异: clip_qc 精准拦截全黑/纯色废图/画幅错配",
          q_black["ok"] is False and q_flat["ok"] is False and q_wide["ok"] is False,
          "black=%s flat=%s wide=%s" % (q_black["reasons"], q_flat["reasons"], q_wide["reasons"]))
    check("E6: score_keyframe_candidate 返回实测区分度分数（清晰图显著高于纯色图）",
          isinstance(sc_good, int) and isinstance(sc_flat, int) and sc_good > sc_flat + 25,
          "good=%s flat=%s" % (sc_good, sc_flat))

    wav_good = os.path.join(td, "dlg_good.wav")
    wav_silent = os.path.join(td, "dlg_silent.wav")
    wav_hum = os.path.join(td, "dlg_hum60.wav")
    t_w = np.arange(16000) / 16000.0
    _write_wav(wav_good, 0.2 * np.sin(2 * np.pi * 800.0 * t_w))
    _write_wav(wav_silent, np.zeros_like(t_w))
    _write_wav(wav_hum, 0.2 * np.sin(2 * np.pi * 60.0 * t_w))
    check("E6: check_dialogue_wav 放行有效人声，拦截静音与纯 60Hz 低频噪音",
          clip_qc.check_dialogue_wav(wav_good)["ok"] is True
          and clip_qc.check_dialogue_wav(wav_silent)["ok"] is False
          and clip_qc.check_dialogue_wav(wav_hum)["ok"] is False)

    # 无 ffmpeg 环境检查视频返回诚实 not_verified（有文件且 >=4KB 时）
    fake_mp4 = os.path.join(td, "dummy.mp4")
    with open(fake_mp4, "wb") as fp:
        fp.write(b"\x00" * 8192)
    with mock.patch("shutil.which", return_value=None):
        v_nv = clip_qc.check_video_clip(fake_mp4)
        check("E6: 无 ffmpeg 时 check_video_clip 诚实标 not_verified 不冒充通过",
              v_nv["verdict"] == "not_verified", str(v_nv))


# =====================================================================
# 7. E8: Worker 后台心跳线程 + lease_epoch fencing + 选角 preserve_existing + QC #8 诚实门禁
# =====================================================================
from film.jobs.worker import Worker

hb_events = []
class _FakeQueue:
    def claim(self, now):
        return {"id": 99, "type": "auto_produce", "lease_epoch": 3, "attempts": 1}

    def heartbeat(self, jid, epoch, now):
        hb_events.append((jid, epoch))

    def complete(self, jid, epoch, cp):
        self.completed = (jid, epoch, cp)

    def fail(self, *a, **kw):
        raise AssertionError("unexpected fail")

fq = _FakeQueue()
w = Worker(fq, heartbeat_sec=1)
def _slow_handler(job):
    time.sleep(1.35)
    return {"produced_keys": ["ok.mp4"]}

w.run_once(_slow_handler, now=1000)
check("E8: Worker 长任务期间后台线程自动调用 queue.heartbeat(jid, epoch)",
      len(hb_events) >= 1 and hb_events[0] == (99, 3),
      str(hb_events))

# API 级端到端验证（独立临时 SQLite）
tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
tmp_db.close()
os.environ["DATABASE_URL"] = "sqlite:///%s" % tmp_db.name
os.environ["ADMIN_USERNAME"] = "admin"
os.environ["ADMIN_PASSWORD"] = "test-password"
try:
    from fastapi.testclient import TestClient
    from apps.api import main as api_main
    from film.jobs import db as jobs_db
    from sqlalchemy import select

    tc = TestClient(api_main.app)
    lr = tc.post("/api/auth/login", json={"username": "admin", "password": "test-password"})
    hdr = {"Authorization": "Bearer " + lr.json()["token"]}
    p_res = tc.post("/api/dramas", headers=hdr, json={
        "title": "P0工程测试剧", "genre": "悬疑", "platform": "短剧平台", "rating": "12+",
        "episodes": 1, "minutes": 2, "logline": "P0工程测试用短剧梗概，不少于十字",
    }).json()
    pid = p_res["id"]

    # 1) 断点续跑保声线 (preserve_existing=True)
    with api_main.Session() as s:
        s.add(jobs_db.Character(project_id=pid, name="林小满", voice_key="longanlingxin", status="已定妆", source_meta={}))
        s.add(jobs_db.Character(project_id=pid, name="新角色乙", voice_key="v1", status="草稿", source_meta={}))
        s.commit()
    cast_res = tc.post("/api/dramas/%d/characters/auto-cast-voices" % pid, headers=hdr, json={"preserve_existing": True}).json()
    by_n = {x["name"]: x for x in cast_res.get("cast", [])}
    check("E8: auto-cast-voices(preserve_existing=True) 保留既有声线并仅分配新角色",
          by_n.get("林小满", {}).get("voice_key") == "longanlingxin"
          and by_n.get("林小满", {}).get("preserved") is True
          and by_n.get("新角色乙", {}).get("voice_key") not in ("", "v1", "longanlingxin"),
          str(cast_res))

    # 2) lease_epoch fencing 拒绝过时 worker 写回
    with api_main.Session() as s:
        jrow = jobs_db.Job(
            type="auto_produce", project_id=str(pid), episode_id=1,
            idempotency_key="fencing-test-%d" % pid, status="running", lease_epoch=2,
        )
        s.add(jrow)
        s.commit()
        jid_f = jrow.id
    fenced = False
    try:
        api_main._update_auto_produce_job(jid_f, lease_epoch=1, step="video", message="stale worker")
    except jobs_db.QueueError:
        fenced = True
    check("E8: _update_auto_produce_job 拦截过期 lease_epoch 防脑裂双写", fenced)

    # 3) QC 报告第 8 项在无实测 MP4 时诚实标 not_verified（绝不硬编码 pass）
    qc_empty = tc.get("/api/dramas/%d/qc-report" % pid, headers=hdr).json()
    item8 = next((x for x in qc_empty.get("items", []) if "字幕防重叠" in x.get("item", "")), {})
    check("E6: qc-report 第 8 项无成片时诚实标 not_verified（绝不假通过）",
          item8.get("verdict") == "not_verified", str(item8))

    # 4) 抽卡候选无伪造随机分数（Mock 模式下 score=None）
    tc.post("/api/dramas/%d/run" % pid, headers=hdr)
    shots_l = tc.get("/api/dramas/%d/shots" % pid, headers=hdr).json()
    if shots_l:
        sh0 = shots_l[0]["id"]
        tc.post("/api/shots/%d/candidates" % sh0, headers=hdr)
        cands = tc.get("/api/shots/%d/candidates" % sh0, headers=hdr).json()
        check("E6: Mock 抽卡候选 score=None（绝不伪造 randint 假分数）",
              len(cands) == 4 and all(c.get("score") is None for c in cands), str(cands))
    else:
        check("E6: Mock 抽卡候选（前置镜表非空）", False, "empty shots")
finally:
    try:
        os.unlink(tmp_db.name)
    except OSError:
        pass

total = _total[0]
passed = total - len(_failed)
print(json.dumps({"module": "engineering-p0-audit", "total": total, "pass": passed, "fail": len(_failed)}, ensure_ascii=False))
if _failed:
    for f in _failed:
        print("  - %s" % f, file=sys.stderr)
    sys.exit(1)
print("PASS", total)
sys.exit(0)
