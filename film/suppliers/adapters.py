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

    def __init__(self, message, retryable=True, retry_after=None, status_code=None):
        super().__init__(message)
        self.retryable = retryable
        self.retry_after = retry_after
        self.status_code = status_code
        self.is_rate_limit = (status_code == 429) or ("429" in str(message))


def _join(base, path):
    return base.rstrip("/") + path


def _parse_retry_after(resp):
    try:
        v = resp.headers.get("retry-after") or resp.headers.get("Retry-After")
        return max(0.5, min(45.0, float(v))) if v else None
    except Exception:  # noqa: BLE001
        return None


def _is_balance_exhausted(text):
    """识别厂商在 429/403 中返回的确定性余额不足/欠费/资源包耗尽（绝不可重试或死等限流冷却，应转 402 降级）。"""
    t = str(text or "").lower()
    return any(k in t for k in (
        "balance not enough", "insufficient", "arrears", "overdue",
        "account balance", "quota exceeded", "\"code\":1102", "\"code\": 1102",
        "余额不足", "欠费", "额度不足",
    ))


def _is_connect_only_exc(exc):
    """仅建连阶段异常可安全重试；ReadTimeout 可能服务端已执行，付费提交绝不盲目双发。"""
    name = type(exc).__name__
    return name in ("ConnectTimeout", "ConnectError", "RemoteProtocolError", "PoolTimeout")


def _with_retry(fn, retries=2, base_delay=1.5):
    """对可重试异常（建连超时/429/5xx）做指数退避+抖动重试；429 自动延长重试窗口避免瞬间打爆限流。"""
    last_err = None
    attempt = 0
    while True:
        try:
            return fn()
        except ProviderError as e:
            last_err = e
            max_att = max(retries, 4) if getattr(e, "is_rate_limit", False) else retries
            if not e.retryable or attempt >= max_att:
                raise
            if e.retry_after is not None:
                delay = float(e.retry_after)
            elif getattr(e, "is_rate_limit", False):
                delay = min(30.0, 2.5 * (2 ** attempt) + random.uniform(0.2, 1.0))
            else:
                delay = base_delay * (2 ** attempt) + random.uniform(0, 0.4)
            time.sleep(delay)
            attempt += 1
    raise last_err


class OpenAICompatText:
    """OpenAI 兼容文本生成（chat/completions），内置重试、JSON 模式与 token 统计。"""

    def __init__(self, api_key, api_url, model, timeout=240, max_retries=2):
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
        url_l = str(self.api_url or "").lower()
        mod_l = str(self.model or "").lower()
        if payload.get("enable_thinking") is False and ("dashscope" in url_l or "aliyuncs" in url_l or "qwen" in mod_l):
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
                raise ProviderError("文本请求失败：%s" % e, retryable=_is_connect_only_exc(e))
            if r.status_code >= 500 or r.status_code == 429:
                raise ProviderError("文本供应商 %d" % r.status_code, retryable=True, retry_after=_parse_retry_after(r))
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

    def __init__(self, api_key, api_url, model, size="1024x1024", timeout=240):
        self.api_key, self.api_url, self.model = api_key, api_url, model
        self.size, self.timeout = size, timeout

    def submit(self, payload):
        import httpx
        url = _join(self.api_url, "/images/generations")
        body = {"model": self.model, "prompt": payload.get("prompt", ""), "size": payload.get("size") or self.size, "n": 1}

        def _do():
            try:
                r = httpx.post(url, json=body, timeout=self.timeout,
                               headers={"Authorization": "Bearer " + self.api_key})
            except Exception as e:  # noqa: BLE001
                raise ProviderError("图像请求失败：%s" % e, retryable=_is_connect_only_exc(e))
            if r.status_code >= 500 or r.status_code == 429:
                raise ProviderError("图像供应商 %d" % r.status_code, retryable=True, retry_after=_parse_retry_after(r))
            if r.status_code >= 400:
                raise ProviderError("图像供应商 %d：%s" % (r.status_code, r.text[:200]), retryable=False)
            return r.json()

        data = _with_retry(_do, retries=2)
        items = data.get("data", [])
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
        body = {"model": self.model, "input": payload.get("prompt", ""), "voice": payload.get("voice") or self.voice}
        if payload.get("rate") is not None:
            body["speed"] = max(0.5, min(2.0, float(payload["rate"])))

        def _do():
            try:
                r = httpx.post(url, json=body, timeout=self.timeout,
                               headers={"Authorization": "Bearer " + self.api_key})
            except Exception as e:  # noqa: BLE001
                raise ProviderError("TTS 请求失败：%s" % e, retryable=_is_connect_only_exc(e))
            if r.status_code >= 500 or r.status_code == 429:
                raise ProviderError("TTS 供应商 %d" % r.status_code, retryable=True, retry_after=_parse_retry_after(r), status_code=r.status_code)
            if r.status_code >= 400:
                raise ProviderError("TTS 供应商 %d：%s" % (r.status_code, r.text[:200]), retryable=False, status_code=r.status_code)
            return r.content

        audio_bytes = _with_retry(_do, retries=2)
        if not audio_bytes:
            raise ProviderError("TTS 供应商返回空音频字节", retryable=False)
        return {"task_id": "tts-ok", "status": "done", "bytes": len(audio_bytes),
                "audio_bytes": audio_bytes, "audio_chars": len(payload.get("prompt", ""))}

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
        ar = payload.get("aspect_ratio") or payload.get("ratio")
        if ar:
            body["aspect_ratio"] = str(ar)
        if payload.get("generate_audio") is not None:
            body["generate_audio"] = bool(payload["generate_audio"])

        def _do():
            try:
                r = httpx.post(url, json=body, timeout=self.timeout,
                               headers={"Authorization": "Bearer " + self.api_key})
            except Exception as e:  # noqa: BLE001
                raise ProviderError("视频提交失败：%s" % e, retryable=_is_connect_only_exc(e))
            if r.status_code >= 500 or r.status_code == 429:
                raise ProviderError("视频供应商 %d" % r.status_code, retryable=True, retry_after=_parse_retry_after(r), status_code=r.status_code)
            if r.status_code >= 400:
                raise ProviderError("视频供应商 %d：%s" % (r.status_code, r.text[:200]), retryable=False, status_code=r.status_code)
            return r.json()

        data = _with_retry(_do, retries=2)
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
        for k in ("video_url", "audio_url", "image_url", "reference_images", "aspect_ratio", "duration"):
            if payload.get(k):
                body[k] = payload[k]
        if payload.get("fingerprint"):
            body["idempotency_key"] = payload["fingerprint"]
        try:
            r = httpx.post(url, json=body, timeout=self.timeout,
                           headers={"Authorization": "Bearer " + self.api_key})
        except Exception as e:  # noqa: BLE001
            raise ProviderError("%s 提交失败：%s" % (self.kind, e), retryable=_is_connect_only_exc(e))
        if r.status_code == 429 and _is_balance_exhausted(r.text):
            raise ProviderError("%s 供应商余额/配额不足：%s" % (self.kind, r.text[:200]), retryable=False, status_code=402)
        if r.status_code >= 500 or r.status_code == 429:
            raise ProviderError("%s 供应商 %d" % (self.kind, r.status_code), retryable=True, status_code=r.status_code, retry_after=_parse_retry_after(r))
        if r.status_code >= 400:
            raise ProviderError("%s 供应商 %d：%s" % (self.kind, r.status_code, r.text[:200]), retryable=False, status_code=r.status_code)
        d = r.json()
        out = d.get("output") or d.get("result") or {}
        url_sync = (out.get("url") if isinstance(out, dict) else None) or d.get("url") or d.get("video_url") or ""
        res = {"task_id": d.get("id") or d.get("task_id"), "status": "done" if url_sync else "submitted"}
        if url_sync:
            res["url"] = url_sync
        return res

    def query(self, task_id):
        import httpx
        url = _join(self.api_url, self.create_path + "/%s" % task_id)
        r = httpx.get(url, timeout=self.timeout, headers={"Authorization": "Bearer " + self.api_key})
        if r.status_code >= 500 or r.status_code == 429:
            raise ProviderError("%s 轮询 %d" % (self.kind, r.status_code), retryable=True, status_code=r.status_code)
        if r.status_code >= 400:
            raise ProviderError("%s 轮询失败 %d：%s" % (self.kind, r.status_code, r.text[:200]), retryable=False, status_code=r.status_code)
        d = r.json()
        status = str(d.get("status", "running") or "running").strip().lower()
        done = status in ("succeeded", "done", "complete", "completed")
        failed = status in ("failed", "error", "canceled", "cancelled", "rejected")
        out = d.get("output") or d.get("result") or {}
        url_out = (out.get("url") if isinstance(out, dict) else None) or d.get("url") or d.get("video_url")
        err_msg = d.get("error") or (out.get("error") if isinstance(out, dict) else "") or d.get("message") or ""
        return {
            "task_id": task_id,
            "status": "done" if done else ("failed" if failed else status),
            "url": url_out,
            "error": str(err_msg)[:200] if failed else "",
        }

    def download(self, result):
        return {"object_key": "%s/out.bin" % self.kind, "url": result.get("url")}

    def wait(self, task_id):
        for _ in range(self.max_polls):
            q = self.query(task_id)
            if q["status"] == "done":
                return q
            if q["status"] == "failed":
                raise ProviderError("%s 任务 %s 失败：%s" % (self.kind, task_id, q.get("error") or "供应商返回 failed"), retryable=False)
            time.sleep(self.poll_sec)
        raise ProviderError("%s 任务 %s 轮询超时" % (self.kind, task_id), retryable=True)


def is_dashscope_native_url(api_url):
    """判断是否使用阿里云百炼 DashScope 原生 /api/v1 端点。"""
    u = (api_url or "").strip().rstrip("/").lower()
    return ("aliyuncs.com" in u) and u.endswith("/api/v1")


class DashScopeImageProvider:
    """阿里云百炼 DashScope 原生多模态生图（wan2.7-image-pro / qwen-image-3.0-pro）。"""

    def __init__(self, api_key, api_url, model, timeout=240):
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
        if payload.get("negative_prompt"):
            body["parameters"]["negative_prompt"] = str(payload["negative_prompt"]).strip()[:400]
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
        refs = [str(u).strip() for u in (payload.get("reference_images") or []) if str(u).strip()]
        audio_url = str(payload.get("audio_url") or "").strip()
        is_wan3 = str(self.model or "").lower().startswith("wan3")
        inp = {"prompt": payload.get("prompt", "")}
        params = {}
        if payload.get("duration"):
            params["duration"] = int(payload["duration"])
        if payload.get("size"):
            params["size"] = payload["size"]
        if payload.get("resolution"):
            params["resolution"] = payload["resolution"]
        if payload.get("ratio"):
            params["ratio"] = payload["ratio"]
        if payload.get("audio") is not None:
            params["audio"] = bool(payload["audio"])
        if payload.get("prompt_extend") is not None:
            params["prompt_extend"] = bool(payload["prompt_extend"])
        if payload.get("negative_prompt"):
            inp["negative_prompt"] = str(payload["negative_prompt"]).strip()[:400]

        if is_wan3:
            # Wan 3.0 All-in-One 官方协议：支持 3 种音频主权模式
            # 1) first_frame_native（默认推荐）：first_frame 像素锁死首帧（零跳变）+ 可选 last_frame + 原生音画 + prompt_extend=False（防 AI 自绘重叠字幕！）
            # 2) first_frame_tts：first_frame 像素锁死首帧 + audio=False（静音表演，后期混入纯净情感配音轨）
            # 3) tts_r2v：reference_image + reference_audio 全模态音频参考驱动
            audio_mode = str(payload.get("audio_mode") or "").strip().lower()
            if not audio_mode:
                audio_mode = "tts_r2v" if (audio_url.startswith(("http://", "https://")) and refs) else "first_frame_native"
            last_frame_url = str(payload.get("last_frame_url") or "").strip()
            media = []
            if audio_mode == "tts_r2v" and audio_url.startswith(("http://", "https://")) and refs:
                # V2.0：Wan 3.0 R2V 支持最多 10 张 reference_image；挂入 [本镜关键帧, 核心道具/生物资产图] 实现运动中道具零漂移
                for _r_img in refs[:3]:
                    media.append({"type": "reference_image", "url": _r_img})
                media.append({"type": "reference_audio", "url": audio_url})
                params.setdefault("audio", True)
                audio_driven_used = True
                native_audio_used = bool(params.get("audio", True))
            elif audio_mode == "first_frame_tts" and refs:
                media.append({"type": "first_frame", "url": refs[0]})
                if last_frame_url:
                    media.append({"type": "last_frame", "url": last_frame_url})
                params["audio"] = False
                audio_driven_used = False
                native_audio_used = False
            elif refs:
                media.append({"type": "first_frame", "url": refs[0]})
                if last_frame_url:
                    media.append({"type": "last_frame", "url": last_frame_url})
                params.setdefault("audio", True)
                audio_driven_used = False
                native_audio_used = bool(params.get("audio", True))
            elif audio_url.startswith(("http://", "https://")):
                media.append({"type": "reference_audio", "url": audio_url})
                params.setdefault("audio", True)
                audio_driven_used = True
                native_audio_used = bool(params.get("audio", True))
            else:
                params.setdefault("audio", True)
                audio_driven_used = False
                native_audio_used = bool(params.get("audio", True))
            if media:
                inp["media"] = media
            params.setdefault("resolution", "720P")
            # 关键：关闭 prompt_extend，彻底阻断 Wan 3.0 提示词扩写器自加「配中文字幕」导致画面出现重叠乱码字幕！
            params.setdefault("prompt_extend", False)
        else:
            if refs:
                inp["img_url"] = refs[0]
                if len(refs) > 1:
                    inp["reference_images"] = refs
            # Wan 2.5 / 2.6 原生音频驱动（传入公网 audio_url 实现口型 + 表情 + 肢体音画合一）
            if audio_url.startswith(("http://", "https://")):
                inp["audio_url"] = audio_url
            audio_driven_used = bool(inp.get("audio_url"))
            native_audio_used = bool(params.get("audio"))

        body = {"model": self.model, "input": inp}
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

        fallback_reason = ""
        try:
            resp_json = _with_retry(lambda: _do(body), retries=2)
        except ProviderError as e:
            # 1) 若网关限制短时长（如 duration=3/4 报 400），自动回退到 5 秒并保留全部多模态参考
            if "400" in str(e) and params.get("duration") and int(params["duration"]) < 5:
                fb_dur_params = dict(params)
                fb_dur_params["duration"] = 5
                fb_dur_body = {"model": self.model, "input": inp, "parameters": fb_dur_params}
                try:
                    resp_json = _with_retry(lambda: _do(fb_dur_body), retries=1)
                except ProviderError as e_dur:
                    e = e_dur
                    resp_json = None
            else:
                resp_json = None
            # 2) 若上游拒绝 audio_url / reference_audio（400），降级为首帧原生图生视频并显式记录原因（不静默隐瞒）
            if resp_json is None:
                if audio_driven_used and "400" in str(e):
                    fallback_reason = str(e)[:180]
                    fb_inp = {"prompt": payload.get("prompt", "")}
                    fb_params = dict(params)
                    if fb_params.get("duration") and int(fb_params["duration"]) < 5:
                        fb_params["duration"] = 5
                    if is_wan3 and refs:
                        fb_inp["media"] = [{"type": "first_frame", "url": refs[0]}]
                    else:
                        if refs:
                            fb_inp["img_url"] = refs[0]
                        fb_params.pop("audio", None)
                        native_audio_used = False
                    fb_body = {"model": self.model, "input": fb_inp}
                    if fb_params:
                        fb_body["parameters"] = fb_params
                    resp_json = _with_retry(lambda: _do(fb_body), retries=1)
                    audio_driven_used = False
                else:
                    raise
        out = (resp_json.get("output") or {})
        return {
            "task_id": out.get("task_id"),
            "status": "submitted",
            "audio_driven": audio_driven_used,
            "native_audio": native_audio_used,
            "fallback_reason": fallback_reason,
        }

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
        from film import acting as acting_mod
        url = _join(self.api_url, "/services/audio/tts/SpeechSynthesizer")
        req_voice = payload.get("voice") or self.voice
        compat_voice = acting_mod.resolve_compatible_voice(req_voice, self.model)
        params = {
            "voice": compat_voice,
            "format": payload.get("format") or self.fmt,
            "sample_rate": int(payload.get("sample_rate") or self.sample_rate),
        }
        # CosyVoice v2/v3 & Qwen-Audio-3.0 情感演戏控制（instruction + 动态语速 rate）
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

        def _gender_safe_fallback_voice(cur_v):
            """绝不跨性别回退音色（防男主角 400 降级后开口变温柔女声 longanlingxin）。"""
            cv_l = str(cur_v or "").strip().lower()
            male_hints = (
                "longlaotie", "longshu", "longcheng", "longhua", "longfei",
                "longshuo", "longjing", "longzhe", "longxiaochun_m", "ethan",
            )
            if any(cv_l.startswith(m) for m in male_hints):
                return acting_mod.resolve_compatible_voice("longshu", self.model)
            return acting_mod.resolve_compatible_voice(self.voice, self.model)

        actual_voice = compat_voice
        acting_applied = bool(params.get("instruction") or params.get("rate") is not None)
        fallback_reason = ""
        try:
            data = _with_retry(lambda: _do(body), retries=2)
        except ProviderError as e:
            # 独立阶梯降级（E1）：先仅降 instruction（保留 rate），仍 400 再降 rate，最后才同性别回退音色
            fallback_reason = str(e)[:180]
            safe_fb_v = _gender_safe_fallback_voice(req_voice or compat_voice)
            if "400" in str(e) and params.get("instruction"):
                fb_p1 = {k: v for k, v in params.items() if k != "instruction"}
                try:
                    data = _with_retry(lambda: _do({"model": self.model, "input": body["input"], "parameters": fb_p1}), retries=1)
                    acting_applied = ("rate" in fb_p1)
                except ProviderError as e1:
                    fb_p2 = {k: v for k, v in fb_p1.items() if k != "rate"}
                    acting_applied = False
                    try:
                        data = _with_retry(lambda: _do({"model": self.model, "input": body["input"], "parameters": fb_p2}), retries=1)
                    except ProviderError as e2:
                        if "400" in str(e2) and fb_p2.get("voice") != safe_fb_v:
                            actual_voice = safe_fb_v
                            data = _with_retry(lambda: _do({"model": self.model, "input": body["input"], "parameters": dict(fb_p2, voice=safe_fb_v)}), retries=1)
                        else:
                            raise e2
            elif "400" in str(e) and params.get("rate") is not None:
                fb_p2 = {k: v for k, v in params.items() if k != "rate"}
                acting_applied = False
                data = _with_retry(lambda: _do({"model": self.model, "input": body["input"], "parameters": fb_p2}), retries=1)
            elif "400" in str(e) and params.get("voice") != safe_fb_v:
                actual_voice = safe_fb_v
                fallback_body = dict(body)
                fallback_body["parameters"] = dict(params, voice=safe_fb_v)
                data = _with_retry(lambda: _do(fallback_body), retries=1)
            else:
                raise
        elapsed_ms = int((time.time() - t0) * 1000)
        audio = ((data.get("output") or {}).get("audio") or {})
        aud_url = str(audio.get("url") or "").strip()
        if not aud_url:
            raise ProviderError("百炼语音返回空音频 URL（模型：%s）" % self.model, retryable=False)
        usage = data.get("usage") or {}
        return {"task_id": audio.get("id") or "ds-tts-ok", "status": "done",
                "url": aud_url, "usage": usage,
                "actual_voice": actual_voice,
                "acting_applied": acting_applied,
                "fallback_reason": fallback_reason,
                "audio_chars": int(usage.get("characters") or len(payload.get("prompt", ""))),
                "elapsed_ms": elapsed_ms}

    def query(self, task_id):
        return {"task_id": task_id, "status": "done"}

    def download(self, result):
        return {"object_key": "audio/dashscope_voice.%s" % self.fmt, "url": result.get("url")}


def is_volcengine_ark_url(api_url, model=""):
    """判断是否使用火山方舟 Ark（Seedance 2.0/2.5、Seedream 5.0）协议。"""
    u = (api_url or "").strip().lower()
    return ("volces.com" in u) or ("volcengine.com" in u)


def _normalize_seedream_size(raw_size):
    """将尺寸规格归一化为火山方舟 Seedream 4.5/5.0 支持的高清 WxH（满足 2K 像素下限并严格保持纵横比）。"""
    s = str(raw_size or "").strip().lower().replace("*", "x")
    if s in ("2k", "4k"):
        return s.upper()
    if s == "9:16":
        return "1440x2560"
    if s == "16:9":
        return "2560x1440"
    if s == "1:1":
        return "2048x2048"
    if "x" in s:
        parts = s.split("x", 1)
        try:
            w, h = int(parts[0]), int(parts[1])
            if w > 0 and h > 0:
                ratio = float(w) / float(h)
                if abs(ratio - 9.0 / 16.0) < 0.05:
                    return "1440x2560"
                if abs(ratio - 16.0 / 9.0) < 0.05:
                    return "2560x1440"
                if abs(ratio - 1.0) < 0.05:
                    return "2048x2048"
                if ratio > 2.1:
                    return "2880x1208"
                # 保证至少接近 2K 像素级（Seedream 4.5/5.0 常见最低要求 >= 3686400 像素）
                if w * h < 3686400:
                    scale = (3686400.0 / float(w * h)) ** 0.5
                    nw = int(round((w * scale) / 8.0)) * 8
                    nh = int(round((h * scale) / 8.0)) * 8
                    return "%dx%d" % (max(1024, nw), max(1024, nh))
                return "%dx%d" % (w, h)
        except Exception:  # noqa: BLE001
            pass
    return "1440x2560"


class VolcengineSeedreamImageProvider:
    """火山方舟 Ark Seedream 5.0 / 4.5 旗舰生图适配器（支持单/多图参考、去水印、多抽与缺额 402 快速降级）。"""

    def __init__(self, api_key, api_url, model, size="1440x2560", timeout=240):
        self.api_key, self.api_url, self.model = api_key, api_url, model
        self.size, self.timeout = size, timeout

    def submit(self, payload):
        import httpx
        url = _join(self.api_url, "/images/generations")
        n_req = max(1, min(4, int(payload.get("n") or 1)))
        norm_size = _normalize_seedream_size(payload.get("size") or self.size)
        refs = [str(u).strip() for u in (payload.get("reference_images") or []) if str(u).strip().startswith(("http://", "https://"))][:10]
        base_body = {
            "model": self.model,
            "prompt": str(payload.get("prompt") or ""),
            "size": norm_size,
            "response_format": "url",
            "watermark": False,
        }
        if len(refs) == 1:
            base_body["image"] = refs[0]
        elif len(refs) >= 2:
            base_body["image"] = refs

        def _do(req_body):
            try:
                r = httpx.post(url, json=req_body, timeout=self.timeout,
                               headers={"Authorization": "Bearer " + self.api_key})
            except Exception as e:  # noqa: BLE001
                raise ProviderError("火山方舟 Seedream 请求失败：%s" % e, retryable=_is_connect_only_exc(e))
            if r.status_code in (403, 429) and (_is_balance_exhausted(r.text) or "setlimitexceeded" in (r.text or "").lower()):
                raise ProviderError("火山方舟 Seedream 402/额度受限：%s" % r.text[:160], retryable=False, status_code=402)
            if r.status_code >= 500 or r.status_code == 429:
                raise ProviderError("火山方舟 Seedream %d：%s" % (r.status_code, r.text[:120]), retryable=True, retry_after=_parse_retry_after(r), status_code=r.status_code)
            if r.status_code >= 400:
                raise ProviderError("火山方舟 Seedream %d：%s" % (r.status_code, r.text[:200]), retryable=False, status_code=r.status_code)
            return r.json()

        t0 = time.time()
        img_urls = []
        last_data = {}
        for take_idx in range(n_req):
            try:
                try:
                    data = _with_retry(lambda: _do(base_body), retries=2)
                except ProviderError as e:
                    if e.status_code == 400 and any(k in base_body for k in ("watermark", "image")):
                        fb = dict(base_body)
                        fb.pop("watermark", None)
                        if isinstance(fb.get("image"), list):
                            fb["image"] = fb["image"][0]
                        try:
                            data = _with_retry(lambda: _do(fb), retries=1)
                        except ProviderError as e2:
                            if e2.status_code == 400 and "image" in fb:
                                fb2 = dict(fb)
                                fb2.pop("image", None)
                                data = _with_retry(lambda: _do(fb2), retries=1)
                            else:
                                raise
                    else:
                        raise
            except ProviderError:
                if img_urls:
                    break
                raise
            last_data = data or {}
            for item in (last_data.get("data") or []):
                if isinstance(item, dict) and item.get("url"):
                    img_urls.append(item["url"])
        elapsed_ms = int((time.time() - t0) * 1000)
        usage = last_data.get("usage") or {}
        return {
            "task_id": last_data.get("id") or "ark-seedream-ok",
            "status": "done",
            "url": img_urls[0] if img_urls else None,
            "urls": img_urls,
            "usage": usage,
            "image_count": len(img_urls),
            "elapsed_ms": elapsed_ms,
            "raw": last_data,
        }

    def query(self, task_id):
        return {"task_id": task_id, "status": "done"}

    def download(self, result):
        return {"object_key": "image/seedream_out.png", "url": result.get("url")}


def is_kling_url(api_url, model=""):
    """判断是否使用可灵 Kling 官方异步视频协议。"""
    u = (api_url or "").strip().lower()
    return "klingai.com" in u


def is_vidu_url(api_url, model=""):
    """判断是否使用生数 Vidu 官方异步视频协议。"""
    u = (api_url or "").strip().lower()
    return ("vidu.cn" in u) or ("vidu.com" in u) or ("shengshu" in u)


def is_google_veo_url(api_url, model=""):
    """判断是否使用 Google Gemini Veo 长时运行接口（:predictLongRunning）。"""
    u = (api_url or "").strip().lower()
    return "generativelanguage.googleapis.com" in u


def _make_kling_jwt(api_key):
    """可灵鉴权：若填 `AK:SK` 则按官方规范用标准库生成 HS256 JWT，否则直接当作 Bearer Token。"""
    raw = str(api_key or "").strip()
    if ":" not in raw or raw.startswith(("eyJ", "sk-")):
        return raw
    import base64
    import hashlib
    import hmac
    import json
    ak, sk = raw.split(":", 1)
    now = int(time.time())
    hdr = base64.urlsafe_b64encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8")).rstrip(b"=")
    pld = base64.urlsafe_b64encode(json.dumps({"iss": ak.strip(), "exp": now + 1800, "nbf": now - 5}, separators=(",", ":")).encode("utf-8")).rstrip(b"=")
    msg = hdr + b"." + pld
    sig = base64.urlsafe_b64encode(hmac.new(sk.strip().encode("utf-8"), msg, hashlib.sha256).digest()).rstrip(b"=")
    return (msg + b"." + sig).decode("ascii")


class VolcengineSeedanceProvider:
    """火山方舟 Ark Seedance 2.0 / 2.5 异步视频生成（支持多参考图 + 原生音画）。"""

    def __init__(self, api_key, api_url, model, poll_sec=10, max_polls=90, timeout=60):
        self.api_key, self.api_url, self.model = api_key, api_url, model
        self.poll_sec, self.max_polls, self.timeout = poll_sec, max_polls, timeout

    def submit(self, payload):
        import httpx
        url = _join(self.api_url, "/contents/generations/tasks")
        content = [{"type": "text", "text": str(payload.get("prompt") or "")}]
        refs_sd = [r for r in (payload.get("reference_images") or []) if r][:10]
        last_f = str(payload.get("last_frame_url") or "").strip()
        # 火山方舟 Seedance 2.5 实测硬约束：first_frame/last_frame 严禁与 reference_image 混传（否则 400 InvalidParameter）
        # - 多图参考（>=2 张图，如首帧+角色/核心道具）→ 全部用 role="reference_image" 走原生 r2v 模式
        # - 单图 + 尾帧 → first_frame + last_frame 走原生 flf2v 模式
        # - 单图无尾帧 → first_frame 走原生 i2v 模式
        if len(refs_sd) >= 2:
            for ref in refs_sd:
                content.append({"type": "image_url", "image_url": {"url": ref}, "role": "reference_image"})
        elif len(refs_sd) == 1:
            content.append({"type": "image_url", "image_url": {"url": refs_sd[0]}, "role": "first_frame"})
            if last_f:
                content.append({"type": "image_url", "image_url": {"url": last_f}, "role": "last_frame"})
        body = {"model": self.model, "content": content}
        if payload.get("duration"):
            body["duration"] = max(4, min(30, int(payload["duration"])))
        ar_sd = payload.get("aspect_ratio") or payload.get("ratio")
        # 火山方舟 Seedance 2.5 实测约束：i2v/flf2v（单图 first_frame / 首尾帧）禁止传 ratio（自动跟随首帧画幅，传 ratio 会 400 InvalidParameter.TaskTypeConstraint）；
        # 仅 t2v（0 图）或多图 r2v（>=2 张 reference_image）传递 ratio。
        if ar_sd and len(refs_sd) != 1:
            body["ratio"] = str(ar_sd)
        res_sd = str(payload.get("resolution") or "720p").strip().lower()
        if res_sd in ("480p", "720p", "1080p", "4k"):
            body["resolution"] = res_sd
        body["watermark"] = False
        # 静音镜或 tts_r2v 锁音色模式下关闭模型自带配音，防止跨模型随机音色污染锁定的角色声线
        silent_or_tts_lock = (payload.get("audio") is False) or (
            str(payload.get("audio_mode") or "") == "tts_r2v" and bool(payload.get("audio_url"))
        )
        if silent_or_tts_lock:
            body["generate_audio"] = False
        else:
            body["generate_audio"] = True

        def _do(req_body):
            try:
                r = httpx.post(url, json=req_body, timeout=self.timeout,
                               headers={"Authorization": "Bearer " + self.api_key})
            except Exception as e:  # noqa: BLE001
                raise ProviderError("火山方舟 Seedance 提交失败：%s" % e, retryable=_is_connect_only_exc(e))
            if r.status_code == 429 and _is_balance_exhausted(r.text):
                raise ProviderError("火山方舟 Seedance 402/余额不足：%s" % r.text[:160], retryable=False, status_code=402)
            if r.status_code >= 500 or r.status_code == 429:
                raise ProviderError("火山方舟 Seedance %d：%s" % (r.status_code, r.text[:120]), retryable=True, retry_after=_parse_retry_after(r), status_code=r.status_code)
            if r.status_code >= 400:
                raise ProviderError("火山方舟 Seedance %d：%s" % (r.status_code, r.text[:200]), retryable=False)
            return r.json()

        native_audio_ok = bool(body.get("generate_audio"))
        try:
            data = _with_retry(lambda: _do(body), retries=2)
        except ProviderError as e:
            if "400" in str(e) and any(k in body for k in ("generate_audio", "watermark", "resolution", "ratio")):
                fb = dict(body)
                fb.pop("watermark", None)
                fb.pop("resolution", None)
                fb.pop("ratio", None)
                if fb.get("generate_audio"):
                    fb.pop("generate_audio", None)
                    native_audio_ok = False
                data = _with_retry(lambda: _do(fb), retries=1)
            else:
                raise
        tid = data.get("id") or data.get("task_id")
        if not tid:
            raise ProviderError("火山方舟 Seedance 未返回 task_id", retryable=False)
        return {"task_id": str(tid), "status": "submitted", "audio_driven": False, "native_audio": native_audio_ok}

    def query(self, task_id):
        import httpx
        url = _join(self.api_url, "/contents/generations/tasks/%s" % task_id)

        def _do():
            try:
                r = httpx.get(url, timeout=self.timeout, headers={"Authorization": "Bearer " + self.api_key})
            except Exception as e:  # noqa: BLE001
                raise ProviderError("火山方舟 Seedance 查询失败：%s" % e, retryable=True)
            if r.status_code >= 500 or r.status_code == 429:
                raise ProviderError("火山方舟 Seedance 查询 %d" % r.status_code, retryable=True, retry_after=_parse_retry_after(r))
            if r.status_code >= 400:
                raise ProviderError("火山方舟 Seedance 查询 %d：%s" % (r.status_code, r.text[:200]), retryable=False)
            return r.json()

        data = _with_retry(_do, retries=2)
        st = str(data.get("status") or "running").lower()
        if st in ("succeeded", "done", "completed"):
            status = "done"
        elif st in ("failed", "cancelled", "canceled", "expired"):
            status = "failed"
        else:
            status = "running"
        content = data.get("content") or {}
        video_url = content.get("video_url") or data.get("video_url") or data.get("url")
        return {"task_id": task_id, "status": status, "url": video_url, "usage": data.get("usage") or {}, "raw": data}

    def download(self, result):
        return {"object_key": "video/seedance_out.mp4", "url": result.get("url")}


class KlingVideoProvider:
    """可灵 Kling 4.0 / 3.0 官方异步视频生成（双协议自适应：Kling 4.0 新版 contents+omni/i2v 协议 & Kling 3.0 v1 协议；AK:SK 自动签 JWT 或 Bearer Token）。"""

    def __init__(self, api_key, api_url, model, poll_sec=10, max_polls=90, timeout=60):
        self.api_key, self.api_url, self.model = api_key, api_url, model
        self.poll_sec, self.max_polls, self.timeout = poll_sec, max_polls, timeout

    def _auth_header(self):
        return {"Authorization": "Bearer " + _make_kling_jwt(self.api_key)}

    def _is_kling4(self):
        m = str(self.model or "").strip().lower()
        return ("kling-4" in m) or ("kling-v4" in m) or ("kling-video-v4" in m)

    def _v4_root(self):
        u = str(self.api_url or "").strip().rstrip("/")
        if u.lower().endswith("/v1"):
            u = u[:-3]
        return u

    def _v1_root(self):
        u = str(self.api_url or "").strip().rstrip("/")
        if not u.lower().endswith("/v1"):
            u = u + "/v1"
        return u

    def submit(self, payload):
        import httpx
        refs = [r for r in (payload.get("reference_images") or []) if r]
        dur = int(payload.get("duration") or 5)
        silent_or_tts_lock = (payload.get("audio") is False) or (
            str(payload.get("audio_mode") or "") == "tts_r2v" and bool(payload.get("audio_url"))
        )

        # ---- 1) Kling 4.0 新协议（POST /omni-video/kling-4.0 或 /image-to-video/kling-4.0，轮询 GET /tasks?task_ids=） ----
        if self._is_kling4():
            is_omni = len(refs) >= 2
            is_i2v = len(refs) == 1
            model_slug = "kling-4.0-flash" if "flash" in str(self.model or "").lower() else "kling-4.0"
            if is_omni:
                path = "/omni-video/%s" % model_slug
            elif is_i2v:
                path = "/image-to-video/%s" % model_slug
            else:
                path = "/text-to-video/%s" % model_slug
            url = _join(self._v4_root(), path)
            contents = []
            if refs:
                contents.append({"type": "first_frame", "url": refs[0], "id": "frame_1"})
                for idx, ref_u in enumerate(refs[1:8], start=1):
                    contents.append({"type": "refer_image", "url": ref_u, "id": "image_%d" % idx})
            if payload.get("last_frame_url"):
                contents.append({"type": "last_frame", "url": str(payload["last_frame_url"]), "id": "frame_end"})
            prompt_txt = str(payload.get("prompt") or "")
            if payload.get("dialect_vendor") != "kling4":
                from film.suppliers import dialect as _dialect_k4
                prompt_txt = _dialect_k4.compile_video_dialect(
                    prompt_txt, "kling4",
                    ref_count=len(refs[:8]),
                    duration=dur,
                )["prompt"]
            elif is_omni and "@image_1" not in prompt_txt:
                ref_tags = " ".join("@image_%d" % i for i in range(1, len(refs[:8])))
                prompt_txt = ("Maintain @frame_1 composition and %s subject consistency. " % ref_tags) + prompt_txt
            contents.append({"type": "prompt", "text": prompt_txt})
            ar_kl = str(payload.get("aspect_ratio") or payload.get("ratio") or "adaptive").strip()
            if ar_kl not in ("16:9", "9:16", "1:1", "adaptive"):
                ar_kl = "9:16" if "9:16" in ar_kl else ("adaptive" if (is_omni or is_i2v) else "16:9")
            res_kl = str(payload.get("resolution") or "1080p").strip().lower()
            if res_kl not in ("720p", "1080p", "4k"):
                res_kl = "1080p"
            settings = {
                "resolution": res_kl,
                "aspect_ratio": ar_kl,
                "duration": max(3, min(30, dur)),
                "hdr": "sdr",
            }
            if silent_or_tts_lock:
                settings["sound"] = "off"
            body = {
                "model": self.model,
                "settings": settings,
                "options": {"watermark_info": {"enabled": False}},
            }
            # 实测 /text-to-video/kling-4.0 要求顶层 prompt 字段；/image-to-video 与 /omni-video 要求 contents 数组
            if is_omni or is_i2v:
                body["contents"] = contents
            else:
                body["prompt"] = prompt_txt
            if payload.get("negative_prompt"):
                body["negative_prompt"] = str(payload["negative_prompt"]).strip()[:400]

            def _do_v4(req_body):
                try:
                    r = httpx.post(url, json=req_body, timeout=self.timeout, headers=self._auth_header())
                except Exception as e:  # noqa: BLE001
                    raise ProviderError("可灵 Kling 4.0 提交失败：%s" % e, retryable=_is_connect_only_exc(e))
                if r.status_code == 429 and _is_balance_exhausted(r.text):
                    raise ProviderError("可灵 Kling 4.0 402/余额不足：%s" % r.text[:160], retryable=False, status_code=402)
                if r.status_code >= 500 or r.status_code == 429:
                    raise ProviderError("可灵 Kling 4.0 %d：%s" % (r.status_code, r.text[:120]), retryable=True, retry_after=_parse_retry_after(r), status_code=r.status_code)
                if r.status_code >= 400:
                    raise ProviderError("可灵 Kling 4.0 %d：%s" % (r.status_code, r.text[:200]), retryable=False)
                return r.json()

            try:
                data = _with_retry(lambda: _do_v4(body), retries=2)
            except ProviderError as e:
                if "400" in str(e) and (body.get("negative_prompt") or "sound" in settings):
                    fb = dict(body)
                    fb.pop("negative_prompt", None)
                    fb_s = dict(settings)
                    fb_s.pop("sound", None)
                    fb["settings"] = fb_s
                    data = _with_retry(lambda: _do_v4(fb), retries=1)
                else:
                    raise
            inner = data.get("data") or {}
            raw_id = inner.get("id") or inner.get("task_id") or data.get("id") or data.get("task_id")
            if not raw_id:
                raise ProviderError("可灵 Kling 4.0 未返回 task_id", retryable=False)
            return {
                "task_id": "v4:" + str(raw_id),
                "status": "submitted",
                "audio_driven": False,
                "native_audio": (not silent_or_tts_lock),
            }

        # ---- 2) Kling 3.0 兼容协议（POST /v1/videos/image2video 或 /v1/videos/text2video） ----
        is_i2v = bool(refs)
        path = "/videos/image2video" if is_i2v else "/videos/text2video"
        url = _join(self._v1_root(), path)
        body = {
            "model_name": self.model,
            "prompt": str(payload.get("prompt") or ""),
            "duration": "10" if dur >= 8 else "5",
            "mode": str(payload.get("mode") or "pro"),
        }
        if payload.get("negative_prompt"):
            body["negative_prompt"] = str(payload["negative_prompt"]).strip()[:400]
        if silent_or_tts_lock:
            body["sound"] = "off"
        else:
            body["sound"] = "on"
        if is_i2v:
            body["image"] = refs[0]
            # 仅显式传入 last_frame_url 时才填 image_tail，绝不把 refs[1] 角色定妆照当尾帧导致画面变形！
            if payload.get("last_frame_url"):
                body["image_tail"] = str(payload["last_frame_url"])
        ar_kl = payload.get("aspect_ratio") or payload.get("ratio")
        if ar_kl and not is_i2v:
            body["aspect_ratio"] = str(ar_kl)

        def _do(req_body):
            try:
                r = httpx.post(url, json=req_body, timeout=self.timeout, headers=self._auth_header())
            except Exception as e:  # noqa: BLE001
                raise ProviderError("可灵 Kling 提交失败：%s" % e, retryable=_is_connect_only_exc(e))
            if r.status_code == 429 and _is_balance_exhausted(r.text):
                raise ProviderError("可灵 Kling 402/余额不足：%s" % r.text[:160], retryable=False, status_code=402)
            if r.status_code >= 500 or r.status_code == 429:
                raise ProviderError("可灵 Kling %d：%s" % (r.status_code, r.text[:120]), retryable=True, retry_after=_parse_retry_after(r), status_code=r.status_code)
            if r.status_code >= 400:
                raise ProviderError("可灵 Kling %d：%s" % (r.status_code, r.text[:200]), retryable=False)
            return r.json()

        native_audio_ok = (body.get("sound") == "on")
        try:
            data = _with_retry(lambda: _do(body), retries=2)
        except ProviderError as e:
            if "400" in str(e) and body.get("sound"):
                fb = dict(body)
                fb.pop("sound", None)
                data = _with_retry(lambda: _do(fb), retries=1)
                native_audio_ok = False
            else:
                raise
        inner = data.get("data") or {}
        raw_id = inner.get("task_id") or inner.get("id") or data.get("task_id")
        if not raw_id:
            raise ProviderError("可灵 Kling 未返回 task_id", retryable=False)
        prefix = "i2v:" if is_i2v else "t2v:"
        return {"task_id": prefix + str(raw_id), "status": "submitted", "audio_driven": False, "native_audio": native_audio_ok}

    def query(self, task_id):
        import httpx
        tid = str(task_id or "")
        if tid.startswith("v4:"):
            raw_id = tid[3:]
            url = _join(self._v4_root(), "/tasks?task_ids=%s" % raw_id)
        elif tid.startswith("i2v:"):
            url = _join(self._v1_root(), "/videos/image2video/%s" % tid[4:])
        elif tid.startswith("t2v:"):
            url = _join(self._v1_root(), "/videos/text2video/%s" % tid[4:])
        else:
            url = _join(self._v1_root(), "/videos/image2video/%s" % tid)

        def _do():
            try:
                r = httpx.get(url, timeout=self.timeout, headers=self._auth_header())
            except Exception as e:  # noqa: BLE001
                raise ProviderError("可灵 Kling 查询失败：%s" % e, retryable=True)
            if r.status_code >= 500 or r.status_code == 429:
                raise ProviderError("可灵 Kling 查询 %d" % r.status_code, retryable=True, retry_after=_parse_retry_after(r))
            if r.status_code >= 400:
                raise ProviderError("可灵 Kling 查询 %d：%s" % (r.status_code, r.text[:200]), retryable=False)
            return r.json()

        data = _with_retry(_do, retries=2)
        raw_data = data.get("data")
        if isinstance(raw_data, list):
            inner = raw_data[0] if (raw_data and isinstance(raw_data[0], dict)) else {}
        elif isinstance(raw_data, dict):
            inner = raw_data
        else:
            inner = {}
        st = str(inner.get("task_status") or inner.get("status") or "processing").lower()
        if st in ("succeed", "succeeded", "done", "completed"):
            status = "done"
        elif st in ("failed", "canceled", "cancelled"):
            status = "failed"
        else:
            status = "running"
        outputs = inner.get("outputs") or []
        out_vid_url = None
        out_dur = None
        if isinstance(outputs, list):
            for _o in outputs:
                if isinstance(_o, dict) and _o.get("url"):
                    if _o.get("type") == "video" or out_vid_url is None:
                        out_vid_url = _o.get("url")
                        out_dur = _o.get("duration")
                        if _o.get("type") == "video":
                            break
        videos = ((inner.get("task_result") or {}).get("videos") or [])
        video_url = (
            out_vid_url
            or (videos[0].get("url") if videos and isinstance(videos[0], dict) else None)
            or (inner.get("output") or {}).get("video_url")
            or inner.get("video_url")
        )
        raw_usage = inner.get("usage") if isinstance(inner.get("usage"), dict) else {}
        usage_out = dict(raw_usage)
        dur_v = raw_usage.get("output_duration") or out_dur
        if dur_v is not None:
            try:
                usage_out["video_duration"] = float(dur_v)
            except Exception:  # noqa: BLE001
                pass
        return {"task_id": task_id, "status": status, "url": video_url, "usage": usage_out, "raw": inner}

    def download(self, result):
        return {"object_key": "video/kling_out.mp4", "url": result.get("url")}


class ViduVideoProvider:
    """生数 Vidu Q2 官方异步视频生成（支持多人参考图 reference2video 与 Token 鉴权）。"""

    def __init__(self, api_key, api_url, model, poll_sec=10, max_polls=90, timeout=60):
        self.api_key, self.api_url, self.model = api_key, api_url, model
        self.poll_sec, self.max_polls, self.timeout = poll_sec, max_polls, timeout

    def _auth_header(self):
        k = str(self.api_key or "").strip()
        if k.lower().startswith(("token ", "bearer ")):
            return {"Authorization": k}
        return {"Authorization": "Token " + k}

    def submit(self, payload):
        import httpx
        refs = [r for r in (payload.get("reference_images") or []) if r][:7]
        path = "/reference2video" if refs else "/text2video"
        url = _join(self.api_url, path)
        body = {
            "model": self.model,
            "prompt": str(payload.get("prompt") or ""),
            "duration": max(4, min(8, int(payload.get("duration") or 5))),
        }
        if refs:
            body["images"] = refs
        ar_vd = payload.get("aspect_ratio") or payload.get("ratio")
        if ar_vd:
            body["aspect_ratio"] = str(ar_vd)
        if payload.get("audio") is not False:
            body["audio"] = True
            body["bgm"] = False
        if payload.get("is_kinetic"):
            body["movement_amplitude"] = "large"

        def _do(req_body):
            try:
                r = httpx.post(url, json=req_body, timeout=self.timeout, headers=self._auth_header())
            except Exception as e:  # noqa: BLE001
                raise ProviderError("生数 Vidu 提交失败：%s" % e, retryable=_is_connect_only_exc(e))
            if r.status_code >= 500 or r.status_code == 429:
                raise ProviderError("生数 Vidu %d" % r.status_code, retryable=True, retry_after=_parse_retry_after(r))
            if r.status_code >= 400:
                raise ProviderError("生数 Vidu %d：%s" % (r.status_code, r.text[:200]), retryable=False)
            return r.json()

        native_audio_vd = bool(body.get("audio"))
        try:
            data = _with_retry(lambda: _do(body), retries=2)
        except ProviderError as e:
            if "400" in str(e) and (body.get("audio") or "bgm" in body):
                fb_vd = {k: v for k, v in body.items() if k not in ("audio", "bgm")}
                data = _with_retry(lambda: _do(fb_vd), retries=1)
                native_audio_vd = False
            else:
                raise
        tid = data.get("task_id") or data.get("id")
        if not tid:
            raise ProviderError("生数 Vidu 未返回 task_id", retryable=False)
        return {"task_id": str(tid), "status": "submitted", "audio_driven": False, "native_audio": native_audio_vd}

    def query(self, task_id):
        import httpx
        url = _join(self.api_url, "/tasks/%s/creations" % task_id)

        def _do():
            try:
                r = httpx.get(url, timeout=self.timeout, headers=self._auth_header())
            except Exception as e:  # noqa: BLE001
                raise ProviderError("生数 Vidu 查询失败：%s" % e, retryable=True)
            if r.status_code >= 500 or r.status_code == 429:
                raise ProviderError("生数 Vidu 查询 %d" % r.status_code, retryable=True, retry_after=_parse_retry_after(r))
            if r.status_code >= 400:
                raise ProviderError("生数 Vidu 查询 %d：%s" % (r.status_code, r.text[:200]), retryable=False)
            return r.json()

        data = _with_retry(_do, retries=2)
        st = str(data.get("state") or data.get("status") or "processing").lower()
        if st in ("success", "succeeded", "done"):
            status = "done"
        elif st in ("failed", "canceled", "cancelled"):
            status = "failed"
        else:
            status = "running"
        creations = data.get("creations") or []
        video_url = creations[0].get("url") if creations and isinstance(creations[0], dict) else data.get("url")
        return {"task_id": task_id, "status": status, "url": video_url, "usage": {}, "raw": data}

    def download(self, result):
        return {"object_key": "video/vidu_out.mp4", "url": result.get("url")}


def is_gemini_image_url(api_url, model=""):
    """判断是否使用 Google Gemini 原生多模态生图协议（Nano Banana / gemini-2.5-flash-image / gemini-3-pro-image-preview）。"""
    u = str(api_url or "").strip().lower()
    m = str(model or "").strip().lower()
    if "openrouter.ai" in u:
        return False
    if "generativelanguage.googleapis.com" in u:
        return True
    if ("nano-banana" in m) or (m.startswith("gemini-") and "image" in m):
        return True
    return False


def _normalize_gemini_aspect_ratio(size_str="", aspect_str=""):
    """将像素尺寸（如 1080*1920）或画幅比转为 Gemini imageConfig.aspectRatio 枚举。"""
    ar = str(aspect_str or "").strip()
    if ar in ("9:16", "16:9", "1:1", "3:4", "4:3", "21:9", "2:3", "3:2"):
        return ar
    if "2.39" in ar:
        return "21:9"
    s = str(size_str or "").strip().lower().replace("x", "*")
    if "*" in s:
        try:
            w, h = [int(p.strip()) for p in s.split("*", 1)]
            if w > 0 and h > 0:
                r = float(w) / float(h)
                if r <= 0.65:
                    return "9:16"
                if r <= 0.85:
                    return "3:4"
                if r <= 1.15:
                    return "1:1"
                if r <= 1.50:
                    return "4:3"
                if r >= 2.05:
                    return "21:9"
                return "16:9"
        except Exception:  # noqa: BLE001
            pass
    return "9:16"


def _load_ref_as_gemini_inline_data(ref, timeout=30):
    """将参考图（data URI / 本地路径 / /media/ 路径 / http(s) URL）转为 Gemini inlineData 字典。"""
    import base64
    import mimetypes
    import os
    s = str(ref or "").strip()
    if not s:
        return None
    if s.startswith("data:") and ";base64," in s:
        hdr, b64 = s.split(";base64,", 1)
        mime = hdr[len("data:"):].strip() or "image/png"
        return {"mimeType": mime, "data": b64}
    from film.storage import media_cache as _mc
    local_p = None
    if s.startswith("/media/"):
        cand = _mc.local_media_path(s)
        if cand and _mc.is_path_within_media_dir(cand):
            local_p = cand
    elif _mc.is_path_within_media_dir(s):
        # LFI 护栏：严禁读取 media_dir 之外的任意宿主机路径（如 /etc/passwd / .env）
        local_p = s
    if local_p and os.path.isfile(local_p):
        try:
            if os.path.getsize(local_p) > 8 * 1024 * 1024:
                return None
            with open(local_p, "rb") as f:
                raw = f.read(8 * 1024 * 1024 + 1)
            if raw and len(raw) <= 8 * 1024 * 1024:
                mime = mimetypes.guess_type(local_p)[0] or "image/png"
                if mime.startswith("image/"):
                    return {"mimeType": mime, "data": base64.b64encode(raw).decode("ascii")}
        except Exception:  # noqa: BLE001
            return None
    if s.startswith(("http://", "https://")):
        if not _mc.is_safe_remote_url(s):
            return None
        try:
            import httpx
            max_b = 8 * 1024 * 1024
            with httpx.Client(trust_env=False, timeout=timeout, follow_redirects=True) as _cl:
                if hasattr(_cl, "stream"):
                    with _cl.stream("GET", s) as r:
                        if r.status_code != 200:
                            return None
                        mime = (r.headers.get("content-type") or "").split(";", 1)[0].strip().lower()
                        if not mime.startswith("image/"):
                            return None
                        cl_h = r.headers.get("content-length")
                        if cl_h and cl_h.isdigit() and int(cl_h) > max_b:
                            return None
                        buf = bytearray()
                        for ch in r.iter_bytes():
                            buf.extend(ch)
                            if len(buf) > max_b:
                                return None
                        if buf:
                            return {"mimeType": mime, "data": base64.b64encode(bytes(buf)).decode("ascii")}
                else:
                    r = _cl.get(s)
                    if r.status_code == 200 and r.content and len(r.content) <= max_b:
                        mime = (r.headers.get("content-type") or "").split(";", 1)[0].strip().lower()
                        if mime.startswith("image/"):
                            return {"mimeType": mime, "data": base64.b64encode(r.content).decode("ascii")}
        except Exception:  # noqa: BLE001
            return None
    return None


class GeminiImageProvider:
    """Google Gemini 原生多模态生图适配器（Nano Banana / gemini-2.5-flash-image / gemini-3-pro-image-preview）。

    协议：POST `{base}/models/{model}:generateContent`
    - 鉴权：官方端点使用 `x-goog-api-key`；兼容中转网关同时兼容 `x-goog-api-key` 与 `Authorization: Bearer`；
    - 多图锚点强锁：自动将角色定妆/场景定景/核心生物道具参考图编码为 `inlineData` 置于提示词前，实现跨镜高保真一致性；
    - 返回：`data:<mime>;base64,...` 列表，经 `media_cache.persist_remote_media` 自动原子落盘为 `/media/image/...`。
    """

    def __init__(self, api_key, api_url, model, timeout=180):
        self.api_key, self.api_url, self.model, self.timeout = api_key, api_url, model, timeout

    def _base(self):
        u = str(self.api_url or "https://generativelanguage.googleapis.com/v1beta").strip().rstrip("/")
        if u.lower().endswith("/openai"):
            return u[:-len("/openai")]
        return u

    def _headers(self):
        h = {"Content-Type": "application/json", "x-goog-api-key": str(self.api_key or "")}
        if "generativelanguage.googleapis.com" not in self._base().lower():
            h["Authorization"] = "Bearer " + str(self.api_key or "")
        return h

    def submit(self, payload):
        import httpx
        base = self._base()
        url = _join(base, "/models/%s:generateContent" % self.model)
        parts = []
        refs = [r for r in (payload.get("reference_images") or []) if r][:6]
        for ref in refs:
            inl = _load_ref_as_gemini_inline_data(ref)
            if inl:
                parts.append({"inlineData": inl})
        prompt_txt = str(payload.get("prompt") or "").strip()
        neg_txt = str(payload.get("negative_prompt") or "").strip()
        if payload.get("dialect_vendor") != "gemini":
            from film.suppliers import dialect as _dialect_gm
            _gm_c = _dialect_gm.compile_image_dialect(
                prompt_txt, "gemini",
                negative_prompt=neg_txt,
                ref_count=len(refs),
            )
            prompt_txt = _gm_c["prompt"]
            neg_txt = _gm_c["negative_prompt"]
        if neg_txt:
            prompt_txt = "%s\nAvoid / strictly exclude: %s" % (prompt_txt, neg_txt[:260])
        parts.append({"text": prompt_txt})
        ar = _normalize_gemini_aspect_ratio(
            size_str=payload.get("size") or "",
            aspect_str=payload.get("aspect_ratio") or payload.get("ratio") or "",
        )
        n_req = max(1, min(2, int(payload.get("n") or 1)))
        body = {
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {
                "responseModalities": ["IMAGE", "TEXT"],
                "imageConfig": {"aspectRatio": ar},
            },
        }
        t0 = time.time()
        img_urls = []
        tot_usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        last_raw = {}

        def _do_one(req_body):
            try:
                r = httpx.post(url, json=req_body, timeout=self.timeout, headers=self._headers())
            except Exception as e:  # noqa: BLE001
                raise ProviderError("Gemini 生图请求失败：%s" % e, retryable=_is_connect_only_exc(e))
            body_l = (r.text or "").lower()
            is_billing_exhausted = (r.status_code == 402) or (
                r.status_code in (403, 429)
                and any(k in body_l for k in ("billing", "balance", "limit: 0", "quota exceeded for metric", "daily quota"))
            )
            if is_billing_exhausted:
                raise ProviderError("Gemini 生图额度受限 402：%s" % r.text[:160], retryable=False, status_code=402)
            if r.status_code >= 500 or r.status_code == 429:
                raise ProviderError("Gemini 生图 %d：%s" % (r.status_code, r.text[:160]),
                                    retryable=True, retry_after=_parse_retry_after(r), status_code=r.status_code)
            if r.status_code >= 400:
                raise ProviderError("Gemini 生图 %d：%s" % (r.status_code, r.text[:220]),
                                    retryable=False, status_code=r.status_code)
            return r.json()

        for _ in range(n_req):
            try:
                try:
                    data = _with_retry(lambda: _do_one(body), retries=1)
                except ProviderError as e:
                    if getattr(e, "status_code", None) == 400 or "400" in str(e):
                        # 400 降级链：1) 剥离 imageConfig；2) 若含多图参考则退回纯文本
                        fb_body = {
                            "contents": body["contents"],
                            "generationConfig": {"responseModalities": ["IMAGE", "TEXT"]},
                        }
                        try:
                            data = _with_retry(lambda: _do_one(fb_body), retries=1)
                        except ProviderError:
                            if len(parts) > 1:
                                text_only = {
                                    "contents": [{"role": "user", "parts": [{"text": prompt_txt}]}],
                                    "generationConfig": {"responseModalities": ["IMAGE", "TEXT"]},
                                }
                                data = _with_retry(lambda: _do_one(text_only), retries=1)
                            else:
                                raise
                    else:
                        raise
            except ProviderError:
                # Best-of-2 时若第 1 张已成功付费落袋、第 2 张失败，保留第 1 张绝不白扔！
                if img_urls:
                    break
                raise
            last_raw = data if isinstance(data, dict) else {}
            um = last_raw.get("usageMetadata") or {}
            tot_usage["prompt_tokens"] += int(um.get("promptTokenCount") or 0)
            tot_usage["completion_tokens"] += int(um.get("candidatesTokenCount") or 0)
            tot_usage["total_tokens"] += int(um.get("totalTokenCount") or 0)
            for cand in (last_raw.get("candidates") or []):
                c_parts = ((cand.get("content") or {}).get("parts") or [])
                for pt in c_parts:
                    if not isinstance(pt, dict):
                        continue
                    inl_out = pt.get("inlineData") or pt.get("inline_data")
                    if isinstance(inl_out, dict) and inl_out.get("data"):
                        mime_o = str(inl_out.get("mimeType") or inl_out.get("mime_type") or "image/png")
                        img_urls.append("data:%s;base64,%s" % (mime_o, inl_out["data"]))
                        break
        if not img_urls:
            raise ProviderError("Gemini 生图未返回图像数据（可能触发安全过滤或纯文本回复）", retryable=False)
        elapsed_ms = int((time.time() - t0) * 1000)
        return {
            "task_id": last_raw.get("responseId") or "gemini-image-ok",
            "status": "done",
            "url": img_urls[0],
            "urls": img_urls,
            "usage": tot_usage,
            "image_count": len(img_urls),
            "elapsed_ms": elapsed_ms,
            "raw": last_raw,
        }

    def query(self, task_id):
        return {"task_id": task_id, "status": "done"}

    def download(self, result):
        return {"object_key": "image/gemini_out.png", "url": result.get("url")}


class GoogleVeoProvider:
    """Google Gemini Veo 3.1 长时异步视频生成（:predictLongRunning + x-goog-api-key）。"""

    def __init__(self, api_key, api_url, model, poll_sec=10, max_polls=90, timeout=60):
        self.api_key, self.api_url, self.model = api_key, api_url, model
        self.poll_sec, self.max_polls, self.timeout = poll_sec, max_polls, timeout

    def _base(self):
        u = str(self.api_url or "").strip().rstrip("/")
        if u.lower().endswith("/openai"):
            return u[:-len("/openai")]
        return u

    def submit(self, payload):
        import httpx
        url = _join(self._base(), "/models/%s:predictLongRunning" % self.model)
        inst = {"prompt": str(payload.get("prompt") or "")}
        refs_veo = [r for r in (payload.get("reference_images") or []) if r]
        if refs_veo:
            inst["image"] = {"uri": refs_veo[0]}
        params = {}
        if payload.get("duration"):
            params["durationSeconds"] = max(4, min(8, int(payload["duration"])))
        ar_veo = payload.get("aspect_ratio") or payload.get("ratio")
        if ar_veo:
            params["aspectRatio"] = str(ar_veo)
        body = {"instances": [inst]}
        if params:
            body["parameters"] = params

        def _do():
            try:
                r = httpx.post(url, json=body, timeout=self.timeout,
                               headers={"x-goog-api-key": self.api_key})
            except Exception as e:  # noqa: BLE001
                raise ProviderError("Google Veo 提交失败：%s" % e, retryable=_is_connect_only_exc(e))
            if r.status_code >= 500 or r.status_code == 429:
                raise ProviderError("Google Veo %d" % r.status_code, retryable=True, retry_after=_parse_retry_after(r))
            if r.status_code >= 400:
                raise ProviderError("Google Veo %d：%s" % (r.status_code, r.text[:200]), retryable=False)
            return r.json()

        data = _with_retry(_do, retries=2)
        tid = data.get("name") or data.get("task_id")
        if not tid:
            raise ProviderError("Google Veo 未返回任务名", retryable=False)
        return {"task_id": str(tid), "status": "submitted", "audio_driven": False, "native_audio": True}

    def query(self, task_id):
        import httpx
        path = "/" + str(task_id or "").lstrip("/")
        url = _join(self._base(), path)

        def _do():
            try:
                r = httpx.get(url, timeout=self.timeout, headers={"x-goog-api-key": self.api_key})
            except Exception as e:  # noqa: BLE001
                raise ProviderError("Google Veo 查询失败：%s" % e, retryable=True)
            if r.status_code >= 500 or r.status_code == 429:
                raise ProviderError("Google Veo 查询 %d" % r.status_code, retryable=True, retry_after=_parse_retry_after(r))
            if r.status_code >= 400:
                raise ProviderError("Google Veo 查询 %d：%s" % (r.status_code, r.text[:200]), retryable=False)
            return r.json()

        data = _with_retry(_do, retries=2)
        if not data.get("done"):
            return {"task_id": task_id, "status": "running", "url": None, "usage": {}, "raw": data}
        if data.get("error"):
            return {"task_id": task_id, "status": "failed", "url": None, "usage": {}, "raw": data}
        samples = (((data.get("response") or {}).get("generateVideoResponse") or {}).get("generatedSamples") or [])
        video_url = ((samples[0].get("video") or {}).get("uri")) if samples and isinstance(samples[0], dict) else None
        return {"task_id": task_id, "status": "done", "url": video_url, "usage": {}, "raw": data}

    def download(self, result):
        return {"object_key": "video/veo_out.mp4", "url": result.get("url")}


# 全量供应商适配器透明接入调用日志埋点（不改变类身份与返回/异常语义；无 sink 时零开销）
from . import call_logger as _call_logger  # noqa: E402

for _cls, _kind, _async_q in (
    (OpenAICompatText, "text", False),
    (OpenAICompatImage, "image", False),
    (OpenAICompatTTS, "tts", False),
    (AsyncVideoProvider, "video", True),
    (AsyncTaskProvider, "music", True),
    (DashScopeImageProvider, "image", False),
    (DashScopeVideoProvider, "video", True),
    (DashScopeTTSProvider, "tts", False),
    (VolcengineSeedreamImageProvider, "image", False),
    (GeminiImageProvider, "image", False),
    (VolcengineSeedanceProvider, "video", True),
    (KlingVideoProvider, "video", True),
    (ViduVideoProvider, "video", True),
    (GoogleVeoProvider, "video", True),
):
    _call_logger.instrument_adapter_class(_cls, _kind, async_query=_async_q)
