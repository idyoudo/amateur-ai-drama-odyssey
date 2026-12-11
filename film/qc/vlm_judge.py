"""Tier-2 多模态视觉导演审片器（复用现有兼容 OpenAI 的多模态文本模型如 qwen4-max）。

职责：
1. 门禁 1（S1-S3）：定景母图生成后先审后用（空间尺度开阔度、空镜纯净度、时段天气一致）。
2. 门禁 2（K2-K5）：关键帧生视频前拼三联对照图审片（场景尺度一致、人数/外貌一致、无裁边、无文字）。
3. 门禁 3（M4）：成片终审网格图跨镜连续性巡检（跳画风、跳昼夜、场景崩坏、字幕截断/遮挡）。

治理铁律（AGENTS.md §3.6）：未配置真实模型或调用异常时诚实返回 verdict="not_verified"，绝不伪造通过。
"""
import base64
import io
import json
import os
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw


def _is_vlm_configured(text_cfg: Optional[Dict[str, Any]]) -> bool:
    if not isinstance(text_cfg, dict):
        return False
    return bool(str(text_cfg.get("api_key") or "").strip() and str(text_cfg.get("api_url") or "").strip())


def _img_to_data_uri(img: Image.Image, max_side: int = 576, quality: int = 70) -> str:
    im = img.convert("RGB")
    w, h = im.size
    if max(w, h) > max_side:
        scale = float(max_side) / float(max(w, h))
        im = im.resize((max(16, int(round(w * scale))), max(16, int(round(h * scale)))), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=quality)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _draw_badge(im: Image.Image, label: str) -> Image.Image:
    out = im.copy()
    draw = ImageDraw.Draw(out)
    txt = str(label or "")[:24]
    if txt:
        box_w = min(out.width - 8, max(56, len(txt) * 9 + 12))
        draw.rectangle([3, 3, 3 + box_w, 22], fill=(15, 15, 15))
        draw.text((8, 6), txt, fill=(255, 240, 120))
    return out


def stitch_comparison_strip(
    panels: Sequence[Tuple[str, str]],
    cell_w: int = 216,
    cell_h: int = 324,
) -> Optional[Image.Image]:
    """将多张参考图/待审图横向拼接为带清晰标签的对照审片图。"""
    loaded: List[Image.Image] = []
    for label, path in panels:
        if not path or not os.path.isfile(path):
            continue
        try:
            with Image.open(path) as raw:
                im = raw.convert("RGB")
                im.thumbnail((cell_w, cell_h), Image.LANCZOS)
                tile = Image.new("RGB", (cell_w, cell_h), (24, 24, 24))
                ox = (cell_w - im.width) // 2
                oy = (cell_h - im.height) // 2
                tile.paste(im, (ox, oy))
                loaded.append(_draw_badge(tile, label))
        except Exception:  # noqa: BLE001
            continue
    if not loaded:
        return None
    canvas = Image.new("RGB", (cell_w * len(loaded), cell_h), (18, 18, 18))
    for i, tile in enumerate(loaded):
        canvas.paste(tile, (i * cell_w, 0))
    return canvas


def stitch_contact_grid(
    panels: Sequence[Tuple[str, str]],
    cols: int = 4,
    cell_w: int = 180,
    cell_h: int = 288,
) -> Optional[Image.Image]:
    """将整集多镜关键帧/成片抽帧拼成审片网格图（最多 16 格）。"""
    valid = [(lbl, p) for lbl, p in panels if p and os.path.isfile(p)][:16]
    if not valid:
        return None
    n = len(valid)
    c = max(1, min(cols, n))
    rows = (n + c - 1) // c
    canvas = Image.new("RGB", (c * cell_w, rows * cell_h), (18, 18, 18))
    for i, (lbl, p) in enumerate(valid):
        try:
            with Image.open(p) as raw:
                im = raw.convert("RGB")
                im.thumbnail((cell_w, cell_h), Image.LANCZOS)
                tile = Image.new("RGB", (cell_w, cell_h), (24, 24, 24))
                tile.paste(im, ((cell_w - im.width) // 2, (cell_h - im.height) // 2))
                tile = _draw_badge(tile, lbl)
                canvas.paste(tile, ((i % c) * cell_w, (i // c) * cell_h))
        except Exception:  # noqa: BLE001
            continue
    return canvas


def _extract_json_obj(raw_text: str) -> Optional[Dict[str, Any]]:
    txt = str(raw_text or "").strip()
    if not txt:
        return None
    txt = re.sub(r"^```(?:json)?\s*", "", txt, flags=re.IGNORECASE)
    txt = re.sub(r"\s*```$", "", txt)
    try:
        obj = json.loads(txt)
        if isinstance(obj, dict):
            return obj
        if isinstance(obj, list) and obj:
            # 容错：模型偶发返回逐项审核数组，自动汇总为标准对象
            fails = [x for x in obj if isinstance(x, dict) and str(x.get("result") or x.get("verdict") or "").lower() in ("fail", "reject", "block")]
            reasons = [str(x.get("reason") or x.get("detail") or "") for x in fails if x.get("reason") or x.get("detail")]
            return {
                "verdict": "fail" if fails else "pass",
                "score": 45 if fails else 85,
                "defects": [str(x.get("item") or x.get("code") or "DEFECT") for x in fails],
                "reasons": reasons,
                "rewrite_hint": "",
            }
    except Exception:  # noqa: BLE001
        pass
    m = re.search(r"\{[\s\S]*\}", txt)
    if m:
        try:
            obj = json.loads(m.group(0))
            if isinstance(obj, dict):
                return obj
        except Exception:  # noqa: BLE001
            pass
    return None


def _call_vlm_json(
    img: Image.Image,
    system_prompt: str,
    user_prompt: str,
    text_cfg: Optional[Dict[str, Any]],
    max_tokens: int = 380,
    max_side: int = 576,
    timeout: int = 45,
    gate_name: str = "",
) -> Tuple[Optional[Dict[str, Any]], str, Dict[str, Any]]:
    """调用多模态视觉模型（降分辨率 + 极简提示 + 关闭 thinking，将视觉 Token 压降 ~70%），返回 (parsed, err, usage)。"""
    if not _is_vlm_configured(text_cfg):
        return None, "未配置真实多模态模型（诚实标 not_verified）", {}
    import datetime as _dt
    import time as _t
    import httpx
    from film.suppliers import call_logger as _call_logger

    base_url = str(text_cfg.get("api_url") or "").strip().rstrip("/")
    url = base_url if base_url.endswith("/chat/completions") else (base_url + "/chat/completions")
    model = str(text_cfg.get("model") or "qwen4-max").strip()
    api_key = str(text_cfg.get("api_key") or "").strip()
    data_uri = _img_to_data_uri(img, max_side=max_side, quality=70)
    base_payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": data_uri}},
                {"type": "text", "text": user_prompt},
            ]},
        ],
        "temperature": 0.1,
        "max_tokens": max(320, int(max_tokens)),
    }
    payload = dict(base_payload)
    payload["enable_thinking"] = False
    payload["response_format"] = {"type": "json_object"}
    headers = {"Authorization": "Bearer " + api_key, "Content-Type": "application/json"}

    started_at = _dt.datetime.utcnow()
    t0 = _t.monotonic()

    def _emit(parsed_v, err_v, usage_v, http_st=None):
        _call_logger.log_vlm_call(
            started_at=started_at,
            ended_at=_dt.datetime.utcnow(),
            duration_ms=int((_t.monotonic() - t0) * 1000),
            api_url=url,
            model=model,
            gate_name=gate_name,
            user_prompt=user_prompt,
            max_tokens=max_tokens,
            max_side=max_side,
            parsed=parsed_v,
            err=err_v,
            usage=usage_v,
            http_status=http_st,
        )

    try:
        r = httpx.post(url, headers=headers, json=payload, timeout=timeout)
        if r.status_code == 400:
            r = httpx.post(url, headers=headers, json=base_payload, timeout=timeout)
    except Exception as e:  # noqa: BLE001
        err_s = "VLM 请求异常：%s" % str(e)[:120]
        _emit(None, err_s, {}, http_st=None)
        return None, err_s, {}
    if r.status_code >= 400:
        err_s = "VLM HTTP %d：%s" % (r.status_code, (r.text or "")[:120])
        _emit(None, err_s, {}, http_st=int(r.status_code))
        return None, err_s, {}
    usage = {}
    try:
        data = r.json()
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        msg = (data.get("choices") or [{}])[0].get("message") or {}
        content = msg.get("content") or ""
        if isinstance(content, list):
            content = "".join(str(x.get("text") or "") for x in content if isinstance(x, dict))
        if not str(content).strip() and msg.get("reasoning_content"):
            content = str(msg.get("reasoning_content"))
    except Exception as e:  # noqa: BLE001
        err_s = "VLM 响应解析异常：%s" % str(e)[:120]
        _emit(None, err_s, usage, http_st=int(r.status_code))
        return None, err_s, usage
    parsed = _extract_json_obj(str(content))
    if parsed is None:
        err_s = "VLM 返回非 JSON：%s" % str(content)[:160]
        _emit(None, err_s, usage, http_st=int(r.status_code))
        return None, err_s, usage
    _emit(parsed, "", usage, http_st=int(r.status_code))
    return parsed, "", usage


_STRUCTURAL_DEFECTS = frozenset((
    "K2_SCENE_DRIFT",
    "K3_HEADCOUNT_OR_FACE",
    "K4_EDGE_CROP",
    "K6_LIGHTING_JUMP",
    "S1_NARROW_SCALE",
    "S2_COLLAGE",
    "S3_LIGHTING_MISMATCH",
))
_LOCAL_PATCHABLE_DEFECTS = frozenset((
    "K5_TEXT_ARTIFACT",
    "K7_ACTION_PROP_MISMATCH",
    "S2_HAS_TEXT",
))


def classify_vlm_fix_mode(
    defects: Sequence[str],
    raw_fix_mode: str = "",
    has_color_drift: bool = False,
) -> str:
    """O2 确定性缺陷二分路由：结构性硬伤/色偏强制整图重抽，仅纯局部瑕疵走外科手术局部编辑。"""
    if has_color_drift:
        return "structural_reroll"
    dset = {str(d or "").strip().upper() for d in (defects or []) if str(d or "").strip()}
    if dset & _STRUCTURAL_DEFECTS:
        return "structural_reroll"
    rfm = str(raw_fix_mode or "").strip().lower()
    if rfm == "structural_reroll":
        return "structural_reroll"
    if dset and dset.issubset(_LOCAL_PATCHABLE_DEFECTS):
        return "local_patch"
    if rfm == "local_patch" and not (dset & _STRUCTURAL_DEFECTS):
        return "local_patch"
    return "structural_reroll"


def _normalize_vlm_verdict(
    parsed: Optional[Dict[str, Any]],
    err: str,
    gate_name: str,
    usage: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    if parsed is None:
        return {
            "gate": gate_name,
            "ok": None,
            "verdict": "not_verified",
            "score": None,
            "defects": [],
            "reasons": [err] if err else ["VLM 未返回有效结果"],
            "rewrite_hint": "",
            "usage": usage or {},
        }
    raw_v = str(parsed.get("verdict") or "").strip().lower()
    ok_flag = parsed.get("pass")
    if raw_v in ("pass", "ok", "approved"):
        passed = True
    elif raw_v in ("fail", "block", "reject", "rejected"):
        passed = False
    elif isinstance(ok_flag, bool):
        passed = ok_flag
    else:
        sc_try = parsed.get("score")
        if isinstance(sc_try, (int, float)):
            passed = int(sc_try) >= 70
        else:
            # Fail-Closed：无 verdict/pass/score 字段的畸形 JSON 绝不静默放行
            return {
                "gate": gate_name,
                "ok": None,
                "verdict": "not_verified",
                "score": None,
                "defects": [],
                "reasons": ["VLM 返回缺少 verdict/pass/score 字段（Fail-Closed 未验证）"],
                "rewrite_hint": "",
                "usage": usage or {},
            }
    defects = [str(x).strip() for x in (parsed.get("defects") or []) if str(x).strip()]
    reasons = [str(x).strip() for x in (parsed.get("reasons") or defects) if str(x).strip()]
    if not passed and not reasons:
        reasons = ["VLM 审片判定不通过"]
    score = parsed.get("score")
    score_int = int(max(0, min(100, round(float(score))))) if isinstance(score, (int, float)) else (85 if passed else 45)
    fix_mode = "none" if passed else classify_vlm_fix_mode(defects, str(parsed.get("fix_mode") or ""))
    return {
        "gate": gate_name,
        "ok": passed,
        "verdict": "pass" if passed else "fail",
        "score": score_int,
        "defects": defects,
        "fix_mode": fix_mode,
        "reasons": reasons,
        "rewrite_hint": str(parsed.get("rewrite_hint") or "").strip()[:160],
        "shot_issues": parsed.get("shot_issues") if isinstance(parsed.get("shot_issues"), list) else [],
        "usage": usage or {},
    }


def judge_location_anchor(
    img_path: str,
    loc_meta: Optional[Dict[str, Any]] = None,
    text_cfg: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """门禁 1（S1-S3）：定景母图先审后用（空间尺度、纯空镜纯净度、时段天气）。"""
    if not img_path or not os.path.isfile(img_path):
        return _normalize_vlm_verdict(None, "定景母图文件不存在", "S1-S3:location_anchor")
    loc = loc_meta or {}
    try:
        with Image.open(img_path) as raw:
            im = raw.convert("RGB")
    except Exception as e:  # noqa: BLE001
        return _normalize_vlm_verdict(None, "定景母图读取失败：%s" % e, "S1-S3:location_anchor")

    sys_p = (
        "电影美术质检官。只输出单个精简JSON对象（禁止数组/Markdown，理由<=25字）："
        '{"verdict":"pass|fail","score":0-100,'
        '"defects":["S1_NARROW_SCALE|S2_HAS_PEOPLE|S2_HAS_TEXT|S2_COLLAGE|S3_LIGHTING_MISMATCH"],'
        '"reasons":["简短缺陷"],"rewrite_hint":"若fail给一句重绘修正词，否则空串"}'
    )
    user_p = (
        "审空镜母图：%s｜%s/%s｜%s。\n"
        "S1开阔度(水域若压成窄水沟或室内贴墙逼仄=fail);S2纯空镜(有人/字/拼格=fail);S3光色与时段天气一致。"
    ) % (
        str(loc.get("name") or "")[:24],
        str(loc.get("time_of_day") or "日"),
        str(loc.get("weather") or "晴"),
        str(loc.get("visual_anchor") or "")[:64],
    )
    parsed, err, usage = _call_vlm_json(
        im, sys_p, user_p, text_cfg, max_tokens=360, max_side=512, gate_name="S1-S3:location_anchor"
    )
    return _normalize_vlm_verdict(parsed, err, "S1-S3:location_anchor", usage=usage)


def judge_keyframe_continuity(
    kf_path: str,
    loc_img_path: str = "",
    portrait_paths: Optional[Sequence[Tuple[str, str]]] = None,
    shot_meta: Optional[Dict[str, Any]] = None,
    text_cfg: Optional[Dict[str, Any]] = None,
    prop_img_path: str = "",
) -> Dict[str, Any]:
    """门禁 2（K2-K6）：关键帧生视频前拼对照图审片（场景一致、精确人数、道具匹配、动作表情还原、防裁边、无文字）。"""
    if not kf_path or not os.path.isfile(kf_path):
        return _normalize_vlm_verdict(None, "关键帧文件不存在", "K2-K5:keyframe_vlm")
    panels: List[Tuple[str, str]] = []
    if loc_img_path and os.path.isfile(loc_img_path):
        panels.append(("REF:S", loc_img_path))
    for i, (_cname, ppath) in enumerate((portrait_paths or [])[:2], 1):
        if ppath and os.path.isfile(ppath):
            panels.append(("REF:C%d" % i, ppath))
    if prop_img_path and os.path.isfile(prop_img_path):
        panels.append(("REF:P", prop_img_path))
    panels.append(("CHECK", kf_path))
    # Wave 1 人脸/上半身 2× 局部放大面板：消除 640px 横拼图单格仅 ~130px 审不出微变脸的盲区
    tmp_zoom = ""
    try:
        import tempfile as _tf_z
        from PIL import Image as _ImgZ
        with _ImgZ.open(kf_path) as _imz:
            _imz = _imz.convert("RGB")
            zw, zh = _imz.size
            if zw >= 120 and zh >= 120:
                crop_box = (int(zw * 0.15), int(zh * 0.05), int(zw * 0.85), int(zh * 0.62))
                _zc = _imz.crop(crop_box)
                _fd, tmp_zoom = _tf_z.mkstemp(prefix="vlm_zoom_", suffix=".jpg")
                os.close(_fd)
                _zc.save(tmp_zoom, format="JPEG", quality=85)
                panels.append(("ZOOM:FACE", tmp_zoom))
    except Exception:  # noqa: BLE001
        tmp_zoom = ""
    try:
        strip = stitch_comparison_strip(panels)
    finally:
        if tmp_zoom:
            try:
                os.unlink(tmp_zoom)
            except OSError:
                pass
    if strip is None:
        return _normalize_vlm_verdict(None, "对照图拼接失败", "K2-K5:keyframe_vlm")

    sm = shot_meta or {}
    exp_chars = [str(c) for c in (sm.get("characters") or []) if str(c).strip()]
    action_txt = str(sm.get("action") or "").strip()[:96]
    sys_p = (
        "电影连续性质检官。左为REF参考图(REF:S场景/REF:C角色/REF:P核心道具)，CHECK为待审关键帧，ZOOM:FACE为其人脸2倍局部放大。"
        "只输出单个精简JSON对象（禁止数组/Markdown，理由<=25字）："
        '{"verdict":"pass|fail","score":0-100,"fix_mode":"local_patch|structural_reroll",'
        '"defects":["K2_SCENE_DRIFT|K3_HEADCOUNT_OR_FACE|K4_EDGE_CROP|K5_TEXT_ARTIFACT|K6_LIGHTING_JUMP|K7_ACTION_PROP_MISMATCH"],'
        '"reasons":["简短缺陷"],"rewrite_hint":"若fail给一句修正提示词，否则空串"}'
    )
    user_p = (
        "审CHECK与ZOOM:FACE：景别%s｜预期%d人(%s)｜时段%s｜剧情动作:%s。\n"
        "K2场景尺度与REF:S一致(水面不缩沟);K3人数=%d(无分身路人)且五官衣领严格对齐REF:C;"
        "K4主角脸/半身无粗暴裁边;K5无文字水印;K6无晴日跳夕阳;K7动作表情与REF:P道具形态符合剧情要求。"
    ) % (
        str(sm.get("size") or "MCU"),
        len(exp_chars),
        "、".join(exp_chars)[:24] if exp_chars else "空镜",
        str(sm.get("time_of_day") or "日"),
        action_txt or "自然演戏",
        len(exp_chars),
    )
    parsed, err, usage = _call_vlm_json(
        strip, sys_p, user_p, text_cfg, max_tokens=360, max_side=800, gate_name="K2-K5:keyframe_vlm"
    )
    return _normalize_vlm_verdict(parsed, err, "K2-K5:keyframe_vlm", usage=usage)


def judge_keyframe_pairwise(
    cand_paths: Sequence[str],
    loc_img_path: str = "",
    portrait_paths: Optional[Sequence[Tuple[str, str]]] = None,
    prop_img_path: str = "",
    shot_meta: Optional[Dict[str, Any]] = None,
    text_cfg: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """V4.0 Wave 2 Pairwise VLM Best-of-2 审片择优器：
    拼装 `[REF:S, REF:C1, REF:P, CAND_A, CAND_B]` 对照长图，由 VLM 一次调用完成：
    1. 语义+审美+脸部/服装/道具相似度+动作表情还原度二选一（彻底取代纯拉普拉斯清晰度盲选）；
    2. 同步给出胜出图的 `verdict`（pass/fail）与 `rewrite_hint`，若两张均不合格则 fail-closed 触发返工。
    """
    valid_cands = [str(p) for p in (cand_paths or [])[:2] if p and os.path.isfile(str(p))]
    if len(valid_cands) < 2:
        return {
            "gate": "K2-K5:pairwise_vlm",
            "verified": False,
            "winner_idx": 0,
            "verdict": "not_verified",
            "ok": None,
            "score": None,
            "scores": [None] * len(cand_paths or []),
            "defects": [],
            "reasons": ["候选关键帧不足 2 张"],
            "rewrite_hint": "",
            "usage": {},
        }
    panels: List[Tuple[str, str]] = []
    if loc_img_path and os.path.isfile(loc_img_path):
        panels.append(("REF:S", loc_img_path))
    for i, (_cname, ppath) in enumerate((portrait_paths or [])[:2], 1):
        if ppath and os.path.isfile(ppath):
            panels.append(("REF:C%d" % i, ppath))
    if prop_img_path and os.path.isfile(prop_img_path):
        panels.append(("REF:P", prop_img_path))
    panels.append(("CAND_A", valid_cands[0]))
    panels.append(("CAND_B", valid_cands[1]))
    strip = stitch_comparison_strip(panels)
    if strip is None:
        return {
            "gate": "K2-K5:pairwise_vlm",
            "verified": False,
            "winner_idx": 0,
            "verdict": "not_verified",
            "ok": None,
            "score": None,
            "scores": [None, None],
            "defects": [],
            "reasons": ["双候选对照图拼接失败"],
            "rewrite_hint": "",
            "usage": {},
        }
    sm = shot_meta or {}
    exp_chars = [str(c) for c in (sm.get("characters") or []) if str(c).strip()]
    action_txt = str(sm.get("action") or "").strip()[:96]
    sys_p = (
        "顶级影视视觉总监。左侧为REF参考图，右侧为同一镜头的两张候选图 CAND_A 与 CAND_B。"
        "请比较 CAND_A 与 CAND_B 在人物脸衣一致性、场景光影连贯、核心道具还原、剧情动作表情准确度与画面美学上的优劣，"
        "选出更优的一张（winner: A 或 B），并判断胜出图是否达到上线放行标准（verdict: pass 或 fail）。"
        "只输出单个精简JSON对象（禁止数组/Markdown）："
        '{"winner":"A|B","score_a":0-100,"score_b":0-100,"verdict":"pass|fail",'
        '"defects":["K2_SCENE_DRIFT|K3_HEADCOUNT_OR_FACE|K4_EDGE_CROP|K5_TEXT_ARTIFACT|K6_LIGHTING_JUMP|K7_ACTION_PROP_MISMATCH"],'
        '"reasons":["简短理由<=25字"],"rewrite_hint":"若fail给一句修正提示词，否则空串"}'
    )
    user_p = (
        "二选一评判 CAND_A vs CAND_B：景别%s｜预期%d人(%s)｜时段%s｜剧情动作:%s。\n"
        "优先淘汰出现分身路人、脸衣崩坏、道具畸形、画面文字水印或情绪僵硬的候选；若两张均有硬伤则 verdict=fail。"
    ) % (
        str(sm.get("size") or "MCU"),
        len(exp_chars),
        "、".join(exp_chars)[:24] if exp_chars else "空镜",
        str(sm.get("time_of_day") or "日"),
        action_txt or "自然演戏",
    )
    parsed, err, usage = _call_vlm_json(
        strip, sys_p, user_p, text_cfg, max_tokens=420, max_side=800, gate_name="K2-K5:pairwise_vlm"
    )
    if parsed is None:
        return {
            "gate": "K2-K5:pairwise_vlm",
            "verified": False,
            "winner_idx": 0,
            "verdict": "not_verified",
            "ok": None,
            "score": None,
            "scores": [None, None],
            "defects": [],
            "reasons": [err] if err else ["VLM 未返回有效二选一结果"],
            "rewrite_hint": "",
            "usage": usage or {},
        }
    raw_w = str(parsed.get("winner") or "").strip().upper()
    sa = parsed.get("score_a")
    sb = parsed.get("score_b")
    sa_i = int(max(0, min(100, round(float(sa))))) if isinstance(sa, (int, float)) else None
    sb_i = int(max(0, min(100, round(float(sb))))) if isinstance(sb, (int, float)) else None
    if raw_w in ("B", "1", "CAND_B", "2"):
        winner_idx = 1
    elif raw_w in ("A", "0", "CAND_A"):
        winner_idx = 0
    elif sa_i is not None and sb_i is not None:
        winner_idx = 1 if sb_i > sa_i else 0
    else:
        winner_idx = 0
    norm = _normalize_vlm_verdict(parsed, err, "K2-K5:pairwise_vlm", usage=usage)
    win_score = (sb_i if winner_idx == 1 else sa_i)
    if win_score is None:
        win_score = norm.get("score")
    return {
        "gate": "K2-K5:pairwise_vlm",
        "verified": True,
        "winner_idx": winner_idx,
        "verdict": norm["verdict"],
        "ok": norm["ok"],
        "score": win_score,
        "scores": [sa_i, sb_i],
        "defects": norm["defects"],
        "reasons": norm["reasons"],
        "rewrite_hint": norm["rewrite_hint"],
        "usage": usage or {},
    }


def _run_batched_vlm_grids(valid_frames, sys_p, user_p, text_cfg, gate_name, batch_size=6, cols=3, max_side=1080):
    """V4.0 分批高清 VLM 网格聚合器：将整集按 ≤6 镜/批切分（分辨率提升 2×），彻底消除 12 镜以上盲区并汇总全部缺陷与用量。"""
    if not text_cfg or not (text_cfg.get("api_key") and text_cfg.get("api_url") and text_cfg.get("model")):
        return _normalize_vlm_verdict(None, "未配置视觉文本模型凭据", gate_name)
    batches = [valid_frames[i:i + batch_size] for i in range(0, len(valid_frames), batch_size)]
    merged_defects = []
    merged_reasons = []
    merged_issues = []
    merged_hints = []
    scores = []
    tot_usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    any_verified = False
    any_fail = False
    unverified_batches = 0
    last_err = ""
    for b in batches:
        grid = stitch_contact_grid([("#%02d" % sn, p) for sn, p in b], cols=min(cols, len(b)))
        if grid is None:
            last_err = "网格图拼接失败"
            unverified_batches += 1
            continue
        parsed, err, usage = _call_vlm_json(
            grid, sys_p, user_p, text_cfg, max_tokens=720, max_side=max_side, timeout=60, gate_name=gate_name
        )
        res = _normalize_vlm_verdict(parsed, err, gate_name, usage=usage)
        if usage and isinstance(usage, dict):
            for k in ("prompt_tokens", "completion_tokens", "total_tokens"):
                tot_usage[k] += int(usage.get(k) or 0)
        if res.get("verdict") == "not_verified":
            last_err = str(res.get("error") or err or "VLM 未验证")
            unverified_batches += 1
            continue
        any_verified = True
        if res.get("score") is not None:
            scores.append(int(res["score"]))
        if res.get("verdict") == "fail":
            any_fail = True
        for d in (res.get("defects") or []):
            if d not in merged_defects:
                merged_defects.append(d)
        for r in (res.get("reasons") or []):
            if r and r not in merged_reasons:
                merged_reasons.append(r)
        merged_issues.extend(res.get("shot_issues") or [])
        if res.get("rewrite_hint"):
            merged_hints.append(str(res["rewrite_hint"]))
    if not any_verified:
        return _normalize_vlm_verdict(None, last_err or "VLM 批次均未完成验证", gate_name, usage=tot_usage)
    if (not any_fail) and unverified_batches > 0:
        return {
            "ok": None,
            "verdict": "not_verified",
            "gate": gate_name,
            "score": int(min(scores)) if scores else None,
            "defects": merged_defects,
            "reasons": ["共有 %d/%d 批分镜未完成 VLM 终审（Fail-Closed：%s）" % (unverified_batches, len(batches), last_err or "超时")] + merged_reasons[:6],
            "shot_issues": merged_issues[:16],
            "rewrite_hint": "；".join(merged_hints[:2])[:180],
            "batches_checked": len(batches) - unverified_batches,
            "shots_covered": len(valid_frames),
            "usage": tot_usage,
        }
    return {
        "ok": not any_fail,
        "verdict": "fail" if any_fail else "pass",
        "gate": gate_name,
        "score": int(min(scores)) if scores else (45 if any_fail else 88),
        "defects": merged_defects,
        "reasons": merged_reasons[:8],
        "shot_issues": merged_issues[:16],
        "rewrite_hint": "；".join(merged_hints[:2])[:180],
        "batches_checked": len(batches),
        "shots_covered": len(valid_frames),
        "usage": tot_usage,
    }


def judge_episode_contact_sheet(
    shot_frames: Sequence[Tuple[int, str]],
    episode_meta: Optional[Dict[str, Any]] = None,
    text_cfg: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """门禁 3（M4）：整集分镜/成片分批高分辨率网格图（≤6 镜/批，全覆盖 1..N 镜无 12 镜盲区）跨镜连续性导演终审。"""
    valid = [(int(sn), p) for sn, p in shot_frames if p and os.path.isfile(p)]
    if not valid:
        return _normalize_vlm_verdict(None, "缺少可终审的成片抽帧", "M4:episode_director_vlm")
    em = episode_meta or {}
    sys_p = (
        "短剧终审总导演。输入为按#镜号排列的高清成片网格图（左上角#数字为系统编号，底部描边字为系统烧录的正规中文字幕）。只输出单个精简JSON对象（禁止数组/Markdown，只列真正硬伤镜，理由<=25字）："
        '{"verdict":"pass|fail","score":0-100,'
        '"defects":["DAY_NIGHT_JUMP|SCENE_SCALE_COLLAPSE|STYLE_DRIFT|CROPPED_CHARACTER|SUBTITLE_CUTOFF"],'
        '"reasons":["简短总评"],"shot_issues":[{"shot_no":1,"code":"缺陷码","detail":"简短说明"}],"rewrite_hint":"优先修复建议"}'
    )
    user_p = (
        "《%s》第%s集｜%s｜画风%s。\n"
        "查：1)同场晴日跳夕阳/黑夜(DAY_NIGHT_JUMP);2)场景缩水变窄沟/乱换场(SCENE_SCALE_COLLAPSE);3)人物严重裁边或双胞胎分身(CROPPED_CHARACTER);4)画风突变(STYLE_DRIFT)或底部字幕被裁出画外/双行严重重叠(SUBTITLE_CUTOFF)。无硬伤判pass且shot_issues为空。"
    ) % (
        str(em.get("title") or "")[:24],
        str(em.get("episode") or 1),
        str(em.get("genre") or "")[:12],
        str(em.get("style") or "")[:16],
    )
    return _run_batched_vlm_grids(valid, sys_p, user_p, text_cfg, "M4:episode_director_vlm", batch_size=6, cols=3, max_side=1080)


def judge_raw_video_clips(
    shot_frames: Sequence[Tuple[int, str]],
    episode_meta: Optional[Dict[str, Any]] = None,
    text_cfg: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """新红线 R3：成片烧录字幕前的原始单镜视频分批高分辨率抽帧巡检（≤6 镜/批，全覆盖 1..N 镜无 12 镜盲区）。"""
    valid = [(int(sn), p) for sn, p in shot_frames if p and os.path.isfile(p)]
    if not valid:
        return _normalize_vlm_verdict(None, "缺少原始视频抽帧", "R3:raw_video_clip_vlm")
    em = episode_meta or {}
    sys_p = (
        "短剧原始视频质检官。输入为烧录字幕前的单镜视频高清网格图。重要：每格最左上角黑底黄字编号（如#01/#02）是系统贴的排号标签，绝不算画面文字，必须忽略！只输出单个精简JSON对象（禁止数组/Markdown，只列真正问题镜，理由<=25字）："
        '{"verdict":"pass|fail","score":0-100,'
        '"defects":["GIBBERISH_TEXT|SCENE_SCALE_COLLAPSE|CLONE_OR_DRIFT|CROPPED_CHARACTER|DAY_NIGHT_JUMP"],'
        '"reasons":["简短总评"],"shot_issues":[{"shot_no":1,"code":"缺陷码","detail":"简短说明"}],"rewrite_hint":"重拍修正提示词"}'
    )
    user_p = (
        "《%s》第%s集原始视频（未烧字幕）｜%s｜角色:%s。\n"
        "忽略每格左上角黑底黄字「#数字」编号标签，只严查画面内部："
        "1)画面主体/底部出现AI自生中英文或乱码假字幕/水印(GIBBERISH_TEXT=必fail);"
        "2)场景尺度缩水变窄沟/乱换景(SCENE_SCALE_COLLAPSE);"
        "3)人物变双胞胎撞衫/年龄服装错误(CLONE_OR_DRIFT)或严重裁边(CROPPED_CHARACTER);"
        "4)同场晴日跳夕阳/黑夜(DAY_NIGHT_JUMP)。无硬伤判pass且shot_issues为空数组。"
    ) % (
        str(em.get("title") or "未命名")[:24],
        str(em.get("episode") or 1),
        str(em.get("genre") or "")[:16],
        str(em.get("cast_summary") or "")[:48],
    )
    return _run_batched_vlm_grids(valid, sys_p, user_p, text_cfg, "R3:raw_video_clip_vlm", batch_size=6, cols=3, max_side=1080)


def judge_character_appeal(
    img_path: str,
    char_meta: Optional[Dict[str, Any]] = None,
    aesthetic_label: str = "皮克斯/追光萌系治愈电影 3D",
    text_cfg: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """V2.0 美学门禁 A1：评估角色定妆照的商业颜值/可爱度/观众缘（低于 78 分或出现丑化/诡异/多格直接拦截重绘）。"""
    if not img_path or not os.path.isfile(img_path):
        return _normalize_vlm_verdict(None, "角色定妆照文件不存在", "A1:character_appeal_vlm")
    try:
        with Image.open(img_path) as raw:
            im = raw.convert("RGB")
    except Exception as e:  # noqa: BLE001
        return _normalize_vlm_verdict(None, "定妆照读取失败：%s" % e, "A1:character_appeal_vlm")
    cm = char_meta or {}
    sys_p = (
        "顶级漫剧美术总监（皮克斯/彩条屋标准）。审核单人定妆照的商业颜值与可爱度。只输出单个精简JSON对象（禁止数组/Markdown，理由<=25字）："
        '{"verdict":"pass|fail","score":0-100,'
        '"defects":["A1_NOT_CUTE_OR_UNAPPEALING|A1_UNCANNY_OR_SCARY|A1_ROUGH_UGLY_SKIN|A1_COLLAGE_OR_TEXT|A1_AGE_MISMATCH"],'
        '"reasons":["简短评语"],"rewrite_hint":"若fail给一句提升萌感/颜值的重绘词，否则空串"}'
    )
    user_p = (
        "审定妆照：角色「%s」｜预期：%s｜目标画风：%s。\n"
        "标准：1)第一眼讨喜有观众缘（儿童必须圆润大眼软萌可爱，成年必须亲和上镜，显老/丑/狰狞/糙皮/诡异=fail且score<75）；"
        "2)必须为单人纯色影棚净图（多格三视图/出现文字/多出路人=fail）；3)年龄气质符合预期。"
    ) % (
        str(cm.get("name") or "")[:16],
        str(cm.get("expect") or "")[:48],
        str(aesthetic_label or "")[:24],
    )
    parsed, err, usage = _call_vlm_json(
        im, sys_p, user_p, text_cfg, max_tokens=360, max_side=512, gate_name="A1:character_appeal_vlm"
    )
    res = _normalize_vlm_verdict(parsed, err, "A1:character_appeal_vlm", usage=usage)
    if res.get("verdict") == "pass" and isinstance(res.get("score"), int) and res["score"] < 78:
        res["verdict"] = "fail"
        res["ok"] = False
        res["reasons"] = list(res.get("reasons") or []) + ["商业颜值/可爱度评分偏低(%d<78)" % res["score"]]
    return res


def judge_prop_anchor(
    img_path: str,
    prop_meta: Optional[Dict[str, Any]] = None,
    text_cfg: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """V2.0 资产门禁 P1：评估核心生物/道具资产参考图（鲜活亮丽、单主体居中、无死气、无文字拼贴）。"""
    if not img_path or not os.path.isfile(img_path):
        return _normalize_vlm_verdict(None, "核心道具/生物资产图不存在", "P1:prop_anchor_vlm")
    try:
        with Image.open(img_path) as raw:
            im = raw.convert("RGB")
    except Exception as e:  # noqa: BLE001
        return _normalize_vlm_verdict(None, "资产图读取失败：%s" % e, "P1:prop_anchor_vlm")
    pm = prop_meta or {}
    sys_p = (
        "顶级3D电影资产质检官。审核核心生物/道具设定图。只输出单个精简JSON对象（禁止数组/Markdown，理由<=25字）："
        '{"verdict":"pass|fail","score":0-100,'
        '"defects":["P1_DEAD_OR_DULL|P1_WRONG_COLOR_OR_SHAPE|P1_HAS_PEOPLE_OR_TEXT|P1_COLLAGE"],'
        '"reasons":["简短评语"],"rewrite_hint":"若fail给一句修正词，否则空串"}'
    )
    user_p = (
        "审核心资产图：「%s」｜类别：%s｜要求：%s。\n"
        "标准：1)主体完整居中、色彩鲜活晶莹有生命力（活体生物若灰暗僵硬像死物=fail）；"
        "2)纯底单一主体，严禁出现人物、分格拼贴或文字水印。"
    ) % (
        str(pm.get("name") or "")[:24],
        str(pm.get("category") or "hero_prop"),
        str(pm.get("visual_anchor") or "")[:56],
    )
    parsed, err, usage = _call_vlm_json(
        im, sys_p, user_p, text_cfg, max_tokens=360, max_side=512, gate_name="P1:prop_anchor_vlm"
    )
    return _normalize_vlm_verdict(parsed, err, "P1:prop_anchor_vlm", usage=usage)
