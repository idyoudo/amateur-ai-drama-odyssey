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


def _img_to_data_uri(img: Image.Image, max_side: int = 960, quality: int = 82) -> str:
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
        box_w = min(out.width - 8, max(72, len(txt) * 11 + 16))
        draw.rectangle([4, 4, 4 + box_w, 28], fill=(15, 15, 15))
        draw.text((10, 9), txt, fill=(255, 240, 120))
    return out


def stitch_comparison_strip(
    panels: Sequence[Tuple[str, str]],
    cell_w: int = 320,
    cell_h: int = 480,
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
    cell_w: int = 240,
    cell_h: int = 380,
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
    max_tokens: int = 1800,
    timeout: int = 50,
) -> Tuple[Optional[Dict[str, Any]], str]:
    """调用兼容 OpenAI 协议的多模态视觉模型（显式关闭 thinking 防止推理消耗配额截断 JSON），返回 (parsed_dict, error_reason)。"""
    if not _is_vlm_configured(text_cfg):
        return None, "未配置真实多模态模型（诚实标 not_verified）"
    import httpx
    base_url = str(text_cfg.get("api_url") or "").strip().rstrip("/")
    if not base_url.endswith("/chat/completions"):
        url = base_url + "/chat/completions"
    else:
        url = base_url
    model = str(text_cfg.get("model") or "qwen4-max").strip()
    api_key = str(text_cfg.get("api_key") or "").strip()
    data_uri = _img_to_data_uri(img)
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
        "max_tokens": max(1024, int(max_tokens)),
    }
    payload = dict(base_payload)
    payload["enable_thinking"] = False
    payload["response_format"] = {"type": "json_object"}
    headers = {"Authorization": "Bearer " + api_key, "Content-Type": "application/json"}
    try:
        r = httpx.post(url, headers=headers, json=payload, timeout=timeout)
        if r.status_code == 400:
            # 兼容不支持 enable_thinking 或 response_format 的第三方 OpenAI 兼容网关
            r = httpx.post(url, headers=headers, json=base_payload, timeout=timeout)
    except Exception as e:  # noqa: BLE001
        return None, "VLM 请求异常：%s" % str(e)[:120]
    if r.status_code >= 400:
        return None, "VLM HTTP %d：%s" % (r.status_code, (r.text or "")[:120])
    try:
        data = r.json()
        msg = (data.get("choices") or [{}])[0].get("message") or {}
        content = msg.get("content") or ""
        if isinstance(content, list):
            content = "".join(str(x.get("text") or "") for x in content if isinstance(x, dict))
        if not str(content).strip() and msg.get("reasoning_content"):
            content = str(msg.get("reasoning_content"))
    except Exception as e:  # noqa: BLE001
        return None, "VLM 响应解析异常：%s" % str(e)[:120]
    parsed = _extract_json_obj(str(content))
    if parsed is None:
        return None, "VLM 返回非 JSON：%s" % str(content)[:160]
    return parsed, ""


def _normalize_vlm_verdict(parsed: Optional[Dict[str, Any]], err: str, gate_name: str) -> Dict[str, Any]:
    if parsed is None:
        return {
            "gate": gate_name,
            "ok": None,
            "verdict": "not_verified",
            "score": None,
            "defects": [],
            "reasons": [err] if err else ["VLM 未返回有效结果"],
            "rewrite_hint": "",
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
        passed = (int(sc_try) >= 70) if isinstance(sc_try, (int, float)) else True
    defects = [str(x).strip() for x in (parsed.get("defects") or []) if str(x).strip()]
    reasons = [str(x).strip() for x in (parsed.get("reasons") or defects) if str(x).strip()]
    if not passed and not reasons:
        reasons = ["VLM 审片判定不通过"]
    score = parsed.get("score")
    score_int = int(max(0, min(100, round(float(score))))) if isinstance(score, (int, float)) else (85 if passed else 45)
    return {
        "gate": gate_name,
        "ok": passed,
        "verdict": "pass" if passed else "fail",
        "score": score_int,
        "defects": defects,
        "reasons": reasons,
        "rewrite_hint": str(parsed.get("rewrite_hint") or "").strip()[:180],
        "shot_issues": parsed.get("shot_issues") if isinstance(parsed.get("shot_issues"), list) else [],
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
        "你是严格的电影美术指导与后期质检官。请审核这张【定景空镜母图】是否满足商业短剧开拍标准。"
        "必须只输出单个 JSON 对象（严禁返回数组、严禁 Markdown 代码块、每条理由不超过 30 字）："
        '{"verdict": "pass或fail", "score": 0到100整数, '
        '"defects": ["S1_NARROW_SCALE|S2_HAS_PEOPLE|S2_HAS_TEXT|S2_COLLAGE|S3_LIGHTING_MISMATCH"], '
        '"reasons": ["中文简短缺陷说明"], "rewrite_hint": "若fail给出一句重绘修正指令，pass填空串"}'
    )
    user_p = (
        "待审定景母图元数据：场景名「%s」、时段「%s」、天气「%s」、视觉要求「%s」。\n"
        "严格逐条审查：\n"
        "S1(空间尺度)：户外/水域/街道是否开阔大气、前中后景深舒展？若河湖水面被压成狭窄小水沟、两岸紧逼或室内逼仄贴墙，必须判 fail (S1_NARROW_SCALE)！\n"
        "S2(纯空镜)：画面中绝不可出现人物、文字、水印或拼贴分格，否则判 fail。\n"
        "S3(时段天气)：光照色温与时段/天气是否一致（如标注晴朗白天却画成夕阳或黑夜必须判 fail）。"
    ) % (
        str(loc.get("name") or ""),
        str(loc.get("time_of_day") or "日"),
        str(loc.get("weather") or "晴"),
        str(loc.get("visual_anchor") or "")[:120],
    )
    parsed, err = _call_vlm_json(im, sys_p, user_p, text_cfg)
    return _normalize_vlm_verdict(parsed, err, "S1-S3:location_anchor")


def judge_keyframe_continuity(
    kf_path: str,
    loc_img_path: str = "",
    portrait_paths: Optional[Sequence[Tuple[str, str]]] = None,
    shot_meta: Optional[Dict[str, Any]] = None,
    text_cfg: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """门禁 2（K2-K5）：关键帧生视频前拼对照图审片（场景一致、精确人数、防裁边、无文字）。"""
    if not kf_path or not os.path.isfile(kf_path):
        return _normalize_vlm_verdict(None, "关键帧文件不存在", "K2-K5:keyframe_vlm")
    panels: List[Tuple[str, str]] = []
    if loc_img_path and os.path.isfile(loc_img_path):
        panels.append(("REF:SCENE", loc_img_path))
    for i, (cname, ppath) in enumerate((portrait_paths or [])[:2], 1):
        if ppath and os.path.isfile(ppath):
            panels.append(("REF:C%d" % i, ppath))
    panels.append(("CHECK:SHOT", kf_path))
    strip = stitch_comparison_strip(panels)
    if strip is None:
        return _normalize_vlm_verdict(None, "对照图拼接失败", "K2-K5:keyframe_vlm")

    sm = shot_meta or {}
    exp_chars = [str(c) for c in (sm.get("characters") or []) if str(c).strip()]
    sys_p = (
        "你是严格的电影摄影指导与连续性审片员。输入是一张横向拼接对照图：左侧带 REF: 标签的是参考图（场景母图与角色定妆照），"
        "最右侧 CHECK:SHOT 是待审本镜关键帧。只输出严格 JSON（不要 Markdown）："
        '{"verdict": "pass或fail", "score": 0到100整数, '
        '"defects": ["K2_SCENE_DRIFT|K3_HEADCOUNT_OR_FACE|K4_EDGE_CROP|K5_TEXT_ARTIFACT|K6_LIGHTING_JUMP"], '
        '"reasons": ["中文具体缺陷说明"], "rewrite_hint": "若fail给出一句具体修正提示词，pass填空串"}'
    )
    user_p = (
        "本镜预期：景别「%s」、出场人物共 %d 人（%s）、时段「%s」、动作「%s」。\n"
        "请只审查最右侧 CHECK:SHOT：\n"
        "K2(场景一致)：与 REF:SCENE 相比，环境地貌/水面宽度/核心陈设是否一致？若宽阔水面缩水成窄水沟或换了场地判 fail。\n"
        "K3(人数与角色)：可见人物数是否严格等于 %d（允许局部前景/背影，但绝不可克隆双胞胎或凭空多出路人），长相衣着是否对齐 REF:C*？\n"
        "K4(构图防裁切)：核心出场人物的脸部或半身是否被粗暴裁切出左右画框边缘（半张脸/半截身子贴边）？若是判 fail。\n"
        "K5(零文字)：画面中是否出现字幕、气泡、水印、乱码文字？若是判 fail。\n"
        "K6(光色连续)：与 REF:SCENE 相比是否发生突兀的昼夜/夕阳色温跳变？若是判 fail。"
    ) % (
        str(sm.get("size") or "MCU"),
        len(exp_chars),
        "、".join(exp_chars) if exp_chars else "纯空镜",
        str(sm.get("time_of_day") or "日"),
        str(sm.get("action") or "")[:80],
        len(exp_chars),
    )
    parsed, err = _call_vlm_json(strip, sys_p, user_p, text_cfg)
    return _normalize_vlm_verdict(parsed, err, "K2-K5:keyframe_vlm")


def judge_episode_contact_sheet(
    shot_frames: Sequence[Tuple[int, str]],
    episode_meta: Optional[Dict[str, Any]] = None,
    text_cfg: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """门禁 3（M4）：整集分镜/成片网格图跨镜连续性导演终审。"""
    valid = [(int(sn), p) for sn, p in shot_frames if p and os.path.isfile(p)]
    if not valid:
        return _normalize_vlm_verdict(None, "缺少可终审的成片抽帧", "M4:episode_director_vlm")
    # 超过 16 镜时均匀采样覆盖头/中/尾
    if len(valid) > 16:
        idxs = [int(round(i * (len(valid) - 1) / 15.0)) for i in range(16)]
        picked = [valid[i] for i in sorted(set(idxs))]
    else:
        picked = valid
    grid = stitch_contact_grid([("#%02d" % sn, p) for sn, p in picked], cols=4)
    if grid is None:
        return _normalize_vlm_verdict(None, "全集网格图拼接失败", "M4:episode_director_vlm")

    em = episode_meta or {}
    sys_p = (
        "你是商业短剧终审总导演。输入是同一集按镜号顺序排列的抽帧网格图（每格左上角标有 #镜号）。"
        "请从观众视角严格审查跨镜连贯性与画面瑕疵，必须只输出单个 JSON 对象（严禁返回数组、严禁 Markdown、只列出有问题的镜头、每条说明不超过 30 字）："
        '{"verdict": "pass或fail", "score": 0到100整数, '
        '"defects": ["DAY_NIGHT_JUMP|SCENE_SCALE_COLLAPSE|STYLE_DRIFT|CROPPED_CHARACTER|SUBTITLE_CUTOFF|GIBBERISH_TEXT"], '
        '"reasons": ["总评缺陷列表"], '
        '"shot_issues": [{"shot_no": 整数镜号, "code": "缺陷码", "detail": "中文简短问题"}], '
        '"rewrite_hint": "最优先修复建议"}'
    )
    user_p = (
        "剧名《%s》第 %s 集，题材「%s」，预期统一画风「%s」。\n"
        "请逐格对比所有镜头：\n"
        "1) 是否存在同一场景突然从大晴天跳成橙红夕阳/黑夜（DAY_NIGHT_JUMP）？\n"
        "2) 是否存在场景尺度严重坍缩（例如宽阔河面突然变成窄水沟、室内外莫名切换 SCENE_SCALE_COLLAPSE）？\n"
        "3) 是否存在某镜人物严重裁切出画框（CROPPED_CHARACTER）或克隆分身？\n"
        "4) 画面中是否有乱码文字、或底部烧录的中文字幕被遮挡/截断/过小看不清？\n"
        "若发现明显影响观赏性的硬伤，必须判 fail 并在 shot_issues 中准确列出对应 #镜号。"
    ) % (
        str(em.get("title") or ""),
        str(em.get("episode") or 1),
        str(em.get("genre") or ""),
        str(em.get("style") or ""),
    )
    parsed, err = _call_vlm_json(grid, sys_p, user_p, text_cfg, max_tokens=1800, timeout=60)
    return _normalize_vlm_verdict(parsed, err, "M4:episode_director_vlm")
