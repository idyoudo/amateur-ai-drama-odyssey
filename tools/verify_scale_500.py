#!/usr/bin/env python3
"""500 集工业级长篇规模压力复测（0 付费成本：20 万字小说 + 500 集 + 12,500 镜 + 25,000 用量行）。"""
import json
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

# 使用独立临时库，不污染任何持久化数据
_TMP_DIR = tempfile.TemporaryDirectory(prefix="aado_scale500_")
os.environ["DATABASE_URL"] = "sqlite:///%s" % os.path.join(_TMP_DIR.name, "scale500.db")
os.environ["ADMIN_USERNAME"] = "admin"
os.environ["ADMIN_PASSWORD"] = "scale-test-pw"
os.environ["SECRET_KEY"] = "scale-test-secret"

from fastapi.testclient import TestClient

from apps.api import main as api_main
from film import memory as mem_mod, season_planner
from film.jobs import db as jobs_db

_total = [0]
_failed = []


def check(name, cond, detail=""):
    _total[0] += 1
    if not cond:
        _failed.append("%s (%s)" % (name, detail) if detail else name)


# ---------------- 1. 构造 20 万字中文长篇小说（100 章 × ~2000 字） ----------------
chapters_txt = []
for ch in range(1, 101):
    paras = ["第%d章 暗潮涌动与铁证交锋" % ch]
    for p_i in range(1, 29):
        if p_i == 14:
            paras.append("暴雨倾盆而下，林沉猛地甩出十年前的血书铁证，满座权贵脸色骤变，反派会长厉声喝令封锁全场，枪口瞬间对准了他的眉心！")
        else:
            paras.append("第%d章第%d段：都市霓虹在湿冷雨幕中折射出锐利寒光，林沉不动声色地推演着棋局每一步，暗处各方势力正悄然收网，危机步步逼近，每一秒都决定生死存亡。" % (ch, p_i))
    chapters_txt.append("\n".join(paras))
NOVEL_200K = "\n\n".join(chapters_txt)
check("构造 20 万字长篇原著成功", len(NOVEL_200K) >= 200000, "chars=%d" % len(NOVEL_200K))

# ---------------- 2. 确定性 500 集分季规划（0 付费调用） ----------------
t0 = time.perf_counter()
plan = season_planner.plan_season(NOVEL_200K, total_episodes=500, target_episode_seconds=180, arc_size=10)
plan_ms = (time.perf_counter() - t0) * 1000.0
eps = plan["episodes"]
check("500 集规划耗时 < 1000ms", plan_ms < 1000.0, "%.1fms" % plan_ms)
check("精确生成 500 集 × 50 Arc", len(eps) == 500 and len(plan["arcs"]) == 50, "eps=%d arcs=%d" % (len(eps), len(plan["arcs"])))

# 连续无缝校验：0 重叠、0 丢字、单调递增
contiguous_ok = True
prev_end = 0
for ep in eps:
    cs, ce = ep["char_start"], ep["char_end"]
    if cs != prev_end or ce <= cs:
        contiguous_ok = False
        break
    prev_end = ce
check("500 集切段 0 重叠 0 漏字（覆盖 100% 原文）", contiguous_ok and prev_end == len(NOVEL_200K),
      "prev_end=%d novel=%d" % (prev_end, len(NOVEL_200K)))

# ---------------- 3. O(1) 滚动记忆 500 集压测（Ep480 / Ep50 ≤ 1.15） ----------------
rm = mem_mod.init_rolling_memory(
    world_bible="现代都市悬疑：少年林沉携十年前血案真相逆袭破局，对抗暗网财团。",
    pinned_entities=["林沉", "神秘会长", "苏晚"],
)
len_ep50 = 0
len_ep480 = 0
for ep_i in range(1, 501):
    rm = mem_mod.advance_rolling_memory(
        rm,
        ep_i,
        ep_outline={
            "ending_cliffhanger": "第%d集卡点：暗门后竟露出第%d号秘密金库！" % (ep_i, ep_i),
            "scenes": [{"event": "第%d集雨夜激战，林沉反杀第%d路杀手" % (ep_i, ep_i),
                        "dialogue": [{"speaker": "林沉", "line": "来吧！"}, {"speaker": "龙套%d" % ep_i, "line": "拦住他！"}]}],
        },
        entities_seen={"林沉": "觉醒第%d阶" % ep_i, "配角%d" % ep_i: "退场"},
        new_hooks=["伏笔%d：密钥碎片下落" % ep_i],
    )
    if ep_i == 50:
        len_ep50 = len(mem_mod.assemble_rolling_context(rm, active_entities=["林沉"]))
    elif ep_i == 480:
        len_ep480 = len(mem_mod.assemble_rolling_context(rm, active_entities=["林沉"]))

ratio = float(len_ep480) / float(max(1, len_ep50))
check("O(1) 滚动记忆：Ep480/Ep50 ≤ 1.15 且 ≤ 2400 字",
      ratio <= 1.15 and len_ep480 <= 2400 and mem_mod.validate_rolling_memory(rm) == [],
      "ep50=%d ep480=%d ratio=%.2f" % (len_ep50, len_ep480, ratio))
check("核心主角永不从滚动记忆账本淘汰",
      all(n in rm["entity_ledger"] for n in ("林沉", "神秘会长", "苏晚")))

# ---------------- 4. API + 数据库 12,500 镜 / 25,000 用量行压测 ----------------
client = TestClient(api_main.app)
r_login = client.post("/api/auth/login", json={"username": "admin", "password": "scale-test-pw"})
check("压测登录成功", r_login.status_code == 200 and bool(r_login.json().get("token")))
H = {"Authorization": "Bearer " + r_login.json()["token"]}

# 4a. 导入 20 万字小说并立项 500 集 × 4 分钟
import base64 as _b64
r_nov = client.post("/api/novels/import", headers=H, json={
    "filename": "scale200k.txt",
    "content_b64": _b64.b64encode(NOVEL_200K.encode("utf-8")).decode("ascii"),
})
check("导入 20 万字小说成功", r_nov.status_code == 200, str(r_nov.status_code) + " " + r_nov.text[:100])
nov_id = r_nov.json().get("novel_id") or r_nov.json().get("id")

r_proj = client.post("/api/dramas", headers=H, json={
    "title": "五百集工业压测剧",
    "logline": "都市悬疑 500 集工业长篇全链路基准测试",
    "platform": "红果漫剧",
    "rating": "12+",
    "genre": "悬疑",
    "episodes": 500,
    "episode_seconds": 240,
    "aspect": "9:16",
    "source_type": "novel",
    "source_meta": {"novel_id": nov_id, "style_key": "guoman_3d"},
})
check("立项 500 集 × 4 分钟(240s) 成功", r_proj.status_code == 200 and r_proj.json()["episode_seconds"] == 240,
      str(r_proj.status_code) + " " + r_proj.text[:120])
pid = r_proj.json()["id"]

# 4b. 调用 POST /season/plan 落库 500 条 EpisodePlan
t0 = time.perf_counter()
r_plan = client.post("/api/dramas/%d/season/plan" % pid, headers=H, json={"target_episodes": 500, "target_episode_seconds": 180})
api_plan_ms = (time.perf_counter() - t0) * 1000.0
check("POST /season/plan 落库 500 集成功 (<1500ms)",
      r_plan.status_code == 200 and r_plan.json()["total_episodes"] == 500 and api_plan_ms < 1500.0,
      "%.1fms" % api_plan_ms)

# 4c. 批量灌入 12,500 条 Shot（500集×25镜）+ 25,000 条 UsageLog + 1,000 条 Candidate
with api_main.Session() as s:
    shots_bulk = []
    for ep_no in range(1, 501):
        for sh_no in range(1, 26):
            shots_bulk.append({
                "project_id": pid, "episode_id": ep_no, "shot_no": sh_no, "scene_no": (sh_no - 1) // 5 + 1,
                "size": "MCU", "angle": "eye_level", "move": "推", "duration": 3,
                "characters": ["林沉"], "dialogue": "测试台词", "prompt": "测试画面",
                "status": "已生成" if ep_no <= 20 else "待生成",
                "image_key": "/media/image/demo.png" if ep_no <= 20 else None,
                "continuity": {"video_status": "已完成", "voice_url": "/media/audio/a.mp3"} if ep_no <= 5 else {},
            })
    s.execute(jobs_db.Shot.__table__.insert(), shots_bulk)
    usage_bulk = [
        {"project_id": pid, "episode_id": (i % 500) + 1, "kind": ("text" if i % 4 == 0 else "image"),
         "action": "scale_bench", "model": "qwen-max",
         "prompt_tokens": 1200 if i % 4 == 0 else 0, "completion_tokens": 600 if i % 4 == 0 else 0,
         "cached_tokens": 800 if i % 4 == 0 else 0, "total_tokens": 1800 if i % 4 == 0 else 0,
         "image_count": 0 if i % 4 == 0 else 1, "video_seconds": 0.0, "audio_chars": 0,
         "elapsed_ms": 120, "status": "成功"}
        for i in range(25000)
    ]
    s.execute(jobs_db.UsageLog.__table__.insert(), usage_bulk)
    s.commit()

# 4d. 测速热点查询（12,500 镜 + 25,000 用量行下必须 < 250ms）
metrics = {}
for label, url in (
    ("usage_summary", "/api/usage/summary?project_id=%d" % pid),
    ("list_dramas", "/api/dramas?limit=20&offset=0"),
    ("season_arc25", "/api/dramas/%d/season/episodes?arc_no=25&limit=50" % pid),
    ("qc_report", "/api/dramas/%d/qc-report" % pid),
    ("delivery_sheet", "/api/dramas/%d/delivery-sheet" % pid),
):
    t0 = time.perf_counter()
    resp = client.get(url, headers=H)
    ms = round((time.perf_counter() - t0) * 1000.0, 1)
    metrics[label] = ms
    check("热点接口 %s 200 且耗时 < 250ms" % label, resp.status_code == 200 and ms < 250.0, "%.1fms" % ms)

check("delivery_sheet 精确汇总 12,500 镜", client.get("/api/dramas/%d/delivery-sheet" % pid, headers=H).json()["content"]["shots"] == 12500)
check("usage_summary 精确聚合 25,000 行", client.get("/api/usage/summary?project_id=%d" % pid, headers=H).json()["calls"] == 25000)

# 4e. 测试可恢复批次生产 + 预算硬熔断 + 零重复续跑
r_dry = client.post("/api/dramas/%d/season/batch-run" % pid, headers=H, json={
    "ep_start": 1, "ep_end": 5, "stages": ["script", "storyboard"], "budget_cap_cny": 0.25, "dry_run": True
})
check("batch-run dry_run 返回准确费用估算", r_dry.status_code == 200 and r_dry.json()["estimated_cny"] == 0.5)

r_over = client.post("/api/dramas/%d/season/batch-run" % pid, headers=H, json={"ep_start": 1, "ep_end": 25})
check("单批 >20 集安全护栏拦截 (422)", r_over.status_code == 422)

r_bat = client.post("/api/dramas/%d/season/batch-run" % pid, headers=H, json={
    "ep_start": 1, "ep_end": 5, "stages": ["script", "storyboard"], "budget_cap_cny": 0.25
})
bj = r_bat.json()
check("预算硬熔断：0.25 元上限在完成 2 集(0.20元)后精准暂停",
      r_bat.status_code == 200 and bj["status"] == "budget_paused" and bj["completed_eps"] == 2 and bj["spent_cny"] <= 0.25,
      str(bj))

r_res = client.post("/api/dramas/%d/season/batch-runs/%d/resume" % (pid, bj["id"]), headers=H, json={"budget_cap_cny": 1.0})
rj = r_res.json()
check("断点续跑：补齐剩余 3 集且总花费 == 0.50 元（duplicate_paid == 0）",
      r_res.status_code == 200 and rj["status"] == "completed" and rj["completed_eps"] == 5 and rj["spent_cny"] == 0.5,
      str(rj))

# 4f. 12,500 镜 SQL 子查询级联删除压测（零 SQLite 999 参数崩溃）
with api_main.Session() as s:
    t0 = time.perf_counter()
    deleted_n = api_main._delete_shots_cascade(s, pid)
    s.commit()
    del_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    metrics["delete_12500_shots"] = del_ms
    check("级联删除 12,000+ 镜无 999 变量上限崩溃 (<500ms)", deleted_n >= 12000 and del_ms < 500.0,
          "deleted=%d %.1fms" % (deleted_n, del_ms))

_TMP_DIR.cleanup()

total = _total[0]
passed = total - len(_failed)
print(json.dumps({
    "module": "scale-500-benchmark",
    "total": total, "pass": passed, "fail": len(_failed),
    "timings_ms": metrics,
}, ensure_ascii=False))
if _failed:
    for f in _failed:
        print("  - %s" % f, file=sys.stderr)
    sys.exit(1)
print("PASS", total)
sys.exit(0)
