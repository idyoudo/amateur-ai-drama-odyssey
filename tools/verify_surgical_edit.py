#!/usr/bin/env python3
"""O2 外科手术式局部图编辑独立复测（VLM fix_mode 路由 + 4 大像素守恒负样本 + API 编辑/回滚/状态图回写）。"""
import os
import sys
import tempfile

import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from film.qc import clip_qc, vlm_judge

passed = 0
failed = 0


def check(name: str, cond: bool, detail: str = ""):
    global passed, failed
    if cond:
        passed += 1
    else:
        failed += 1
        print("FAIL:", name, detail)


def main():
    # 1. VLM fix_mode 确定性二分路由验证
    check("fix_mode_local_text_artifact",
          vlm_judge.classify_vlm_fix_mode(["K5_TEXT_ARTIFACT"]) == "local_patch")
    check("fix_mode_local_prop_mismatch",
          vlm_judge.classify_vlm_fix_mode(["K7_ACTION_PROP_MISMATCH"]) == "local_patch")
    check("fix_mode_structural_face_drift",
          vlm_judge.classify_vlm_fix_mode(["K3_HEADCOUNT_OR_FACE", "K7_ACTION_PROP_MISMATCH"]) == "structural_reroll")
    check("fix_mode_color_drift_forces_reroll",
          vlm_judge.classify_vlm_fix_mode(["K7_ACTION_PROP_MISMATCH"], raw_fix_mode="local_patch", has_color_drift=True) == "structural_reroll")
    norm_v = vlm_judge._normalize_vlm_verdict(
        {"verdict": "fail", "score": 55, "defects": ["K7_ACTION_PROP_MISMATCH"], "reasons": ["杯子拿错"]},
        "", "K2-K5:keyframe_vlm",
    )
    check("normalize_verdict_sets_fix_mode", norm_v.get("fix_mode") == "local_patch", str(norm_v))

    # 2. 纯 Pillow/NumPy 离线像素守恒门禁 + 4 大负样本变异测试
    with tempfile.TemporaryDirectory() as td:
        rng = np.random.RandomState(123)
        base_arr = rng.randint(60, 180, size=(320, 240, 3), dtype=np.uint8)
        p_orig = os.path.join(td, "orig.png")
        Image.fromarray(base_arr).save(p_orig)

        # 合规样本：仅修改 mask_box=(80, 100, 160, 180) 内部，非 mask 区完全守恒
        ok_arr = base_arr.copy()
        ok_arr[100:180, 80:160, :] = np.clip(ok_arr[100:180, 80:160, :].astype(np.int32) + 45, 0, 255).astype(np.uint8)
        p_ok = os.path.join(td, "ok_patch.png")
        Image.fromarray(ok_arr).save(p_ok)
        res_ok = clip_qc.check_surgical_edit_fidelity(p_ok, p_orig, mask_box=(80, 100, 160, 180))
        check("pixel_fidelity_valid_patch_passes",
              res_ok["ok"] and res_ok["metrics"]["outside_mae"] <= 0.1 and res_ok["metrics"]["outside_psnr_db"] >= 42.0,
              str(res_ok))

        # 负样本 1：整图变色/换脸冒充局部编辑（非 mask MAE 拦截）
        bad_full = np.clip(base_arr.astype(np.int32) + 25, 0, 255).astype(np.uint8)
        p_bad_full = os.path.join(td, "bad_full.png")
        Image.fromarray(bad_full).save(p_bad_full)
        res_n1 = clip_qc.check_surgical_edit_fidelity(p_bad_full, p_orig, mask_box=(80, 100, 160, 180))
        check("neg1_fake_local_full_drift_blocked", not res_n1["ok"] and res_n1["metrics"]["outside_mae"] > 2.0, str(res_n1))

        # 负样本 2：返回原图未改（mask 内差异=0 拦截）
        p_noop = os.path.join(td, "noop.png")
        Image.fromarray(base_arr).save(p_noop)
        res_n2 = clip_qc.check_surgical_edit_fidelity(p_noop, p_orig, mask_box=(80, 100, 160, 180))
        check("neg2_noop_unchanged_blocked", not res_n2["ok"] and res_n2["metrics"]["inside_mae"] < 0.1, str(res_n2))

        # 负样本 3：尺寸缩放变形图（拦截）
        p_resize = os.path.join(td, "resized.png")
        Image.fromarray(ok_arr).resize((200, 300)).save(p_resize)
        res_n3 = clip_qc.check_surgical_edit_fidelity(p_resize, p_orig, mask_box=(80, 100, 160, 180))
        check("neg3_resized_dim_mismatch_blocked", not res_n3["ok"], str(res_n3))

        # 负样本 4：无 mask 模式整图剧烈色温突变（拦截）
        bad_tint = base_arr.copy()
        bad_tint[:, :, 0] = np.clip(bad_tint[:, :, 0].astype(np.int32) + 80, 0, 255).astype(np.uint8)
        bad_tint[:, :, 2] = np.clip(bad_tint[:, :, 2].astype(np.int32) - 60, 0, 255).astype(np.uint8)
        p_tint = os.path.join(td, "tint.png")
        Image.fromarray(bad_tint).save(p_tint)
        res_n4 = clip_qc.check_surgical_edit_fidelity(p_tint, p_orig, mask_box=None)
        check("neg4_global_color_shift_blocked", not res_n4["ok"], str(res_n4))

    # 3. API 端到端闭环：编辑 + 深度上限拦截 + StoryStateGraph 回写 + 0 费用原子回滚
    with tempfile.TemporaryDirectory() as td_db:
        os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(td_db, "o2_test.db")
        os.environ["MEDIA_DIR"] = os.path.join(td_db, "media")
        os.environ["AADO_MEDIA_DIR"] = os.path.join(td_db, "media")
        os.environ["ADMIN_USERNAME"] = "admin"
        os.environ["ADMIN_PASSWORD"] = "test-password"
        os.environ["SECRET_KEY"] = "test-secret-o2"
        from fastapi.testclient import TestClient
        from apps.api import main as api_main
        from film.jobs import db as jobs_db

        client = TestClient(api_main.app)
        lr = client.post("/api/auth/login", json={"username": "admin", "password": "test-password"})
        headers = {"Authorization": "Bearer " + lr.json()["token"]} if lr.status_code == 200 else {}
        cr = client.post("/api/dramas", json={
            "title": "O2局部编辑测试剧", "logline": "审讯室青瓷杯碎裂揭开连环悬案",
            "platform": "红果漫剧", "rating": "12+", "genre": "悬疑", "episodes": 1,
        }, headers=headers)
        check("api_create_project_200", cr.status_code == 200, cr.text)
        pid = cr.json()["id"]
        rr = client.post("/api/dramas/%d/run" % pid, headers=headers)
        check("api_run_project_200", rr.status_code == 200, rr.text)
        sr = client.get("/api/dramas/%d/shots?episode=1" % pid, headers=headers)
        shots = sr.json()
        sid = shots[0]["id"]

        # 预设初始关键帧
        with api_main.Session() as s:
            sh = s.get(jobs_db.Shot, sid)
            sh.image_key = "mock/shot_1_master.png"
            s.commit()

        # 触发 O2 局部编辑（修改道具状态 + 情绪）
        er = client.post("/api/shots/%d/surgical-edit" % sid, json={
            "instruction": "把桌面青瓷杯改为碎裂状态，主角眼神收紧",
            "edit_type": "prop_state",
            "emotion": "震惊",
            "prop_updates": {"青瓷杯": "shattered"},
        }, headers=headers)
        check("api_surgical_edit_200", er.status_code == 200, er.text)
        ed = er.json()
        check("api_surgical_edit_depth_and_master",
              ed.get("edit_depth") == 1 and ed.get("pre_edit_image_key") == "mock/shot_1_master.png",
              str(ed))

        # 验证 StoryStateGraph 已被原子回写（杜绝图剧双轨分裂）
        with api_main.Session() as s:
            pr = s.get(jobs_db.Project, pid)
            ssg = ((pr.source_meta or {}).get("rolling_memory") or {}).get("story_state_graph") or {}
            check("api_surgical_edit_updates_ssg",
                  (ssg.get("prop_states") or {}).get("青瓷杯", {}).get("state") == "shattered",
                  str(ssg))

        # 禁止链式递归编辑（base_from_master=False 且 edit_depth>=1 → 422）
        er_chain = client.post("/api/shots/%d/surgical-edit" % sid, json={
            "instruction": "再次叠加修改",
            "base_from_master": False,
        }, headers=headers)
        check("api_surgical_edit_blocks_chained_depth", er_chain.status_code == 422, str(er_chain.status_code))

        # 0 费用原子回滚
        rb = client.post("/api/shots/%d/surgical-edit/rollback" % sid, headers=headers)
        check("api_surgical_rollback_200",
              rb.status_code == 200 and rb.json().get("image_key") == "mock/shot_1_master.png" and rb.json().get("edit_depth") == 0,
              rb.text)

    print("verify_surgical_edit: %d passed, %d failed" % (passed, failed))
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
