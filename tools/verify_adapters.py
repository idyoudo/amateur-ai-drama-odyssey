#!/usr/bin/env python3
"""真实供应商适配器复测（mock HTTP，不联网）：三段式协议 + 错误分类。"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from film.suppliers import adapters

_t = [0]; _f = []
def check(n, c):
    _t[0] += 1
    if not c: _f.append(n)


class FakeResp:
    def __init__(self, status, payload=None, content=b"", text=""):
        self.status_code = status
        self._p = payload or {}
        self.content = content
        self.text = text or json.dumps(self._p)
    def json(self):
        return self._p


class FakeHttpx:
    """可编程的假 httpx：按 URL 返回预设响应，记录调用。"""
    def __init__(self, post_map=None, get_map=None):
        self.post_map = post_map or {}
        self.get_map = get_map or {}
        self.calls = []
    def post(self, url, json=None, timeout=None, headers=None):
        self.calls.append(("POST", url, json, headers))
        for k, v in self.post_map.items():
            if k in url:
                return v
        return FakeResp(500, text="no mock")
    def get(self, url, timeout=None, headers=None):
        self.calls.append(("GET", url, None, headers))
        for k, v in self.get_map.items():
            if k in url:
                return v
        return FakeResp(500, text="no mock")


def with_httpx(fake):
    sys.modules["httpx"] = fake


# 文本
with_httpx(FakeHttpx(post_map={"chat/completions": FakeResp(200, {"choices": [{"message": {"content": "ok"}}]})}))
tp = adapters.OpenAICompatText("k", "https://api.x/v1", "m")
r = tp.submit({"prompt": "hi"})
check("文本 submit 成功", r["status"] == "done" and r["text"]["choices"])
check("文本带 Bearer 头", any(c[3] and "Bearer k" in c[3].get("Authorization", "") for c in sys.modules["httpx"].calls))

# 文本 4xx → 不可重试
with_httpx(FakeHttpx(post_map={"chat/completions": FakeResp(400, text="bad param")}))
try:
    adapters.OpenAICompatText("k", "https://api.x/v1", "m").submit({"prompt": "x"})
    check("文本 4xx 抛错", False)
except adapters.ProviderError as e:
    check("文本 4xx 不可重试", e.retryable is False)

# 文本 5xx → 可重试
with_httpx(FakeHttpx(post_map={"chat/completions": FakeResp(503)}))
try:
    adapters.OpenAICompatText("k", "https://api.x/v1", "m", max_retries=0).submit({"prompt": "x"})
    check("文本 5xx 抛错", False)
except adapters.ProviderError as e:
    check("文本 5xx 可重试", e.retryable is True)

# 自动重试（首次 503 → 二次 200 成功）
_retry_state = {"n": 0}
class RetryHttpx(FakeHttpx):
    def post(self, url, json=None, timeout=None, headers=None):
        _retry_state["n"] += 1
        if _retry_state["n"] == 1:
            return FakeResp(503, text="busy")
        return FakeResp(200, {"choices": [{"message": {"content": "recovered"}}], "usage": {"total_tokens": 42}})
with_httpx(RetryHttpx())
_orig_sleep = adapters.time.sleep
adapters.time.sleep = lambda _s: None
try:
    rr = adapters.OpenAICompatText("k", "https://api.x/v1", "m", max_retries=2).submit({"prompt": "hi"})
    check("5xx 自动重试成功", rr["status"] == "done" and _retry_state["n"] == 2 and rr["usage"]["total_tokens"] == 42)
finally:
    adapters.time.sleep = _orig_sleep

# 图像
with_httpx(FakeHttpx(post_map={"images/generations": FakeResp(200, {"data": [{"url": "https://img/1.png"}]})}))
ip = adapters.OpenAICompatImage("k", "https://api.x/v1", "m")
r = ip.submit({"prompt": "a cat"})
check("图像 submit 返回 url", r["url"] == "https://img/1.png")
check("图像 download 有 object_key", "object_key" in ip.download(r))

# TTS
with_httpx(FakeHttpx(post_map={"audio/speech": FakeResp(200, content=b"\x00" * 100)}))
tt = adapters.OpenAICompatTTS("k", "https://api.x/v1", "m")
r = tt.submit({"prompt": "你好"})
check("TTS submit 字节数", r["bytes"] == 100)

# 视频异步三段式
with_httpx(FakeHttpx(
    post_map={"videos/generations": FakeResp(200, {"id": "task-1"})},
    get_map={"videos/generations/task-1": FakeResp(200, {"status": "succeeded", "output": {"url": "https://v/1.mp4"}})}))
vp = adapters.AsyncVideoProvider("k", "https://api.x/v1", "m")
sub = vp.submit({"prompt": "shot"})
check("视频 submit 返回 task_id", sub["task_id"] == "task-1" and sub["status"] == "submitted")
q = vp.query("task-1")
check("视频 query done", q["status"] == "done" and q["url"] == "https://v/1.mp4")
check("视频 download 有 object_key", "object_key" in vp.download(q))

# 通用异步（音乐/口型）
with_httpx(FakeHttpx(
    post_map={"music/generations": FakeResp(200, {"id": "m1"})},
    get_map={"music/generations/m1": FakeResp(200, {"status": "complete", "output": {"url": "https://m/1.mp3"}})}))
mp = adapters.AsyncTaskProvider("k", "https://api.x/v1", "m", kind="music", create_path="/music/generations")
sub = mp.submit({"prompt": "cue", "fingerprint": "fp1"})
check("音乐 submit task_id", sub["task_id"] == "m1")
q = mp.query("m1")
check("音乐 query done", q["status"] == "done" and q["url"] == "https://m/1.mp3")

# make_adapter 分发（import 需在 mock 之外）
from film.suppliers.adapter import make_adapter
cfg = {"model": "m", "api_key": "k", "api_url": "https://x/v1"}
check("text 分发真实", type(make_adapter("text", cfg)).__name__ == "OpenAICompatText")
check("video 分发真实", type(make_adapter("video", cfg)).__name__ == "AsyncVideoProvider")
check("music 分发真实", type(make_adapter("music", cfg)).__name__ == "AsyncTaskProvider")
check("未配置回 Mock", type(make_adapter("text", {"model": "", "api_key": ""})).__name__ == "MockProvider")

# 百炼 DashScope 原生适配（图像/视频/语音）
ds_url = "https://llm-test.cn-beijing.maas.aliyuncs.com/api/v1"
check("识别百炼原生 URL", adapters.is_dashscope_native_url(ds_url) is True)
check("兼容模式不误判原生", adapters.is_dashscope_native_url("https://llm-test.cn-beijing.maas.aliyuncs.com/compatible-mode/v1") is False)
check("百炼 image 分发 DashScopeImageProvider",
      type(make_adapter("image", {"model": "wan2.7-image-pro", "api_key": "k", "api_url": ds_url})).__name__ == "DashScopeImageProvider")
check("百炼 video 分发 DashScopeVideoProvider",
      type(make_adapter("video", {"model": "wan3.0-video", "api_key": "k", "api_url": ds_url})).__name__ == "DashScopeVideoProvider")
check("百炼 tts 分发 DashScopeTTSProvider",
      type(make_adapter("tts", {"model": "qwen-audio-3.0-tts-plus", "api_key": "k", "api_url": ds_url})).__name__ == "DashScopeTTSProvider")

with_httpx(FakeHttpx(post_map={
    "multimodal-generation/generation": FakeResp(200, {
        "request_id": "req-img",
        "output": {"choices": [{"message": {"content": [{"type": "image", "image": "https://oss/img.png"}]}}]},
    }),
    "video-generation/video-synthesis": FakeResp(200, {"output": {"task_id": "ds-vid-1", "task_status": "PENDING"}}),
    "audio/tts/SpeechSynthesizer": FakeResp(200, {"output": {"audio": {"id": "a1", "url": "https://oss/v.mp3"}}}),
}, get_map={
    "tasks/ds-vid-1": FakeResp(200, {"output": {"task_id": "ds-vid-1", "task_status": "SUCCEEDED", "video_url": "https://oss/v.mp4"}}),
}))
ds_img = adapters.DashScopeImageProvider("k", ds_url, "wan2.7-image-pro").submit({"prompt": "定妆照"})
check("百炼生图提取 image url", ds_img["url"] == "https://oss/img.png")
ds_vp = adapters.DashScopeVideoProvider("k", ds_url, "wan3.0-video")
ds_vs = ds_vp.submit({"prompt": "雨夜镜头", "reference_images": ["https://oss/img.png"]})
check("百炼视频异步提交 task_id", ds_vs["task_id"] == "ds-vid-1")
ds_vq = ds_vp.query("ds-vid-1")
check("百炼视频轮询提取 video_url", ds_vq["status"] == "done" and ds_vq["url"] == "https://oss/v.mp4")
ds_tts = adapters.DashScopeTTSProvider("k", ds_url, "qwen-audio-3.0-tts-plus").submit({"prompt": "你好"})
check("百炼语音提取 audio url", ds_tts["url"] == "https://oss/v.mp3")

total = _t[0]; passed = total - len(_f)
print(json.dumps({"module": "M17-real-adapters", "total": total, "pass": passed, "fail": len(_f)}, ensure_ascii=False))
sys.exit(1 if _f else 0)
