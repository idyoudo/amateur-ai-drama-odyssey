"""全量模型接口调用日志采集与防膨胀摘要提取器（M14 / M17）。

职责：
1. 通过 contextvars 在请求/流水线/Worker 内透传业务上下文（project_id / episode_id / shot_id / action / default_action）。
2. 提供进程级日志 sink 回调（由 API/Worker 注册写库），默认空 sink，保持 film/ 纯函数无 DB 依赖。
3. 严格裁剪请求与结果摘要（绝不存储原始视频/音频二进制、base64 Data URI 或超大文本，单条 JSON ≤ 2 KB），并脱敏密钥与凭据参数。
4. 透明插桩 13 类供应商适配器（不改变 isinstance 类身份、返回值或异常语义）与 VLM 审片调用；日志采集路径全量异常隔离，绝不干扰已执行的业务调用。
"""
import contextlib
import contextvars
import datetime as _dt
import functools
import json
import os
import re
import sys
import threading
import time
from typing import Any, Callable, Dict, Optional, Tuple
from urllib.parse import urlsplit, urlunsplit

MAX_SUMMARY_BYTES = 2048
MAX_STR_LEN = 220
MAX_PREVIEW_LEN = 160
MAX_URL_LEN = 240
MAX_ERROR_LEN = 500
MAX_LIST_ITEMS = 10

_TERMINAL_POLL_STATUSES = frozenset({
    "done", "succeeded", "success", "completed",
    "failed", "error", "cancelled", "canceled", "rejected", "timeout",
})

_DATA_URI_RE = re.compile(r"^data:[^;,\s]{1,64};base64,", re.IGNORECASE)
_HTTP_STATUS_RE = re.compile(
    r"(?:HTTP|status[_\s]*code|status|供应商|查询|响应|返回)\s*[:=]?\s*([45]\d{2})\b",
    re.IGNORECASE,
)
_BEARER_SECRET_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9._~+/=-]{8,}", re.IGNORECASE)
_QUERY_SECRET_RE = re.compile(
    r"([?&](?:api_?key|key|token|access_token|secret|password|auth|sig|signature)=)[^&\s\"'<>]+",
    re.IGNORECASE,
)

_SENSITIVE_KEYS = frozenset({
    "api_key", "authorization", "secret", "password", "token", "access_token",
    "x-goog-api-key", "x-api-key", "b64_json", "image_base64", "audio_base64", "video_base64",
})

_CALL_CTX: contextvars.ContextVar = contextvars.ContextVar("aado_model_call_ctx", default=None)

_SINK_LOCK = threading.Lock()
_LOG_SINK: Optional[Callable[[Dict[str, Any]], None]] = None
_LAST_WARN_TS = 0.0


def _warn_rate_limited(msg: str) -> None:
    global _LAST_WARN_TS
    now = time.monotonic()
    if now - _LAST_WARN_TS >= 15.0:
        _LAST_WARN_TS = now
        try:
            sys.stderr.write("[aado.call_logger] %s\n" % msg)
        except Exception:  # noqa: BLE001
            pass


def set_log_sink(sink: Optional[Callable[[Dict[str, Any]], None]]) -> None:
    """注册（或清空）进程级调用日志写入回调。"""
    global _LOG_SINK
    with _SINK_LOCK:
        _LOG_SINK = sink


def get_log_sink() -> Optional[Callable[[Dict[str, Any]], None]]:
    with _SINK_LOCK:
        return _LOG_SINK


def get_call_context() -> Dict[str, Any]:
    cur = _CALL_CTX.get()
    return dict(cur) if isinstance(cur, dict) else {}


def _coerce_int(val: Any) -> Optional[int]:
    if val is None or val == "" or isinstance(val, bool):
        return None
    try:
        return int(val)
    except Exception:  # noqa: BLE001
        return None


def _safe_int(val: Any, default: int = 0) -> int:
    if val is None or isinstance(val, bool):
        return default
    try:
        return int(val)
    except Exception:  # noqa: BLE001
        try:
            return int(float(val))
        except Exception:  # noqa: BLE001
            return default


def _safe_float(val: Any, default: float = 0.0) -> float:
    if val is None or isinstance(val, bool):
        return default
    try:
        return float(val)
    except Exception:  # noqa: BLE001
        return default


@contextlib.contextmanager
def call_context(
    project_id: Optional[int] = None,
    episode_id: Optional[int] = None,
    shot_id: Optional[int] = None,
    run_id: Optional[int] = None,
    stage_key: Optional[str] = None,
    item_id: Optional[int] = None,
    action: Optional[str] = None,
    default_action: Optional[str] = None,
    stage: Optional[str] = None,
    label: Optional[str] = None,
    inflight_hook: Optional[Callable[[str, Dict[str, Any]], None]] = None,
    replace: bool = False,
):
    """在当前协程/线程上下文内绑定项目/分集/镜头/工作流运行与动作标签（支持嵌套叠加）。

    action 用于显式业务环节（高优先级）；default_action 用于路由/流水线级兜底（可被 VLM 门禁名覆盖）。
    inflight_hook(phase, info) 用于向工作流监控器实时上报外部模型调用起止（全异常隔离）。
    """
    base = {} if replace else get_call_context()
    if project_id is not None:
        pid = _coerce_int(project_id)
        if pid is not None:
            base["project_id"] = pid
    if episode_id is not None:
        eid = _coerce_int(episode_id)
        if eid is not None:
            base["episode_id"] = eid
    if shot_id is not None:
        sid = _coerce_int(shot_id)
        if sid is not None:
            base["shot_id"] = sid
    if run_id is not None:
        rid = _coerce_int(run_id)
        if rid is not None:
            base["run_id"] = rid
    if stage_key:
        base["stage_key"] = str(stage_key).strip()[:32]
    if item_id is not None:
        iid = _coerce_int(item_id)
        if iid is not None:
            base["item_id"] = iid
    if action:
        base["action"] = str(action).strip()[:64]
    if default_action:
        base["default_action"] = str(default_action).strip()[:64]
    if stage:
        base["stage"] = str(stage).strip()[:32]
    if label:
        base["label"] = str(label).strip()[:96]
    if inflight_hook is not None:
        base["inflight_hook"] = inflight_hook
    token = _CALL_CTX.set(base)
    try:
        yield base
    finally:
        _CALL_CTX.reset(token)


def _notify_inflight(phase: str, info: Dict[str, Any]) -> None:
    """安全触发当前上下文绑定的活跃调用钩子（绝不抛出异常干扰业务）。"""
    ctx = get_call_context()
    hook = ctx.get("inflight_hook")
    if not callable(hook):
        return
    try:
        payload = dict(info)
        if "run_id" not in payload and ctx.get("run_id") is not None:
            payload["run_id"] = ctx.get("run_id")
        if "stage_key" not in payload and ctx.get("stage_key"):
            payload["stage_key"] = ctx.get("stage_key")
        if "item_id" not in payload and ctx.get("item_id") is not None:
            payload["item_id"] = ctx.get("item_id")
        if "label" not in payload and ctx.get("label"):
            payload["label"] = ctx.get("label")
        hook(phase, payload)
    except Exception as exc:  # noqa: BLE001
        _warn_rate_limited("inflight_hook 异常已隔离：%s" % str(exc)[:160])


def compute_call_date(dt_utc: _dt.datetime) -> str:
    """按配置时区（默认东八区 UTC+8）计算 YYYY-MM-DD 日期字符串，便于按自然日 SQL 聚合。"""
    try:
        offset_h = float(os.environ.get("AADO_LOG_TZ_OFFSET_HOURS", "8"))
    except Exception:  # noqa: BLE001
        offset_h = 8.0
    local_dt = dt_utc + _dt.timedelta(hours=offset_h)
    return local_dt.strftime("%Y-%m-%d")


def sanitize_endpoint(url: Optional[str]) -> str:
    """去除 URL 中的查询凭据与片段，保留 scheme://host/path，防止泄露 key 或超长签名。"""
    raw = str(url or "").strip()
    if not raw:
        return ""
    try:
        parts = urlsplit(raw)
        if parts.scheme and parts.netloc:
            netloc = parts.netloc.split("@")[-1]
            clean = urlunsplit((parts.scheme, netloc, parts.path, "", ""))
            return clean[:256]
    except Exception:  # noqa: BLE001
        pass
    return raw.split("?", 1)[0][:256]


def sanitize_error_message(msg: Optional[str]) -> str:
    """对错误文本脱敏（移除 Bearer 凭据、敏感 URL 查询参数与内嵌 base64 Data URI）。"""
    s = str(msg or "").strip()
    if not s:
        return ""
    s = _BEARER_SECRET_RE.sub(r"\1<redacted>", s)
    s = _QUERY_SECRET_RE.sub(r"\1<redacted>", s)
    if "base64," in s:
        s = re.sub(r"data:[^;,\s]{1,64};base64,[A-Za-z0-9+/=]{20,}", "<data_uri_redacted>", s, flags=re.IGNORECASE)
    return s[:MAX_ERROR_LEN]


def detect_vendor(api_url: Optional[str] = None, model: Optional[str] = None, cls_name: str = "") -> str:
    """从适配器类名 / URL / 模型名识别供应商标识。"""
    cname = str(cls_name or "").lower()
    url_l = str(api_url or "").lower()
    mod_l = str(model or "").lower()
    if "dashscope" in cname or "dashscope" in url_l or "aliyuncs.com" in url_l:
        return "dashscope"
    if (
        "volcengine" in cname or "volces.com" in url_l or "volcengine.com" in url_l
        or "seedance" in mod_l or "seedream" in mod_l or "doubao" in mod_l
    ):
        return "volcengine"
    if "kling" in cname or "klingai" in url_l or "kling" in mod_l:
        return "kling"
    if "vidu" in cname or "vidu" in url_l or "shengshu" in url_l or "vidu" in mod_l:
        return "vidu"
    if "google" in cname or "veo" in cname or "googleapis.com" in url_l or "veo" in mod_l or "gemini" in mod_l:
        return "google"
    if "openai.com" in url_l or mod_l.startswith(("gpt-", "o1-", "o3-", "o4-", "dall-e", "tts-")):
        return "openai"
    if "deepseek" in url_l or "deepseek" in mod_l:
        return "deepseek"
    if "anthropic" in url_l or "claude" in mod_l:
        return "anthropic"
    if "minimax" in url_l or "minimax" in mod_l:
        return "minimax"
    return "openai_compat"


def _compact_str(val: str, max_len: int = MAX_STR_LEN) -> str:
    if _DATA_URI_RE.match(val):
        return "<data_uri:%d_chars>" % len(val)
    if len(val) <= max_len:
        return val
    return val[:max_len] + "…(+%d chars)" % (len(val) - max_len)


def _compact_url(val: Any) -> Optional[str]:
    if not val:
        return None
    s = str(val).strip()
    if not s:
        return None
    if _DATA_URI_RE.match(s):
        return "<data_uri:%d_chars>" % len(s)
    # 若 URL 携带敏感查询参数，先脱敏
    s = _QUERY_SECRET_RE.sub(r"\1<redacted>", s)
    if len(s) <= MAX_URL_LEN:
        return s
    clean = sanitize_endpoint(s)
    if clean and len(clean) <= MAX_URL_LEN - 16:
        return clean + "?<signed>"
    return s[:MAX_URL_LEN - 3] + "..."


def sanitize_value(val: Any, max_str: int = MAX_STR_LEN, max_list: int = MAX_LIST_ITEMS, _depth: int = 0) -> Any:
    """递归裁剪任意对象，杜绝二进制/base64/超大文本与凭据进入日志表。"""
    if val is None or isinstance(val, (bool, int, float)):
        return val
    if isinstance(val, (bytes, bytearray, memoryview)):
        return "<bytes:%d>" % len(val)
    if isinstance(val, str):
        return _compact_str(val, max_len=max_str)
    if _depth >= 4:
        return "<truncated_depth>"
    if isinstance(val, (list, tuple)):
        out = [sanitize_value(x, max_str=max_str, max_list=max_list, _depth=_depth + 1)
               for x in val[:max_list]]
        if len(val) > max_list:
            out.append("<+%d more>" % (len(val) - max_list))
        return out
    if isinstance(val, dict):
        out_d = {}
        items = list(val.items())
        for k, v in items[:24]:
            ks = str(k)[:64]
            kl = ks.lower()
            if kl in _SENSITIVE_KEYS:
                if isinstance(v, (bytes, bytearray, str)):
                    out_d[ks] = "<omitted:%d>" % len(v)
                else:
                    out_d[ks] = "<omitted>"
                continue
            if kl == "audio_bytes" and not isinstance(v, (int, float)):
                out_d[ks] = "<omitted:%d>" % len(v) if isinstance(v, (bytes, bytearray, str)) else "<omitted>"
                continue
            out_d[ks] = sanitize_value(v, max_str=max_str, max_list=max_list, _depth=_depth + 1)
        if len(items) > 24:
            out_d["_omitted_keys"] = len(items) - 24
        return out_d
    return _compact_str(str(val), max_len=max_str)


def cap_json_bytes(obj: Dict[str, Any], max_bytes: int = MAX_SUMMARY_BYTES) -> Dict[str, Any]:
    """确保字典序列化为 UTF-8 JSON 后严格不超过 max_bytes，防止极端情况撑爆数据库。"""
    cleaned = sanitize_value(obj)
    if not isinstance(cleaned, dict):
        cleaned = {"value": cleaned}
    try:
        raw = json.dumps(cleaned, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(raw) <= max_bytes:
            return cleaned
    except Exception:  # noqa: BLE001
        return {"_truncated": True}

    tight = sanitize_value(cleaned, max_str=96, max_list=4)
    try:
        raw2 = json.dumps(tight, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(raw2) <= max_bytes:
            return tight
    except Exception:  # noqa: BLE001
        pass

    kept = {}
    used = 32
    for k, v in tight.items():
        piece = json.dumps({k: v}, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if used + len(piece) <= max_bytes:
            kept[k] = v
            used += len(piece)
        else:
            kept["_truncated"] = True
            break
    return kept


def summarize_request(kind: str, operation: str, payload: Any = None, task_id: Optional[str] = None) -> Dict[str, Any]:
    """提取轻量化请求摘要（不含 base64 图片或完整超长剧本原文）。"""
    if operation == "query":
        return cap_json_bytes({"task_id": str(task_id or "")[:128]})
    p = payload if isinstance(payload, dict) else {}
    out: Dict[str, Any] = {}
    prompt = p.get("prompt")
    if isinstance(prompt, str) and prompt:
        one_line = " ".join(prompt.split())
        out["prompt_chars"] = len(prompt)
        out["prompt_preview"] = _compact_str(one_line, max_len=MAX_PREVIEW_LEN)
    sys_p = p.get("system_prompt")
    if isinstance(sys_p, str) and sys_p:
        out["system_prompt_chars"] = len(sys_p)

    ref_cnt = 0
    for list_key in ("reference_images", "images", "ref_images"):
        v = p.get(list_key)
        if isinstance(v, (list, tuple)):
            ref_cnt += len([x for x in v if x])
    for single_key in ("image_url", "first_frame", "last_frame", "image", "image_tail"):
        if p.get(single_key):
            ref_cnt += 1
    if ref_cnt:
        out["ref_image_count"] = ref_cnt
    if p.get("audio_url"):
        out["has_audio_url"] = True
    if p.get("reference_audio_url"):
        out["has_ref_audio"] = True

    scalar_keys = (
        "size", "ratio", "aspect_ratio", "resolution", "duration",
        "voice", "n", "json_mode", "enable_thinking", "max_tokens",
        "generate_audio", "mode", "tier", "gate",
    )
    for k in scalar_keys:
        if k in p and p[k] is not None and p[k] != "":
            out[k] = p[k]
    return cap_json_bytes(out)


def _extract_usage_metrics(res: Dict[str, Any], kind: str) -> Dict[str, Any]:
    u = res.get("usage") if isinstance(res.get("usage"), dict) else {}
    pt = _safe_int(u.get("prompt_tokens") if u.get("prompt_tokens") is not None else u.get("input_tokens"), 0)
    ct = _safe_int(u.get("completion_tokens") if u.get("completion_tokens") is not None else u.get("output_tokens"), 0)
    tt = _safe_int(u.get("total_tokens"), 0) or (pt + ct)
    p_det = u.get("prompt_tokens_details") if isinstance(u.get("prompt_tokens_details"), dict) else {}
    cached = _safe_int(
        p_det.get("cached_tokens") if p_det.get("cached_tokens") is not None else u.get("cached_tokens"),
        0,
    )

    imgs = _safe_int(u.get("image_count") if u.get("image_count") is not None else res.get("image_count"), 0)
    if not imgs and kind == "image":
        urls = res.get("urls")
        if isinstance(urls, list) and urls:
            imgs = len([x for x in urls if x])
        elif res.get("url"):
            imgs = 1

    raw_vs = (
        u.get("video_duration")
        if u.get("video_duration") is not None
        else (
            u.get("output_duration")
            if u.get("output_duration") is not None
            else (u.get("duration") if u.get("duration") is not None else res.get("video_seconds"))
        )
    )
    vsec = _safe_float(raw_vs, 0.0)
    achars = _safe_int(res.get("audio_chars") if res.get("audio_chars") is not None else u.get("characters"), 0)
    return {
        "prompt_tokens": max(0, pt),
        "completion_tokens": max(0, ct),
        "cached_tokens": max(0, cached),
        "total_tokens": max(0, tt),
        "image_count": max(0, imgs),
        "video_seconds": round(max(0.0, vsec), 2),
        "audio_chars": max(0, achars),
    }


def _extract_remote_error(res: Dict[str, Any]) -> Tuple[Optional[str], Optional[str]]:
    """从异步视频/任务失败响应中提取简洁错误码与脱敏错误信息。"""
    raw = res.get("raw") if isinstance(res.get("raw"), dict) else {}
    nested_err = raw.get("error") if isinstance(raw.get("error"), dict) else {}
    err_code = (
        res.get("error_code")
        or nested_err.get("code")
        or raw.get("code")
        or raw.get("err_code")
    )
    err_msg = (
        res.get("error")
        or res.get("message")
        or nested_err.get("message")
        or raw.get("task_status_msg")
        or raw.get("message")
        or raw.get("fail_reason")
    )
    if isinstance(err_msg, dict):
        err_msg = err_msg.get("message") or json.dumps(err_msg, ensure_ascii=False)
    ec = str(err_code).strip()[:64] if err_code else None
    em = sanitize_error_message(err_msg) if err_msg else None
    return ec, (em or None)


def summarize_result(
    kind: str,
    operation: str,
    result: Any,
) -> Tuple[str, Optional[str], Dict[str, Any], Dict[str, Any], Optional[str], Optional[str]]:
    """解析适配器返回值为：(status, provider_task_id, metrics, result_summary, err_code, err_msg)。"""
    r = result if isinstance(result, dict) else {"value": result}
    raw_status = str(r.get("status") or "").strip().lower()
    task_id = str(r.get("task_id") or "").strip()[:128] or None
    metrics = _extract_usage_metrics(r, kind)

    if raw_status in ("failed", "error", "cancelled", "canceled", "rejected"):
        status = "failed"
    elif raw_status == "submitted":
        status = "submitted"
    elif raw_status in ("running", "pending", "queued", "processing", "in_progress"):
        status = "running"
    else:
        status = "success"

    err_code: Optional[str] = None
    err_msg: Optional[str] = None
    if status == "failed":
        err_code, err_msg = _extract_remote_error(r)
        if not err_code:
            err_code = "remote_failed"

    summary: Dict[str, Any] = {}
    if raw_status:
        summary["remote_status"] = raw_status
    if task_id:
        summary["task_id"] = task_id

    if kind == "text":
        txt_obj = r.get("text")
        if isinstance(txt_obj, dict):
            if txt_obj.get("id"):
                summary["response_id"] = str(txt_obj.get("id"))[:96]
            if txt_obj.get("model"):
                summary["response_model"] = str(txt_obj.get("model"))[:96]
            choices = txt_obj.get("choices")
            if isinstance(choices, list) and choices and isinstance(choices[0], dict):
                c0 = choices[0]
                if c0.get("finish_reason"):
                    summary["finish_reason"] = str(c0.get("finish_reason"))[:32]
                msg = c0.get("message") if isinstance(c0.get("message"), dict) else {}
                content = msg.get("content") or ""
                if isinstance(content, list):
                    content = "".join(str(x.get("text") or "") for x in content if isinstance(x, dict))
                content_s = str(content)
                summary["text_chars"] = len(content_s)
                if content_s.strip():
                    summary["text_preview"] = _compact_str(" ".join(content_s.split()), max_len=MAX_PREVIEW_LEN)
                if msg.get("reasoning_content"):
                    summary["has_reasoning"] = True
        elif isinstance(txt_obj, str):
            summary["text_chars"] = len(txt_obj)
            summary["text_preview"] = _compact_str(" ".join(txt_obj.split()), max_len=MAX_PREVIEW_LEN)
    elif kind == "image":
        urls_raw = r.get("urls") if isinstance(r.get("urls"), list) else ([r.get("url")] if r.get("url") else [])
        compact_urls = [u for u in (_compact_url(x) for x in urls_raw[:4]) if u]
        summary["image_count"] = metrics["image_count"] or len(urls_raw)
        if compact_urls:
            summary["urls"] = compact_urls
        if r.get("url") and not compact_urls:
            summary["has_url"] = True
    elif kind == "tts":
        ab = r.get("audio_bytes")
        byte_len = len(ab) if isinstance(ab, (bytes, bytearray)) else _safe_int(r.get("bytes"), 0)
        if byte_len:
            summary["audio_bytes"] = byte_len
        if metrics["audio_chars"]:
            summary["audio_chars"] = metrics["audio_chars"]
        u = _compact_url(r.get("url"))
        if u:
            summary["url"] = u
            summary["has_url"] = True
    else:
        u = _compact_url(r.get("url"))
        if u:
            summary["has_url"] = True
            summary["url"] = u
        elif operation == "query" and status == "success":
            summary["has_url"] = False
        if metrics["video_seconds"]:
            summary["video_seconds"] = metrics["video_seconds"]
        if "native_audio" in r:
            summary["native_audio"] = bool(r.get("native_audio"))
        if "audio_driven" in r:
            summary["audio_driven"] = bool(r.get("audio_driven"))
        if err_code:
            summary["error_code"] = err_code
        if err_msg:
            summary["error_message"] = _compact_str(err_msg, max_len=200)

    return status, task_id, metrics, cap_json_bytes(summary), err_code, err_msg


def summarize_exception(exc: BaseException) -> Tuple[str, Optional[int], str, str, Dict[str, Any]]:
    """将异常归一化为：(status, http_status, error_code, error_message, result_summary)。"""
    raw_msg = str(exc or "").strip()
    exc_name = type(exc).__name__
    msg_l = raw_msg.lower()
    is_timeout = (
        "timeout" in exc_name.lower()
        or "timed out" in msg_l
        or "timeout" in msg_l
    )
    status = "timeout" if is_timeout else "failed"

    http_status = _coerce_int(getattr(exc, "status_code", None))
    if http_status is None:
        m = _HTTP_STATUS_RE.search(raw_msg)
        if m:
            http_status = _coerce_int(m.group(1))
    if http_status is not None and not (100 <= http_status <= 599):
        http_status = None

    if is_timeout:
        err_code = "timeout"
    elif http_status == 402:
        err_code = "balance_exhausted"
    elif http_status == 429:
        err_code = "rate_limited"
    elif http_status is not None and http_status >= 400:
        err_code = "http_%d" % http_status
    else:
        err_code = exc_name[:64]

    err_msg = sanitize_error_message(raw_msg or exc_name)
    summary = {
        "error_type": exc_name,
        "retryable": getattr(exc, "retryable", None),
        "http_status": http_status,
        "error_code": err_code,
    }
    return status, http_status, err_code, err_msg, cap_json_bytes(summary)


def emit_call_log(record: Dict[str, Any]) -> None:
    """安全派发一条模型调用日志；写日志本身绝不抛出异常干扰业务。"""
    sink = get_log_sink()
    if sink is None:
        return
    try:
        sink(record)
    except Exception as exc:  # noqa: BLE001
        _warn_rate_limited("sink 写入异常：%s" % str(exc)[:160])


def _should_log_poll_status(raw_status: str) -> bool:
    if str(os.environ.get("AADO_LOG_ALL_POLLS", "")).strip().lower() in ("1", "true", "yes"):
        return True
    return str(raw_status or "").strip().lower() in _TERMINAL_POLL_STATUSES


def _build_record(
    *,
    started_at: _dt.datetime,
    ended_at: _dt.datetime,
    duration_ms: int,
    kind: str,
    operation: str,
    vendor: str,
    model: str,
    endpoint: str,
    status: str,
    http_status: Optional[int],
    provider_task_id: Optional[str],
    metrics: Dict[str, Any],
    error_code: Optional[str],
    error_message: Optional[str],
    request_summary: Dict[str, Any],
    result_summary: Dict[str, Any],
    action_override: Optional[str] = None,
) -> Dict[str, Any]:
    ctx = get_call_context()
    # 显式业务 action > 适配器/VLM 门禁 action_override > 路由/流水线兜底 default_action > kind_operation
    action = str(
        ctx.get("action")
        or action_override
        or ctx.get("default_action")
        or ("%s_%s" % (kind, operation))
    )[:64]
    return {
        "project_id": ctx.get("project_id"),
        "episode_id": ctx.get("episode_id"),
        "shot_id": ctx.get("shot_id"),
        "run_id": ctx.get("run_id"),
        "stage_key": ctx.get("stage_key"),
        "item_id": ctx.get("item_id"),
        "call_date": compute_call_date(started_at),
        "started_at": started_at,
        "ended_at": ended_at,
        "duration_ms": max(0, _safe_int(duration_ms, 0)),
        "kind": str(kind or "text")[:24],
        "operation": str(operation or "submit")[:24],
        "action": action,
        "vendor": str(vendor or "unknown")[:48],
        "model": str(model or "")[:128],
        "endpoint": sanitize_endpoint(endpoint),
        "status": str(status or "success")[:24],
        "http_status": _coerce_int(http_status),
        "provider_task_id": provider_task_id,
        "prompt_tokens": max(0, _safe_int(metrics.get("prompt_tokens"), 0)),
        "completion_tokens": max(0, _safe_int(metrics.get("completion_tokens"), 0)),
        "cached_tokens": max(0, _safe_int(metrics.get("cached_tokens"), 0)),
        "total_tokens": max(0, _safe_int(metrics.get("total_tokens"), 0)),
        "image_count": max(0, _safe_int(metrics.get("image_count"), 0)),
        "video_seconds": round(max(0.0, _safe_float(metrics.get("video_seconds"), 0.0)), 2),
        "audio_chars": max(0, _safe_int(metrics.get("audio_chars"), 0)),
        "error_code": (str(error_code)[:64] if error_code else None),
        "error_message": (sanitize_error_message(error_message) if error_message else None),
        "request_summary": cap_json_bytes(request_summary),
        "result_summary": cap_json_bytes(result_summary),
    }


def log_vlm_call(
    *,
    started_at: _dt.datetime,
    ended_at: _dt.datetime,
    duration_ms: int,
    api_url: str,
    model: str,
    gate_name: str,
    user_prompt: str,
    max_tokens: int,
    max_side: int,
    parsed: Optional[Dict[str, Any]],
    err: str,
    usage: Optional[Dict[str, Any]],
    http_status: Optional[int] = None,
) -> None:
    """记录一条 VLM 多模态视觉审片调用日志（全异常隔离，绝不存储 base64 图像）。"""
    if get_log_sink() is None:
        return
    try:
        u = usage if isinstance(usage, dict) else {}
        metrics = _extract_usage_metrics({"usage": u}, "vlm")
        req_sum = summarize_request("vlm", "vlm_judge", {
            "gate": gate_name or "vlm_judge",
            "prompt": user_prompt,
            "max_tokens": max_tokens,
            "ref_images": ["<vlm_image>"],
        })
        if max_side:
            req_sum["max_side"] = _safe_int(max_side, 0)

        if parsed is not None:
            status = "success"
            err_code = None
            err_msg = None
            defects = [str(x)[:48] for x in (parsed.get("defects") or [])[:8]]
            reasons = [_compact_str(str(x), max_len=120) for x in (parsed.get("reasons") or [])[:3]]
            res_sum = {
                "gate": gate_name or "vlm_judge",
                "verdict": parsed.get("verdict"),
                "pass": parsed.get("pass"),
                "score": parsed.get("score"),
                "defects": defects,
                "reasons": reasons,
                "rewrite_hint": _compact_str(str(parsed.get("rewrite_hint") or ""), max_len=120),
            }
        else:
            err_l = str(err or "").lower()
            status = "timeout" if ("timeout" in err_l or "timed out" in err_l) else "failed"
            err_code = "timeout" if status == "timeout" else (("http_%d" % http_status) if http_status else "vlm_error")
            err_msg = sanitize_error_message(err or "VLM 调用失败")
            res_sum = {
                "gate": gate_name or "vlm_judge",
                "verdict": "not_verified",
                "error_code": err_code,
                "error_message": _compact_str(err_msg, max_len=200),
            }

        clean_gate = re.sub(r"[^a-z0-9_]+", "_", str(gate_name or "").lower()).strip("_")
        default_action = ("vlm_gate_" + clean_gate)[:64] if clean_gate else "vlm_judge"
        rec = _build_record(
            started_at=started_at,
            ended_at=ended_at,
            duration_ms=duration_ms,
            kind="vlm",
            operation="vlm_judge",
            vendor=detect_vendor(api_url, model, "vlm_judge"),
            model=model,
            endpoint=api_url,
            status=status,
            http_status=http_status,
            provider_task_id=None,
            metrics=metrics,
            error_code=err_code,
            error_message=err_msg,
            request_summary=req_sum,
            result_summary=res_sum,
            action_override=default_action,
        )
        emit_call_log(rec)
    except Exception as exc:  # noqa: BLE001
        _warn_rate_limited("log_vlm_call 异常已隔离：%s" % str(exc)[:160])


def instrument_adapter_class(cls, default_kind: str, async_query: bool = False):
    """透明包裹适配器类的 submit（及异步类的 query），不改变类身份与行为；日志采集全异常隔离。"""
    if getattr(cls, "_aado_call_logged", False):
        return cls

    orig_submit = cls.submit

    @functools.wraps(orig_submit)
    def _wrapped_submit(self, payload, *args, **kwargs):
        ctx_now = get_call_context()
        has_hook = callable(ctx_now.get("inflight_hook"))
        has_sink = get_log_sink() is not None
        if not has_sink and not has_hook:
            return orig_submit(self, payload, *args, **kwargs)
        kind = str(getattr(self, "kind", None) or default_kind)
        api_url = str(getattr(self, "api_url", "") or "")
        model = str(getattr(self, "model", "") or "")
        vendor = detect_vendor(api_url, model, type(self).__name__)
        call_action = str(ctx_now.get("action") or ctx_now.get("default_action") or ("%s_submit" % kind))[:64]
        call_id = "%s:%d:%d" % (kind, threading.get_ident(), int(time.time() * 1000))
        if has_sink:
            try:
                req_sum = summarize_request(kind, "submit", payload)
            except Exception:  # noqa: BLE001
                req_sum = {}
        else:
            req_sum = {}
        started_at = _dt.datetime.utcnow()
        started_epoch = round(time.time(), 2)
        t0 = time.monotonic()
        if has_hook:
            _notify_inflight("start", {
                "call_id": call_id,
                "kind": kind,
                "action": call_action,
                "vendor": vendor,
                "model": model,
                "started_at": started_epoch,
            })
        try:
            res = orig_submit(self, payload, *args, **kwargs)
        except Exception as exc:
            dur_ms = int((time.monotonic() - t0) * 1000)
            st, h_st, e_code, e_msg, res_sum = summarize_exception(exc)
            if has_hook:
                _notify_inflight("end", {
                    "call_id": call_id,
                    "kind": kind,
                    "action": call_action,
                    "vendor": vendor,
                    "model": model,
                    "status": st,
                    "duration_ms": dur_ms,
                    "error_code": e_code,
                    "error_message": e_msg,
                })
            if has_sink:
                try:
                    ended_at = _dt.datetime.utcnow()
                    rec = _build_record(
                        started_at=started_at,
                        ended_at=ended_at,
                        duration_ms=dur_ms,
                        kind=kind,
                        operation="submit",
                        vendor=vendor,
                        model=model,
                        endpoint=api_url,
                        status=st,
                        http_status=h_st,
                        provider_task_id=None,
                        metrics={},
                        error_code=e_code,
                        error_message=e_msg,
                        request_summary=req_sum,
                        result_summary=res_sum,
                    )
                    emit_call_log(rec)
                except Exception as log_exc:  # noqa: BLE001
                    _warn_rate_limited("submit 异常日志构建失败已隔离：%s" % str(log_exc)[:160])
            raise
        dur_ms = int((time.monotonic() - t0) * 1000)
        st, tid, metrics, res_sum, e_code, e_msg = summarize_result(kind, "submit", res)
        if has_hook:
            _notify_inflight("end", {
                "call_id": call_id,
                "kind": kind,
                "action": call_action,
                "vendor": vendor,
                "model": model,
                "status": st,
                "duration_ms": dur_ms,
                "error_code": e_code,
                "error_message": e_msg,
            })
        if has_sink:
            try:
                ended_at = _dt.datetime.utcnow()
                rec = _build_record(
                    started_at=started_at,
                    ended_at=ended_at,
                    duration_ms=dur_ms,
                    kind=kind,
                    operation="submit",
                    vendor=vendor,
                    model=model,
                    endpoint=api_url,
                    status=st,
                    http_status=200,
                    provider_task_id=tid,
                    metrics=metrics,
                    error_code=e_code,
                    error_message=e_msg,
                    request_summary=req_sum,
                    result_summary=res_sum,
                )
                emit_call_log(rec)
            except Exception as log_exc:  # noqa: BLE001
                _warn_rate_limited("submit 成功日志构建失败已隔离：%s" % str(log_exc)[:160])
        return res

    cls.submit = _wrapped_submit

    if async_query and hasattr(cls, "query"):
        orig_query = cls.query

        @functools.wraps(orig_query)
        def _wrapped_query(self, task_id, *args, **kwargs):
            if get_log_sink() is None:
                return orig_query(self, task_id, *args, **kwargs)
            kind = str(getattr(self, "kind", None) or default_kind)
            api_url = str(getattr(self, "api_url", "") or "")
            model = str(getattr(self, "model", "") or "")
            vendor = detect_vendor(api_url, model, type(self).__name__)
            try:
                req_sum = summarize_request(kind, "query", task_id=task_id)
            except Exception:  # noqa: BLE001
                req_sum = {}
            started_at = _dt.datetime.utcnow()
            t0 = time.monotonic()
            try:
                res = orig_query(self, task_id, *args, **kwargs)
            except Exception as exc:
                try:
                    ended_at = _dt.datetime.utcnow()
                    dur_ms = int((time.monotonic() - t0) * 1000)
                    st, h_st, e_code, e_msg, res_sum = summarize_exception(exc)
                    rec = _build_record(
                        started_at=started_at,
                        ended_at=ended_at,
                        duration_ms=dur_ms,
                        kind=kind,
                        operation="query",
                        vendor=vendor,
                        model=model,
                        endpoint=api_url,
                        status=st,
                        http_status=h_st,
                        provider_task_id=str(task_id or "")[:128] or None,
                        metrics={},
                        error_code=e_code,
                        error_message=e_msg,
                        request_summary=req_sum,
                        result_summary=res_sum,
                    )
                    emit_call_log(rec)
                except Exception as log_exc:  # noqa: BLE001
                    _warn_rate_limited("query 异常日志构建失败已隔离：%s" % str(log_exc)[:160])
                raise
            try:
                ended_at = _dt.datetime.utcnow()
                dur_ms = int((time.monotonic() - t0) * 1000)
                raw_status = str((res or {}).get("status") or "") if isinstance(res, dict) else ""
                if _should_log_poll_status(raw_status):
                    st, tid, metrics, res_sum, e_code, e_msg = summarize_result(kind, "query", res)
                    rec = _build_record(
                        started_at=started_at,
                        ended_at=ended_at,
                        duration_ms=dur_ms,
                        kind=kind,
                        operation="query",
                        vendor=vendor,
                        model=model,
                        endpoint=api_url,
                        status=st,
                        http_status=200,
                        provider_task_id=tid or (str(task_id or "")[:128] or None),
                        metrics=metrics,
                        error_code=e_code,
                        error_message=e_msg,
                        request_summary=req_sum,
                        result_summary=res_sum,
                    )
                    emit_call_log(rec)
            except Exception as log_exc:  # noqa: BLE001
                _warn_rate_limited("query 成功日志构建失败已隔离：%s" % str(log_exc)[:160])
            return res

        cls.query = _wrapped_query

    cls._aado_call_logged = True
    return cls
