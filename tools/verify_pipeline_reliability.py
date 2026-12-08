#!/usr/bin/env python3
"""全流程自动创作稳定性与合理性回归验收套件（覆盖 P0/P1 审计修复，含变异负样本）。"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from film import acting, director_storyboard, formats, memory, novels, preflight_qc, season_planner
from film.suppliers import adapters
from film.timeline import compose

_failed = []
_total = [0]


def check(name, cond, detail=""):
    _total[0] += 1
    if not cond:
        _failed.append("%s (%s)" % (name, detail) if detail else name)


# 1. 小说解析：CRLF 归一化 + 自动题材识别 + 极短对话段落 logline 兜底
raw_crlf = "柳树下的大鱼\r\n\r\n七月的午后，八岁的林小天拿着竹竿在村庄小河边钓鱼，阳光温暖，童年成长故事。\r\n".encode("utf-8")
txt_dec, enc = novels.decode_bytes(raw_crlf)
check("decode_bytes 归一化 CRLF 为 LF", "\r" not in txt_dec and "\n\n" in txt_dec, repr(txt_dec[:40]))
parsed_nov = novels.parse_novel(txt_dec, "fish.txt")
check("小说自动识别治愈/成长题材（不再硬编码悬疑）", parsed_nov["inferred_genre"] == "治愈/成长", parsed_nov["inferred_genre"])
dlg_only = "短剧标题\n\n“走！”\n\n“去哪？”\n\n“快跑！”"
check("纯短句对话小说 logline 不为空", bool(novels.parse_novel(dlg_only, "d.txt")["logline"]))

# 2. 分集规模估算：15 万字无章节长篇绝不误判为 1 章短篇
rec_chless = formats.recommend(platform="hongguo", source_type="novel", words_wan=15.0, chapters=1, char_count=150000)
check("15万字无章节长篇按字数推算合理长季（>=60集）", rec_chless["episodes"] >= 60, str(rec_chless["episodes"]))
rec_short = formats.recommend(platform="hongguo", source_type="novel", words_wan=0.12, chapters=1, char_count=1200)
check("1200字短篇推荐 1–3 集", 1 <= rec_short["episodes"] <= 3, str(rec_short["episodes"]))

# 3. 500 集分季规划：极短正文不产生 char_start > char_end 倒置；目录块不污染第 1 章
plan_tiny = season_planner.plan_season("一段很短的正文内容，只有二十几个字。", total_episodes=50, target_episode_seconds=120)
check("极短正文分50集无 char_start > char_end 倒置", all(ep["char_start"] <= ep["char_end"] for ep in plan_tiny["episodes"]))
toc_txt = "第一章 开端\n第二章 冲突\n第三章 反转\n第一章 开端\n" + ("这是真实第一章正文内容，包含丰富人物动作与对话。" * 15)
idx_toc = season_planner.index_novel_structure(toc_txt)
check("TOC 目录行不被误锚定为正文第1章", idx_toc["chapter_count"] == 1 and idx_toc["body_start"] > 15, str(idx_toc))

# 4. 滚动记忆：从 dialogue_turns 与 characters 自动填充 entity_ledger
rm0 = memory.init_rolling_memory(world_bible="都市悬疑", pinned_entities=["林小天"])
rm1 = memory.advance_rolling_memory(rm0, 1, ep_outline={
    "ending_cliffhanger": "鱼竿突然被拽弯",
    "scenes": [{
        "number": 1, "event": "河边钓鱼起冲突", "characters": ["林小天", "张叔", "李叔"],
        "dialogue_turns": [{"speaker": "张叔", "line": "拿馒头渣钓鱼啊？"}, {"speaker": "林小天", "line": "我来吹吹风。"}],
    }],
})
check("rolling_memory 从 dialogue_turns 填充 entity_ledger", "张叔" in rm1["entity_ledger"] and "李叔" in rm1["entity_ledger"], str(rm1["entity_ledger"]))

# 5. 导演连续分镜：两阶段匹配 + 6 轮对白不截断 + 第3角色保留 + 情绪别名 + 数组包裹 JSON 解包
check("_match_in_pool 精确匹配优先于短子串", director_storyboard._match_in_pool("哈利·波特", ["哈利", "哈利·波特"]) == "哈利·波特")
ls_alias = director_storyboard.resolve_lighting_script("conflict_hype")
check("resolve_lighting_script 识别 conflict_hype 别名", ls_alias["mood"] == "confrontation_high", ls_alias["mood"])
sc6 = {
    "number": 1, "location_id": "LOC_01", "location": "村口河岸", "time_of_day": "日", "weather": "晴",
    "event": "三人合力捞起大鱼", "conflict": "要不要放生", "result": "放生大鱼游远",
    "characters": ["林小天", "张叔", "李叔"],
    "dialogue_turns": [{"speaker": ["林小天", "张叔", "李叔"][i % 3], "line": "第%d句测试台词！" % (i + 1)} for i in range(6)],
}
det_shots, _ = director_storyboard.generate_continuous_storyboard(
    [sc6], {"style_key": "guoman_3d", "anti_celebrity": True}, ["林小天", "张叔", "李叔"], {}, text_adapter=None,
)
check("确定性分镜保留全部 6 轮对白不截断", sum(1 for x in det_shots if x["dialogue"]) == 6, str(len(det_shots)))
check("开场建立镜保留第3位在场角色李叔", "李叔" in det_shots[0]["characters"], str(det_shots[0]["characters"]))


class _ArrayWrapLLM:
    def submit(self, payload):
        body = [{"shots": [
            {"size": "WS", "angle": "eye_level", "move": "推", "characters": ["林小天", "张叔"], "speaker": "", "dialogue": "", "visual_action": "河岸全景"},
            {"size": "MCU", "angle": "eye_level", "move": "固定", "characters": ["张叔", "林小天"], "speaker": "林小天", "dialogue": "救命啊！", "visual_action": "男孩大喊"},
        ]}]
        return {"text": json.dumps(body, ensure_ascii=False), "usage": {"total_tokens": 120}, "elapsed_ms": 50}


llm_shots, _ = director_storyboard.generate_continuous_storyboard(
    [sc6], {"style_key": "guoman_3d", "anti_celebrity": True}, ["林小天", "张叔", "李叔"], {}, text_adapter=_ArrayWrapLLM(),
)
check("LLM 分镜自动解包数组包裹 JSON 且 speaker 置顶", len(llm_shots) == 2 and llm_shots[1]["characters"][0] == "林小天", str([s["characters"] for s in llm_shots]))

# 6. Preflight QC + Acting 安全脱敏：消除误报并堵住漏报
check("Q1 不误杀合法台词‘目标 100万’", preflight_qc._has_placeholder("目标 100万不是梦") == "")
check("Q1 精准命中占位符‘事件 1’", preflight_qc._has_placeholder("第1集·事件 1") != "")
check("Q7 不误杀自然口语‘原来如此’与‘我心里明白’", acting.detect_book_reading_dialogue("原来如此，我心里明白！") is None)
vp_scrub = acting.compile_performance_video_prompt("教室内景", dialogue="别碰我！", speaker="哈利·波特", physical_beat="哈利·波特后退一步")
check("视频提示词自动脱敏 speaker 与 physical_beat 中的 IP 原名", "哈利·波特" not in vp_scrub, vp_scrub)
qc_reg = preflight_qc.run_preflight_qc(
    project_meta={"visual_constitution": {"style_key": "guoman_3d", "anti_celebrity": True}},
    characters=[{"name": "林小天", "voice_key": "longanlufeng", "portrait_url": "/media/p/1.png",
                 "source_meta": {"bible": {"visual": {"appearance": "8岁男孩", "costume": "白T恤"}}}}],
    shots=[
        {"shot_no": 1, "scene_no": 1, "size": "MS", "move": "推", "characters": ["林小天"], "prompt": "国漫3D 河岸",
         "continuity": {"location": "河岸", "day_night": "日", "props_state": {"rod": "broken"}}},
        {"shot_no": 2, "scene_no": 1, "size": "CU", "move": "固定", "characters": ["林小天"], "prompt": "国漫3D 特写",
         "continuity": {"location": "河岸", "day_night": "日", "props_state": {"rod": "missing"}}},
        {"shot_no": 3, "scene_no": 1, "size": "MCU", "move": "摇", "characters": ["林小天"], "prompt": "国漫3D 反打",
         "continuity": {"location": "河岸", "day_night": "日", "props_state": {"rod": "intact"}}},
    ],
    script_meta={"real_llm": True}, real_mode=True,
)
check("Q5 捕获跨镜道具不可逆回退（broken->missing->intact）", any(b["code"] == "Q5_TIMELINE_REGRESSION" for b in qc_reg["blockers"]))

# 7. 字幕不截断 & 户外河畔音景不退化
wrapped = compose._wrap_dialogue("这是一句超过二十八个字用来验证不会静默截断的长台词测试内容！", max_chars=12)
check("长字幕 _wrap_dialogue 绝不静默丢弃末尾文字", "测试内容！" in wrapped, wrapped)

# 8. API 层核心可靠性验证（跨集 LOC_01 撞号、锁定角色冻结、gen_shot_video JSON 脏写、batch-run 422 拦幽灵扣费）
tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
tmp_db.close()
os.environ["DATABASE_URL"] = "sqlite:///" + tmp_db.name
os.environ["ADMIN_USERNAME"] = "admin"
os.environ["ADMIN_PASSWORD"] = "test-password"
try:
    from fastapi.testclient import TestClient
    from apps.api import main as api_main
    # 验证 _sync_extracted_locations 跨集 LOC_01 撞号自动分配新号并回写 scene
    class _FakeProj:
        source_meta = {"locations": [{"location_id": "LOC_01", "name": "女贞路厨房", "image_key": "/media/image/kitchen.png"}]}
    fp = _FakeProj()
    ep2_scenes = [{"number": 1, "location_id": "LOC_01", "location": "霍格沃茨礼堂"}]
    # mock flag_modified for plain object
    orig_fm = api_main.flag_modified
    api_main.flag_modified = lambda *a, **k: None
    try:
        merged_locs = api_main._sync_extracted_locations(
            fp, [{"location_id": "LOC_01", "name": "霍格沃茨礼堂", "visual_anchor": "宏伟礼堂"}], scenes=ep2_scenes
        )
    finally:
        api_main.flag_modified = orig_fm
    by_n = {x["name"]: x for x in merged_locs}
    check("跨集 LOC_01 撞号不覆盖第1集厨房且保留原图", by_n["女贞路厨房"]["location_id"] == "LOC_01" and by_n["女贞路厨房"].get("image_key") == "/media/image/kitchen.png")
    check("跨集新场景自动分配 LOC_02 且不串旧图", by_n["霍格沃茨礼堂"]["location_id"] == "LOC_02" and not by_n["霍格沃茨礼堂"].get("image_key"))
    check("跨集 scene.location_id 同步改写为 LOC_02", ep2_scenes[0]["location_id"] == "LOC_02", str(ep2_scenes))

    # 验证 batch-run 对未实现媒体阶段返回 422（杜绝幽灵扣费）
    tc = TestClient(api_main.app)
    lr = tc.post("/api/auth/login", json={"username": "admin", "password": "test-password"})
    hdr = {"Authorization": "Bearer " + lr.json()["token"]}
    cr = tc.post("/api/dramas", json={"title": "可靠性压测", "logline": "测试用短剧梗概，不少于十字", "platform": "短剧平台", "rating": "12+", "genre": "治愈/成长", "episodes": 3, "minutes": 2}, headers=hdr)
    assert cr.status_code == 200, cr.text
    pid = cr.json()["id"]
    br_bad = tc.post("/api/dramas/%d/season/batch-run" % pid, json={"ep_start": 1, "ep_end": 2, "stages": ["script", "video"]}, headers=hdr)
    check("season/batch-run 拒绝未接通的 video 阶段防幽灵扣费 (422)", br_bad.status_code == 422, str(br_bad.status_code))
    cn_r = tc.post("/api/dramas/%d/episodes/1/auto-produce/cancel" % pid, headers=hdr)
    check("auto-produce/cancel 接口正常响应 (200)", cn_r.status_code == 200, str(cn_r.status_code))

    # 验证 SQLAlchemy Shot.continuity JSON 脏写修复（先写配音再写视频任务后，新会话仍保留 video_task_id 与 voice_url）
    with api_main.Session() as s_t:
        sh_t = api_main.jobs_db.Shot(
            project_id=pid, episode_id=1, shot_no=1, scene_no=1, size="MCU", angle="eye_level",
            move="推", duration=3, characters=["林小天"], dialogue="救命啊！", prompt="国漫3D 河岸", status="待生成", continuity={}
        )
        s_t.add(sh_t)
        s_t.commit()
        sid_t = sh_t.id
    vr_t = tc.post("/api/shots/%d/video" % sid_t, json={}, headers=hdr)
    check("gen_shot_video 正常提交 (200)", vr_t.status_code == 200, str(vr_t.status_code))
    with api_main.Session() as s_chk:
        sh_chk = s_chk.get(api_main.jobs_db.Shot, sid_t)
        c_chk = sh_chk.continuity or {}
        check("gen_shot_video 后新 DB 会话持久化保留 video_task_id 与 video_status",
              bool(c_chk.get("video_task_id")) and c_chk.get("video_status") == "已完成", str(c_chk))

    # 验证音频主权模式切换 API（first_frame_native / first_frame_tts / tts_r2v）
    am_bad = tc.put("/api/dramas/%d/audio-mode" % pid, json={"audio_mode": "invalid_mode"}, headers=hdr)
    check("非法 audio_mode 返回 422", am_bad.status_code == 422, str(am_bad.status_code))
    am_ok = tc.put("/api/dramas/%d/audio-mode" % pid, json={"audio_mode": "first_frame_tts"}, headers=hdr)
    check("合法 audio_mode 切换成功并持久化 (200)", am_ok.status_code == 200 and am_ok.json()["audio_mode"] == "first_frame_tts")
    pg_r = tc.get("/api/dramas/%d/episodes/1/progress" % pid, headers=hdr)
    check("分集进度返回持久化 audio_mode", pg_r.status_code == 200 and pg_r.json().get("audio_mode") == "first_frame_tts")

    # 验证 M13 持久化 DB Worker 队列：入队 → 单飞防重 → DB 取消
    os.environ["AADO_USE_WORKER_QUEUE"] = "1"
    try:
        ap1 = tc.post("/api/dramas/%d/episodes/1/auto-produce" % pid, headers=hdr)
        check("外部 Worker 模式下 auto-produce 持久化入队", ap1.status_code == 200 and ap1.json().get("started") is True and ap1.json().get("job_id") is not None, str(ap1.json()))
        ap2 = tc.post("/api/dramas/%d/episodes/1/auto-produce" % pid, headers=hdr)
        check("持久化队列单飞防重拦住重复启动", ap2.status_code == 200 and ap2.json().get("already_running") is True, str(ap2.json()))
        ap_st = tc.get("/api/dramas/%d/episodes/1/auto-produce/status" % pid, headers=hdr).json()
        check("auto-produce/status 从 DB 返回 queued/running 状态", ap_st.get("worker_backed") is True and ap_st.get("queue_status") == "queued", str(ap_st))
        ap_cn = tc.post("/api/dramas/%d/episodes/1/auto-produce/cancel" % pid, headers=hdr).json()
        check("取消排队中任务后 DB 状态置为 cancelled", ap_cn.get("cancelled") is True and ap_cn["state"].get("status") == "cancelled", str(ap_cn))
    finally:
        os.environ.pop("AADO_USE_WORKER_QUEUE", None)

    # 验证 M11 诚实 QC 报告（无实测 MP4 时不伪造 pass，硬件 ΔE/PSE 始终标 not_verified）
    qc_r = tc.get("/api/dramas/%d/qc-report" % pid, headers=hdr).json()
    check("QC 报告 v2.0 诚实标注 media_probed=False 与 not_verified",
          qc_r.get("report_version") == "2.0" and qc_r.get("media_probed") is False and qc_r["summary"].get("not_verified", 0) >= 5,
          str(qc_r.get("summary")))
    hw_item = next((x for x in qc_r.get("items", []) if "ΔE" in x.get("item", "")), {})
    check("硬件 ΔE/PSE 未测项诚实标 not_verified（不冒充通过）", hw_item.get("verdict") == "not_verified", str(hw_item))
finally:
    try:
        os.unlink(tmp_db.name)
    except OSError:
        pass

total = _total[0]
passed = total - len(_failed)
print(json.dumps({"module": "pipeline-reliability-audit", "total": total, "pass": passed, "fail": len(_failed)}, ensure_ascii=False))
if _failed:
    for f in _failed:
        print("  - %s" % f, file=sys.stderr)
    sys.exit(1)
print("PASS", total)
sys.exit(0)
