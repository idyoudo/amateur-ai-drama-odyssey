"""真实供应商适配器（提交/查询/下载三段式）。

- 文本/图像/配音：多数供应商兼容 OpenAI 风格（`/chat/completions`、`/images/generations`、`/audio/speech`）。
- 视频：异步三段式（创建任务 → 轮询状态 → 下载产物）。
- 所有适配器用 httpx；无凭据时由 make_adapter 返回 MockProvider（见 adapter.py）。
依据：PRD/M17.5-F02（屏蔽各供应商差异）、C-13。
"""
import random
import time


class ProviderError(Exception):
    """供应商调用失败（携带可重试性与可选 Retry-After 秒数）。"""

    def __init__(self, message, retryable=True, retry_after=None):
        super().__init__(message)
        self.retryable = retryable
        self.retry_after = retry_after


def _join(base, path):
    return base.rstrip("/") + path


def _parse_retry_after(resp):
    try:
        v = resp.headers.get("retry-after") or resp.headers.get("Retry-After")
        return max(0.5, min(30.0, float(v))) if v else None
    except Exception:  # noqa: BLE001
        return None


def _is_connect_only_exc(exc):
    """仅建连阶段异常可安全重试；ReadTimeout 可能服务端已执行，付费提交绝不盲目双发。"""
    name = type(exc).__name__
    return name in ("ConnectTimeout", "ConnectError", "RemoteProtocolError", "PoolTimeout")


def _with_retry(fn, retries=2, base_delay=1.5):
    """对可重试异常（建连超时/429/5xx）做指数退避+抖动重试；4xx 与 ReadTimeout 不重复付费。"""
    last_err = None
    for attempt in range(retries + 1):
        try:
            return fn()
        except ProviderError as e:
            last_err = e
            if not e.retryable or attempt >= retries:
                raise
            delay = e.retry_after if e.retry_after is not None else (base_delay * (2 ** attempt) + random.uniform(0, 0.4))
            time.sleep(delay)
    raise last_err


class OpenAICompatText:
    """OpenAI 兼容文本生成（chat/completions），内置重试、JSON 模式与 token 统计。"""

    def __init__(self, api_key, api_url, model, timeout=120, max_retries=2):
        self.api_key, self.api_url, self.model = api_key, api_url, model
        self.timeout, self.max_retries = timeout, max_retries
        self._cache = {}

    def submit(self, payload):
        import httpx
        url = _join(self.api_url, "/chat/completions")
        msgs = []
        if payload.get("system_prompt"):
            msgs.append({"role": "system", "content": payload["system_prompt"]})
        msgs.append({"role": "user", "content": payload.get("prompt", "")})
        body = {"model": self.model, "messages": msgs}
        if payload.get("enable_thinking") is False:
            body["enable_thinking"] = False
        if payload.get("json_mode"):
            body["response_format"] = {"type": "json_object"}
        if payload.get("max_tokens"):
            body["max_tokens"] = int(payload["max_tokens"])

        t0 = time.time()

        def _do():
            try:
                r = httpx.post(url, json=body, timeout=self.timeout,
                               headers={"Authorization": "Bearer " + self.api_key})
            except Exception as e:  # noqa: BLE001
                raise ProviderError("文本请求失败：%s" % e, retryable=True)
            if r.status_code >= 500 or r.status_code == 429:
                raise ProviderError("文本供应商 %d" % r.status_code, retryable=True)
            if r.status_code >= 400:
                raise ProviderError("文本供应商 %d：%s" % (r.status_code, r.text[:200]), retryable=False)
            return r.json()

        data = _with_retry(_do, retries=self.max_retries)
        elapsed_ms = int((time.time() - t0) * 1000)
        usage = data.get("usage") or {}
        res = {"task_id": "text-ok", "status": "done", "text": data,
               "usage": usage, "elapsed_ms": elapsed_ms}
        self._cache["text-ok"] = res
        return res

    def query(self, task_id):
        return self._cache.get(task_id) or {"task_id": task_id, "status": "done"}

    def download(self, result):
        return {"object_key": "text/response.json", "data": result.get("text")}


class OpenAICompatImage:
    """OpenAI 兼容图像生成（images/generations）。"""

    def __init__(self, api_key, api_url, model, size="1024x1024", timeout=120):
        self.api_key, self.api_url, self.model = api_key, api_url, model
        self.size, self.timeout = size, timeout

    def submit(self, payload):
        import httpx
        url = _join(self.api_url, "/images/generations")
        body = {"model": self.model, "prompt": payload.get("prompt", ""), "size": self.size, "n": 1}
        try:
            r = httpx.post(url, json=body, timeout=self.timeout,
                           headers={"Authorization": "Bearer " + self.api_key})
        except Exception as e:  # noqa: BLE001
            raise ProviderError("图像请求失败：%s" % e, retryable=True)
        if r.status_code >= 500 or r.status_code == 429:
            raise ProviderError("图像供应商 %d" % r.status_code, retryable=True)
        if r.status_code >= 400:
            raise ProviderError("图像供应商 %d：%s" % (r.status_code, r.text[:200]), retryable=False)
        items = r.json().get("data", [])
        return {"task_id": "image-ok", "status": "done", "url": items[0].get("url") if items else None}

    def query(self, task_id):
        return {"task_id": task_id, "status": "done"}

    def download(self, result):
        return {"object_key": "image/out.png", "url": result.get("url")}


class OpenAICompatTTS:
    """OpenAI 兼容语音合成（audio/speech）。"""

    def __init__(self, api_key, api_url, model, voice="alloy", timeout=60):
        self.api_key, self.api_url, self.model = api_key, api_url, model
        self.voice, self.timeout = voice, timeout

    def submit(self, payload):
        import httpx
        url = _join(self.api_url, "/audio/speech")
        body = {"model": self.model, "input": payload.get("prompt", ""), "voice": self.voice}
        try:
            r = httpx.post(url, json=body, timeout=self.timeout,
                           headers={"Authorization": "Bearer " + self.api_key})
        except Exception as e:  # noqa: BLE001
            raise ProviderError("TTS 请求失败：%s" % e, retryable=True)
        if r.status_code >= 500 or r.status_code == 429:
            raise ProviderError("TTS 供应商 %d" % r.status_code, retryable=True)
        if r.status_code >= 400:
            raise ProviderError("TTS 供应商 %d：%s" % (r.status_code, r.text[:200]), retryable=False)
        return {"task_id": "tts-ok", "status": "done", "bytes": len(r.content)}

    def query(self, task_id):
        return {"task_id": task_id, "status": "done"}

    def download(self, result):
        return {"object_key": "audio/voice.mp3"}


class AsyncVideoProvider:
    """异步视频生成（创建任务 → 轮询 → 下载），适配可灵/Seedance/Vidu 等的通用协议。"""

    def __init__(self, api_key, api_url, model, poll_sec=10, max_polls=60, timeout=60):
        self.api_key, self.api_url, self.model = api_key, api_url, model
        self.poll_sec, self.max_polls, self.timeout = poll_sec, max_polls, timeout

    def submit(self, payload):
        import httpx
        url = _join(self.api_url, "/videos/generations")
        body = {"model": self.model, "prompt": payload.get("prompt", ""),
                "reference_images": payload.get("reference_images", [])}
        if payload.get("audio_url"):
            body["audio_url"] = payload["audio_url"]
        if payload.get("duration"):
            body["duration"] = int(payload["duration"])
        if payload.get("aspect_ratio"):
            body["aspect_ratio"] = payload["aspect_ratio"]
        if payload.get("generate_audio") is not None:
            body["generate_audio"] = bool(payload["generate_audio"])
        try:
            r = httpx.post(url, json=body, timeout=self.timeout,
                           headers={"Authorization": "Bearer " + self.api_key})
        except Exception as e:  # noqa: BLE001
            raise ProviderError("视频提交失败：%s" % e, retryable=True)
        if r.status_code >= 500 or r.status_code == 429:
            raise ProviderError("视频供应商 %d" % r.status_code, retryable=True)
        if r.status_code >= 400:
            raise ProviderError("视频供应商 %d：%s" % (r.status_code, r.text[:200]), retryable=False)
        data = r.json()
        return {"task_id": data.get("id") or data.get("task_id"), "status": "submitted"}

    def query(self, task_id):
        import httpx
        url = _join(self.api_url, "/videos/generations/%s" % task_id)
        r = httpx.get(url, timeout=self.timeout, headers={"Authorization": "Bearer " + self.api_key})
        d = r.json()
        status = d.get("status", "running")
        return {"task_id": task_id, "status": "done" if status in ("succeeded", "done") else status,
                "url": (d.get("output") or {}).get("url") if isinstance(d.get("output"), dict) else d.get("url")}

    def download(self, result):
        return {"object_key": "video/out.mp4", "url": result.get("url")}

    def wait(self, task_id):
        """轮询至完成或超时（供联调使用）。"""
        for _ in range(self.max_polls):
            q = self.query(task_id)
            if q["status"] == "done":
                return q
            time.sleep(self.poll_sec)
        raise ProviderError("视频任务 %s 轮询超时" % task_id, retryable=True)


class AsyncTaskProvider:
    """通用异步任务供应商（音乐 Suno/Mureka、口型 Sync.so 等：创建 → 轮询 → 下载）。

    create_path / query_path 可按供应商调整；默认 `/generations` 与 `/generations/{id}`。
    """

    def __init__(self, api_key, api_url, model, kind="async",
                 create_path="/generations", timeout=60, poll_sec=10, max_polls=60):
        self.api_key, self.api_url, self.model = api_key, api_url, model
        self.kind, self.create_path = kind, create_path
        self.timeout, self.poll_sec, self.max_polls = timeout, poll_sec, max_polls

    def submit(self, payload):
        import httpx
        url = _join(self.api_url, self.create_path)
        body = {"model": self.model, "prompt": payload.get("prompt", "")}
        if payload.get("fingerprint"):
            body["idempotency_key"] = payload["fingerprint"]
        try:
            r = httpx.post(url, json=body, timeout=self.timeout,
                           headers={"Authorization": "Bearer " + self.api_key})
        except Exception as e:  # noqa: BLE001
            raise ProviderError("%s 提交失败：%s" % (self.kind, e), retryable=True)
        if r.status_code >= 500 or r.status_code == 429:
            raise ProviderError("%s 供应商 %d" % (self.kind, r.status_code), retryable=True)
        if r.status_code >= 400:
            raise ProviderError("%s 供应商 %d：%s" % (self.kind, r.status_code, r.text[:200]), retryable=False)
        d = r.json()
        return {"task_id": d.get("id") or d.get("task_id"), "status": "submitted"}

    def query(self, task_id):
        import httpx
        url = _join(self.api_url, self.create_path + "/%s" % task_id)
        r = httpx.get(url, timeout=self.timeout, headers={"Authorization": "Bearer " + self.api_key})
        d = r.json()
        status = d.get("status", "running")
        done = status in ("succeeded", "done", "complete", "completed")
        out = d.get("output") or d.get("result") or {}
        url_out = out.get("url") if isinstance(out, dict) else d.get("url")
        return {"task_id": task_id, "status": "done" if done else status, "url": url_out}

    def download(self, result):
        return {"object_key": "%s/out.bin" % self.kind, "url": result.get("url")}

    def wait(self, task_id):
        for _ in range(self.max_polls):
            q = self.query(task_id)
            if q["status"] == "done":
                return q
            time.sleep(self.poll_sec)
        raise ProviderError("%s 任务 %s 轮询超时" % (self.kind, task_id), retryable=True)


def is_dashscope_native_url(api_url):
    """判断是否使用阿里云百炼 DashScope 原生 /api/v1 端点。"""
    u = (api_url or "").strip().rstrip("/").lower()
    return ("aliyuncs.com" in u) and u.endswith("/api/v1")


class DashScopeImageProvider:
    """阿里云百炼 DashScope 原生多模态生图（wan2.7-image-pro / qwen-image-3.0-pro）。"""

    def __init__(self, api_key, api_url, model, timeout=120):
        self.api_key, self.api_url, self.model, self.timeout = api_key, api_url, model, timeout

    def submit(self, payload):
        import httpx
        url = _join(self.api_url, "/services/aigc/multimodal-generation/generation")
        content = []
        for ref in (payload.get("reference_images") or []):
            if ref:
                content.append({"image": ref})
        content.append({"text": payload.get("prompt", "")})
        body = {
            "model": self.model,
            "input": {"messages": [{"role": "user", "content": content}]},
            "parameters": {"n": int(payload.get("n") or 1)},
        }
        if payload.get("size"):
            body["parameters"]["size"] = payload["size"]
        t0 = time.time()

        def _do():
            try:
                r = httpx.post(url, json=body, timeout=self.timeout,
                               headers={"Authorization": "Bearer " + self.api_key})
            except Exception as e:  # noqa: BLE001
                raise ProviderError("百炼图像请求失败：%s" % e, retryable=_is_connect_only_exc(e))
            if r.status_code >= 500 or r.status_code == 429:
                raise ProviderError("百炼图像供应商 %d" % r.status_code, retryable=True, retry_after=_parse_retry_after(r))
            if r.status_code >= 400:
                raise ProviderError("百炼图像供应商 %d：%s" % (r.status_code, r.text[:200]), retryable=False)
            return r.json()

        data = _with_retry(_do, retries=2)
        elapsed_ms = int((time.time() - t0) * 1000)
        img_urls = []
        choices = (data.get("output") or {}).get("choices") or []
        for ch in choices:
            items = ((ch.get("message") or {}).get("content")) or []
            for it in items:
                if isinstance(it, dict) and it.get("image"):
                    img_urls.append(it["image"])
        img_url = img_urls[0] if img_urls else None
        usage = data.get("usage") or {}
        return {"task_id": data.get("request_id") or "ds-image-ok", "status": "done",
                "url": img_url, "urls": img_urls, "usage": usage,
                "image_count": int(usage.get("image_count") or len(img_urls)),
                "elapsed_ms": elapsed_ms, "raw": data}

    def query(self, task_id):
        return {"task_id": task_id, "status": "done"}

    def download(self, result):
        return {"object_key": "image/dashscope_out.png", "url": result.get("url")}


class DashScopeVideoProvider:
    """阿里云百炼 DashScope 原生异步视频生成（wan3.0-video / happyhorse-1.1-r2v 等）。"""

    def __init__(self, api_key, api_url, model, poll_sec=10, max_polls=90, timeout=60):
        self.api_key, self.api_url, self.model = api_key, api_url, model
        self.poll_sec, self.max_polls, self.timeout = poll_sec, max_polls, timeout

    def submit(self, payload):
        import httpx
        url = _join(self.api_url, "/services/aigc/video-generation/video-synthesis")
        inp = {"prompt": payload.get("prompt", "")}
        refs = payload.get("reference_images") or []
        if refs:
            inp["img_url"] = refs[0]
            if len(refs) > 1:
                inp["reference_images"] = refs
        # Wan 2.5 / 2.6 / 2.7 原生音频驱动（传入公网 audio_url 实现口型 + 表情 + 肢体音画合一）
        audio_url = str(payload.get("audio_url") or "").strip()
        if audio_url.startswith(("http://", "https://")):
            inp["audio_url"] = audio_url
        body = {"model": self.model, "input": inp}
        params = {}
        if payload.get("duration"):
            params["duration"] = int(payload["duration"])
        if payload.get("size"):
            params["size"] = payload["size"]
        if payload.get("resolution"):
            params["resolution"] = payload["resolution"]
        if payload.get("audio") is not None:
            params["audio"] = bool(payload["audio"])
        if payload.get("prompt_extend") is not None:
            params["prompt_extend"] = bool(payload["prompt_extend"])
        if params:
            body["parameters"] = params

        def _do(req_body):
            try:
                r = httpx.post(url, json=req_body, timeout=self.timeout,
                               headers={"Authorization": "Bearer " + self.api_key,
                                        "X-DashScope-Async": "enable"})
            except Exception as e:  # noqa: BLE001
                raise ProviderError("百炼视频提交失败：%s" % e, retryable=_is_connect_only_exc(e))
            if r.status_code >= 500 or r.status_code == 429:
                raise ProviderError("百炼视频供应商 %d" % r.status_code, retryable=True, retry_after=_parse_retry_after(r))
            if r.status_code >= 400:
                raise ProviderError("百炼视频供应商 %d：%s" % (r.status_code, r.text[:200]), retryable=False)
            return r.json()

        audio_driven_used = bool(inp.get("audio_url"))
        try:
            resp_json = _with_retry(lambda: _do(body), retries=2)
        except ProviderError as e:
            # 若旧版模型不支持 audio_url 或 audio 参数（400），自动降级为纯图生视频重试一次
            if audio_driven_used and "400" in str(e):
                fb_inp = dict(inp)
                fb_inp.pop("audio_url", None)
                fb_params = dict(params)
                fb_params.pop("audio", None)
                fb_body = {"model": self.model, "input": fb_inp}
                if fb_params:
                    fb_body["parameters"] = fb_params
                resp_json = _with_retry(lambda: _do(fb_body), retries=1)
                audio_driven_used = False
            else:
                raise
        out = (resp_json.get("output") or {})
        return {"task_id": out.get("task_id"), "status": "submitted", "audio_driven": audio_driven_used}

    def query(self, task_id):
        import httpx
        url = _join(self.api_url, "/tasks/%s" % task_id)

        def _do():
            try:
                r = httpx.get(url, timeout=self.timeout, headers={"Authorization": "Bearer " + self.api_key})
            except Exception as e:  # noqa: BLE001
                raise ProviderError("百炼视频查询网络失败：%s" % e, retryable=True)
            if r.status_code >= 500 or r.status_code == 429:
                raise ProviderError("百炼视频查询 %d" % r.status_code, retryable=True, retry_after=_parse_retry_after(r))
            if r.status_code >= 400:
                raise ProviderError("百炼视频查询 %d：%s" % (r.status_code, r.text[:200]), retryable=False)
            return r.json()

        body_json = _with_retry(_do, retries=2)
        out = dict(body_json.get("output") or {})
        if not out.get("code") and body_json.get("code"):
            out["code"] = body_json.get("code")
        if not out.get("message") and body_json.get("message"):
            out["message"] = body_json.get("message")
        st = str(out.get("task_status") or "RUNNING").upper()
        if st == "SUCCEEDED":
            status = "done"
        elif st in ("FAILED", "CANCELED", "UNKNOWN"):
            status = "failed"
        else:
            status = "running"
        video_url = out.get("video_url") or out.get("url")
        usage = body_json.get("usage") or {}
        return {"task_id": task_id, "status": status, "url": video_url, "usage": usage, "raw": out}

    def download(self, result):
        return {"object_key": "video/dashscope_out.mp4", "url": result.get("url")}

    def wait(self, task_id):
        for _ in range(self.max_polls):
            q = self.query(task_id)
            if q["status"] == "done":
                return q
            if q["status"] == "failed":
                raise ProviderError("百炼视频任务失败：%s" % (q.get("raw") or {}).get("message", task_id), retryable=False)
            time.sleep(self.poll_sec)
        raise ProviderError("百炼视频任务 %s 轮询超时" % task_id, retryable=True)


class DashScopeTTSProvider:
    """阿里云百炼 DashScope 原生语音合成（qwen-audio-3.0-tts-plus）。"""

    def __init__(self, api_key, api_url, model, voice="longanlingxin", fmt="mp3", sample_rate=24000, timeout=60):
        self.api_key, self.api_url, self.model = api_key, api_url, model
        self.voice, self.fmt, self.sample_rate, self.timeout = voice, fmt, sample_rate, timeout

    def submit(self, payload):
        import httpx
        url = _join(self.api_url, "/services/audio/tts/SpeechSynthesizer")
        params = {
            "voice": payload.get("voice") or self.voice,
            "format": payload.get("format") or self.fmt,
            "sample_rate": int(payload.get("sample_rate") or self.sample_rate),
        }
        # CosyVoice v2/v3 情感演戏控制（instruction + 动态语速 rate）
        if payload.get("instruction"):
            params["instruction"] = str(payload["instruction"]).strip()
        if payload.get("rate") is not None:
            params["rate"] = max(0.75, min(1.35, float(payload["rate"])))
        body = {
            "model": self.model,
            "input": {"text": payload.get("prompt", "")},
            "parameters": params,
        }
        t0 = time.time()

        def _do(req_body):
            try:
                r = httpx.post(url, json=req_body, timeout=self.timeout,
                               headers={"Authorization": "Bearer " + self.api_key})
            except Exception as e:  # noqa: BLE001
                raise ProviderError("百炼语音请求失败：%s" % e, retryable=_is_connect_only_exc(e))
            if r.status_code >= 500 or r.status_code == 429:
                raise ProviderError("百炼语音供应商 %d" % r.status_code, retryable=True, retry_after=_parse_retry_after(r))
            if r.status_code >= 400:
                raise ProviderError("百炼语音供应商 %d：%s" % (r.status_code, r.text[:200]), retryable=False)
            return r.json()

        try:
            data = _with_retry(lambda: _do(body), retries=2)
        except ProviderError as e:
            # 阶梯降级：1) 若模型不支持 instruction/rate 则去掉情感参数重试；2) 若音色不支持则回退默认音色
            if "400" in str(e) and (params.get("instruction") or params.get("rate") is not None):
                fb_params = {k: v for k, v in params.items() if k not in ("instruction", "rate")}
                fb_body = {"model": self.model, "input": body["input"], "parameters": fb_params}
                try:
                    data = _with_retry(lambda: _do(fb_body), retries=1)
                except ProviderError as e2:
                    if "400" in str(e2) and fb_params.get("voice") != self.voice:
                        fb2 = dict(fb_body, parameters=dict(fb_params, voice=self.voice))
                        data = _with_retry(lambda: _do(fb2), retries=1)
                    else:
                        raise e2
            elif "400" in str(e) and params.get("voice") != self.voice:
                fallback_body = dict(body)
                fallback_body["parameters"] = dict(params, voice=self.voice)
                data = _with_retry(lambda: _do(fallback_body), retries=1)
            else:
                raise
        elapsed_ms = int((time.time() - t0) * 1000)
        audio = ((data.get("output") or {}).get("audio") or {})
        usage = data.get("usage") or {}
        return {"task_id": audio.get("id") or "ds-tts-ok", "status": "done",
                "url": audio.get("url"), "usage": usage,
                "audio_chars": int(usage.get("characters") or len(payload.get("prompt", ""))),
                "elapsed_ms": elapsed_ms}

    def query(self, task_id):
        return {"task_id": task_id, "status": "done"}

    def download(self, result):
        return {"object_key": "audio/dashscope_voice.%s" % self.fmt, "url": result.get("url")}
