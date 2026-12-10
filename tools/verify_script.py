#!/usr/bin/env python3
"""M2 结构校验契约层 · 独立复测（三幕节拍/15拍/四节点/场次区间/场景三元 + 变异样本）。"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from film.script import enums, outline, structure

_total = [0]
_failed = []


def check(name, cond):
    _total[0] += 1
    if not cond:
        _failed.append(name)


def mk_scenes(n, beat_fn=None):
    out = []
    for i in range(n):
        beats = [beat_fn(i)] if beat_fn else []
        out.append(outline.make_scene(i + 1, "SLUG", "事件", "目标", "冲突", "结果", beats))
    return out


# ---------------- 合法 outline ----------------
scenes = mk_scenes(20, lambda i: enums.BEATS_15[i % 15])
o = outline.make_outline("half_hour", scenes, 0.24, 0.50, 0.80, list(enums.TRUBY_NODES))
check("合法 outline 合规", outline.validate_outline(o) == [])

# ---------------- 三幕节拍位置 ----------------
check("节拍位置合规", structure.validate_beat_positions(0.24, 0.50, 0.80) == [])
check("PPI 越界违规", structure.validate_beat_positions(0.10, 0.50, 0.80) != [])
check("PPII 越界违规", structure.validate_beat_positions(0.24, 0.50, 0.90) != [])

# ---------------- 15 拍覆盖 ----------------
check("15 拍全覆盖合规", structure.validate_beats(list(enums.BEATS_15)) == [])
check("缺拍违规", structure.validate_beats(enums.BEATS_15[:-1]) != [])

# ---------------- 场次区间 ----------------
check("20 场 half_hour 合规", structure.validate_scene_count("half_hour", 20) == [])
check("2 场 half_hour 越界", structure.validate_scene_count("half_hour", 2) != [])
check("120 场 feature 越界", structure.validate_scene_count("feature", 120) != [])

# ---------------- Truby 四节点 ----------------
check("四节点齐备合规", structure.validate_truby(list(enums.TRUBY_NODES)) == [])
check("缺节点违规", structure.validate_truby(["Ghost", "Weakness"]) != [])

# ---------------- 场景三元 ----------------
check("场景三元齐备合规", outline.validate_scene(outline.make_scene(1, "S", "E", "G", "C", "R")) == [])
check("缺冲突违规", outline.validate_scene(outline.make_scene(1, "S", "E", "G", "", "R")) != [])

# ---------------- 整体变异 ----------------
bad_scenes = mk_scenes(20, lambda i: enums.BEATS_15[i % 14])  # 缺第 15 拍
o2 = outline.make_outline("half_hour", bad_scenes, 0.24, 0.50, 0.80, list(enums.TRUBY_NODES))
check("整体缺拍违规", outline.validate_outline(o2) != [])
o3 = outline.make_outline("bogus", scenes, 0.24, 0.50, 0.80, [])
check("非法形态违规", outline.validate_outline(o3) != [])

# ---------------- 生成（实现层，Mock） ----------------
from film.suppliers import adapter as sup_adapter
from film.script import generate as script_gen

ad = sup_adapter.make_adapter("text", {"model": "", "api_key": ""})
ol, cp = script_gen.generate_outline("一句话", ad)
check("生成 outline 结构合规", outline.validate_outline(ol) == [])
check("生成 checkpoint 有产出", len(cp["produced_keys"]) == 1)

# LLM 输出解析
from film.script.generate import _parse_llm_outline
import json as _j
_beats = list(enums.BEATS_15)
_scenes = [{"number": i + 1, "event": "事件%d" % (i + 1), "goal": "g", "conflict": "c",
            "result": "r", "beats": [_beats[i % 15]]} for i in range(20)]
fake = _j.dumps({"scenes": _scenes})
ol_llm = _parse_llm_outline(fake)
check("解析 LLM JSON 成功", ol_llm is not None and len(ol_llm["scenes"]) == 20)
check("解析后结构合法", outline.validate_outline(ol_llm) == [])
check("垃圾输入回退 None", _parse_llm_outline("not json") is None)
check("空输入回退 None", _parse_llm_outline("") is None)
check("code fence 中的 JSON 可解析", _parse_llm_outline("```json\n" + fake + "\n```") is not None)
p_short = script_gen.build_script_prompt("废骨少年逆袭", mode="short_drama", genre="玄幻", formula="极端反差/打脸", characters=["林渊"], memory_context="第1集被逐出家族", episode=2)
check("商业短剧编剧提示词含黄金3秒与配方", "黄金3秒" in p_short and "极端反差/打脸" in p_short and "第 2 集" in p_short)
# 单次 LLM 输出同步提取角色圣经 + 补齐漏拍
_combo = _j.dumps({
    "characters": [{"name": "哈利·波特", "archetype": "逆袭少年", "appearance": "乱黑发翠绿眼闪电疤"}],
    "scenes": [{"number": i + 1, "event": "事件%d" % (i + 1), "goal": "g", "conflict": "c",
                "result": "r", "beats": ["Opening Image"], "characters": ["哈利·波特"], "dialogue_sample": "你是谁？"}
               for i in range(12)],
})
ol_c = _parse_llm_outline(_combo)
check("解析角色圣经并自动补齐15拍", ol_c is not None and outline.validate_outline(ol_c) == []
      and ol_c["extracted_characters"][0]["name"] == "哈利·波特"
      and ol_c["scenes"][0]["dialogue_sample"] == "你是谁？")
_arr = _j.dumps([{"number": i + 1, "event": "场%d" % (i + 1), "goal": "g", "conflict": "c",
                  "result": "r", "beats": ["Opening Image"], "characters": ["哈利·波特", "海格"]} for i in range(12)])
ol_a = _parse_llm_outline(_arr)
check("兼容顶层数组 JSON 并兜底提取角色", ol_a is not None and outline.validate_outline(ol_a) == []
      and {c["name"] for c in ol_a["extracted_characters"]} == {"哈利·波特", "海格"})
# 严防截断残片（<6 场）或空键名占位符假通过，并兼容中英别名键
check("截断残片(1场)拒收返回 None", _parse_llm_outline(_j.dumps({"scenes": [{"number": 1, "event": "残片"}]})) is None)
check("空事件占位符(12场缺event)拒收返回 None", _parse_llm_outline(_j.dumps({"scenes": [{"number": i + 1} for i in range(12)]})) is None)
_alias = _j.dumps({"scenes": [{"场次": i + 1, "事件": "雨夜对峙%d" % (i + 1), "目标": "追查", "冲突": "封锁",
                               "结果": "突破", "台词": "别躲了！", "说话人": "哈利·波特"} for i in range(12)]})
ol_al = _parse_llm_outline(_alias)
check("中英别名键正常解析", ol_al is not None and ol_al["scenes"][0]["event"] == "雨夜对峙1"
      and ol_al["scenes"][0]["dialogue_sample"] == "别躲了！" and ol_al["scenes"][0]["speaker"] == "哈利·波特")
# 回归：qwen4-max 在 json_mode 下把整集短剧对象包在单元素数组 [{"scenes":[...]}] 中也能正确解包
_wrapped_sd = _j.dumps([{
    "opening_hook": "0-3秒强冲突",
    "ending_cliffhanger": "水底冷光断章",
    "characters": [{"name": "林小天", "archetype": "少年"}],
    "locations": [{"location_id": "LOC_01", "name": "河边柳树下"}],
    "scenes": [{"number": i + 1, "location_id": "LOC_01", "location": "河边柳树下",
                "event": "事件%d" % (i + 1), "goal": "钓大鱼", "conflict": "竹竿快断", "result": "金鲤跃水",
                "characters": ["林小天"],
                "dialogue_turns": [{"speaker": "林小天", "line": "抓住你了！", "emotion": "惊喜"}]} for i in range(4)],
}])
ol_wsd = _parse_llm_outline(_wrapped_sd, episode=1, mode="short_drama")
check("兼容 qwen4-max 单元素数组包裹的 short_drama JSON",
      ol_wsd is not None and ol_wsd["form"] == "short_drama" and len(ol_wsd["scenes"]) == 4
      and ol_wsd["extracted_characters"][0]["name"] == "林小天" and ol_wsd["opening_hook"] == "0-3秒强冲突")

class _FlakyTextAdapter:
    def __init__(self):
        self.calls = 0
    def submit(self, payload):
        self.calls += 1
        if self.calls == 1:
            return {"task_id": "llm-1", "text": _j.dumps({"scenes": [{"number": 1, "event": "残片"}]})}
        return {"task_id": "llm-2", "text": _combo, "usage": {"prompt_tokens": 100, "completion_tokens": 500}}
    def query(self, tid):
        return {"task_id": tid, "status": "done", "result": {"object_key": "llm/ok"}}

_flaky = _FlakyTextAdapter()
_ol_r, _cp_r = script_gen.generate_outline("一句话", _flaky, episode=4)
check("真实 LLM 截断自动重试 1 次成功", _flaky.calls == 2 and _cp_r["real_llm"] is True and len(_ol_r["scenes"]) == 12)

# 回归：qwen4-max 在 short_drama 下输出中文键名顶层数组（画面描述/出场人物/地点/台词/旁白/场景编号）也能正确解析不退化为 Mock
_cn_arr_sd = _j.dumps([
    {
        "集数": 1,
        "场景编号": "S0%d" % (i + 1),
        "时间": "七月晴朗午后",
        "地点": "村口宽阔大河边·百年老柳树下",
        "天气/光线": "晴朗烈日",
        "出场人物": ["林小天（8岁萌娃）", "林爷爷（慈祥老人）"],
        "画面描述": "八岁萌娃林小天在宽阔大河老柳树下甩出细竹竿钓大鱼第%d场" % (i + 1),
        "台词/旁白": "哇！这条金红大鲤鱼比我还重！",
    }
    for i in range(4)
])
ol_cnsd = _parse_llm_outline(_cn_arr_sd, episode=1, mode="short_drama")
check("兼容 qwen4-max 中文键名数组（画面描述/出场人物/场景编号）",
      ol_cnsd is not None and ol_cnsd["form"] == "short_drama" and len(ol_cnsd["scenes"]) == 4
      and ol_cnsd["scenes"][0]["number"] == 1
      and ol_cnsd["scenes"][0]["location"] == "村口宽阔大河边·百年老柳树下"
      and ol_cnsd["scenes"][0]["ambient_sound"] == "river_cicada"
      and ol_cnsd["extracted_characters"][0]["name"] == "林小天"
      and ol_cnsd["extracted_characters"][0].get("archetype") == "8岁萌娃")
_sys_m, _usr_m = script_gen.build_script_messages("钓鱼故事", mode="short_drama", episode=1)
check("short_drama user_prompt 显式强约束英文顶层 JSON 对象",
      "严禁把键名翻译成中文" in _usr_m and "dialogue_turns" in _usr_m and "opening_hook" in _usr_m)

# ---------------- 汇总 ----------------
total = _total[0]
passed = total - len(_failed)
print(json.dumps({"module": "M2-script-structure", "total": total, "pass": passed, "fail": len(_failed)}, ensure_ascii=False))
if _failed:
    for f in _failed:
        print("  - %s" % f, file=sys.stderr)
    sys.exit(1)
print("PASS", total)
sys.exit(0)
