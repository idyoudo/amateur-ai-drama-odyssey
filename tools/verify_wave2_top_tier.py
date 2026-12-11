#!/usr/bin/env python3
"""Wave 2 顶流工业化升级独立验收套件（0 付费调用，全临时库）。

覆盖 5 大顶流核心能力：
1. Visual Sub-Cut 快剪分镜（压出红果/番茄 1.8–2.5s ASL + L-Cut 反应镜）；
2. Plan-Before-Paint 混动前置藏嘴构图锁 + 2.5D 电影呼吸漂移与景深暗角；
3. 原生剪映专业版草稿（draft_content.json）+ FCPXML 1.9 + Clean Feed 无字幕母版 + 4 轨 WAV Stems 打包导出；
4. batch_shots 跨场并发 + 短事务落库 + Plan-Before-Paint 实测联动；
5. 500 集长季多服装变体 costume_variants[] + 结构化 Story State Graph + 导演翻页精修抽屉前端校验。
"""
import io
import json
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from unittest import mock

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  [PASS]", name)
    else:
        FAIL += 1
        print("  [FAIL]", name, ("— " + str(detail)) if detail else "")


def test_visual_subcut_and_25d():
    print("1) Visual Sub-Cut, Plan-Before-Paint Mouth-Hiding & 2.5D Motion Engine")
    from film import director_storyboard as dir_sb, pipeline_tiers as pt_mod
    from film.timeline import edl as edl_mod

    raw_shots = [
        {
            "shot_no": 1, "scene_no": 1, "size": "MCU", "angle": "eye_level", "move": "推",
            "duration": 5.0, "characters": ["林小天", "周大叔"],
            "dialogue": "周大叔你别走，那条大红鲤鱼刚才差点把我的竹竿都拖进深水潭里去了！",
            "prompt": "林小天急切拉住周大叔手臂说话",
            "continuity": {"speaker": "林小天", "emotion": "焦急"},
        },
        {
            "shot_no": 2, "scene_no": 1, "size": "CU", "angle": "eye_level", "move": "固定",
            "duration": 2.0, "characters": ["周大叔"],
            "dialogue": "真有这么大？",
            "prompt": "周大叔半信半疑",
            "continuity": {"speaker": "周大叔", "is_cliffhanger": True},
        },
    ]
    cut_shots, n_cuts = dir_sb.apply_visual_subcut(raw_shots)
    check("apply_visual_subcut splits long dialogue shot into 2 tight cuts", n_cuts == 1 and len(cut_shots) == 3, "cuts=%d len=%d" % (n_cuts, len(cut_shots)))
    if len(cut_shots) == 3:
        lead, react = cut_shots[0], cut_shots[1]
        asl = sum(s["duration"] for s in cut_shots) / float(len(cut_shots))
        check("ASL drops into fast-cut range (<= 2.6s)", asl <= 2.6, "asl=%.2f" % asl)
        check("Lead shot marks lcut_carry=True & shorter duration", lead["continuity"].get("lcut_carry") is True and lead["duration"] < 3.5)
        check("Reaction shot is mouth_closed_listener + animatic_hybrid + targets listener",
              react["continuity"].get("is_lcut_reaction") is True
              and react["continuity"].get("mouth_closed_listener") is True
              and react["continuity"].get("pin_render_mode") == "animatic_hybrid"
              and react["characters"] == ["周大叔"],
              str(react))

    # Plan-Before-Paint mouth-hiding
    hint_anim = pt_mod.build_hybrid_composition_hint({"size": "MCU", "dialogue": "你听我说", "prompt": "正面看镜头", "continuity": {}}, is_animatic=True)
    hint_i2v = pt_mod.build_hybrid_composition_hint({"size": "MCU", "dialogue": "你听我说", "prompt": "正面看镜头", "continuity": {}}, is_animatic=False)
    hint_ws = pt_mod.build_hybrid_composition_hint({"size": "WS", "dialogue": "你听我说", "prompt": "全景河岸", "continuity": {}}, is_animatic=True)
    hint_vo = pt_mod.build_hybrid_composition_hint({"size": "MCU", "dialogue": "（旁白）那天下午", "prompt": "人物看远方", "continuity": {"voice_over": True}}, is_animatic=True)
    check("build_hybrid_composition_hint injects mouth-hiding lock for animatic MCU dialogue", "藏嘴构图锁" in hint_anim)
    check("build_hybrid_composition_hint skips i2v / WS / voice_over shots", not hint_i2v and not hint_ws and not hint_vo)

    # 2.5D motion filter
    vf_25d = edl_mod.build_eased_animatic_motion_filter("推", 1080, 1920, 72, fps=24, cinematic_25d=True)
    check("2.5D motion filter adds handheld micro-drift & cinematic vignette",
          "sin(on*0.16)" in vf_25d and "vignette=angle=PI/5.2" in vf_25d, vf_25d)


def test_jianying_and_fcpxml():
    print("2) Native Jianying Pro Draft & FCPXML 1.9 Exporter")
    from film.delivery import jianying as jy_mod

    clips = [
        {"shot_no": 1, "scene_no": 1, "duration": 2.5, "rel_path": "media/shot_001.mp4"},
        {"shot_no": 2, "scene_no": 1, "duration": 2.0, "rel_path": "media/shot_002.png"},
    ]
    cues = [{"start": 0.2, "end": 2.3, "text": "大河里跃出一条金色大鲤鱼！"}]
    stems = {"dialogue": "stems/dialogue.wav", "ambience": "stems/ambience.wav", "bgm": "stems/bgm.wav", "sfx": "stems/sfx.wav"}
    draft = jy_mod.build_jianying_draft("柳树下的大鱼", 1, 1080, 1920, 24, clips=clips, subtitle_cues=cues, stems_map=stems, clean_feed_relpath="06-clean-feed-ep01.mp4")
    dc = draft["draft_content"]
    check("draft_content uses microsecond duration (4.5s = 4,500,000 us)", dc["duration"] == 4500000, str(dc["duration"]))
    check("draft_content builds 1 video + 4 audio stem + 1 text tracks (6 total)", len(dc["tracks"]) == 6, "tracks=%d" % len(dc["tracks"]))
    check("draft_meta_info lists all 4 stems", len(draft["draft_meta_info"]["aado_stems"]) == 4)

    xml_str = jy_mod.build_fcpxml("柳树下的大鱼", 1, 1080, 1920, 24, clips=clips, subtitle_cues=cues)
    root = ET.fromstring(xml_str)
    check("FCPXML 1.9 parses cleanly as valid XML", root.tag == "fcpxml" and root.attrib.get("version") == "1.9")
    check("FCPXML includes 2 asset-clips + 1 title subtitle",
          len(root.findall(".//asset-clip")) == 2 and len(root.findall(".//title")) == 1)


def test_story_state_graph():
    print("3) 500-Episode Structured Story State Graph (O(1) Bounded)")
    from film import memory as mem_mod

    m = mem_mod.init_rolling_memory(world_bible="夏日大河畔悬疑成长记", pinned_entities=["林小天", "周大叔"])
    check("init_rolling_memory initializes story_state_graph", isinstance(m.get("story_state_graph"), dict))
    for ep in range(1, 25):
        m = mem_mod.advance_rolling_memory(
            m, ep,
            ep_outline={
                "ending_cliffhanger": "第%d集大鱼现身暗礁" % ep,
                "scenes": [{"location": "大河渡口%d" % (ep % 4), "characters": ["林小天", "周大叔"], "conflict": "争夺金鳞锦鲤", "event": "河岸对峙"}],
            },
        )
    ssg = m.get("story_state_graph") or {}
    check("story_state_graph tracks entity locations & relations",
          "林小天" in (ssg.get("entity_locations") or {}) and len(ssg.get("relations") or []) >= 1, str(ssg))
    ctx = mem_mod.assemble_rolling_context(m)
    check("assemble_rolling_context injects 【状态图·角色位置】 and stays within O(1) limit",
          "【状态图·角色位置】" in ctx and len(mem_mod.validate_rolling_memory(m)) == 0,
          "len=%d issues=%s" % (len(ctx), mem_mod.validate_rolling_memory(m)))


def test_api_wave2_end_to_end():
    print("4) Concurrent batch_shots + Production-Kit ZIP + Costume Variants + Frontend")
    with tempfile.TemporaryDirectory() as td:
        db_url = "sqlite:///" + os.path.join(td, "wave2.db")
        media_dir = os.path.join(td, "media")
        os.environ["DATABASE_URL"] = db_url
        os.environ["AADO_MEDIA_DIR"] = media_dir
        os.environ["ADMIN_USERNAME"] = "admin"
        os.environ["ADMIN_PASSWORD"] = "test-password"
        os.environ["SECRET_KEY"] = "test-secret-wave2"

        from fastapi.testclient import TestClient
        from apps.api import core as api_core, main as api_main
        from apps.api.routers import shots as shots_router
        from film.jobs import db as jobs_db
        from film.storage import media_cache
        from film.suppliers import adapter as sup_adapter

        client = TestClient(api_main.app)
        tok = client.post("/api/auth/login", json={"username": "admin", "password": "test-password"}).json()["token"]
        H = {"Authorization": "Bearer " + tok}

        # Prepare fake clean feed & 4 WAV stems inside media_cache
        fake_mp4 = os.path.join(td, "cf.mp4")
        with open(fake_mp4, "wb") as f:
            f.write(b"0" * 2048)
        cf_url = media_cache.persist_local_media(fake_mp4, kind="episode", default_ext=".mp4")
        stems_urls = {}
        for sk in ("dialogue", "ambience", "bgm", "sfx"):
            sw = os.path.join(td, "%s.wav" % sk)
            with open(sw, "wb") as f:
                f.write(b"RIFF" + b"\x00" * 128)
            stems_urls[sk] = media_cache.persist_local_media(sw, kind="audio", default_ext=".wav")

        # Create project with 3 scenes (so concurrent batch_shots uses >=2 workers) + character
        with api_core.Session() as s:
            p = jobs_db.Project(
                title="Wave2 顶流验收剧",
                genre="都市悬疑",
                logline="大河畔少年智斗巨鲤",
                source_meta={
                    "quality_tier": "commercial_hybrid",
                    "composed_episodes": {
                        "1": {
                            "episode": 1, "url": cf_url, "clean_feed_url": cf_url,
                            "stems": stems_urls, "width": 1080, "height": 1920, "fps": 24,
                            "segment_durations": [2.2, 2.0, 2.5],
                        }
                    },
                },
            )
            s.add(p)
            s.flush()
            ch = jobs_db.Character(project_id=p.id, name="林小天", voice_key="longanlufeng", status="已定妆", source_meta={})
            s.add(ch)
            shot_ids = []
            for sc_no, (sz, dlg, pin) in enumerate([
                ("MCU", "第一场首镜钩子！", "i2v"),
                ("MCU", "第二场对白走静态动态漫藏嘴！", "animatic_hybrid"),
                ("CU", "第三场收尾悬念！", "i2v"),
            ], start=1):
                sh = jobs_db.Shot(
                    project_id=p.id, episode_id=1, scene_no=sc_no, shot_no=sc_no,
                    size=sz, angle="eye_level", move="推", duration=2.5,
                    characters=["林小天"], dialogue=dlg, prompt="少年在河畔行动",
                    status="待生成", continuity={"pin_render_mode": pin, "speaker": "林小天"},
                )
                s.add(sh)
                s.flush()
                shot_ids.append(sh.id)
            s.commit()
            pid, cid = p.id, ch.id

        # 4A. Test production-kit.zip contains Jianying draft + FCPXML + Clean Feed + 4 WAV stems
        r_zip = client.get("/api/dramas/%d/production-kit.zip" % pid, params={"episode": 1}, headers=H)
        check("GET /production-kit.zip returns 200 ZIP", r_zip.status_code == 200 and len(r_zip.content) > 500)
        with zipfile.ZipFile(io.BytesIO(r_zip.content), "r") as zf:
            names = set(zf.namelist())
            check("ZIP bundles jianying_draft/draft_content.json & draft_meta_info.json",
                  "jianying_draft/draft_content.json" in names and "jianying_draft/draft_meta_info.json" in names, str(names))
            check("ZIP bundles 05-timeline-ep01.fcpxml & 06-clean-feed-ep01.mp4",
                  "05-timeline-ep01.fcpxml" in names and "06-clean-feed-ep01.mp4" in names, str(names))
            check("ZIP bundles all 4 WAV stems",
                  all(("stems/%s.wav" % k) in names for k in ("dialogue", "ambience", "bgm", "sfx")), str(names))

        # 4B. Test costume_variants[] CRUD
        r_cv = client.post("/api/dramas/%d/characters/%d/costumes" % (pid, cid), headers=H, json={
            "label": "晚宴礼服", "costume_desc": "深蓝丝绒西装配银色领结", "episodes": "E05-E12",
        })
        check("POST /characters/{cid}/costumes persists costume variant",
              r_cv.status_code == 200 and len(r_cv.json().get("costume_variants", [])) == 1, str(r_cv.text))
        vid = r_cv.json()["variant"]["variant_id"]
        r_chl = client.get("/api/dramas/%d/characters" % pid, headers=H).json()
        check("GET /characters exposes costume_variants[]", len(r_chl[0].get("costume_variants") or []) == 1)
        r_del = client.delete("/api/dramas/%d/characters/%d/costumes/%s" % (pid, cid, vid), headers=H)
        check("DELETE /characters/{cid}/costumes/{vid} removes variant",
              r_del.status_code == 200 and len(r_del.json().get("costume_variants", [])) == 0)

        # 4C. Test concurrent short-txn batch_shots + Plan-Before-Paint mouth-hiding prompt injection
        import numpy as _np
        tiny_png = os.path.join(td, "gen.png")
        rng_arr = _np.random.default_rng(42).integers(30, 225, size=(540, 960, 3), dtype=_np.uint8)
        Image.fromarray(rng_arr, mode="RGB").save(tiny_png)
        tiny_url = media_cache.persist_local_media(tiny_png, kind="image", default_ext=".png")
        captured_prompts = []

        class _FakeRealImg(object):
            def submit(self, payload):
                captured_prompts.append(str(payload.get("prompt") or ""))
                return {"url": tiny_url, "image_count": 1, "elapsed_ms": 15}

        with mock.patch.object(sup_adapter, "make_adapter", return_value=_FakeRealImg()), \
             mock.patch.object(shots_router, "_submit_image_with_fallback", side_effect=lambda ad, cfg, fb, pay: (ad.submit(pay), {"model": "gemini-2.5-flash-image"}, "")), \
             mock.patch.object(media_cache, "persist_remote_media", return_value=tiny_url):
            r_b = client.post("/api/dramas/%d/shots/batch" % pid, headers=H, json={
                "shot_ids": shot_ids, "enable_vlm_gate": False, "enable_kinetic_last_frame": False, "max_workers": 3,
            })
        check("Concurrent batch_shots returns 200 with generated=3 & concurrency=3",
              r_b.status_code == 200 and r_b.json().get("generated") == 3 and r_b.json().get("concurrency") == 3,
              str(r_b.text))
        check("Plan-Before-Paint injected 【2.5D 动态漫藏嘴构图锁】 on animatic dialogue shot",
              any("藏嘴构图锁" in p for p in captured_prompts), str([p[:60] for p in captured_prompts]))

        # 4D. Frontend syntax + Wave 2 UI assertions
        for rel in ("apps/api/static/js/media_storyboard.js", "apps/api/static/js/casting_stages.js"):
            p_js = os.path.join(ROOT, rel)
            rc = subprocess.run(["node", "--check", p_js], capture_output=True, text=True)
            check("node --check passes: %s" % os.path.basename(rel), rc.returncode == 0, rc.stderr)
        with open(os.path.join(ROOT, "apps/api/static/js/media_storyboard.js"), "r", encoding="utf-8") as f:
            ms_txt = f.read()
        check("Director Flip-Through Drawer renders prev/next & mode pin & Jianying export",
              "← 上一镜" in ms_txt and "下一镜 →" in ms_txt and "pinShotModeFromDrawer" in ms_txt and "导出剪映草稿" in ms_txt)
        with open(os.path.join(ROOT, "apps/api/static/js/casting_stages.js"), "r", encoding="utf-8") as f:
            cs_txt = f.read()
        check("M3 Casting UI renders costume_variants & addCharCostumeVariant",
              "costume_variants" in cs_txt and "addCharCostumeVariant" in cs_txt)


def main():
    test_visual_subcut_and_25d()
    test_jianying_and_fcpxml()
    test_story_state_graph()
    test_api_wave2_end_to_end()
    print("\n=== Wave 2 Top-Tier Industrialization Verify: %d PASS, %d FAIL ===" % (PASS, FAIL))
    sys.exit(0 if FAIL == 0 else 1)


if __name__ == "__main__":
    main()
