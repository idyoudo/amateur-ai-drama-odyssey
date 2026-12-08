#!/usr/bin/env python3
"""AADO 四道自动门禁与 12 条发版硬标准测试 + 实盘黑盒验收 CLI。

用法：
  1) 本地离线变异测试（0 付费）：python3 tools/verify_release_gate.py
  2) 线上容器黑盒验收（读真实磁盘产物）：python3 tools/verify_release_gate.py --live-project 4 --episode 1 [--no-vlm]
"""
import argparse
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


def _run_live(project_id: int, episode_no: int, run_vlm: bool) -> int:
    from apps.api import main as api_main
    report = api_main.run_episode_release_gate_api(project_id, episode_no, {"run_vlm": run_vlm})
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report.get("verdict") == "PASS" else 2


def _make_color_img(path: str, rgb_top, rgb_bot, w=360, h=640):
    arr = np.zeros((h, w, 3), dtype=np.uint8)
    arr[: h // 2, :, :] = np.array(rgb_top, dtype=np.uint8)
    arr[h // 2 :, :, :] = np.array(rgb_bot, dtype=np.uint8)
    Image.fromarray(arr).save(path)


def _run_offline_tests() -> int:
    from film.qc import release_gate, vlm_judge

    failed = []
    total = [0]

    def check(name, cond, detail=""):
        total[0] += 1
        if not cond:
            failed.append("%s%s" % (name, (" -> " + str(detail)) if detail else ""))

    with tempfile.TemporaryDirectory(prefix="aado_rg_test_") as td:
        # 1) K1: 正样本（晴朗蓝天同色温）放行 + 负样本（大晴天突然跳橙红夕阳）拦截
        loc_noon = os.path.join(td, "loc_noon.png")
        shot_noon = os.path.join(td, "shot_noon.png")
        shot_sunset = os.path.join(td, "shot_sunset.png")
        shot_night = os.path.join(td, "shot_night.png")
        _make_color_img(loc_noon, (115, 175, 235), (90, 145, 95))
        _make_color_img(shot_noon, (125, 180, 230), (100, 140, 90))
        _make_color_img(shot_sunset, (245, 130, 65), (175, 95, 55))
        _make_color_img(shot_night, (18, 22, 35), (12, 16, 25))

        k1_ok = release_gate.check_frame_color_against_anchor(shot_noon, loc_noon)
        k1_sun = release_gate.check_frame_color_against_anchor(shot_sunset, loc_noon)
        k1_dark = release_gate.check_frame_color_against_anchor(shot_night, loc_noon)
        check("K1 正样本: 同晴日色温关键帧放行", k1_ok["verdict"] == "pass", str(k1_ok))
        check("K1 变异: 晴日跳橙红夕阳(#19类事故)被精准拦截", k1_sun["verdict"] == "fail", str(k1_sun))
        check("K1 变异: 白天跳黑夜曝光突变被精准拦截", k1_dark["verdict"] == "fail", str(k1_dark))

        # 整集同地跨镜巡检：回闪镜头豁免，正常跳夕阳镜头必抓
        ep_k1 = release_gate.check_same_location_color_drift(
            [
                {"shot_no": 1, "location_id": "LOC_01", "time_of_day": "日", "image_path": shot_noon},
                {"shot_no": 19, "location_id": "LOC_01", "time_of_day": "日", "image_path": shot_sunset},
                {"shot_no": 20, "location_id": "LOC_01", "time_of_day": "日", "is_flashback": True, "image_path": shot_night},
            ],
            location_images={"LOC_01": loc_noon},
        )
        out_nos = [o["shot_no"] for o in ep_k1["outliers"]]
        check("K1 整集巡检: 抓出跳夕阳的镜 19 且豁免合法闪回镜 20",
              ep_k1["verdict"] == "fail" and out_nos == [19], str(ep_k1))

        # 2) M1 字幕 ROI 像素检测：有烧录白字 > 180px，无白字 = 0px
        sub_yes = os.path.join(td, "sub_yes.png")
        sub_no = os.path.join(td, "sub_no.png")
        _make_color_img(sub_no, (70, 120, 80), (60, 100, 70))
        arr_y = np.asarray(Image.open(sub_no).convert("RGB")).copy()
        arr_y[460:485, 80:280, :] = 252  # 模拟字幕安全区内的清晰白字
        Image.fromarray(arr_y).save(sub_yes)
        px_yes = release_gate._subtitle_roi_pixel_count(sub_yes, is_vertical=True)
        px_no = release_gate._subtitle_roi_pixel_count(sub_no, is_vertical=True)
        check("M1 像素探针: 有字幕帧高白字像素，无字幕帧为 0", px_yes >= 4000 and px_no == 0, "yes=%d no=%d" % (px_yes, px_no))

        # 3) VLM 审片器：未配置模型时诚实标 not_verified（绝不假通过）
        nv_loc = vlm_judge.judge_location_anchor(loc_noon, {"name": "河边"}, text_cfg={})
        check("S1-S3 VLM 未配置模型时诚实标 not_verified", nv_loc["verdict"] == "not_verified", str(nv_loc))

        # 3b) _extract_json_obj 容错解析模型偶发返回的数组结构
        arr_parsed = vlm_judge._extract_json_obj('[{"item": "S1", "result": "fail", "reason": "河道过窄"}]')
        check("VLM 解析器兼容数组返回结构并准确识别 fail",
              isinstance(arr_parsed, dict) and arr_parsed.get("verdict") == "fail", str(arr_parsed))

        # 4) VLM 审片器：mock 多模态返回 FAIL（窄水沟）与 PASS，以及三联图/网格图拼接
        class _FakeResp:
            def __init__(self, body_dict):
                self.status_code = 200
                self._body = body_dict
                self.text = json.dumps(body_dict)

            def json(self):
                return self._body

        fake_cfg = {"api_url": "https://api.example.com/v1", "api_key": "sk-test", "model": "qwen4-max"}
        with mock.patch("httpx.post", return_value=_FakeResp({
            "choices": [{"message": {"content": json.dumps({
                "verdict": "fail", "score": 38, "defects": ["S1_NARROW_SCALE"],
                "reasons": ["河道过窄被压成小水沟"], "rewrite_hint": "拉远广角展现开阔大片河面"
            }, ensure_ascii=False)}}]
        })) as mock_vlm_post:
            r_narrow = vlm_judge.judge_location_anchor(loc_noon, {"name": "村口老柳树下河岸边"}, text_cfg=fake_cfg)
            sent_p = mock_vlm_post.call_args[1]["json"]
            check("S1-S3 VLM 关闭 enable_thinking 且使用低 Token 紧凑配额",
                  sent_p.get("enable_thinking") is False and 320 <= int(sent_p.get("max_tokens", 0)) <= 512,
                  str(sent_p.get("enable_thinking")) + "/" + str(sent_p.get("max_tokens")))
            check("S1-S3 VLM 正确识别并拦截 S1_NARROW_SCALE + 返回 rewrite_hint",
                  r_narrow["verdict"] == "fail" and "S1_NARROW_SCALE" in r_narrow["defects"] and bool(r_narrow["rewrite_hint"]),
                  str(r_narrow))

        with mock.patch("httpx.post", return_value=_FakeResp({
            "choices": [{"message": {"content": json.dumps({
                "verdict": "fail", "score": 45, "defects": ["K4_EDGE_CROP"],
                "reasons": ["右侧人物被裁掉一半"], "rewrite_hint": "改用广角中全景让全部人物完整入画"
            }, ensure_ascii=False)}}]
        })):
            r_kf = vlm_judge.judge_keyframe_continuity(
                shot_noon, loc_img_path=loc_noon, portrait_paths=[("林小天", shot_noon)],
                shot_meta={"size": "WS", "characters": ["林小天", "张叔"], "time_of_day": "日"},
                text_cfg=fake_cfg,
            )
            check("K2-K5 VLM 三联图正确拦截 K4_EDGE_CROP 裁边缺陷",
                  r_kf["verdict"] == "fail" and "K4_EDGE_CROP" in r_kf["defects"], str(r_kf))

        # 5) 整集总控 run_episode_release_gate：任一门禁 FAIL 必须返回 BLOCK + blockers
        with mock.patch("httpx.post", return_value=_FakeResp({
            "choices": [{"message": {"content": json.dumps({
                "verdict": "pass", "score": 90, "defects": [], "reasons": [], "shot_issues": [], "rewrite_hint": ""
            })}}]
        })):
            rg_blk = release_gate.run_episode_release_gate(
                mp4_path="",
                shots_data=[
                    {"shot_no": 1, "location_id": "LOC_01", "time_of_day": "日", "image_path": shot_noon},
                    {"shot_no": 19, "location_id": "LOC_01", "time_of_day": "日", "image_path": shot_sunset},
                ],
                locations_data=[{"location_id": "LOC_01", "name": "河岸", "image_path": loc_noon}],
                text_cfg=fake_cfg,
                run_vlm=True,
            )
            check("总控门禁: K1 失败时整集判决 BLOCK 且 blockers 含镜 19",
                  rg_blk["verdict"] == "BLOCK" and rg_blk["deliverable"] is False
                  and any("19" in b for b in rg_blk["blockers"]),
                  str(rg_blk["blockers"]))

        # 5b) 新红线 R1（静音灌水与黄金3秒开场红线）：5号项目式 62.5% 静音+8.2s 开场哑剧必须拦截；紧凑短剧放行
        r1_bad = release_gate.check_pacing_and_subtitle_density([
            {"shot_no": 1, "duration": 3.0, "dialogue": ""},
            {"shot_no": 2, "duration": 3.0, "dialogue": ""},
            {"shot_no": 3, "duration": 2.5, "dialogue": ""},
            {"shot_no": 4, "duration": 3.5, "dialogue": "大鱼可看不上！"},
            {"shot_no": 5, "duration": 3.5, "dialogue": "钓不着也没关系。"},
            {"shot_no": 6, "duration": 3.0, "dialogue": ""},
            {"shot_no": 7, "duration": 3.0, "dialogue": ""},
        ])
        r1_good = release_gate.check_pacing_and_subtitle_density([
            {"shot_no": 1, "duration": 2.6, "dialogue": ""},
            {"shot_no": 2, "duration": 3.5, "dialogue": "拿馒头渣钓鱼啊？"},
            {"shot_no": 3, "duration": 3.5, "dialogue": "钓不着也没关系！"},
            {"shot_no": 4, "duration": 3.2, "dialogue": "水里有怪兽！"},
        ])
        check("红线 R1 变异: 62%+ 静音灌水与 8.5s 开场静音被精准拦截",
              r1_bad["verdict"] == "fail" and len(r1_bad["reasons"]) >= 2, str(r1_bad))
        check("红线 R1 正样本: 开场 2.6s + 79% 对白密度短剧放行",
              r1_good["verdict"] == "pass" and r1_good["metrics"]["dialogue_ratio"] >= 0.75, str(r1_good))

        # 5c) 新红线 R2（声画同源耦合）：first_frame_tts 盲拍硬贴必拦；tts_r2v 音频驱动放行
        r2_bad = release_gate.check_audio_motion_coupling(
            [{"shot_no": 4, "dialogue": "大鱼可看不上！", "audio_mode": "first_frame_tts", "audio_driven": False, "use_native_audio": False}],
            audio_mode="first_frame_tts",
        )
        r2_good = release_gate.check_audio_motion_coupling(
            [{"shot_no": 4, "dialogue": "大鱼可看不上！", "audio_mode": "tts_r2v", "audio_driven": True, "use_native_audio": True}],
            audio_mode="tts_r2v",
        )
        check("红线 R2 变异: first_frame_tts 盲拍硬贴被精准拦截", r2_bad["verdict"] == "fail", str(r2_bad))
        check("红线 R2 正样本: tts_r2v 声画同源音频驱动放行",
              r2_good["verdict"] == "pass" and r2_good["metrics"]["coupled_r2v"] == 1, str(r2_good))

        # 5d) 新红线 R3（原始视频抽帧防 AI 乱码假字幕）+ acting tts_r2v 显式图1/音频1绑定
        with mock.patch("httpx.post", return_value=_FakeResp({
            "choices": [{"message": {"content": json.dumps({
                "verdict": "fail", "score": 32, "defects": ["GIBBERISH_TEXT"],
                "reasons": ["镜5原始视频画面出现AI乱码假字幕"],
                "shot_issues": [{"shot_no": 5, "code": "GIBBERISH_TEXT", "detail": "出现乱码中文字"}],
                "rewrite_hint": "纯净无文字画面重拍",
            }, ensure_ascii=False)}}]
        })):
            r3_bad = vlm_judge.judge_raw_video_clips([(5, shot_noon)], episode_meta={"title": "大鱼", "episode": 1}, text_cfg=fake_cfg)
            check("红线 R3 变异: 原始视频 AI 乱码字被精准拦截并定位镜 5",
                  r3_bad["verdict"] == "fail" and any(i.get("shot_no") == 5 for i in r3_bad.get("shot_issues") or []),
                  str(r3_bad))

        from film import acting as acting_mod
        r2v_prompt = acting_mod.compile_performance_video_prompt(
            "河岸草坡上男孩拉紧竹竿", dialogue="水里有怪兽！", speaker="林小天",
            audio_driven=True, compact_i2v=True,
            prev_state="小天握紧竹竿", end_state="张叔脸色大变",
        )
        check("tts_r2v 提示词显式绑定图1与音频1(Audio 1)同源同步且无【】串词括号",
              ("图1" in r2v_prompt) and ("音频1" in r2v_prompt) and ("Audio 1" in r2v_prompt)
              and ("【" not in r2v_prompt) and ("单镜头一镜到底" in r2v_prompt),
              r2v_prompt)

        # 5e) 新红线 R4（静音镜禁原生音频 + 对白节奏紧剪）：静音镜开 native audio 或平均 4.9s 拖沓必拦
        r4_bad = release_gate.check_speech_pacing_cleanliness([
            {"shot_no": 1, "dialogue": "", "use_native_audio": True, "composed_duration": 3.0},
            {"shot_no": 2, "dialogue": "馒头渣钓大鱼？", "use_native_audio": True, "composed_duration": 4.9},
            {"shot_no": 3, "dialogue": "钓不着就吹吹风！", "use_native_audio": True, "composed_duration": 4.9},
        ])
        r4_good = release_gate.check_speech_pacing_cleanliness([
            {"shot_no": 1, "dialogue": "", "use_native_audio": False, "composed_duration": 2.6},
            {"shot_no": 2, "dialogue": "馒头渣钓大鱼？", "use_native_audio": True, "composed_duration": 3.1},
            {"shot_no": 3, "dialogue": "钓不着就吹吹风！", "use_native_audio": True, "composed_duration": 2.8},
        ])
        check("红线 R4 变异: 静音镜泄露原声与平均 4.9s 拖沓被精准拦截",
              r4_bad["verdict"] == "fail" and len(r4_bad["reasons"]) == 2, str(r4_bad))
        check("红线 R4 正样本: 静音镜关原声且平均 2.95s 紧凑短剧节奏放行",
              r4_good["verdict"] == "pass" and r4_good["metrics"]["avg_dialogue_shot_sec"] < 3.5, str(r4_good))

        # 6) API 端点与 QC 报告集成验证（独立临时 SQLite）
        tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp_db.close()
        os.environ["DATABASE_URL"] = "sqlite:///%s" % tmp_db.name
        os.environ["ADMIN_USERNAME"] = "admin"
        os.environ["ADMIN_PASSWORD"] = "test-password"
        try:
            from fastapi.testclient import TestClient
            from apps.api import main as api_main
            tc = TestClient(api_main.app)
            lr = tc.post("/api/auth/login", json={"username": "admin", "password": "test-password"})
            hdr = {"Authorization": "Bearer " + lr.json()["token"]}
            pid = tc.post("/api/dramas", headers=hdr, json={
                "title": "门禁测试剧", "logline": "用于验证四道门禁接口与报告的短剧梗概",
                "platform": "短剧平台", "rating": "12+", "genre": "治愈/成长", "episodes": 1, "minutes": 2,
            }).json()["id"]
            rg_api = tc.post("/api/dramas/%d/episodes/1/release-gate" % pid, headers=hdr, json={"run_vlm": False})
            check("API POST /release-gate 正常响应(200)且无成片时诚实标 not_verified",
                  rg_api.status_code == 200 and rg_api.json()["summary"]["not_verified"] >= 3,
                  str(rg_api.json()))
            qc_r = tc.get("/api/dramas/%d/qc-report" % pid, headers=hdr).json()
            item_names = [x["item"] for x in qc_r.get("items", [])]
            check("QC 报告包含 M1 黑盒字幕验收与 K1 色温一致性项",
                  any("M1" in n for n in item_names) and any("K1" in n for n in item_names),
                  str(item_names))
        finally:
            try:
                os.unlink(tmp_db.name)
            except OSError:
                pass

    print(json.dumps({"module": "release-gate-v1", "total": total[0], "pass": total[0] - len(failed), "fail": len(failed)}, ensure_ascii=False))
    if failed:
        for f in failed:
            print("  - %s" % f, file=sys.stderr)
        return 1
    print("PASS", total[0])
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--live-project", type=int, default=0)
    ap.add_argument("--episode", type=int, default=1)
    ap.add_argument("--no-vlm", action="store_true")
    args = ap.parse_args()
    if args.live_project > 0:
        sys.exit(_run_live(args.live_project, args.episode, run_vlm=not args.no_vlm))
    sys.exit(_run_offline_tests())


if __name__ == "__main__":
    main()
