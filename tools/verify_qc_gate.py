#!/usr/bin/env python3
"""独立复测：程序化连续性与成本止血总门禁（film/preflight_qc.py）+ 变异负样本测试。

验证 Q1–Q6 每条规则既对合规黄金样本 100% 放行，又对对应违例变异样本 100% 精准拦截（证明非恒真）。
"""
import copy
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from film import preflight_qc  # noqa: E402


def _golden_fixture():
    project_meta = {
        "visual_constitution": {
            "style_key": "guoman_3d",
            "style_immutable": True,
            "anti_celebrity": True,
        }
    }
    characters = [
        {
            "name": "哈利·波特",
            "voice_key": "longshuo",
            "portrait_url": "/media/portrait/aa/harry_clean.png",
            "bible": {
                "visual": {
                    "appearance": "11岁清瘦黑发东亚少年，戴细黑圆框眼镜，额头细微闪电疤",
                    "costume": "洗旧深灰连帽卫衣配深蓝牛仔裤",
                }
            },
        },
        {
            "name": "弗农·德思礼",
            "voice_key": "longcheng",
            "portrait_url": "/media/portrait/bb/vernon_clean.png",
            "bible": {
                "visual": {
                    "appearance": "微胖浓眉暴躁中年男子，短平头，神情严厉",
                    "costume": "深灰条纹西装配暗红领带",
                }
            },
        },
    ]
    script_meta = {"real_llm": True}
    shots = [
        {
            "id": 1, "shot_no": 1, "scene_no": 1, "size": "MS", "angle": "eye_level", "move": "推",
            "dialogue": "楼梯间收件？什么低级电信诈骗！",
            "characters": ["弗农·德思礼", "哈利·波特"],
            "image_key": "/media/image/11/shot1.png",
            "prompt": "高精 3D 国漫电影 CG 渲染，原创虚构东亚角色建模。女贞路现代别墅客厅，微胖深灰西装中年男把翠绿信封塞进碎纸机，瘦削圆框眼镜少年伸手阻拦。",
            "continuity": {
                "location": "女贞路现代别墅客厅", "day_night": "日",
                "speaker": "弗农·德思礼", "safe_style": "guoman_3d",
                "props_state": {"letter": "intact"},
            },
        },
        {
            "id": 2, "shot_no": 2, "scene_no": 1, "size": "CU", "angle": "low", "move": "固定",
            "dialogue": "那信上写着我住的楼梯隔间！",
            "characters": ["哈利·波特"],
            "image_key": "/media/image/22/shot2.png",
            "prompt": "高精 3D 国漫电影 CG 渲染，原创虚构东亚少年特写。女贞路现代别墅客厅，冷白顶光下少年紧攥碎纸机口残留的翠绿蜡封碎片，眼神灼亮逼视镜头。",
            "continuity": {
                "location": "女贞路现代别墅客厅", "day_night": "日",
                "speaker": "哈利·波特", "safe_style": "guoman_3d",
                "props_state": {"letter": "shredded"},
            },
        },
    ]
    return project_meta, characters, script_meta, shots


def main():
    passed = 0
    failed = 0

    def check(name, cond, detail=""):
        nonlocal passed, failed
        if cond:
            passed += 1
        else:
            failed += 1
            print(f"FAIL [{name}]: {detail}", file=sys.stderr)

    # 1. Golden pass (image / video / voice in real_mode)
    pm, chars, sm, shots = _golden_fixture()
    for act in ("image", "video", "voice"):
        res = preflight_qc.run_preflight_qc(pm, chars, sm, shots, real_mode=True, action=act)
        check(f"golden_{act}", res["ok"] and len(res["blockers"]) == 0, str(res["blockers"]))

    # 2. Q1: character placeholder blocked
    pm, chars, sm, shots = _golden_fixture()
    chars[0]["bible"]["visual"]["appearance"] = "轮廓立体、极具辨识度"
    res = preflight_qc.run_preflight_qc(pm, chars, sm, shots, real_mode=True, action="image")
    check("Q1_char_placeholder", not res["ok"] and any(b["code"] == "Q1_CHAR_PLACEHOLDER" for b in res["blockers"]), str(res))

    # 3. Q1: dirty OpenAI dict repr in shot prompt blocked
    pm, chars, sm, shots = _golden_fixture()
    shots[0]["prompt"] = "{'id': 'chatcmpl-123', 'choices': [{'message': {'content': 'test'}}]}"
    res = preflight_qc.run_preflight_qc(pm, chars, sm, shots, real_mode=True, action="image")
    check("Q1_dirty_dict_repr", not res["ok"] and any(b["code"] == "Q1_SHOT_PLACEHOLDER" for b in res["blockers"]), str(res))

    # 4. Q2: missing style_lock in real_mode blocked
    pm, chars, sm, shots = _golden_fixture()
    pm["visual_constitution"]["style_key"] = ""
    res = preflight_qc.run_preflight_qc(pm, chars, sm, shots, real_mode=True, action="image")
    check("Q2_missing_style_lock", not res["ok"] and any(b["code"] == "Q2_MISSING_STYLE_LOCK" for b in res["blockers"]), str(res))

    # 5. Q2: mixed styles (guoman_3d + photoreal) in same episode blocked
    pm, chars, sm, shots = _golden_fixture()
    shots[1]["continuity"]["safe_style"] = "east_asian_original"
    shots[1]["prompt"] = "现代都市实拍质感，真人摄影镜头，女贞路客厅少年特写，冷白顶光。"
    res = preflight_qc.run_preflight_qc(pm, chars, sm, shots, real_mode=True, action="image")
    codes = {b["code"] for b in res["blockers"]}
    check("Q2_mixed_styles", not res["ok"] and ("Q2_MIXED_STYLES_IN_EPISODE" in codes or "Q2_STYLE_DRIFT" in codes), str(codes))

    # 6. Q3: speaker not in shot characters blocked
    pm, chars, sm, shots = _golden_fixture()
    shots[1]["continuity"]["speaker"] = "弗农·德思礼"  # characters only has Harry
    res = preflight_qc.run_preflight_qc(pm, chars, sm, shots, real_mode=True, action="image")
    check("Q3_speaker_mismatch", not res["ok"] and any(b["code"] == "Q3_SPEAKER_MISMATCH" for b in res["blockers"]), str(res))

    # 7. Q3: speaker allowed if voice_over=True
    pm, chars, sm, shots = _golden_fixture()
    shots[1]["continuity"]["speaker"] = "弗农·德思礼"
    shots[1]["continuity"]["voice_over"] = True
    res = preflight_qc.run_preflight_qc(pm, chars, sm, shots, real_mode=True, action="image")
    check("Q3_voice_over_allowed", res["ok"], str(res["blockers"]))

    # 8. Q3: unlocked character (missing real portrait) blocked in real_mode
    pm, chars, sm, shots = _golden_fixture()
    chars[0]["portrait_url"] = ""
    res = preflight_qc.run_preflight_qc(pm, chars, sm, shots, real_mode=True, action="image")
    check("Q3_char_unlocked", not res["ok"] and any(b["code"] == "Q3_CHAR_UNLOCKED" for b in res["blockers"]), str(res))

    # 9. Q3: video blocked if keyframe missing in real_mode
    pm, chars, sm, shots = _golden_fixture()
    shots[0]["image_key"] = "mock/shot_1.png"
    res = preflight_qc.run_preflight_qc(pm, chars, sm, shots, real_mode=True, action="video")
    check("Q3_missing_keyframe", not res["ok"] and any(b["code"] == "Q3_MISSING_KEYFRAME" for b in res["blockers"]), str(res))

    # 10. Q4: SLUG placeholder blocked
    pm, chars, sm, shots = _golden_fixture()
    shots[0]["continuity"]["location"] = "SLUG"
    res = preflight_qc.run_preflight_qc(pm, chars, sm, shots, real_mode=True, action="image")
    check("Q4_slug_blocked", not res["ok"] and any(b["code"] == "Q4_SLUG_PLACEHOLDER" for b in res["blockers"]), str(res))

    # 11. Q4: day/night flip inside same scene blocked
    pm, chars, sm, shots = _golden_fixture()
    shots[1]["continuity"]["day_night"] = "夜"
    res = preflight_qc.run_preflight_qc(pm, chars, sm, shots, real_mode=True, action="image")
    check("Q4_time_drift", not res["ok"] and any(b["code"] == "Q4_SCENE_TIME_DRIFT" for b in res["blockers"]), str(res))

    # 12. Q5: timeline regression (shredded -> intact) blocked
    pm, chars, sm, shots = _golden_fixture()
    shots[0]["continuity"]["props_state"] = {"display_glass": "vanished"}
    shots[1]["continuity"]["props_state"] = {"display_glass": "intact"}
    res = preflight_qc.run_preflight_qc(pm, chars, sm, shots, real_mode=True, action="image")
    check("Q5_timeline_regression", not res["ok"] and any(b["code"] == "Q5_TIMELINE_REGRESSION" for b in res["blockers"]), str(res))

    # 13. Q5: duplicate adjacent shot blocked
    pm, chars, sm, shots = _golden_fixture()
    s_dup = copy.deepcopy(shots[0])
    s_dup["id"] = 2
    s_dup["shot_no"] = 2
    res = preflight_qc.run_preflight_qc(pm, chars, sm, [shots[0], s_dup], real_mode=True, action="image")
    check("Q5_duplicate_shot", not res["ok"] and any(b["code"] == "Q5_DUPLICATE_SHOT" for b in res["blockers"]), str(res))

    # 14. Q5: mock script blocked in real_mode
    pm, chars, sm, shots = _golden_fixture()
    sm["real_llm"] = False
    res = preflight_qc.run_preflight_qc(pm, chars, sm, shots, real_mode=True, action="image")
    check("Q5_mock_script_guard", not res["ok"] and any(b["code"] == "Q5_MOCK_SCRIPT_GUARD" for b in res["blockers"]), str(res))

    # 15. Q6: raw IP name in visual prompt blocked
    pm, chars, sm, shots = _golden_fixture()
    shots[0]["prompt"] = "高精 3D 国漫电影 CG 渲染，哈利·波特冲向碎纸机阻止弗农毁掉信封。"
    res = preflight_qc.run_preflight_qc(pm, chars, sm, shots, real_mode=True, action="image")
    check("Q6_raw_ip_name", not res["ok"] and any(b["code"] == "Q6_RAW_IP_NAME" for b in res["blockers"]), str(res))

    out = {"module": "preflight-qc-gate", "total": passed + failed, "pass": passed, "fail": failed}
    print(json.dumps(out, ensure_ascii=False))
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
