#!/usr/bin/env python3
"""V2.0 Phase P0 架构重构机器验证（0 费用离线正/负变异测试）。

覆盖五大支柱：
1. 商业审美宪章（film/aesthetic.py）：治愈/童趣 3D 自动激活 pixar_cute_3d、净化缺牙/眉疤/深皱纹丑化词、萌童/成年差异化定妆编译；
2. 核心生物/道具资产库（film/props.py）：自动提取 PROP_01（七八斤金红大鲤鱼）、跨镜匹配、强动势检测与首尾双关键帧尾帧编译；
3. 字级 ASR 强制对齐与 CER 门禁（film/audio_align.py）：字级时间戳精确切句、串词/漏字/静音乱语拦截；
4. A1 颜值门禁 + P1 资产门禁（film/qc/vlm_judge.py）：score < 78 自动拦截并返工；
5. API 端点集成：POST /props/anchors + POST /auto-produce {pause_after_assets: true} 前置资产审定卡点。
"""
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main():
    from film import aesthetic, audio_align, props
    from film.qc import release_gate, vlm_judge
    from film.timeline import compose

    failed = []
    total = [0]

    def check(name, cond, detail=""):
        total[0] += 1
        if not cond:
            failed.append("%s%s" % (name, (" -> " + str(detail)) if detail else ""))

    # 1) 商业审美宪章 + 丑化词净化
    ps_cute = aesthetic.resolve_aesthetic_preset(style_key="guoman_3d", genre="治愈/成长", title="柳树下的大鱼")
    ps_susp = aesthetic.resolve_aesthetic_preset(style_key="guoman_3d", genre="都市悬疑", title="回声")
    check("治愈童趣 3D 自动激活 pixar_cute_3d 萌系宪章", ps_cute["key"] == "pixar_cute_3d", str(ps_cute["key"]))
    check("都市悬疑 3D 激活 guoman_handsome_3d 高颜值宪章", ps_susp["key"] == "guoman_handsome_3d", str(ps_susp["key"]))

    dirty_boy = "八岁男孩，圆脸晒成小麦色，板寸头额前一撮翘毛，左眉尾一道浅白旧疤，门牙缺一颗"
    clean_boy = aesthetic.sanitize_character_appeal(dirty_boy, preset_key="pixar_cute_3d")
    check("萌系宪章自动剔除旧疤与缺门牙丑化特征",
          ("旧疤" not in clean_boy) and ("门牙缺" not in clean_boy) and ("整齐小白牙" in clean_boy),
          clean_boy)

    boy_p = aesthetic.build_portrait_appeal_prompt(
        "林小天",
        {"visual": {"appearance": dirty_boy, "costume": "洗到发白的蓝色T恤"}, "persona": {"archetype": "八岁顽童"}},
        preset=ps_cute,
    )
    check("萌童定妆提示词注入 3.2 头身大眼萌感且无旧疤/缺牙",
          ("3.2头身" in boy_p) and ("旧疤" not in boy_p) and ("干净明亮" in boy_p),
          boy_p[:160])

    # 回归：29岁男性/18岁少女等两位数成年年龄绝不得被 "9岁"/"8岁" 子串误判为萌童比例
    check("成年角色 29岁男性 不被误判为儿童",
          aesthetic.is_child_character("陆砚舟", "29岁男性，国字脸浓眉压眼，油亮背头", "暴躁豪门继承人") is False)
    check("成年角色 28岁女性 不被误判为儿童",
          aesthetic.is_child_character("沈清瓷", "28岁女性，高马尾泪痣", "顶级女鉴宝师") is False)
    check("真实儿童 8岁男孩 / 八岁萌娃 准确判定为儿童",
          aesthetic.is_child_character("林小天", "8岁男孩，圆脸大眼睛", "八岁萌娃") is True)
    adult_p = aesthetic.build_portrait_appeal_prompt(
        "陆砚舟",
        {"visual": {"appearance": "29岁男性，浓眉压眼背头", "costume": "炭灰色三件套西装"}, "persona": {"archetype": "豪门少爷"}},
        preset=ps_susp,
    )
    check("29岁成年男性定妆提示词走成年国漫人物造型而非少年/萌童比例",
          ("萌童比例" not in adult_p) and ("高颜值立体国漫电影人物造型" in adult_p),
          adult_p[:160])

    # 2) 核心生物/道具资产库 PROP_01 + 强动势尾帧编译
    ex_props = props.extract_hero_props(
        title="柳树下的大鱼",
        logline="八岁男童在河边钓起七八斤金红大鲤鱼并放生",
    )
    check("自动提取 PROP_01 核心活体生物「七八斤金红大鲤鱼」",
          len(ex_props) == 1 and ex_props[0]["prop_id"] == "PROP_01" and ex_props[0]["category"] == "living_creature",
          str(ex_props))
    matched = props.match_shot_props("林小天吃力拽住弯成弓形的竹竿，水面炸出巨型大鲤鱼", ex_props)
    check("镜头提示词准确命中 PROP_01 资产并判定为强动势动作镜",
          len(matched) == 1 and props.is_kinetic_action_shot("水面炸出巨型大鲤鱼", matched_props=matched),
          str(matched))
    lf_p = props.compile_kinetic_end_frame_prompt("【多图参考强锁定：xxx】河岸上大鲤鱼破水跃出", matched_props=matched)
    check("强动势尾帧提示词含活蹦乱跳S形弓身水花且无残留锁定头",
          ("【多图参考强锁定" not in lf_p) and ("水花" in lf_p) and ("严禁僵直平躺像死鱼" in lf_p),
          lf_p[:160])

    # 3) 字级 ASR 对齐与 CER 计算（纯离线确定性校验）
    cer_good = audio_align.compute_cer("钓不着我就吹吹风呗！", "钓不着我就吹吹风呗")
    cer_leak = audio_align.compute_cer("行，叔等着看你空军——", "行叔等着看你空军小天竹竿竹空杆")
    check("CER 精确匹配返回 0.0 / 召回 1.0", cer_good["cer"] == 0.0 and cer_good["recall"] == 1.0, str(cer_good))
    check("CER 精准抓出 Wan 3.0 尾部串词多念 7 字", cer_leak["extra_chars"] >= 6 and cer_leak["cer"] > 0.5, str(cer_leak))
    check("audio_align 导入期自动注入 HF_ENDPOINT 镜像（防 huggingface_hub 冻结不可达端点）",
          bool(os.environ.get("HF_ENDPOINT")), str(os.environ.get("HF_ENDPOINT")))
    # 回归：_load_audio_16k_float32 将 48kHz WAV 无损重采样为 16kHz float32 ndarray（绕过 PyAV metadata_errors 坑）
    import wave as _w_test
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as _tfw:
        _w_path = _tfw.name
    try:
        with _w_test.open(_w_path, "wb") as _wf:
            _wf.setnchannels(1)
            _wf.setsampwidth(2)
            _wf.setframerate(48000)
            _wf.writeframes((np.zeros(4800, dtype="<i2")).tobytes())
        _arr16 = audio_align._load_audio_16k_float32(_w_path)
        check("_load_audio_16k_float32 将 48kHz WAV 转为 16kHz float32 数组绕过 PyAV",
              isinstance(_arr16, np.ndarray) and _arr16.dtype == np.float32 and len(_arr16) == 1600,
              str((type(_arr16), getattr(_arr16, "dtype", None), len(_arr16) if hasattr(_arr16, "__len__") else None)))
    finally:
        try:
            os.unlink(_w_path)
        except OSError:
            pass

    asr_words = [
        {"start": 0.62, "end": 0.90, "word": "救命"},
        {"start": 0.90, "end": 1.12, "word": "啊"},
        {"start": 1.45, "end": 1.75, "word": "水里"},
        {"start": 1.75, "end": 1.92, "word": "有"},
        {"start": 1.92, "end": 2.35, "word": "怪兽"},
    ]
    mapped = audio_align.map_clauses_to_asr_words(["救命啊！", "水里有怪兽！！"], asr_words, 0.05, 3.5)
    check("字级 ASR 时间轴精确对齐真实开口 0.62s（绝不被 0.1s 水花提前触发）且零重叠",
          len(mapped) == 2 and abs(mapped[0][0] - 0.62) < 0.05 and mapped[1][0] >= mapped[0][1] + 0.04,
          str(mapped))

    with tempfile.TemporaryDirectory(prefix="aado_v2_p0_") as td:
        ass_p = os.path.join(td, "asr_test.ass")
        ass_txt = compose._write_clip_ass(ass_p, "救命啊！水里有怪兽！！", 0.05, 3.5, 720, 1280, asr_words=asr_words)
        check("compose._write_clip_ass 支持 asr_words 并生成 0:00:00.62 精准起点",
              "0:00:00.62" in ass_txt and "水里有怪兽" in ass_txt, ass_txt[-260:])

        # 4) A1 颜值门禁（score=68 低于 78 强制判 fail）+ P1 资产门禁
        img_p = os.path.join(td, "char.png")
        Image.fromarray(np.full((320, 200, 3), 180, dtype=np.uint8)).save(img_p)

        class _FakeResp:
            def __init__(self, d):
                self.status_code = 200
                self._d = d
                self.text = json.dumps(d)

            def json(self):
                return self._d

        fake_cfg = {"api_url": "https://api.example.com/v1", "api_key": "sk-test", "model": "qwen4-max"}
        with mock.patch("httpx.post", return_value=_FakeResp({
            "choices": [{"message": {"content": json.dumps({
                "verdict": "pass", "score": 68, "defects": [], "reasons": ["略显粗糙"], "rewrite_hint": "增加皮克斯大眼萌感"
            }, ensure_ascii=False)}}]
        })):
            a1 = vlm_judge.judge_character_appeal(img_p, {"name": "林小天", "expect": "八岁可爱男孩"}, text_cfg=fake_cfg)
            check("A1 颜值门禁强制拦截低于 78 分的定妆照", a1["verdict"] == "fail" and a1["score"] == 68, str(a1))

        with mock.patch("httpx.post", return_value=_FakeResp({
            "choices": [{"message": {"content": json.dumps({
                "verdict": "fail", "score": 40, "defects": ["P1_DEAD_OR_DULL"],
                "reasons": ["鱼呈灰白死鱼态"], "rewrite_hint": "改为金红鲜活大鲤鱼带水光"
            }, ensure_ascii=False)}}]
        })):
            p1 = vlm_judge.judge_prop_anchor(img_p, ex_props[0], text_cfg=fake_cfg)
            check("P1 核心资产门禁精准拦截灰白死鱼设定图", p1["verdict"] == "fail" and "P1_DEAD_OR_DULL" in p1["defects"], str(p1))

        # 5) R5 ASR 门禁在无 faster-whisper 环境诚实标 not_verified
        if not audio_align.is_asr_available():
            r5_nv = release_gate.check_asr_speech_fidelity([{"shot_no": 1, "dialogue": "测试", "video_path": img_p}])
            check("R5 在无 faster-whisper 本地环境诚实返回 not_verified", r5_nv["verdict"] == "not_verified", str(r5_nv))

        # 6) API 端点测试：POST /props/anchors + POST /auto-produce {pause_after_assets: true}
        tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp_db.close()
        os.environ["DATABASE_URL"] = "sqlite:///%s" % tmp_db.name
        os.environ["ADMIN_USERNAME"] = "admin"
        os.environ["ADMIN_PASSWORD"] = "test-password"
        os.environ["AADO_USE_WORKER_QUEUE"] = "0"
        try:
            from fastapi.testclient import TestClient
            from apps.api import main as api_main
            tc = TestClient(api_main.app)
            lr = tc.post("/api/auth/login", json={"username": "admin", "password": "test-password"})
            hdr = {"Authorization": "Bearer " + lr.json()["token"]}
            pid = tc.post("/api/dramas", headers=hdr, json={
                "title": "柳树下的大鱼V2测试",
                "logline": "七月午后八岁男童在宽阔大河边钓起七八斤金红大鲤鱼后放生",
                "platform": "红果漫剧", "rating": "全龄", "genre": "治愈/成长", "episodes": 1, "minutes": 1,
            }).json()["id"]
            pr_r = tc.post("/api/dramas/%d/props/anchors" % pid, headers=hdr, json={})
            check("API POST /props/anchors 自动提取并生成 PROP_01 大鲤鱼资产",
                  pr_r.status_code == 200 and pr_r.json()["generated"] == 1
                  and pr_r.json()["props"][0]["prop_id"] == "PROP_01",
                  str(pr_r.json()))
            ap_r = tc.post("/api/dramas/%d/episodes/1/auto-produce" % pid, headers=hdr, json={"pause_after_assets": True})
            check("API POST /auto-produce 支持 pause_after_assets=True 前置资产审定卡点",
                  ap_r.status_code == 200 and ap_r.json().get("job_id") is not None,
                  str(ap_r.json()))

            # 7) GET /api/formats 暴露 5 套商业创作母版 + POST /api/dramas 立项持久化双轴解耦配置
            fmts = tc.get("/api/formats", headers=hdr).json()
            check("API GET /api/formats 返回 5 套商业创作母版与双轴审美/节奏预设",
                  len(fmts.get("production_recipes") or []) >= 5 and len(fmts.get("aesthetic_presets") or []) >= 4
                  and len(fmts.get("narrative_pacings") or []) >= 3,
                  str(list(fmts.keys())))
            p_rec = tc.post("/api/dramas", headers=hdr, json={
                "title": "红果悬疑双轴解耦测试",
                "logline": "高颜值女主三秒反转揭穿假富豪身份",
                "platform": "红果漫剧", "rating": "12+", "genre": "都市悬疑", "episodes": 1, "minutes": 1,
                "source_meta": {
                    "production_recipe": "hongguo_suspense_twist",
                    "aesthetic_preset": "anime_cinematic_2d",
                    "narrative_pacing": "fast_hook",
                    "audio_mode": "tts_r2v",
                },
            }).json()
            sm_r = p_rec.get("source_meta") or {}
            check("立项支持选红果强反转母版并独立覆盖为日漫2D皮肤（双轴解耦）",
                  sm_r.get("production_recipe") == "hongguo_suspense_twist"
                  and sm_r.get("aesthetic_preset") == "anime_cinematic_2d"
                  and sm_r.get("narrative_pacing") == "fast_hook"
                  and sm_r.get("audio_mode") == "tts_r2v",
                  str(sm_r))
        finally:
            try:
                os.unlink(tmp_db.name)
            except OSError:
                pass

    # 8) 黄金三模型即插即用路由（Kling 3.0 + Seedance 2.5 + Wan 3.0，不含 Vidu）
    from film.suppliers import adapters as sup_adapters, route as sup_route
    profs_3 = {
        1: {"id": 1, "name": "百炼·Wan3.0", "enabled": True, "vendor": "dashscope",
            "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "api_key": "sk-w",
            "models": {"video": "wan3.0-video"}},
        2: {"id": 2, "name": "可灵·Kling3.0", "enabled": True, "vendor": "kling",
            "base_url": "https://api-beijing.klingai.com/v1", "api_key": "ak:sk",
            "models": {"video": "kling-v3"}},
        3: {"id": 3, "name": "方舟·Seedance2.5", "enabled": True, "vendor": "volcengine",
            "base_url": "https://ark.cn-beijing.volces.com/api/v3", "api_key": "sk-s",
            "models": {"video": "doubao-seedance-2-5-260628"}},
    }
    def_wan = {"model": "wan3.0-video", "api_url": "https://dashscope.aliyuncs.com/api/v1", "api_key": "sk-w"}
    r_act = sup_route.resolve_video_route({"shot_no": 5, "size": "MCU", "prompt": "金红大鲤鱼破水跃出甩尾炸起水花", "continuity": {"is_kinetic": True}}, def_wan, {}, profs_3)
    r_mul = sup_route.resolve_video_route({"shot_no": 6, "size": "MS", "characters": ["林小天", "张叔"], "prompt": "两人河边对话", "continuity": {"matched_props": ["PROP_01"]}}, def_wan, {}, profs_3)
    r_dlg = sup_route.resolve_video_route({"shot_no": 3, "size": "CU", "characters": ["林小天"], "dialogue": "钓不着我就吹吹风呗！", "prompt": "小男孩微笑眨眼"}, def_wan, {}, profs_3)
    r_std = sup_route.resolve_video_route({"shot_no": 10, "size": "WS", "characters": [], "prompt": "阳光洒在宽阔河面与老柳树"}, def_wan, {}, profs_3)
    check("三模型路由: 强动势物理镜自动派发 Kling 3.0", r_act["vendor"] == "kling" and r_act["tier"] == "action", str(r_act))
    check("三模型路由: 多主体+道具锁镜自动派发 Seedance 2.5", r_mul["vendor"] == "seedance" and r_mul["tier"] == "multi_character", str(r_mul))
    check("三模型路由: 近景特写对白镜自动派发 Seedance 2.5（替代 Vidu）", r_dlg["vendor"] == "seedance" and r_dlg["tier"] == "dialogue_closeup", str(r_dlg))
    check("三模型路由: 大场景常规镜自动派发 Wan 3.0", r_std["vendor"] == "wan3" and r_std["tier"] == "standard", str(r_std))

    # 9) Kling 3.0 / Seedance 2.5 适配器：首尾帧 + 负向词 + tts_r2v 跨模型防串音静音护栏
    class _MockHttp:
        def __init__(self, body):
            self.status_code = 200
            self._b = body
            self.text = json.dumps(body)

        def json(self):
            return self._b

    with mock.patch("httpx.post", return_value=_MockHttp({"data": {"id": "k4-omni-9"}})) as mk_k4:
        k4 = sup_adapters.KlingVideoProvider("ak:sk", "https://api-beijing.klingai.com/v1", "kling-4.0")
        k4_res = k4.submit({
            "prompt": "金红大鲤鱼破水跃出甩尾", "negative_prompt": "字幕,乱码",
            "reference_images": ["https://a/1.png", "https://a/prop.png"], "last_frame_url": "https://a/2.png",
            "duration": 6, "aspect_ratio": "9:16", "resolution": "1080p",
            "audio_mode": "tts_r2v", "audio_url": "https://a/tts.mp3",
        })
        k4_url = mk_k4.call_args[0][0]
        k4_sent = mk_k4.call_args[1]["json"]
        k4_types = [c.get("type") for c in (k4_sent.get("contents") or [])]
        check("Kling 4.0 多参考图自动走 /omni-video/kling-4.0 协议(含首帧+refer_image+尾帧+去水印+tts_r2v静音)",
              k4_url == "https://api-beijing.klingai.com/omni-video/kling-4.0"
              and k4_types == ["first_frame", "refer_image", "last_frame", "prompt"]
              and (k4_sent.get("options") or {}).get("watermark_info", {}).get("enabled") is False
              and k4_res.get("task_id") == "v4:k4-omni-9"
              and k4_res.get("native_audio") is False,
              str((k4_url, k4_types, k4_res)))

    with mock.patch("httpx.get", return_value=_MockHttp({
        "data": [{"id": "k4-omni-9", "status": "succeeded",
                  "outputs": [{"type": "video", "id": "vid-1", "url": "https://kling.cdn/v4.mp4", "duration": "4.041"}],
                  "usage": {"output_duration": "4"}}]
    })) as mk_k4q:
        k4_q = k4.query("v4:k4-omni-9")
        check("Kling 4.0 轮询正确解析 outputs[0].url 与 usage.output_duration",
              k4_q.get("status") == "done" and k4_q.get("url") == "https://kling.cdn/v4.mp4"
              and float((k4_q.get("usage") or {}).get("video_duration") or 0) == 4.0,
              str(k4_q))
        check("Kling 4.0 轮询走 /tasks?task_ids= 并解析列表响应提取 video_url",
              mk_k4q.call_args[0][0] == "https://api-beijing.klingai.com/tasks?task_ids=k4-omni-9"
              and k4_q["status"] == "done" and k4_q["url"] == "https://kling.cdn/v4.mp4",
              str((mk_k4q.call_args[0][0], k4_q)))

    with mock.patch("httpx.post", return_value=_MockHttp({"data": {"task_id": "kl-1"}})) as mk_kl:
        kl = sup_adapters.KlingVideoProvider("ak:sk", "https://api-beijing.klingai.com", "kling-v3")
        kl_res = kl.submit({
            "prompt": "大鲤鱼跃水", "negative_prompt": "字幕,乱码",
            "reference_images": ["https://a/1.png"], "last_frame_url": "https://a/2.png",
            "audio_mode": "tts_r2v", "audio_url": "https://a/tts.mp3",
        })
        kl_sent = mk_kl.call_args[1]["json"]
        check("Kling 3.0 向下兼容 v1 协议(image_tail + negative_prompt + tts_r2v 静音)",
              mk_kl.call_args[0][0] == "https://api-beijing.klingai.com/v1/videos/image2video"
              and kl_sent.get("image_tail") == "https://a/2.png"
              and kl_sent.get("sound") == "off"
              and kl_res.get("native_audio") is False,
              str((mk_kl.call_args[0][0], kl_sent, kl_res)))

    with mock.patch("httpx.post", return_value=_MockHttp({"data": {"id": "k4-t2v-1"}})) as mk_k4t:
        k4_t = k4.submit({"prompt": "夕阳下的宽阔河面与垂柳", "duration": 5, "aspect_ratio": "9:16", "audio": False})
        k4t_url = mk_k4t.call_args[0][0]
        k4t_sent = mk_k4t.call_args[1]["json"]
        check("Kling 4.0 文生视频走 /text-to-video/kling-4.0 并传顶层 prompt（非 contents）",
              k4t_url == "https://api-beijing.klingai.com/text-to-video/kling-4.0"
              and k4t_sent.get("prompt") == "夕阳下的宽阔河面与垂柳"
              and "contents" not in k4t_sent
              and k4_t.get("task_id") == "v4:k4-t2v-1",
              str((k4t_url, k4t_sent)))

    with mock.patch("httpx.post", return_value=_MockHttp({"id": "sd-1"})) as mk_sd:
        sd = sup_adapters.VolcengineSeedanceProvider("sk-s", "https://ark.cn-beijing.volces.com/api/v3", "doubao-seedance-2-5-260628")
        sd_res = sd.submit({
            "prompt": "林小天抱起金红大鲤鱼微笑",
            "reference_images": ["https://a/1.png", "https://a/char.png", "https://a/prop.png"],
            "last_frame_url": "https://a/end.png",
            "audio_mode": "tts_r2v", "audio_url": "https://a/tts.mp3",
        })
        sd_sent = mk_sd.call_args[1]["json"]
        roles = [c.get("role") for c in (sd_sent.get("content") or []) if c.get("type") == "image_url"]
        check("Seedance 2.5 多图 r2v 严禁混传 first/last_frame（全为 reference_image + 去水印 + 720p + tts_r2v 静音）",
              roles == ["reference_image", "reference_image", "reference_image"]
              and sd_sent.get("watermark") is False
              and sd_sent.get("resolution") == "720p"
              and sd_sent.get("generate_audio") is False
              and sd_res.get("native_audio") is False,
              str((roles, sd_sent, sd_res)))

    with mock.patch("httpx.post", return_value=_MockHttp({"id": "sd-flf"})) as mk_sd2:
        sd.submit({
            "prompt": "大鲤鱼从水面跃出",
            "reference_images": ["https://a/1.png"],
            "last_frame_url": "https://a/end.png",
            "ratio": "16:9",
            "aspect_ratio": "16:9",
            "audio": False,
        })
        sd2_sent = mk_sd2.call_args[1]["json"]
        roles2 = [c.get("role") for c in (sd2_sent.get("content") or []) if c.get("type") == "image_url"]
        check("Seedance 2.5 单图+尾帧走原生 flf2v 且不传 ratio 防 400 TaskTypeConstraint",
              roles2 == ["first_frame", "last_frame"] and ("ratio" not in sd2_sent), str((roles2, sd2_sent)))

    # 10) 2.39:1 宽银幕项目：生图/视频画幅口径统一为 16:9（合成再居中裁切 1280x536），防 Tier-1 画幅门禁误杀与 Kling 4.0 21:9 报错
    class _FakeScopeProj:
        episode_seconds = 60
        delivery_spec = {"master": "2.39:1"}
    import apps.api.main as _api_m
    sp_scope = _api_m._project_aspect_spec(_FakeScopeProj())
    check("2.39:1 项目 img_aspect/vid_ratio 与 1920*1080 一致(16:9)，成片升级为全高清 1920x804",
          sp_scope["img_size"] == "1920*1080" and sp_scope["img_aspect"] == "16:9"
          and sp_scope["vid_ratio"] == "16:9"
          and sp_scope["target_w"] == 1920 and sp_scope["target_h"] == 804,
          str(sp_scope))
    with mock.patch("httpx.post", return_value=_MockHttp({"data": {"id": "k4-ar-1"}})) as mk_k4ar:
        k4.submit({"prompt": "大鲤鱼破水", "reference_images": ["https://a/1.png"], "aspect_ratio": "21:9"})
        ar_sent = (mk_k4ar.call_args[1]["json"].get("settings") or {}).get("aspect_ratio")
        check("Kling 4.0 非标准 21:9 自动归一化为 adaptive 防 400", ar_sent == "adaptive", str(ar_sent))

    class _MockHttp429Bal:
        status_code = 429
        headers = {}
        text = '{"code":1102,"message":"Account balance not enough"}'
        def json(self):
            return json.loads(self.text)
    with mock.patch("httpx.post", return_value=_MockHttp429Bal()):
        bal_caught = None
        try:
            k4.submit({"prompt": "test", "reference_images": ["https://a/1.png"]})
        except sup_adapters.ProviderError as _pe:
            bal_caught = _pe
        check("Kling 4.0 HTTP 429 code=1102(余额不足) 立即转非重试 402 触发自动降级，绝不死循环限流冷却",
              bal_caught is not None and bal_caught.retryable is False and bal_caught.status_code == 402 and "402" in str(bal_caught),
              str(bal_caught))

    # 11) V2.1 工程加固 5 项验收（R2 防静音对白路由 / Whisper 尾段幻觉过滤 / M1 字幕尾段驻留 / fast_hook 节奏与 ECU 插入镜 / 场景 QC 重算端点）
    r_r2_dlg = sup_route.resolve_video_route({
        "shot_no": 5, "size": "MCU", "characters": ["林小天"],
        "dialogue": "救命啊！水里有怪兽！",
        "prompt": "林小天急得大喊猛拉竹竿", "audio_mode": "tts_r2v",
        "continuity": {"is_kinetic": True},
    }, def_wan, {}, profs_3)
    check("V2.1 R2耦合护栏: tts_r2v 近景对白动作镜不再派给静音 Kling 4.0，避免 R2 音画解耦",
          r_r2_dlg["tier"] != "action" and r_r2_dlg["vendor"] != "kling", str(r_r2_dlg))

    r_r2_ecu = sup_route.resolve_video_route({
        "shot_no": 6, "size": "ECU", "characters": [], "dialogue": "",
        "prompt": "金红大鲤鱼破水跃出甩尾炸起水花", "audio_mode": "tts_r2v",
        "continuity": {"is_kinetic": True},
    }, def_wan, {}, profs_3)
    check("V2.1 R2耦合护栏: 纯静音物理/ECU 道具爆发镜专派 Kling 4.0",
          r_r2_ecu["tier"] == "action" and r_r2_ecu["vendor"] == "kling", str(r_r2_ecu))

    w_hal = [
        {"start": 0.1, "end": 0.4, "word": "真品"},
        {"start": 0.4, "end": 0.8, "word": "在我手里"},
        {"start": 2.1, "end": 2.8, "word": "字幕製作曲"},
    ]
    w_clean, t_clean = audio_align.strip_whisper_hallucinations(w_hal, "真品在我手里，字幕製作曲", "真品在我手里")
    check("V2.1 R5 幻觉过滤: 自动剥离尾段「字幕製作曲」并同步裁掉污染时间戳的词",
          "字幕" not in t_clean and len(w_clean) == 2 and w_clean[-1]["end"] == 0.8, str((t_clean, w_clean)))
    _, t_keep = audio_align.strip_whisper_hallucinations(w_hal, "这行字幕写错了", "这行字幕写错了")
    check("V2.1 R5 幻觉过滤: 剧本台词真含「字幕」时绝不误删", "字幕" in t_keep, t_keep)

    tail_map = audio_align.map_clauses_to_asr_words(
        ["真正的传家宝，从来都在我手里。"],
        [{"start": 0.10, "end": 1.40, "word": "真正的传家宝"}, {"start": 1.45, "end": 2.60, "word": "从来都在我手里"}],
        fallback_start=0.10, fallback_end=3.45,
    )
    check("V2.1 M1 尾段驻留: ASR 尾词早落(2.60s)时字幕仍覆盖至语音尾端(>=3.45s)不提前消失",
          len(tail_map) == 1 and tail_map[0][1] >= 3.45, str(tail_map))

    from film import director_storyboard as dir_sb
    sb_scenes = [
        {"number": 1, "location_id": "LOC_01", "location": "拍卖大厅", "event": "摔假玉挑衅",
         "dialogue_turns": [{"speaker": "顾辰", "line": "拿假货糊弄我？"}, {"speaker": "沈清瓷", "line": "你砸的才是真货！"}]},
        {"number": 2, "location_id": "LOC_01", "location": "拍卖大厅", "event": "紫光照防伪码反转",
         "dialogue_turns": [{"speaker": "沈清瓷", "line": "看清楚上面的激光码！"}, {"speaker": "顾辰", "line": "不可能！"}]},
    ]
    fh_shots, _ = dir_sb.generate_continuous_storyboard(
        sb_scenes, {"style_key": "guoman_3d"}, ["沈清瓷", "顾辰"], {},
        [{"location_id": "LOC_01", "name": "拍卖大厅"}],
        text_adapter=None, aspect="9:16",
        narrative_pacing="fast_hook",
        props=[{"prop_id": "PROP_01", "name": "翡翠龙纹玉佩", "visual_anchor": "通透翠绿盘龙古玉", "kinetic_cue": "紫光扫过玉佩显现激光防伪码"}],
    )
    ecu_inserts = [s for s in fh_shots if s.get("size") == "ECU" and not (s.get("dialogue") or "").strip()]
    dlg_durs_fh = [float((s.get("continuity") or {}).get("duration_target_ms") or 0) for s in fh_shots if (s.get("dialogue") or "").strip()]
    check("V2.1 红果 fast_hook 导演分镜: 自动插满 >=3 个 2s 静音 ECU 道具极特写且对白镜目标时长 <=3600ms",
          len(ecu_inserts) >= 3 and all(d <= 3600 for d in dlg_durs_fh) and all(s["characters"] == [] for s in ecu_inserts),
          str({"ecu": len(ecu_inserts), "max_dlg_ms": max(dlg_durs_fh or [0])}))

    # 12) V2.2 第一性原理 5 项根因回归测试（母系角色音色防男声 / 双人说话 OTS 单口型锁 / 字幕跨镜不越界 / 抖音竖屏 1080x1920）
    from film import acting as acting_mod
    mom_v = acting_mod.pick_distinct_voice({
        "name": "林秀兰", "archetype": "护犊辣妈/隐藏硬骨头",
        "appearance": "32岁，瘦削瓜子脸颧骨微高，马尾扎得利落露出额头碎发",
    }, used_voices=["longjielidou", "longanlufeng"])
    check("V2.2 角色性别音色零错配: 护犊辣妈「林秀兰」必配女声（绝不再配东北大叔 longlaotie）",
          mom_v in ("longxiaochun", "longanlingxin"), mom_v)

    vp_ots = acting_mod.compile_performance_video_prompt(
        "河岸老柳树下两人对峙", dialogue="这鱼是我钓的！", speaker="林小天",
        characters=["林小天", "赵德贵"], audio_driven=True,
    )
    check("V2.2 防双人张错嘴: 视频提示词锁定仅说话人开口、其余对手严禁张嘴抢口型",
          ("仅林小天面向镜头" in vp_ots) and ("绝不张嘴抢口型" in vp_ots), vp_ots)

    ov_map = audio_align.map_clauses_to_asr_words(
        ["赵德贵你敢碰我儿子试试！"],
        [{"start": 1.20, "end": 3.85, "word": "碰我儿子试试"}],
        fallback_start=0.10, fallback_end=3.80, max_end=3.87,
    )
    check("V2.2 字幕硬边界+漏字防迟到: 严禁超出 max_end 捅穿下一镜且漏听前字时首句不被拖迟",
          len(ov_map) == 1 and ov_map[0][1] <= 3.87 and ov_map[0][0] <= 0.30, str(ov_map))

    class _FakeVertProj:
        episode_seconds = 60
        delivery_spec = {"master": "9:16"}
    sp_vert = _api_m._project_aspect_spec(_FakeVertProj())
    check("V2.2 全高清 1080P 母版: 竖屏 9:16 成片目标升级为 1080x1920（非 720x1280）",
          sp_vert["target_w"] == 1080 and sp_vert["target_h"] == 1920, str(sp_vert))

    print(json.dumps({"module": "v2-p0-top-tier-refactor", "total": total[0], "pass": total[0] - len(failed), "fail": len(failed)}, ensure_ascii=False))
    if failed:
        for f in failed:
            print("  - %s" % f, file=sys.stderr)
        sys.exit(1)
    print("PASS", total[0])


if __name__ == "__main__":
    main()
