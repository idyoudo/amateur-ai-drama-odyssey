#!/usr/bin/env python3
"""AADO V4.0 Wave 1B + Wave 2 独立验收与对抗变异测试脚本。

覆盖范围：
  1. Unified Art & Lighting Constitution (`film/art_bible.py`): 零画风矛盾 + 变异检测拦下冲突提示词；
  2. Write-time character appeal sanitization + compact slot binding (`film/safety.py`):
     保留知名 IP 脱敏，同时消除 70 字重复膨胀与丑化词复活；
  3. Un-truncated `compile_performance_video_prompt` (`film/acting.py`): 保留 >180 字动作；
  4. `VALID_BGM_MOODS` alignment (`film/script/retention.py`);
  5. Stage 0.5 Showrunner Table-Read (`film/script/table_read.py`): 掐表控字数 + 剥离慢热开场 + bgm_mood 规范化；
  6. LLM Genre-Agnostic Hero Props (`film/props.py`): 现代都市悬疑题材提取真实道具，零「关键证物道具」幻觉；
  7. Relational 180° axis blocking (`film/director_storyboard.py`): 按角色身份固定 screen_side/eyeline/ots_fg（非 bi % 2），
     短剧 fast_hook 禁 Shot 1 静默 WS，复活 OTS 前景遮挡；
  8. `Q3_SPEAKER_MISMATCH` (`film/preflight_qc.py`): 显式 L-Cut 放行 + 意外错配严格拦截（Fail-Closed）；
  9. Pairwise VLM Best-of-2 (`film/qc/vlm_judge.py`): VLM 语义二选一胜过拉普拉斯盲选，读取 `action` + `prop_img_path`；
 10. Fail-Closed Keyframe Gate + Anchor Pack (`front_neutral` + `full_body`) + Reverse Plate (`reverse_image_key`) + Surgical Lip-Sync API (`POST /api/shots/{id}/lipsync`).
"""
import json
import os
import sys
import tempfile
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from PIL import Image, ImageDraw

from film import acting, aesthetic, art_bible, director_storyboard as dir_sb, preflight_qc, props, safety
from film.qc import vlm_judge
from film.script import retention, table_read

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ✓ %s" % name)
    else:
        FAIL += 1
        print("  ✗ %s — %s" % (name, detail))


def _make_png(path, color, size=(360, 640), text=""):
    im = Image.new("RGB", size, color)
    draw = ImageDraw.Draw(im)
    draw.rectangle([40, 80, size[0] - 40, size[1] - 80], outline=(255, 255, 255), width=4)
    if text:
        draw.text((60, 120), text, fill=(255, 255, 255))
    im.save(path, format="PNG")
    return path


print("=== 1. Wave 1B: 统一视觉宪章 + 角色净化 + 紧凑槽位 + 视频提示词去截断 ===")

ab_anime = art_bible.resolve_art_bible(
    style_key="anime_cyber", explicit_aesthetic="anime_cinematic_2d", genre="青春奇幻",
)
check(
    "W1B-1: anime_cyber + anime_cinematic_2d 收敛为单一零矛盾 style_clause",
    len(art_bible.detect_style_contradictions(ab_anime["style_clause"])) == 0
    and ("暗黑奇幻" not in ab_anime["style_clause"]),
    ab_anime["style_clause"],
)

bad_prompt = "高细节暗黑奇幻二次元动画风格，明亮清澈大眼与鲜活治愈色彩"
contradictions = art_bible.detect_style_contradictions(bad_prompt)
check(
    "W1B-2(变异): detect_style_contradictions 精准拦截「暗黑奇幻 vs 明亮清澈」画风冲突",
    len(contradictions) >= 1,
    str(contradictions),
)

dirty_bible = {
    "visual": {
        "appearance": "8岁男童，左眉尾有一道浅白旧疤，门牙缺一颗，皮肤黝黑粗糙",
        "costume": "洗到发白的浅蓝背心",
    }
}
clean_bible = art_bible.sanitize_character_bible_once(dirty_bible, preset_key="pixar_cute_3d")
check(
    "W1B-3: sanitize_character_bible_once 写入期永久剥离旧疤/缺门牙/糙皮/发白衣",
    ("旧疤" not in clean_bible["visual"]["appearance"])
    and ("门牙缺" not in clean_bible["visual"]["appearance"])
    and ("皮肤黝黑粗糙" not in clean_bible["visual"]["appearance"])
    and ("洗到发白" not in clean_bible["visual"]["costume"])
    and clean_bible["visual"].get("_appeal_sanitized") == "pixar_cute_3d",
    str(clean_bible),
)

slot_txt = art_bible.compile_slot_bound_prompt(
    "林小天冲向河边拉住竹竿，林小天惊呼，一旁的哈利·波特目瞪口呆",
    char_slot_map={"林小天": "图1人物A"},
    characters=["林小天", "哈利·波特"],
    character_bibles={"林小天": dirty_bible},
)
check(
    "W1B-4: 紧凑槽位绑定把原创名映射为图1人物A、杜绝丑化词复活，同时100%脱敏知名IP",
    ("图1人物A" in slot_txt)
    and ("哈利·波特" not in slot_txt)
    and ("旧疤" not in slot_txt)
    and ("门牙缺" not in slot_txt)
    and len(slot_txt) < 110,
    "len=%d txt=%s" % (len(slot_txt), slot_txt),
)

long_action = (
    "主角迅速跨步冲上湿滑草坡双手紧握弯成满月的翠绿竹竿全力向后倾身拉拽，"
    "水面骤然炸开半米高雪白水花与金色鳞光，水珠迎着暖阳高光飞溅四散，河岸柳丝剧烈摇曳形成电影级纵深动感层次"
)
vp_long = acting.compile_performance_video_prompt(
    long_action, dialogue="快拉住！", speaker="林小天", physical_beat="双手猛力向后拉拽并踉跄稳住重心",
)
check(
    "W1B-5: compile_performance_video_prompt 取消 100 字腰斩，完整保留长动作主干",
    ("河岸柳丝剧烈摇曳" in vp_long) and ("双手猛力向后拉拽并踉跄稳住重心" in vp_long),
    vp_long[:220],
)

check(
    "W1B-6: retention.VALID_BGM_MOODS 涵盖五套商业情绪色板",
    {"confrontation_high", "humiliation_cold", "payoff_rise", "warm_memory", "mystery_tension"} <= retention.VALID_BGM_MOODS,
    str(retention.VALID_BGM_MOODS),
)


print("=== 2. Wave 1B: Stage 0.5 剧本围读 + 题材无关 Props + 关系型 180° 轴线 + L-Cut Q3 ===")

raw_scenes = [
    {
        "number": 1,
        "location_id": "LOC_01",
        "location": "陆氏拍卖大厅",
        "bgm_mood": "conflict",
        "characters": ["沈清瓷", "陆砚舟"],
        "event": "很久以前清晨的阳光洒在拍卖大厅，沈清瓷一掌拍碎青花瓷仿品",
        "dialogue_turns": [
            {"speaker": "沈清瓷", "line": "众所周知，作为一名专业鉴宝师，你要明白这件青花瓷从釉面到底款全都是你伪造的假货，今天我当众揭穿你！"},
            {"speaker": "陆砚舟", "line": "放肆！你敢在陆家大厅砸东西？"},
        ],
    }
]
audit_before = table_read.audit_script_for_table_read(raw_scenes, narrative_pacing="fast_hook")
polished_scenes, tr_rep = table_read.run_table_read_polish(
    title="真假青花", genre="都市悬疑", scenes=raw_scenes, narrative_pacing="fast_hook", text_adapter=None,
)
check(
    "W1B-7: Stage 0.5 围读检出慢开场+超长播音腔+非标 bgm_mood 并自动精修收口",
    (len(audit_before["issues"]) >= 3)
    and (polished_scenes[0]["bgm_mood"] == "confrontation_high")
    and ("很久以前" not in polished_scenes[0]["event"])
    and ("众所周知" not in polished_scenes[0]["dialogue_turns"][0]["line"])
    and (len(polished_scenes[0]["dialogue_turns"][0]["line"]) <= 24),
    "before=%d after=%s" % (len(audit_before["issues"]), polished_scenes[0]),
)

# 题材无关 Hero Props 提取（含模拟 LLM 与离线现代剧模板双轨）
modern_props_offline = props.extract_hero_props_with_llm(
    title="豪门离婚协议",
    logline="女主当众甩出离婚协议与秘密录音笔揭穿反派阴谋",
    scenes=polished_scenes,
    text_adapter=None,
)
check(
    "W1B-8: 现代都市悬疑剧离线自动提取核心道具，绝不返回空数组",
    len(modern_props_offline) >= 1 and all(p["name"] != "关键证物道具" for p in modern_props_offline),
    str(modern_props_offline),
)


class _FakePropLLM:
    is_mock = False

    def submit(self, payload):
        return {
            "text": json.dumps({
                "props": [{
                    "name": "紫光手电与加密U盘",
                    "category": "hero_prop",
                    "aliases": ["紫光手电", "U盘"],
                    "scale_anchor": "掌心大小铝合金紫光灯配钛灰金属U盘",
                    "visual_anchor": "哑光黑色金属机身，冷紫光束照出隐藏编号",
                    "kinetic_cue": "紫光骤然扫过瓷底照出隐藏编码",
                    "initial_state": "powered_on",
                }]
            }, ensure_ascii=False)
        }


modern_props_llm = props.extract_hero_props_with_llm(
    title="真假青花", logline="鉴宝师用紫光手电揭穿赝品", scenes=polished_scenes, text_adapter=_FakePropLLM(),
)
check(
    "W1B-9: extract_hero_props_with_llm 真实 LLM 通道提取任意题材 Hero Prop",
    len(modern_props_llm) == 1 and modern_props_llm[0]["name"] == "紫光手电与加密U盘",
    str(modern_props_llm),
)

# 关系型 180° 轴线机位契约 + fast_hook 禁首镜静默 WS + 复活 OTS + 消除「关键证物道具」
two_char_scenes = [
    {
        "number": 1,
        "location_id": "LOC_01",
        "location": "陆氏拍卖大厅",
        "bgm_mood": "confrontation_high",
        "characters": ["沈清瓷", "陆砚舟"],
        "event": "沈清瓷抬手拦下拍卖锤",
        "conflict": "当众质问真伪",
        "dialogue_turns": [
            {"speaker": "沈清瓷", "line": "这瓶是假的！"},
            {"speaker": "沈清瓷", "line": "敢不敢照底款？"},
            {"speaker": "陆砚舟", "line": "你找死！"},
            {"speaker": "沈清瓷", "line": "看清楚这是什么！"},
        ],
    }
]
fh_shots, _ = dir_sb.generate_continuous_storyboard(
    two_char_scenes,
    visual_constitution={"style_key": "guoman_3d", "aesthetic_preset": "guoman_handsome_3d"},
    characters=["沈清瓷", "陆砚舟"],
    narrative_pacing="fast_hook",
    props=[],
)
shen_sides = {s["continuity"]["screen_side"] for s in fh_shots if s["continuity"].get("speaker") == "沈清瓷"}
shen_eyes = {s["continuity"]["eyeline"] for s in fh_shots if s["continuity"].get("speaker") == "沈清瓷"}
lu_sides = {s["continuity"]["screen_side"] for s in fh_shots if s["continuity"].get("speaker") == "陆砚舟"}
lu_eyes = {s["continuity"]["eyeline"] for s in fh_shots if s["continuity"].get("speaker") == "陆砚舟"}
check(
    "W1B-10: 关系型 180° 轴线按角色身份锁定（连说两句也不跳轴），而非 bi % 2",
    shen_sides == {"left"} and shen_eyes == {"right"} and lu_sides == {"right"} and lu_eyes == {"left"},
    "shen=(%s,%s) lu=(%s,%s)" % (shen_sides, shen_eyes, lu_sides, lu_eyes),
)
check(
    "W1B-11: fast_hook 短剧第 1 镜直接切进对白钩子(MCU/CU)，禁静默 WS 且激活过肩 OTS",
    fh_shots[0]["size"] in ("MCU", "CU")
    and bool(fh_shots[0]["dialogue"])
    and ("过肩纵深构图" in fh_shots[0]["prompt"]),
    "size=%s dlg=%r prompt=%s" % (fh_shots[0]["size"], fh_shots[0]["dialogue"], fh_shots[0]["prompt"][:100]),
)
check(
    "W1B-12: fast_hook 无独立道具时彻底消灭字面「关键证物道具」幻觉",
    all("关键证物道具" not in (s.get("prompt") or "") for s in fh_shots),
    str([s.get("prompt")[:60] for s in fh_shots if "关键证物道具" in (s.get("prompt") or "")]),
)

# Q3_SPEAKER_MISMATCH: 显式 L-Cut 放行 vs 意外错配拦截
qc_lcut_pass = preflight_qc.run_preflight_qc(
    project_meta={"visual_constitution": {"style_key": "guoman_3d"}},
    characters=[{"name": "沈清瓷"}, {"name": "陆砚舟"}],
    shots=[{
        "shot_no": 1, "scene_no": 1, "size": "CU", "characters": ["陆砚舟"],
        "dialogue": "这瓶底款根本不对！",
        "prompt": "高精 3D 国漫电影 CG 渲染，特写陆砚舟脸色骤变紧抿双唇静听，灯光冷峻",
        "continuity": {
            "speaker": "沈清瓷", "voice_over": False,
            "is_lcut_reaction": True, "mouth_closed_listener": True,
            "location": "拍卖厅", "day_night": "夜", "safe_style": "guoman_3d",
        },
    }],
)
qc_mismatch_fail = preflight_qc.run_preflight_qc(
    project_meta={"visual_constitution": {"style_key": "guoman_3d"}},
    characters=[{"name": "沈清瓷"}, {"name": "陆砚舟"}],
    shots=[{
        "shot_no": 1, "scene_no": 1, "size": "CU", "characters": ["陆砚舟"],
        "dialogue": "这瓶底款根本不对！",
        "prompt": "高精 3D 国漫电影 CG 渲染，特写陆砚舟张嘴说话，灯光冷峻",
        "continuity": {
            "speaker": "沈清瓷", "voice_over": False,
            "is_lcut_reaction": False, "mouth_closed_listener": False,
            "location": "拍卖厅", "day_night": "夜", "safe_style": "guoman_3d",
        },
    }],
)
check(
    "W1B-13: Q3_SPEAKER_MISMATCH 放行显式 L-Cut 闭口反应镜，同时严格拦截意外声画错配",
    all(b["code"] != "Q3_SPEAKER_MISMATCH" for b in qc_lcut_pass["blockers"])
    and any(b["code"] == "Q3_SPEAKER_MISMATCH" for b in qc_mismatch_fail["blockers"]),
    "lcut=%s mismatch=%s" % (qc_lcut_pass["blockers"], qc_mismatch_fail["blockers"]),
)


print("=== 3. Wave 2: Pairwise VLM Best-of-2 + Action/Prop 核验 + 中性双视角定妆 + 反打母图 + 手术级口型 ===")

with tempfile.TemporaryDirectory(prefix="aado_v4_w2_") as td:
    loc_p = _make_png(os.path.join(td, "loc.png"), (70, 120, 160))
    char_p = _make_png(os.path.join(td, "char.png"), (180, 150, 130))
    prop_p = _make_png(os.path.join(td, "prop.png"), (220, 120, 40))
    cand_a = _make_png(os.path.join(td, "cand_a.png"), (100, 100, 100), text="A")
    cand_b = _make_png(os.path.join(td, "cand_b.png"), (80, 140, 180), text="B")

    captured_prompts = []

    def _fake_vlm_call(im, sys_p, user_p, text_cfg, **kw):
        captured_prompts.append((sys_p, user_p, im.size))
        if "二选一" in user_p:
            return (
                {"winner": "B", "score_a": 61, "score_b": 92, "verdict": "pass", "defects": [], "reasons": ["B动作与道具更贴合"]},
                "",
                {"prompt_tokens": 120, "completion_tokens": 40, "total_tokens": 160},
            )
        return (
            {"verdict": "pass", "score": 88, "defects": [], "reasons": []},
            "",
            {"prompt_tokens": 90, "completion_tokens": 30, "total_tokens": 120},
        )

    with mock.patch.object(vlm_judge, "_call_vlm_json", side_effect=_fake_vlm_call):
        pw_res = vlm_judge.judge_keyframe_pairwise(
            [cand_a, cand_b],
            loc_img_path=loc_p,
            portrait_paths=[("林小天", char_p)],
            prop_img_path=prop_p,
            shot_meta={"size": "CU", "characters": ["林小天"], "time_of_day": "日", "action": "双手猛拉竹竿钓起金红大鲤鱼"},
            text_cfg={"api_key": "x", "api_url": "http://x", "model": "vlm"},
        )
        single_res = vlm_judge.judge_keyframe_continuity(
            cand_b,
            loc_img_path=loc_p,
            portrait_paths=[("林小天", char_p)],
            prop_img_path=prop_p,
            shot_meta={"size": "CU", "characters": ["林小天"], "time_of_day": "日", "action": "双手猛拉竹竿钓起金红大鲤鱼"},
            text_cfg={"api_key": "x", "api_url": "http://x", "model": "vlm"},
        )

    check(
        "W2-1: judge_keyframe_pairwise 选出 VLM 胜出图(B, idx=1)并校验 action + prop",
        pw_res["verified"] is True
        and pw_res["winner_idx"] == 1
        and pw_res["scores"] == [61, 92]
        and pw_res["verdict"] == "pass"
        and ("双手猛拉竹竿钓起金红大鲤鱼" in captured_prompts[0][1]),
        str(pw_res),
    )
    check(
        "W2-2: judge_keyframe_continuity 读取 action 与 REF:P 道具对照面板",
        single_res["verdict"] == "pass"
        and ("双手猛拉竹竿钓起金红大鲤鱼" in captured_prompts[1][1])
        and (captured_prompts[1][2][0] > 500),
        "single=%s size=%s" % (single_res, captured_prompts[1][2]),
    )

# 中性表情正面定妆 + 全身立绘提示词验证
p_neutral = aesthetic.build_portrait_appeal_prompt("林小天", clean_bible, view="front_neutral")
p_full = aesthetic.build_portrait_appeal_prompt("林小天", clean_bible, view="full_body")
check(
    "W2-3: build_portrait_appeal_prompt 支持 front_neutral（中性表情不僵笑）与 full_body（头到脚全身立绘）",
    ("中性表情" in p_neutral) and ("绝不做夸张咧嘴大笑" in p_neutral)
    and ("全身立绘" in p_full) and ("头顶至双脚鞋履完整入画" in p_full),
    "neutral=%s | full=%s" % (p_neutral[:90], p_full[:90]),
)

# API 端到端集成测试：多视角 anchor_pack + reverse_image_key + Fail-Closed 关键帧拦截 + 手术级口型 API
with tempfile.TemporaryDirectory(prefix="aado_v4_api_") as api_td:
    os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(api_td, "v4.db")
    os.environ["AADO_MEDIA_DIR"] = os.path.join(api_td, "media")
    os.environ["ADMIN_USERNAME"] = "admin"
    os.environ["ADMIN_PASSWORD"] = "test-password"
    os.environ["SECRET_KEY"] = "test-secret"
    from fastapi.testclient import TestClient
    from apps.api import main as api_main
    from film.jobs import db as jobs_db
    media_cache = api_main.media_cache

    client = TestClient(api_main.app)
    r_login = client.post("/api/auth/login", json={"username": "admin", "password": "test-password"})
    assert r_login.status_code == 200, r_login.text
    H = {"Authorization": "Bearer " + r_login.json()["token"]}
    r_p = client.post("/api/dramas", headers=H, json={
        "title": "V4测试短剧", "genre": "都市悬疑", "logline": "女主用青花瓷仿品与离婚协议反杀反派",
        "platform": "douyin", "rating": "12+",
        "episodes": 1, "minutes": 2, "episode_seconds": 120,
        "quality_tier": "hd_flagship",
    })
    assert r_p.status_code == 200, r_p.text
    pid = r_p.json()["id"]

    # 创建角色并生成 front_neutral + full_body
    with api_main.Session() as s:
        ch = jobs_db.Character(
            project_id=pid, name="沈清瓷", voice_key="longxiaochun_v2",
            source_meta={"bible": {"visual": {"appearance": "28岁女性，左眉尾有一道浅白旧疤，皮肤粗糙", "costume": "洗到发白的西装"}}},
        )
        s.add(ch)
        p_row = s.get(jobs_db.Project, pid)
        sm = dict(p_row.source_meta or {})
        sm["locations"] = [
            {"location_id": "LOC_01", "name": "拍卖大厅", "visual_anchor": "挑高大厅与展示台", "time_of_day": "夜", "weather": "晴"},
            {"location_id": "LOC_02", "name": "鉴宝室", "visual_anchor": "长条木桌与放大镜", "time_of_day": "夜", "weather": "晴"},
            {"location_id": "LOC_03", "name": "地下车库", "visual_anchor": "混凝土立柱与出口灯", "time_of_day": "夜", "weather": "晴"},
        ]
        p_row.source_meta = sm
        s.commit()
        cid = ch.id

    rp1 = client.post("/api/dramas/%d/characters/%d/portrait" % (pid, cid), headers=H, json={"view": "front_neutral"})
    rp2 = client.post("/api/dramas/%d/characters/%d/portrait" % (pid, cid), headers=H, json={"view": "full_body"})
    ap_out = (rp2.json().get("anchor_pack") or {})
    check(
        "W2-4: 角色双视角定妆包 anchor_pack 落库 front_neutral + full_body 且保留 portrait_url 兼容",
        rp1.status_code == 200 and rp2.status_code == 200
        and ("front_neutral" in ap_out) and ("full_body" in ap_out)
        and rp2.json().get("portrait_url") == ap_out["front_neutral"],
        str(rp2.json()),
    )

    # 场景 A/B 反打母图严格限量 <=2 个场景
    rloc = client.post("/api/dramas/%d/locations/generate" % pid, headers=H, json={"generate_reverse": True})
    locs_out = rloc.json().get("locations") or []
    rev_cnt = sum(1 for l in locs_out if l.get("reverse_image_key"))
    check(
        "W2-5: 场景 180° 反打母图严格限量 ≤2 个高频对白场景（3 场景仅生成 2 张 reverse_image_key）",
        rloc.status_code == 200 and rev_cnt == 2,
        "rev_cnt=%d locs=%s" % (rev_cnt, [(l.get("location_id"), l.get("reverse_image_key")) for l in locs_out]),
    )

    # 校验 _project_location_image 与 _select_character_anchor_url 的景别/机位选择逻辑
    with api_main.Session() as s:
        p_row = s.get(jobs_db.Project, pid)
        sm = dict(p_row.source_meta or {})
        sm["locations"][0]["image_key"] = "/media/image/loc01_a.png"
        sm["locations"][0]["reverse_image_key"] = "/media/image/loc01_b.png"
        p_row.source_meta = sm
        s.commit()
        img_left = api_main._project_location_image(p_row, "LOC_01", screen_side="left")
        img_right = api_main._project_location_image(p_row, "LOC_01", screen_side="right")
    sel_ws = api_main._select_character_anchor_url(
        "沈清瓷", "WS", {"沈清瓷": "/media/portrait/fn.png"},
        {"沈清瓷": {"front_neutral": "/media/portrait/fn.png", "full_body": "/media/portrait/fb.png"}},
    )
    sel_cu = api_main._select_character_anchor_url(
        "沈清瓷", "CU", {"沈清瓷": "/media/portrait/fn.png"},
        {"沈清瓷": {"front_neutral": "/media/portrait/fn.png", "full_body": "/media/portrait/fb.png"}},
    )
    check(
        "W2-6: 机位与景别自动选板（右机位选 reverse_image_key；WS 选 full_body，CU 选 front_neutral）",
        img_left == "/media/image/loc01_a.png" and img_right == "/media/image/loc01_b.png"
        and sel_ws == "/media/portrait/fb.png" and sel_cu == "/media/portrait/fn.png",
        "loc=(%s,%s) char=(%s,%s)" % (img_left, img_right, sel_ws, sel_cu),
    )

    # 手术级单镜口型修复 API（Opt-in）
    with api_main.Session() as s:
        sh_ls = jobs_db.Shot(
            project_id=pid, episode_id=1, shot_no=1, scene_no=1,
            size="CU", angle="eye_level", move="固定", duration=3,
            characters=["沈清瓷"], dialogue="这瓶是假的！", prompt="特写沈清瓷",
            status="已生成", image_key="/media/image/s1.png",
            continuity={"video_url": "/media/video/s1.mp4", "voice_url": "/media/audio/s1.mp3"},
        )
        s.add(sh_ls)
        s.commit()
        sid_ls = sh_ls.id

    r_ls = client.post("/api/shots/%d/lipsync" % sid_ls, headers=H, json={})
    check(
        "W2-7: POST /api/shots/{id}/lipsync 手术级单镜口型修复落库 lipsync_applied=True",
        r_ls.status_code == 200 and r_ls.json().get("lipsync_applied") is True,
        r_ls.text,
    )

    # Fail-Closed 变异测试：模拟真实生图连续 2 次均未过 VLM 审片 → 必须落库 status='质检拦截' 且计入 failed，绝不可静默放行！
    with api_main.Session() as s:
        sh_fc1 = jobs_db.Shot(
            project_id=pid, episode_id=1, shot_no=2, scene_no=1,
            size="MCU", angle="eye_level", move="推", duration=3,
            characters=["沈清瓷"], dialogue="把底款翻过来！", prompt="中近景沈清瓷指向瓷瓶",
            status="待生成", continuity={"location_id": "LOC_01", "location": "拍卖大厅"},
        )
        sh_fc2 = jobs_db.Shot(
            project_id=pid, episode_id=1, shot_no=3, scene_no=1,
            size="WS", angle="eye_level", move="固定", duration=3,
            characters=["沈清瓷"], dialogue="", prompt="全景拍卖大厅",
            status="待生成", continuity={"location_id": "LOC_01", "location": "拍卖大厅"},
        )
        s.add_all([sh_fc1, sh_fc2])
        s.commit()
        fc_ids = [sh_fc1.id, sh_fc2.id]

    fake_img_path = _make_png(os.path.join(api_td, "gen_fc.png"), (120, 140, 160), size=(540, 960))
    persisted_fc = media_cache.persist_local_media(fake_img_path, kind="image", default_ext=".png")

    class _FakeRealImageAd:
        is_mock = False

        def submit(self, payload):
            n = int(payload.get("n") or 1)
            return {"url": persisted_fc, "urls": [persisted_fc] * n, "image_count": n, "elapsed_ms": 50}

    with mock.patch.object(api_main, "_resolve_project_image_cfg", return_value=({"model": "wan2.7", "api_key": "k", "api_url": "http://x"}, None)), \
         mock.patch("film.suppliers.adapter.make_adapter", return_value=_FakeRealImageAd()), \
         mock.patch.object(api_main, "_project_model_config", return_value={"text": {"api_key": "k", "api_url": "http://x", "model": "vlm"}, "image": {"model": "wan2.7"}}), \
         mock.patch.object(media_cache, "persist_remote_media", return_value=persisted_fc), \
         mock.patch.object(vlm_judge, "judge_keyframe_pairwise", return_value={"gate": "K2-K5:pairwise_vlm", "verified": True, "winner_idx": 0, "verdict": "fail", "ok": False, "score": 35, "scores": [35, 30], "defects": ["K3_HEADCOUNT_OR_FACE"], "reasons": ["角色分身崩坏"], "rewrite_hint": "保持单人清晰", "usage": {}}), \
         mock.patch.object(vlm_judge, "judge_keyframe_continuity", return_value={"gate": "K2-K5:keyframe_vlm", "ok": False, "verdict": "fail", "score": 32, "defects": ["K3_HEADCOUNT_OR_FACE"], "reasons": ["二次返工仍分身"], "rewrite_hint": "重绘", "usage": {}}):
        rb_fc = client.post("/api/dramas/%d/shots/batch" % pid, headers=H, json={"shot_ids": fc_ids, "enable_vlm_gate": True})

    with api_main.Session() as s:
        st1 = s.get(jobs_db.Shot, fc_ids[0]).status
        st2 = s.get(jobs_db.Shot, fc_ids[1]).status
    check(
        "W2-8(Fail-Closed变异): 关键帧连续 2 次未过 VLM 审片时强制标「质检拦截」并计入 failed，绝不静默标「已生成」",
        rb_fc.status_code == 200
        and rb_fc.json().get("generated") == 0
        and len(rb_fc.json().get("failed") or []) == 2
        and st1 == "质检拦截" and st2 == "质检拦截",
        "resp=%s statuses=(%s,%s)" % (rb_fc.json(), st1, st2),
    )

print("\n=== V4.0 Wave 1B + Wave 2 总计：%d PASS / %d FAIL ===" % (PASS, FAIL))
sys.exit(0 if FAIL == 0 else 1)
