"""M2 剧本生成（实现层）：调文本适配器产出 Step Outline 并结构校验。

无凭据时走 MockProvider（确定性 outline）；有凭据后由真实 LLM 输出替换 Mock，解析/校验逻辑不变。
"""
from . import enums, outline


PROMPT_TEMPLATE = (
    "你是商业短剧首席编剧。请围绕故事核「%s」生成高质量单集 Step Outline，"
    "输出严格 JSON：{\"scenes\":[{\"number\":1,\"event\":\"\",\"goal\":\"\",\"conflict\":\"\",\"result\":\"\","
    "\"beats\":[\"Opening Image\"],\"hook\":\"\",\"dialogue_sample\":\"\"}]}。"
    "硬性创作准则："
    "1) 黄金3秒开局：第1场直接抛强冲突/反差画面，禁止慢热背景介绍；"
    "2) 视觉化叙事：每场必须有可拍的具体动作与障碍，禁止大段心理独白和流水账；"
    "3) 台词有潜台词：短句、带锋芒、符合角色性格，禁止播音腔和说教感；"
    "4) 冲突递进与集尾断章：覆盖 Save the Cat 15 拍，场次三元（目标/冲突/结果）齐备，最后1场必留强悬念反转。"
    "只输出合法 JSON，不要多余解释。")


def build_script_prompt(logline, mode="half_hour", genre="", formula="",
                        characters=None, memory_context="", episode=1):
    """编译带爆款节奏、角色设定与跨集记忆的商业编剧提示词。"""
    parts = [PROMPT_TEMPLATE % logline]
    extra = ["当前为第 %d 集（形态：%s）。" % (episode, mode)]
    if genre:
        extra.append("题材：%s。" % genre)
    if formula:
        extra.append("优先遵循爆款叙事配方：%s。" % formula)
    if characters:
        extra.append("核心角色设定：%s。" % "；".join(str(c) for c in characters[:6]))
    if memory_context:
        extra.append("前情连贯性记忆（不得违背既定设定与因果）：%s" % str(memory_context)[:600])
    if mode == "short_drama":
        extra.append("竖屏短剧强节奏约束：每场控制在15-25秒内完成一次情绪波动或反转，台词单句≤18字。")
    parts.append(" ".join(extra))
    return "\n".join(parts)


def _parse_llm_outline(text, episode=1):
    """尝试解析 LLM 返回的 JSON outline；失败返回 None（回退 Mock）。"""
    import json as _json
    import re as _re
    if not text:
        return None
    if isinstance(text, dict):
        data = text
    else:
        m = _re.search(r"\{.*\}", text, _re.S)
        if not m:
            return None
        try:
            data = _json.loads(m.group(0))
        except Exception:
            return None
    scenes_raw = (data or {}).get("scenes")
    if not isinstance(scenes_raw, list) or not scenes_raw:
        return None
    scenes = []
    for i, sc in enumerate(scenes_raw[:30], 1):
        scenes.append(outline.make_scene(
            sc.get("number", i), "SLUG", sc.get("event", "") or "事件 %d" % i,
            sc.get("goal", "") or "目标", sc.get("conflict", "") or "冲突",
            sc.get("result", "") or "结果", sc.get("beats") or ["Opening Image"]))
    return outline.make_outline("half_hour", scenes, 0.24, 0.50, 0.80, list(enums.TRUBY_NODES))


def generate_outline(logline, adapter, episode=1, mode="half_hour",
                     genre="", formula="", characters=None, memory_context=""):
    """调 LLM（或 Mock）生成 Step Outline，结构校验后返回 (outline, checkpoint)。

    真实 LLM：解析其 JSON 输出为 outline；解析失败或 Mock：回退确定性 outline。
    结构不合规抛 ValueError（上游 worker 转 content_reject 失败，不自动重试）。
    """
    prompt = build_script_prompt(
        logline, mode=mode, genre=genre, formula=formula,
        characters=characters, memory_context=memory_context, episode=episode)
    sub = adapter.submit({"prompt": prompt, "enable_thinking": False})
    result = adapter.query(sub["task_id"])
    text = None
    if isinstance(result, dict):
        text = result.get("text") or result.get("data")
        if isinstance(text, dict):
            ch = text.get("choices")
            if isinstance(ch, list) and ch:
                text = (ch[0].get("message") or {}).get("content")
    ol = _parse_llm_outline(text, episode) or _mock_outline(episode)
    violations = outline.validate_outline(ol)
    if violations:
        raise ValueError("生成的 outline 结构不合规：%s" % ";".join(violations))
    checkpoint = {"produced_keys": [result.get("result", {}).get("object_key", "mock/outline")]}
    return ol, checkpoint


def _mock_outline(episode=1):
    """确定性 Mock：每集场次数与节拍起点按集号变化（集间内容不同）；覆盖 15 拍 + 四节点。"""
    n = 18 + (episode % 4)          # 18–21 场
    start = (episode - 1) % 15      # 节拍起点按集偏移
    scenes = []
    for i in range(n):
        scenes.append(outline.make_scene(
            i + 1, "SLUG",
            "第 %d 集·事件 %d" % (episode, i + 1), "目标 %d" % (i + 1),
            "冲突 %d" % (i + 1), "结果 %d" % (i + 1),
            [enums.BEATS_15[(i + start) % 15]]))
    return outline.make_outline("half_hour", scenes, 0.24, 0.50, 0.80, list(enums.TRUBY_NODES))
