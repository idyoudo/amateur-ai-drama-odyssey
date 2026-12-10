#!/usr/bin/env python3
"""M14/M17 全量大模型接口调用日志与分析看板独立验证脚本（含评审对抗式回归用例）。

覆盖：
1. 防膨胀裁剪（超大 base64 / 二进制音视频 / 超长剧本 / 密钥与凭据 URL 脱敏，单条 JSON 严控 ≤ 2048 字节）。
2. 异常与畸形数据隔离（畸形 usage='N/A' 不炸已扣费调用；正则不误判 'max_tokens 512' 为 HTTP 512；Bearer/query 凭据脱敏）。
3. 文件 SQLite 外层未提交写事务共存（非阻塞后台写库队列 + 独立连接池，绝不自死锁且 0 丢日志）。
4. 全适配器透明插桩（不破坏 isinstance；文本/出图/配音/异步视频 submit + 终态 query + 跳过 running 噪音 + 失败/超时捕获）。
5. VLM 审片埋点（严禁落 base64 图像；在 default_action='auto_produce' 下仍保留门禁专属 action）。
6. 多线程并发跨项目 ContextVar 严格隔离（0 串项目污染）。
7. FastAPI 端到端路由（/dramas/{id}/script/rewrite 含 sync_shots=True、不含 project_id 的 /shots/{id}/video & /video/refresh & /candidates）、多维筛选（含 project_id=None、shot_id、日期/翻页）与防公式注入 CSV 导出。
"""
import json
import os
import sys
import tempfile
import threading
import time
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

_tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp.close()
os.environ["DATABASE_URL"] = "sqlite:///" + _tmp.name
os.environ["ADMIN_USERNAME"] = "admin"
os.environ["ADMIN_PASSWORD"] = "test-password"
os.environ["SECRET_KEY"] = "test-secret"

passed = 0
failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
    else:
        failed += 1
        print("FAIL:", name, detail)


def main():
    from PIL import Image
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import sessionmaker

    from film.jobs import call_logs as jobs_call_logs
    from film.jobs import db as jobs_db
    from film.qc import vlm_judge
    from film.suppliers import adapter as sup_adapter
    from film.suppliers import adapters as sup_adapters
    from film.suppliers import call_logger as cl

    # 1. 防膨胀、脱敏与正则边界测试
    huge_b64 = "data:image/jpeg;base64," + ("A" * 200000)
    huge_text = "超长剧本正文" * 20000
    raw_bin = b"\x00\xff" * 100000
    capped = cl.cap_json_bytes({
        "img": huge_b64,
        "script": huge_text,
        "video_blob": raw_bin,
        "api_key": "sk-top-secret-12345",
        "x-goog-api-key": "goog-secret-999",
        "nested": {"list": ["x" * 500 for _ in range(30)]},
    })
    ser = json.dumps(capped, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    check("防膨胀：JSON 严格 ≤ 2048 字节", len(ser) <= 2048, f"len={len(ser)}")
    check("防膨胀：base64 Data URI 被替换为占位符", "AAAA" not in ser.decode("utf-8") and "data_uri" in str(capped.get("img")))
    check("防膨胀：二进制字节被替换为长度占位", str(capped.get("video_blob")).startswith("<bytes:"))
    check("安全脱敏：api_key / x-goog-api-key 不明文落库",
          "sk-top-secret" not in ser.decode("utf-8") and "goog-secret" not in ser.decode("utf-8"))
    check("endpoint 去查询串脱敏",
          cl.sanitize_endpoint("https://api.example.com/v1/chat?key=secret#frag") == "https://api.example.com/v1/chat")

    # 1b. 错误正则与凭据脱敏测试
    st_512, hs_512, ec_512, em_512, _ = cl.summarize_exception(ValueError("max_tokens 512 exceeded"))
    check("非 HTTP 数字 512 不误判为 HTTP 512", hs_512 is None and ec_512 == "ValueError", f"hs={hs_512} ec={ec_512}")
    st_sec, hs_sec, _, em_sec, _ = cl.summarize_exception(
        RuntimeError("HTTP 401 failed for https://api.x.com/v1?api_key=MYSECRET99 header Bearer tok_abcdef123456")
    )
    check("HTTP 401 精准识别且错误消息脱敏 Bearer 与 api_key",
          hs_sec == 401 and "MYSECRET99" not in em_sec and "tok_abcdef123456" not in em_sec, em_sec)

    # 2. 文件型 SQLite（验证真实 WAL + 外层未提交写事务共存，不自死锁）
    file_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    file_db.close()
    file_db_url = "sqlite:///" + file_db.name
    engine = create_engine(file_db_url, connect_args={"check_same_thread": False})
    jobs_db.configure_sqlite_pragmas(engine)
    jobs_db.ensure_schema_upgrades(engine)
    SF = sessionmaker(bind=engine, expire_on_commit=False)

    with SF() as s:
        p1 = jobs_db.Project(title="=HYPERLINK(\"http://bad\")回声剧", logline="悬疑短剧", platform="短剧平台", rating="全龄", genre="悬疑")
        p2 = jobs_db.Project(title="破晓测试剧", logline="奇幻短剧", platform="短剧平台", rating="全龄", genre="奇幻")
        s.add_all([p1, p2])
        s.commit()
        pid1, pid2 = p1.id, p2.id

    prev_sink = cl.get_log_sink()
    test_sink = jobs_call_logs.make_db_log_sink(SF, db_url=file_db_url)
    cl.set_log_sink(test_sink)

    class _FakeResp:
        def __init__(self, status_code=200, data=None, content=b"", text=""):
            self.status_code = status_code
            self._data = data if data is not None else {}
            self.content = content
            self.text = text or json.dumps(self._data, ensure_ascii=False)
            self.headers = {}

        def json(self):
            return self._data

    try:
        # 2a. 验证 isinstance 未被插桩破坏
        ad_txt = sup_adapter.make_adapter("text", {"api_key": "k", "api_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "model": "qwen4-max"})
        ad_img = sup_adapter.make_adapter("image", {"api_key": "k", "api_url": "https://ark.cn-beijing.volces.com/api/v3", "model": "doubao-seedream-5-0"})
        ad_tts = sup_adapter.make_adapter("tts", {"api_key": "k", "api_url": "https://api.openai.com/v1", "model": "tts-1"})
        ad_vid = sup_adapter.make_adapter("video", {"api_key": "k", "api_url": "https://ark.cn-beijing.volces.com/api/v3", "model": "doubao-seedance-2-5-260628"})
        check("isinstance 保持 OpenAICompatText", isinstance(ad_txt, sup_adapters.OpenAICompatText))
        check("isinstance 保持 VolcengineSeedreamImageProvider", isinstance(ad_img, sup_adapters.VolcengineSeedreamImageProvider))
        check("isinstance 保持 OpenAICompatTTS", isinstance(ad_tts, sup_adapters.OpenAICompatTTS))
        check("isinstance 保持 VolcengineSeedanceProvider", isinstance(ad_vid, sup_adapters.VolcengineSeedanceProvider))

        # 2b. 文件 SQLite 写锁共存测试：外层持有未提交写事务时调用模型，绝不自死锁且不丢日志
        fake_text_resp = _FakeResp(200, {
            "id": "chatcmpl-001",
            "model": "qwen4-max",
            "choices": [{"finish_reason": "stop", "message": {"content": "第1场 暴雨夜" + ("台词内容" * 5000)}}],
            "usage": {"prompt_tokens": 1200, "completion_tokens": 800, "total_tokens": 2000,
                      "prompt_tokens_details": {"cached_tokens": 600}},
        })
        t_lock0 = time.monotonic()
        with SF() as outer_s:
            outer_s.add(jobs_db.Shot(project_id=pid1, episode_id=1, shot_no=99, prompt="锁测试"))
            outer_s.flush()  # 持有 SQLite 写锁且未 commit
            with cl.call_context(project_id=pid1, episode_id=1, action="script_rewrite", replace=True):
                with mock.patch("httpx.post", return_value=fake_text_resp):
                    res = ad_txt.submit({"system_prompt": "你是编剧", "prompt": "写第1集", "json_mode": True})
                ad_txt.query("text-ok")
            outer_s.commit()
        lock_elapsed = time.monotonic() - t_lock0
        check("文件 SQLite 外层未提交写事务共存不自死锁（<2s）", res.get("status") == "done" and lock_elapsed < 2.0, f"sec={lock_elapsed:.2f}")

        # 2c. 畸形 usage 负样本：绝不炸崩已成功并扣费的模型调用
        malformed_resp = _FakeResp(200, {
            "id": "chatcmpl-bad-usage", "model": "qwen4-max",
            "choices": [{"finish_reason": "stop", "message": {"content": "正常回复"}}],
            "usage": {"prompt_tokens": "N/A", "completion_tokens": None, "video_duration": "bad"},
        })
        with cl.call_context(project_id=pid1, episode_id=1, action="malformed_usage_test", replace=True):
            with mock.patch("httpx.post", return_value=malformed_resp):
                res_m = ad_txt.submit({"prompt": "畸形 usage 容错"})
        check("畸形 usage='N/A' 不中断模型返回", res_m.get("status") == "done")

        # 2d. TTS 成功调用（带大块二进制 audio_bytes，确认不入库二进制）
        with cl.call_context(project_id=pid1, episode_id=1, shot_id=101, action="shot_voice", replace=True):
            with mock.patch("httpx.post", return_value=_FakeResp(200, content=b"ID3" + (b"\x55" * 120000))):
                tts_res = ad_tts.submit({"prompt": "你好世界，这是一句台词", "voice": "alloy"})
            check("TTS 返回正常", len(tts_res.get("audio_bytes") or b"") == 120003)

        # 2e. 异步视频 submit + running 跳过 + done/failed 终态入库
        with cl.call_context(project_id=pid1, episode_id=1, shot_id=101, action="shot_video", replace=True):
            with mock.patch("httpx.post", return_value=_FakeResp(200, {"id": "cgt-task-999"})):
                vsub = ad_vid.submit({"prompt": "雨夜街头特写", "reference_images": [huge_b64], "duration": 5})
            check("视频提交返回 task_id", vsub.get("task_id") == "cgt-task-999")

        with cl.call_context(project_id=pid1, episode_id=1, shot_id=101, action="shot_video_poll", replace=True):
            with mock.patch("httpx.get", return_value=_FakeResp(200, {"id": "cgt-task-999", "status": "running"})):
                ad_vid.query("cgt-task-999")
            with mock.patch("httpx.get", return_value=_FakeResp(200, {
                "id": "cgt-task-999", "status": "succeeded",
                "content": {"video_url": "https://cdn.example.com/v/999.mp4?token=" + ("z" * 400)},
                "usage": {"video_duration": 5.0},
            })):
                vq_done = ad_vid.query("cgt-task-999")
            check("视频轮询完成", vq_done.get("status") == "done")

            with mock.patch("httpx.get", return_value=_FakeResp(200, {
                "id": "cgt-task-err", "status": "failed",
                "error": {"code": "SetLimitExceeded", "message": "安心体验模式额度已达上限"},
            })):
                vq_fail = ad_vid.query("cgt-task-err")
            check("视频异步失败返回 failed", vq_fail.get("status") == "failed")

        # 2f. 异常/超时调用归属项目 2
        with cl.call_context(project_id=pid2, episode_id=2, action="shot_batch", replace=True):
            with mock.patch("httpx.post", return_value=_FakeResp(403, {"error": {"code": "SetLimitExceeded", "message": "quota exceeded"}})):
                raised_402 = False
                try:
                    ad_img.submit({"prompt": "画一张图", "n": 1})
                except sup_adapters.ProviderError as pe:
                    raised_402 = (pe.status_code == 402)
                check("Seedream 余额不足仍抛 402 ProviderError", raised_402)

            with mock.patch("httpx.post", side_effect=TimeoutError("The read operation timed out")):
                raised_to = False
                try:
                    ad_txt.submit({"prompt": "超时测试"})
                except sup_adapters.ProviderError:
                    raised_to = True
                check("超时异常透明抛出", raised_to)

        # 2g. VLM 视觉审片在 default_action='auto_produce' 下保留门禁 action，且不落 base64
        with cl.call_context(project_id=pid2, episode_id=2, shot_id=205, default_action="auto_produce", replace=True):
            im = Image.new("RGB", (64, 64), (120, 140, 160))
            vlm_resp = _FakeResp(200, {
                "choices": [{"message": {"content": json.dumps({
                    "verdict": "pass", "score": 91, "defects": [], "reasons": ["构图良好"], "rewrite_hint": ""
                }, ensure_ascii=False)}}],
                "usage": {"prompt_tokens": 350, "completion_tokens": 80, "total_tokens": 430},
            })
            with mock.patch("httpx.post", return_value=vlm_resp):
                parsed, err, usage = vlm_judge._call_vlm_json(
                    im, "sys", "user",
                    {"api_key": "k", "api_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "model": "qwen4-max"},
                    gate_name="A1:character_appeal_vlm",
                )
            check("VLM 调用解析成功", parsed is not None and parsed.get("score") == 91)

        # 2h. 全局无项目（Playground，project_id=None）调用
        with cl.call_context(action="playground_text", replace=True):
            with mock.patch("httpx.post", return_value=fake_text_resp):
                ad_txt.submit({"prompt": "全局测试"})

        # 2i. 多线程并发跨项目 ContextVar 严格隔离（10 轮双线程并发，0 串项目）
        def _worker_thread(pid_val, act_val):
            for _ in range(5):
                with cl.call_context(project_id=pid_val, action=act_val, replace=True):
                    time.sleep(0.002)
                    ad_txt.submit({"prompt": f"thread-{pid_val}"})

        with mock.patch("httpx.post", return_value=fake_text_resp):
            th1 = threading.Thread(target=_worker_thread, args=(pid1, "thread_p1"))
            th2 = threading.Thread(target=_worker_thread, args=(pid2, "thread_p2"))
            th1.start()
            th2.start()
            th1.join(timeout=5.0)
            th2.join(timeout=5.0)

        # 2j. Sink 故障隔离：写日志异常绝不中断模型调用
        cl.set_log_sink(lambda _rec: (_ for _ in ()).throw(RuntimeError("DB down")))
        with mock.patch("httpx.post", return_value=fake_text_resp):
            res_iso = ad_txt.submit({"prompt": "容错测试"})
        check("Sink 异常不影响业务返回", res_iso.get("status") == "done")
        cl.set_log_sink(test_sink)

        check("后台异步写库队列 flush 成功", test_sink.flush(timeout=5.0))

        # 3. 校验落库行数、隔离性与字段完整性
        with SF() as s:
            rows = s.scalars(select(jobs_db.ModelCallLog).order_by(jobs_db.ModelCallLog.id.asc())).all()
            # 期望 20 条：p1(script_rewrite, malformed_usage, tts, vid_sub, vid_done, vid_fail, 5*thread_p1 = 11)
            # + p2(img_402, txt_timeout, vlm, 5*thread_p2 = 8) + global(playground_text = 1) = 20
            check("精准记录 20 条调用日志（含并发线程与全局调用，跳过 running 与同步 query）", len(rows) == 20, f"got={len(rows)}")
            for r in rows:
                check(f"row#{r.id} 含有效日期 YYYY-MM-DD", len(r.call_date or "") == 10 and r.call_date[4] == "-")
                check(f"row#{r.id} started_at <= ended_at", r.started_at is not None and r.ended_at is not None and r.started_at <= r.ended_at)
                rs_bytes = len(json.dumps(r.result_summary or {}, ensure_ascii=False).encode("utf-8"))
                rq_bytes = len(json.dumps(r.request_summary or {}, ensure_ascii=False).encode("utf-8"))
                check(f"row#{r.id} result_summary ≤ 2048B", rs_bytes <= 2048, f"bytes={rs_bytes}")
                check(f"row#{r.id} request_summary ≤ 2048B", rq_bytes <= 2048, f"bytes={rq_bytes}")
                check(f"row#{r.id} 无 base64 污染", "AAAA" not in json.dumps(r.request_summary or {}) and "AAAA" not in json.dumps(r.result_summary or {}))

            th1_rows = [r for r in rows if r.action == "thread_p1"]
            th2_rows = [r for r in rows if r.action == "thread_p2"]
            check("多线程隔离：thread_p1 全部归属项目 1", len(th1_rows) == 5 and all(r.project_id == pid1 for r in th1_rows))
            check("多线程隔离：thread_p2 全部归属项目 2", len(th2_rows) == 5 and all(r.project_id == pid2 for r in th2_rows))

            vlm_row = [r for r in rows if r.kind == "vlm"][0]
            check("VLM 在 default_action='auto_produce' 下保留门禁专属 action",
                  vlm_row.action.startswith("vlm_gate_a1") and vlm_row.result_summary.get("score") == 91,
                  f"action={vlm_row.action}")

            tts_row = [r for r in rows if r.kind == "tts"][0]
            check("TTS 日志记录字节数不存二进制", tts_row.result_summary.get("audio_bytes") == 120003)

            # 4. 多维分析（含 project_id=None、shot_id 过滤、日期/翻页/防公式注入 CSV）
            an_all = jobs_call_logs.analyze_model_call_logs(s)
            check("全站分析 total_calls=20, error_calls=3",
                  an_all["overview"]["total_calls"] == 20 and an_all["overview"]["error_calls"] == 3,
                  str(an_all["overview"]))
            check("全站按项目含 project_id=None（全局 / Playground）",
                  len(an_all["by_project"]) == 3 and any(p["project_id"] is None for p in an_all["by_project"]))

            an_shot = jobs_call_logs.analyze_model_call_logs(s, project_id=pid1, shot_id=101)
            check("按 shot_id=101 过滤聚合准确（tts + vid_sub + vid_done + vid_fail = 4）",
                  an_shot["overview"]["total_calls"] == 4, str(an_shot["overview"]))

            ls_page = jobs_call_logs.query_model_call_logs(s, project_id=pid1, status="success", limit=3, offset=2)
            check("分页与状态过滤准确", len(ls_page["items"]) == 3 and ls_page["total"] >= 7)

            csv_out = jobs_call_logs.export_model_call_logs_csv(s, project_id=pid1)
            check("CSV 带 UTF-8 BOM 且防御公式注入（=HYPERLINK 前缀单引号）",
                  csv_out.startswith("\ufeff") and "'=HYPERLINK" in csv_out, csv_out[:300])

        # 5. FastAPI 端到端路由（含不含 project_id 的 /api/shots/{id}/... 与 sync_shots=True）
        from fastapi.testclient import TestClient
        from apps.api import main as api_main

        api_sink = jobs_call_logs.make_db_log_sink(api_main.Session, db_url=api_main.DATABASE_URL)
        cl.set_log_sink(api_sink)

        client = TestClient(api_main.app)
        login_r = client.post("/api/auth/login", json={
            "username": api_main.ADMIN_USERNAME,
            "password": api_main.ADMIN_PASSWORD,
        })
        check("API 登录成功", login_r.status_code == 200)
        hdrs = {"Authorization": "Bearer " + login_r.json()["token"]}

        pr = client.post("/api/dramas", json={
            "title": "日志接口联调剧", "logline": "测试调用日志接口",
            "platform": "短剧平台", "rating": "全龄", "genre": "悬疑",
            "episodes": 2, "minutes": 5,
        }, headers=hdrs)
        check("API 创建项目成功", pr.status_code == 200, pr.text[:200])
        api_pid = pr.json()["id"]

        # 5a. /api/dramas/{id}/script/rewrite (sync_shots=True) 触发剧本 + 导演分镜双调用
        orig_cfg = dict(api_main._model_config)
        api_main._model_config["text"] = {
            "api_key": "sk-test", "api_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "model": "qwen4-max",
        }
        api_main._model_config["video"] = {
            "api_key": "sk-test", "api_url": "https://ark.cn-beijing.volces.com/api/v3", "model": "doubao-seedance-2-5-260628",
        }
        api_main._model_config["image"] = {
            "api_key": "sk-test", "api_url": "https://ark.cn-beijing.volces.com/api/v3", "model": "doubao-seedream-5-0",
        }
        try:
            script_json_resp = _FakeResp(200, {
                "id": "chatcmpl-script-1", "model": "qwen4-max",
                "choices": [{"finish_reason": "stop", "message": {"content": json.dumps({
                    "scenes": [{"number": 1, "location": "雨夜街角", "time_of_day": "夜", "weather": "雨",
                                "goal": "寻人", "conflict": "遭拦截", "result": "逃脱",
                                "event": "雨夜追逐", "dialogue": "快跑！", "characters": ["林默"]}],
                    "characters": [], "locations": [],
                }, ensure_ascii=False)}}],
                "usage": {"prompt_tokens": 500, "completion_tokens": 300, "total_tokens": 800},
            })
            with mock.patch("httpx.post", return_value=script_json_resp):
                rw_r = client.post(f"/api/dramas/{api_pid}/script/rewrite",
                                   json={"episode": 1, "sync_shots": True, "enable_table_read": False},
                                   headers=hdrs)
            check("HTTP 路由精写剧本(sync_shots=True)返回 200", rw_r.status_code == 200, rw_r.text[:200])

            # 5b. 路径不含 project_id 的镜头级路由：/api/shots/{id}/video + /video/refresh
            with api_main.Session() as s_sh:
                sh_row = jobs_db.Shot(project_id=api_pid, episode_id=1, shot_no=1, prompt="雨夜奔跑镜头", duration=5)
                s_sh.add(sh_row)
                s_sh.commit()
                sh_id = sh_row.id

            with mock.patch("httpx.post", return_value=_FakeResp(200, {"id": "vid-route-001"})):
                rv_sub = client.post(f"/api/shots/{sh_id}/video", json={}, headers=hdrs)
            check("POST /api/shots/{id}/video 返回 200", rv_sub.status_code == 200, rv_sub.text[:200])

            with mock.patch("httpx.get", return_value=_FakeResp(200, {
                "id": "vid-route-001", "status": "failed",
                "error": {"code": "BadPrompt", "message": "提示词审核未通过"},
            })):
                rv_poll = client.post(f"/api/shots/{sh_id}/video/refresh", headers=hdrs)
            check("POST /api/shots/{id}/video/refresh 返回 200", rv_poll.status_code == 200, rv_poll.text[:200])
        finally:
            api_main._model_config.clear()
            api_main._model_config.update(orig_cfg)

        check("API 异步日志队列 flush 成功", api_sink.flush(timeout=5.0))

        r_ls = client.get(f"/api/dramas/{api_pid}/model-logs", headers=hdrs)
        items_api = r_ls.json().get("items") or []
        acts_api = {it["action"] for it in items_api}
        check("项目日志含 script_rewrite / shot_video / shot_video_poll 且 100% 归属 api_pid",
              r_ls.status_code == 200
              and all(it["project_id"] == api_pid for it in items_api)
              and {"script_rewrite", "shot_video", "shot_video_poll"}.issubset(acts_api),
              f"acts={acts_api}")

        shot_items = [it for it in items_api if it["shot_id"] == sh_id]
        check("不含 project_id 的 /api/shots/{id} 路由精准反查并落库 project_id + shot_id",
              len(shot_items) == 2 and {it["operation"] for it in shot_items} == {"submit", "query"},
              str(shot_items))

        r_an = client.get(f"/api/dramas/{api_pid}/model-logs/analytics", params={"shot_id": sh_id}, headers=hdrs)
        check("GET /api/dramas/{id}/model-logs/analytics 支持 shot_id 过滤",
              r_an.status_code == 200 and r_an.json()["overview"]["total_calls"] == 2,
              r_an.text[:200])

        r_csv = client.get("/api/model-logs/export", params={"project_id": api_pid, "shot_id": sh_id}, headers=hdrs)
        check("GET /api/model-logs/export 返回 CSV 且含 shot_video",
              r_csv.status_code == 200 and "text/csv" in r_csv.headers.get("content-type", "")
              and "shot_video" in r_csv.text)

        api_sink.close()
    finally:
        cl.set_log_sink(prev_sink)
        test_sink.close()
        engine.dispose()
        for pth in (_tmp.name, file_db.name):
            for suf in ("", "-wal", "-shm"):
                try:
                    os.unlink(pth + suf)
                except OSError:
                    pass

    print(json.dumps({"module": "M14-M17-model-call-logs", "total": passed + failed, "pass": passed, "fail": failed}, ensure_ascii=False))
    if failed:
        sys.exit(1)
    print(f"PASS {passed}")


if __name__ == "__main__":
    main()
