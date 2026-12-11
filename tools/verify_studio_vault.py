#!/usr/bin/env python3
"""O7 工作室级双层跨项目资产库独立复测（双向快照隔离 + 4 大 QA 负样本 + API 端到端闭环）。"""
import os
import sys
import tempfile

from PIL import Image
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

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
    with tempfile.TemporaryDirectory() as td:
        db_path = os.path.join(td, "vault_test.db")
        media_dir = os.path.join(td, "media")
        os.environ["DATABASE_URL"] = "sqlite:///" + db_path
        os.environ["MEDIA_DIR"] = media_dir
        os.environ["AADO_MEDIA_DIR"] = media_dir
        os.environ["ADMIN_USERNAME"] = "admin"
        os.environ["ADMIN_PASSWORD"] = "test-password"
        os.environ["SECRET_KEY"] = "test-secret-o7"

        from fastapi.testclient import TestClient
        from apps.api import main as api_main
        from film.jobs import db as jobs_db
        from film.storage import media_cache, vault as vault_mod

        # 在 media_cache 中写入一个真实本地 PNG
        png_src = os.path.join(td, "src_loc.png")
        Image.fromarray(np.full((128, 128, 3), 120, dtype=np.uint8)).save(png_src)
        loc_url = media_cache.persist_local_media(png_src, kind="location", default_ext=".png")
        loc_local = media_cache.local_media_path(loc_url)
        orig_sha = vault_mod.compute_file_sha256(loc_local)

        client = TestClient(api_main.app)
        tok = client.post("/api/auth/login", json={"username": "admin", "password": "test-password"}).json()["token"]
        H = {"Authorization": "Bearer " + tok}

        def _mk_proj(title, style_key):
            r = client.post("/api/dramas", json={
                "title": title, "logline": "测试故事线", "platform": "红果漫剧",
                "rating": "12+", "genre": "悬疑", "episodes": 1,
            }, headers=H)
            pid = r.json()["id"]
            with api_main.Session() as s:
                pr = s.get(jobs_db.Project, pid)
                pm = dict(pr.source_meta or {})
                pm["visual_constitution"] = {"style_key": style_key}
                pr.source_meta = pm
                from sqlalchemy.orm.attributes import flag_modified
                flag_modified(pr, "source_meta")
                s.commit()
            return pid

        pid_a = _mk_proj("剧A_国漫", "guoman_3d")
        pid_b = _mk_proj("剧B_国漫", "guoman_3d")
        pid_real = _mk_proj("剧C_写实", "east_asian_original")

        # 1. 未过质检资产严禁入母库
        r_bad_qc = client.post("/api/studio-vault", json={
            "asset_type": "location", "name": "审讯室", "style_key": "guoman_3d",
            "qc_passed": False, "media_url": loc_url, "payload": {"name": "审讯室"},
        }, headers=H)
        check("reject_unverified_asset_422", r_bad_qc.status_code == 422, r_bad_qc.text)

        # 2. 合规过审场景入母库 v1
        r_v1 = client.post("/api/studio-vault", json={
            "asset_type": "location", "asset_key": "loc:interrogation", "name": "冷蓝审讯室",
            "style_key": "guoman_3d", "qc_passed": True, "media_url": loc_url,
            "payload": {"name": "冷蓝审讯室", "time_of_day": "夜", "visual_anchor": "铁桌单灯"},
            "source_project_id": pid_a,
        }, headers=H)
        check("promote_loc_v1_200", r_v1.status_code == 200 and r_v1.json()["version"] == 1, r_v1.text)
        vid1 = r_v1.json()["id"]

        # 3. 负样本 4：连续导入同一资产 3 次，严格幂等无重复
        for idx in range(3):
            r_imp = client.post("/api/studio-vault/%d/import/%d" % (vid1, pid_b), json={}, headers=H)
            check("idempotent_import_%d" % (idx + 1),
                  r_imp.status_code == 200 and (r_imp.json()["deduplicated"] == (idx > 0)),
                  r_imp.text)
        with api_main.Session() as s:
            pr_b = s.get(jobs_db.Project, pid_b)
            locs_b = (pr_b.source_meta or {}).get("locations") or []
            check("idempotent_exact_one_location_in_b", len(locs_b) == 1, str(len(locs_b)))

        # 4. 双向隔离验证：母库升 v2 不静默穿透剧 B v1；改剧 B 不污染母库 v1
        r_v2 = client.post("/api/studio-vault", json={
            "asset_type": "location", "asset_key": "loc:interrogation", "name": "冷蓝审讯室v2",
            "style_key": "guoman_3d", "qc_passed": True, "media_url": loc_url,
            "payload": {"name": "冷蓝审讯室v2", "time_of_day": "夜", "visual_anchor": "双面镜"},
        }, headers=H)
        check("promote_loc_v2_immutable", r_v2.status_code == 200 and r_v2.json()["version"] == 2, r_v2.text)
        with api_main.Session() as s:
            pr_b = s.get(jobs_db.Project, pid_b)
            loc_b0 = ((pr_b.source_meta or {}).get("locations") or [])[0]
            check("vault_v2_does_not_mutate_proj_b_v1",
                  loc_b0["name"] == "冷蓝审讯室" and loc_b0["vault_origin"]["version"] == 1,
                  str(loc_b0))
            # 本地修改剧 B 快照不污染母库 v1
            loc_b0["name"] = "剧B本地魔改审讯室"
            pr_b.source_meta = dict(pr_b.source_meta)
            from sqlalchemy.orm.attributes import flag_modified
            flag_modified(pr_b, "source_meta")
            s.commit()
            v1_again = s.get(jobs_db.StudioAsset, vid1)
            check("proj_b_edit_does_not_pollute_vault_v1",
                  (v1_again.payload or {}).get("name") == "冷蓝审讯室",
                  str(v1_again.payload))

        # 5. 负样本 2：guoman_3d 角色强导写实项目（必拦截 422）
        r_ch = client.post("/api/studio-vault", json={
            "asset_type": "character", "name": "林舟", "style_key": "guoman_3d",
            "qc_passed": True, "is_lead_character": True, "media_url": loc_url,
            "payload": {"role": "主角", "voice_key": "longshuo", "rolling_memory": {"dirty": 1}, "bible": {"persona": {"speech_style": "旧剧口癖"}}},
            "source_project_id": pid_a,
        }, headers=H)
        check("promote_char_strips_private_memory",
              r_ch.status_code == 200 and "rolling_memory" not in (r_ch.json()["payload"] or {}),
              r_ch.text)
        cid_v = r_ch.json()["id"]
        r_style_bad = client.post("/api/studio-vault/%d/import/%d" % (cid_v, pid_real), json={"allow_lead_reuse": True}, headers=H)
        check("neg2_cross_style_import_blocked_422", r_style_bad.status_code == 422, r_style_bad.text)

        # 主演跨独立新剧撞脸拦截（未传 allow_lead_reuse）+ 传 allow_lead_reuse 带警告放行
        r_lead_block = client.post("/api/studio-vault/%d/import/%d" % (cid_v, pid_b), json={}, headers=H)
        check("lead_face_collision_blocked_by_default", r_lead_block.status_code == 422, r_lead_block.text)
        r_lead_ok = client.post("/api/studio-vault/%d/import/%d" % (cid_v, pid_b), json={"allow_lead_reuse": True}, headers=H)
        check("lead_face_collision_warns_when_allowed",
              r_lead_ok.status_code == 200 and len(r_lead_ok.json().get("warnings") or []) >= 1,
              r_lead_ok.text)

        # 6. 负样本 3：删除母库索引条目后，项目 B 物理媒体文件与哈希仍完好（绝不 unlink 共享文件）
        r_del = client.delete("/api/studio-vault/%d" % vid1, headers=H)
        check("delete_vault_entry_preserves_disk_file",
              r_del.status_code == 200 and os.path.isfile(loc_local) and vault_mod.compute_file_sha256(loc_local) == orig_sha)

        # 7. 负样本 1：磁盘文件被篡改使 sha256 != verified_hash，必拒绝导入复用旧质检结论
        with open(loc_local, "wb") as f:
            f.write(b"TAMPERED_IMAGE_BYTES_1234567890")
        r_tamp = client.post("/api/studio-vault/%d/import/%d" % (r_v2.json()["id"], pid_a), json={}, headers=H)
        check("neg1_tampered_disk_file_blocked_422", r_tamp.status_code == 422 and "篡改" in r_tamp.text, r_tamp.text)

    print("verify_studio_vault: %d passed, %d failed" % (passed, failed))
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
