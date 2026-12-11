"""程序化连续性与成本止血总门禁（Pre-Flight Continuity & Cost QC Gate）。

纯 Python（兼容 3.9.6），零外部依赖，确定性 fail-closed 校验。
在调用任何付费生图/生视频/配音供应商之前执行，从根源阻断：
  Q1 占位词与 JSON/Dict 序列化脏数据
  Q2 全剧画风母锁缺失或同集跨次元混画风（写实 + 3D 国漫混剪）
  Q3 角色泛称、未定妆硬生图、台词说话人与出场角色/音色错配
  Q4 场景锚点缺失（"SLUG"）或同场昼夜/地点跳变
  Q5 镜序异常、邻镜重复、物理状态机时间倒序（不可逆道具回退）与 Mock 骨架误送付费
  Q6 高危知名 IP 人名未视觉脱敏前置拦截
"""
import re
from typing import Any, Dict, List, Optional, Tuple

from film import acting as acting_mod, safety as safety_mod

# Q1: 严禁进入生图/生视频的模板空壳占位词与脏标记
PLACEHOLDER_TOKENS = (
    "轮廓立体",
    "极具辨识度",
    "固定主色调服装",
    "标志性随身物件",
    "固定随身配饰",
    "余波与悬念延伸",
    "参考槽位：@",
    "mock/",
    "[object Object]",
)

_PLACEHOLDER_NUM_RE = re.compile(r"(?:事件|目标|冲突|结果)\s*1(?!\d)")

_DIRTY_SERIALIZATION_RE = re.compile(
    r"(\{['\"]\w+['\"]\s*:|\"choices\"\s*:|'choices'\s*:|chatcmpl-|第\s*\d+\s*集[·.]事件\s*\d+)"
)

# Q2: 互斥视觉画风桶（同一集内严禁同时命中 >=2 个互斥桶）
STYLE_BUCKETS = {
    "guoman_3d": ("国漫3D", "国漫 3D", "3D 国漫", "3D国漫", "3D 东方", "3D电影CG", "CG渲染", "CG 渲染", "guoman_3d"),
    "anime_cyber": ("二次元", "赛璐璐", "动画风格", "anime_cyber"),
    "photoreal": ("真人实拍", "实拍质感", "写实摄影", "真人摄影", "电影质感写实光影", "east_asian_original", "素人面孔"),
    "stylized_25d": ("2.5D", "半厚涂", "厚涂插画", "stylized_25d"),
}

# Q5: 不可逆物理道具状态转移表（一旦达到右侧终态，同场后续镜头禁止回退到左侧初态）
_IRREVERSIBLE_REGRESSIONS = (
    ({"vanished", "disappeared", "broken", "shattered", "destroyed", "shredded", "torn", "bent", "burned", "dead"},
     {"intact", "whole", "unbroken", "unopened", "alive", "complete"}),
)


_NEGATED_STYLE_RE = re.compile(
    r"(?:非|绝非|不要|禁止|不是)\s*(?:真人摄影|真人实拍|真人照片|写实摄影|实拍质感|二次元|赛璐璐|动画风格|2\.5D|半厚涂|厚涂插画|国漫\s*3D|3D\s*国漫)"
)


def _detect_style_buckets(text, explicit_style=""):
    buckets = set()
    st = str(explicit_style or "").strip()
    if st:
        if st in STYLE_BUCKETS:
            buckets.add(st)
        elif st == "east_asian_original":
            buckets.add("photoreal")
    s = _NEGATED_STYLE_RE.sub("", str(text or ""))
    for bname, kws in STYLE_BUCKETS.items():
        if any(kw in s for kw in kws):
            buckets.add(bname)
    return buckets


def _bigram_set(text):
    clean = re.sub(r"[\s，。！？；：、,.!?;:\-\(\)（）\"'“”]+", "", str(text or ""))
    if len(clean) < 2:
        return {clean} if clean else set()
    return {clean[i:i + 2] for i in range(len(clean) - 1)}


def _jaccard(a, b):
    sa, sb = _bigram_set(a), _bigram_set(b)
    if not sa or not sb:
        return 0.0
    return float(len(sa & sb)) / float(len(sa | sb))


def _is_valid_media_url(url):
    s = str(url or "").strip()
    if not s or "mock/" in s:
        return False
    return s.startswith(("/media/", "http://", "https://"))


def _match_char_name(name, pool):
    n = str(name or "").strip()
    if not n:
        return ""
    for p in pool:
        ps = str(p or "").strip()
        if not ps:
            continue
        if n == ps:
            return ps
        if "·" in ps and n == ps.split("·", 1)[0].strip():
            return ps
        if "·" in n and ps == n.split("·", 1)[0].strip():
            return ps
    for p in pool:
        ps = str(p or "").strip()
        if len(n) >= 2 and len(ps) >= 2 and (n in ps or ps in n):
            return ps
    return ""


def _has_placeholder(text):
    s = str(text or "")
    for tok in PLACEHOLDER_TOKENS:
        if tok in s:
            return tok
    m0 = _PLACEHOLDER_NUM_RE.search(s)
    if m0:
        return m0.group(0)
    m = _DIRTY_SERIALIZATION_RE.search(s)
    if m:
        return m.group(0)
    return ""


def _find_raw_ip_name(text):
    s = str(text or "")
    for k in sorted(safety_mod._KNOWN_IP_VISUAL_MAP.keys(), key=len, reverse=True):
        if k in s:
            return k
    return ""


# O6 单一阈值事实来源（SSOT）：供 preflight_qc (Q8–Q10) 与 release_gate (R1/R4) 共用，保证单调性
PACING_GATE_THRESHOLDS: Dict[str, Any] = {
    "min_dialogue_ratio": 0.50,
    "max_opening_mute_sec": 4.5,
    "max_opening_mute_fast_hook_sec": 3.5,
    "max_avg_dialogue_shot_sec": 4.3,
    "max_chars_per_sec_blocker": 6.2,
    "max_chars_per_sec_warn": 5.2,
    "max_static_streak_warn": 3,
    "max_static_streak_blocker": 4,
    "min_shots_for_episode_block": 4,
}


def run_preflight_qc(
    project_meta: Optional[Dict[str, Any]] = None,
    characters: Optional[List[Dict[str, Any]]] = None,
    script_meta: Optional[Dict[str, Any]] = None,
    shots: Optional[List[Dict[str, Any]]] = None,
    real_mode: bool = False,
    action: str = "image",
) -> Dict[str, Any]:
    """执行 Q1–Q6 程序化连续性与成本止血预检。

    返回:
        {
          "ok": bool,                  # blockers 为空即 True
          "blockers": [dict, ...],     # 硬阻断项（付费调用前必须 0 条）
          "warnings": [dict, ...],     # 提示项（不硬阻断但展示给导演）
          "checks": [dict, ...],       # Q1..Q6 逐项红绿灯摘要
          "checked_shots": int,
        }
    """
    pm = project_meta or {}
    vc = pm.get("visual_constitution") or {}
    style_lock = str(vc.get("style_key") or pm.get("style_lock") or "").strip()
    anti_celeb = bool(vc.get("anti_celebrity", True))
    chars = list(characters or [])
    smeta = script_meta or {}
    shot_list = list(shots or [])

    blockers: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    rule_hits = {k: 0 for k in ("Q1", "Q2", "Q3", "Q4", "Q5", "Q6", "Q7", "Q8", "Q9", "Q10")}

    def _block(rule, code, scope, detail, fix_hint, shot_no=None, shot_id=None, field=""):
        rule_hits[rule] += 1
        item = {
            "rule": rule, "code": code, "scope": scope,
            "detail": detail, "fix_hint": fix_hint,
        }
        if shot_no is not None:
            item["shot_no"] = shot_no
        if shot_id is not None:
            item["shot_id"] = shot_id
        if field:
            item["field"] = field
        blockers.append(item)

    def _warn(rule, code, scope, detail, fix_hint="", shot_no=None):
        item = {"rule": rule, "code": code, "scope": scope, "detail": detail, "fix_hint": fix_hint}
        if shot_no is not None:
            item["shot_no"] = shot_no
        warnings.append(item)

    char_by_name = {}
    real_char_names = []
    for c in chars:
        cn = str(c.get("name") or "").strip()
        if not cn:
            continue
        char_by_name[cn] = c
        if cn not in ("主角", "配角"):
            real_char_names.append(cn)

    # ---------- Q1: 角色圣经与分镜提示词占位词 / 脏序列化检查 ----------
    for c in chars:
        cn = str(c.get("name") or "").strip()
        bib = c.get("bible") or (c.get("source_meta") or {}).get("bible") or {}
        vis = bib.get("visual") or {}
        for fld in ("appearance", "costume"):
            val = str(vis.get(fld) or "")
            bad = _has_placeholder(val)
            if bad:
                _block("Q1", "Q1_CHAR_PLACEHOLDER", "character",
                       "角色「%s」视觉圣经 %s 含模板占位词「%s」" % (cn, fld, bad),
                       "请在「角色与场景锚点」用具体外貌/服装描述替换占位词",
                       field=fld)

    # ---------- Q2: 全剧画风母锁检查 ----------
    if not style_lock:
        if real_mode:
            _block("Q2", "Q2_MISSING_STYLE_LOCK", "project",
                   "项目未锁定全剧唯一画风母锁（visual_constitution.style_key）",
                   "请在立项或「角色与场景锚点」中锁定一套全剧画风预设（推荐 guoman_3d）")
        else:
            _warn("Q2", "Q2_STYLE_LOCK_UNSET", "project",
                  "项目尚未锁定全剧画风母锁，正式付费生成前必须锁定",
                  "设置 visual_constitution.style_key")

    lock_bucket = _detect_style_buckets("", explicit_style=style_lock) if style_lock else set()
    episode_buckets = set()
    bucket_to_shots: Dict[str, List[int]] = {}

    # ---------- Q5 (剧本层): real_mode 下严禁把 Mock 骨架送去付费 ----------
    if real_mode and smeta:
        is_real_script = bool(smeta.get("real_llm") or smeta.get("human_edited"))
        if not is_real_script:
            _block("Q5", "Q5_MOCK_SCRIPT_GUARD", "script",
                   "当前分集仍是占位骨架剧本（非真实 AI 精写或人工定稿），禁止消耗真实付费生图/视频额度",
                   "请先在「剧本与记忆」点击「AI 生成本集短剧剧本」后再渲染画面")

    if real_mode and not shot_list:
        _block("Q5", "Q5_EMPTY_SHOTS", "script",
               "当前分集没有任何分镜，无法进入付费渲染",
               "请先运行 AI 导演拆解连续分镜")
    prev_shot_no = 0
    prev_scene_no = 0
    scene_loc_map: Dict[int, str] = {}
    scene_dn_map: Dict[int, str] = {}
    scene_prev_prompt: Dict[int, Tuple[int, str, str, str, Tuple[str, ...]]] = {}
    scene_props_history: Dict[int, Dict[str, Any]] = {}
    # O6 Q8–Q10 跨场状态机与节拍追踪器
    episode_props_history: Dict[str, Any] = {}
    ssg_seed = ((pm.get("rolling_memory") or {}).get("story_state_graph") or {})
    if isinstance(ssg_seed, dict):
        for _pk, _pv in (ssg_seed.get("prop_states") or {}).items():
            _pkn = str(_pk or "").strip().lower()
            _pvs = str((_pv.get("state") if isinstance(_pv, dict) else _pv) or "").strip().lower()
            if _pkn and _pvs:
                episode_props_history.setdefault(_pkn, set()).add(_pvs)
    scene_costume_map: Dict[int, Dict[str, str]] = {}
    scene_char_side: Dict[int, Dict[str, Tuple[str, int]]] = {}
    static_streak = 0
    static_streak_sig: Tuple[str, str] = ("", "")
    static_streak_shots: List[int] = []
    total_dur_q8 = 0.0
    dlg_dur_q8 = 0.0
    dlg_shots_q8 = 0
    dlg_durs_q8: List[float] = []
    opening_mute_q8 = 0.0
    seen_dlg_q8 = False
    is_silent_art = bool(pm.get("silent_art") or smeta.get("silent_art"))
    narrative_pacing = str(pm.get("narrative_pacing") or smeta.get("narrative_pacing") or "").strip().lower()
    enough_for_ep_block = bool(real_mode and len(shot_list) >= int(PACING_GATE_THRESHOLDS["min_shots_for_episode_block"]))

    for sh in shot_list:
        sno = int(sh.get("shot_no") or 0)
        scno = int(sh.get("scene_no") or 0)
        sid = sh.get("id")
        prompt = str(sh.get("prompt") or "").strip()
        dialogue = str(sh.get("dialogue") or "").strip()
        cont = sh.get("continuity") or {}
        sh_chars = [str(x).strip() for x in (sh.get("characters") or []) if str(x).strip()]

        # Q1: 提示词占位词与序列化泄漏
        bad = _has_placeholder(prompt)
        if bad:
            _block("Q1", "Q1_SHOT_PLACEHOLDER", "shot",
                   "镜 #%d 提示词含脏数据/占位词「%s」" % (sno, bad),
                   "请重新运行 AI 导演连续分镜或手动清理该镜提示词",
                   shot_no=sno, shot_id=sid, field="prompt")
        elif len(prompt) < 15:
            _block("Q1", "Q1_PROMPT_TOO_SHORT", "shot",
                   "镜 #%d 提示词过短（%d 字），画面描述不足" % (sno, len(prompt)),
                   "补全具体的场景、角色动作与构图描述（≥15 字）",
                   shot_no=sno, shot_id=sid, field="prompt")

        # Q2: 单镜画风桶收集与一致性校验
        sh_style = str(cont.get("safe_style") or "").strip()
        bks = _detect_style_buckets(prompt, explicit_style=sh_style)
        for bk in bks:
            episode_buckets.add(bk)
            bucket_to_shots.setdefault(bk, []).append(sno)
        if lock_bucket and bks and not (bks <= lock_bucket):
            conflict_bks = sorted(bks - lock_bucket)
            _block("Q2", "Q2_STYLE_DRIFT", "shot",
                   "镜 #%d 画风(%s)偏离全剧唯一画风锁(%s)" % (sno, ",".join(conflict_bks), style_lock),
                   "严禁单镜跨画风混剪；请统一按全剧画风锁重生成该镜",
                   shot_no=sno, shot_id=sid, field="safe_style")

        # Q3: 角色闭环、定妆前置与说话人校验
        if real_char_names:
            for cn in sh_chars:
                if cn in ("主角", "配角"):
                    _block("Q3", "Q3_GENERIC_CHAR", "shot",
                           "镜 #%d 仍使用泛称角色「%s」" % (sno, cn),
                           "请绑定具体角色名",
                           shot_no=sno, shot_id=sid, field="characters")

        speaker = str(cont.get("speaker") or "").strip()
        voice_over = bool(cont.get("voice_over"))
        # V4.0 显式 L-Cut 听者反应镜白名单：仅当同时显式标记 is_lcut_reaction=True 且 mouth_closed_listener=True 时允许画外说话人声带延续
        is_explicit_lcut = bool(cont.get("is_lcut_reaction")) and bool(cont.get("mouth_closed_listener"))
        if dialogue:
            if not voice_over and not is_explicit_lcut and not speaker and not sh_chars:
                _block("Q3", "Q3_SPEAKER_MISSING", "shot",
                       "镜 #%d 有台词但既无 speaker 也无出场角色，无法对齐配音与画面" % sno,
                       "请指定本镜说话人并加入出场角色",
                       shot_no=sno, shot_id=sid, field="speaker")
            if speaker and not voice_over and not is_explicit_lcut and sh_chars and not _match_char_name(speaker, sh_chars):
                _block("Q3", "Q3_SPEAKER_MISMATCH", "shot",
                       "镜 #%d 说话人「%s」不在本镜出场角色 %s 中（音画错位）" % (sno, speaker, sh_chars),
                       "将说话人加入本镜出场角色或标记 voice_over=true / 显式 L-Cut 反应镜",
                       shot_no=sno, shot_id=sid, field="speaker")
            eff_sp = speaker or (sh_chars[0] if sh_chars else "")
            if action == "voice" and eff_sp:
                matched_c = _match_char_name(eff_sp, list(char_by_name.keys()))
                cobj = char_by_name.get(matched_c) if matched_c else None
                vk = str((cobj or {}).get("voice_key") or "").strip()
                if real_mode and (not vk or vk == "v1"):
                    _block("Q3", "Q3_INVALID_VOICE", "shot",
                           "镜 #%d 说话人「%s」未绑定有效真实音色（当前=%r）" % (sno, eff_sp, vk),
                           "请在角色定妆中为该角色分配独立音色",
                           shot_no=sno, shot_id=sid, field="voice_key")

        if real_mode and action in ("image", "video"):
            for cn in sh_chars:
                matched_c = _match_char_name(cn, list(char_by_name.keys()))
                cobj = char_by_name.get(matched_c) if matched_c else None
                if cobj is None and real_char_names and cn not in ("主角", "配角"):
                    _block("Q3", "Q3_CHAR_UNREGISTERED", "shot",
                           "镜 #%d 出场角色「%s」未登记在角色圣经中，无定妆照与音色锁定" % (sno, cn),
                           "请在角色圣经补录该角色或修正角色名拼写",
                           shot_no=sno, shot_id=sid, field="characters")
                    continue
                purl = (cobj or {}).get("portrait_url") or ((cobj or {}).get("source_meta") or {}).get("portrait_url")
                if cobj and not _is_valid_media_url(purl):
                    _block("Q3", "Q3_CHAR_UNLOCKED", "shot",
                           "镜 #%d 出场角色「%s」尚未生成真实定妆照，禁止盲抽生图" % (sno, cn),
                           "请先在「角色与场景锚点」为该角色生成定妆基准图",
                           shot_no=sno, shot_id=sid, field="characters")

        if real_mode and action == "video":
            if not _is_valid_media_url(sh.get("image_key")):
                _block("Q3", "Q3_MISSING_KEYFRAME", "shot",
                       "镜 #%d 尚未生成真实关键帧，禁止直接提交高价图生视频" % sno,
                       "请先生成并确认本镜关键帧",
                       shot_no=sno, shot_id=sid, field="image_key")

        # Q4: 场景与时空锚点检查
        loc = str(cont.get("location") or "").strip()
        dn = str(cont.get("day_night") or "").strip()
        if loc == "SLUG":
            _block("Q4", "Q4_SLUG_PLACEHOLDER", "shot",
                   "镜 #%d 场景地点为非法占位符 SLUG" % sno,
                   "补全本场真实拍摄地点名称",
                   shot_no=sno, shot_id=sid, field="location")
        if scno > 0:
            if loc:
                if scno in scene_loc_map and scene_loc_map[scno] != loc:
                    _block("Q4", "Q4_SCENE_LOCATION_DRIFT", "shot",
                           "场 %d 内镜 #%d 地点「%s」与同场前镜「%s」不一致" % (scno, sno, loc, scene_loc_map[scno]),
                           "同一场次所有镜头必须锁定同一场景地点",
                           shot_no=sno, shot_id=sid, field="location")
                scene_loc_map.setdefault(scno, loc)
            if dn:
                if scno in scene_dn_map and scene_dn_map[scno] != dn:
                    _block("Q4", "Q4_SCENE_TIME_DRIFT", "shot",
                           "场 %d 内镜 #%d 昼夜时段「%s」与同场前镜「%s」跳变" % (scno, sno, dn, scene_dn_map[scno]),
                           "同一场次所有镜头必须保持同一昼夜时段",
                           shot_no=sno, shot_id=sid, field="day_night")
                scene_dn_map.setdefault(scno, dn)

        # Q5: 镜序、场序、重复与物理状态机检查
        if sno <= prev_shot_no:
            _block("Q5", "Q5_SHOT_ORDER", "shot",
                   "镜号序列异常：镜 #%d 出现在镜 #%d 之后（非严格递增）" % (sno, prev_shot_no),
                   "重新整理分镜序号为 1..N",
                   shot_no=sno, shot_id=sid, field="shot_no")
        prev_shot_no = sno

        if scno < prev_scene_no:
            _block("Q5", "Q5_SCENE_ORDER", "shot",
                   "场序倒退：镜 #%d 所属场 %d 小于前镜场 %d" % (sno, scno, prev_scene_no),
                   "按场次顺序排列分镜",
                   shot_no=sno, shot_id=sid, field="scene_no")
        prev_scene_no = scno

        sig_chars = tuple(sorted(sh_chars))
        if scno in scene_prev_prompt:
            p_no, p_prompt, p_size, p_move, p_chars = scene_prev_prompt[scno]
            if (p_size == str(sh.get("size") or "") and p_move == str(sh.get("move") or "")
                    and p_chars == sig_chars and _jaccard(p_prompt, prompt) >= 0.90):
                _block("Q5", "Q5_DUPLICATE_SHOT", "shot",
                       "镜 #%d 与同场前一镜 #%d 高度重复（相似度 ≥ 90%%），拦截以防重复扣费" % (sno, p_no),
                       "差异化两镜景别/动作或合并重复镜头",
                       shot_no=sno, shot_id=sid, field="prompt")
        scene_prev_prompt[scno] = (sno, prompt, str(sh.get("size") or ""), str(sh.get("move") or ""), sig_chars)

        props = cont.get("props_state")
        if isinstance(props, dict) and scno > 0:
            hist = scene_props_history.setdefault(scno, {})
            for pk, pv in props.items():
                pk_norm = str(pk or "").strip().lower()
                pvs = str(pv or "").strip().lower()
                seen_vals = hist.setdefault(pk_norm, set())
                if pvs and seen_vals:
                    for terminal_set, initial_set in _IRREVERSIBLE_REGRESSIONS:
                        hit_term = next((ov for ov in seen_vals if ov in terminal_set), None)
                        if hit_term and pvs in initial_set:
                            _block("Q5", "Q5_TIMELINE_REGRESSION", "shot",
                                   "场 %d 镜 #%d 道具「%s」状态时间倒序：前镜已为 %s，本镜回退为 %s" % (scno, sno, pk, hit_term, pvs),
                                   "按真实物理时间轴修正分镜先后顺序",
                                   shot_no=sno, shot_id=sid, field="props_state")
                if pvs:
                    seen_vals.add(pvs)

        # Q6: 视觉提示词高危 IP 人名未脱敏前置拦截（视频模式同时扫描 video_prompt）
        if anti_celeb and action in ("image", "video"):
            raw_ip = _find_raw_ip_name(prompt) or (_find_raw_ip_name(cont.get("video_prompt") or "") if action == "video" else None)
            if raw_ip:
                _block("Q6", "Q6_RAW_IP_NAME", "shot",
                       "镜 #%d 视觉提示词含高危经典 IP 人名「%s」，生图/视频极易触发 FaceDetectionSuspect" % (sno, raw_ip),
                       "请用外貌特征描述替换 IP 专名（台词可保留原名）",
                       shot_no=sno, shot_id=sid, field="prompt")

        # Q7: 音画表演合一门禁（阻断书稿朗诵腔对白；预警无说话表演指令的孤立视频）
        if dialogue:
            br_reason = acting_mod.detect_book_reading_dialogue(dialogue)
            if br_reason:
                _block("Q7", "Q7_BOOK_READING_DIALOGUE", "shot",
                       "镜 #%d 台词存在书稿朗诵腔风险：%s" % (sno, br_reason),
                       "将台词改写为 6–20 字角色当面交锋短打，并补全 vocal_delivery 与 physical_beat",
                       shot_no=sno, shot_id=sid, field="dialogue")
            if action == "video" and not cont.get("video_prompt") and not cont.get("physical_beat") and not cont.get("audio_driven"):
                _warn("Q7", "Q7_MISSING_ACTING_CUE", "shot",
                      "镜 #%d 有台词但尚未编译说话表演视频指令或音频驱动，易出现人物闭嘴发呆" % sno,
                      "在生视频前启用 Audio-First 音频驱动或重新执行 AI 导演连续分镜", shot_no=sno)

        # ---------- O6 Q8: 单镜台词可说性（字数/秒）与集级节奏统计 ----------
        overrides = set(str(x).strip().upper() for x in (cont.get("director_override_rules") or []) if str(x).strip())
        dur_s = float(sh.get("duration") or cont.get("duration") or 0.0)
        if dur_s > 0.05:
            total_dur_q8 += dur_s
            if dialogue:
                dlg_shots_q8 += 1
                dlg_dur_q8 += dur_s
                dlg_durs_q8.append(dur_s)
                seen_dlg_q8 = True
            elif not seen_dlg_q8:
                opening_mute_q8 += dur_s
        if dialogue and dur_s > 0.2:
            clean_dlg_q8 = re.sub(r"[\s，。！？；：、,.!?;:…—\"'“”]+", "", dialogue)
            cps = len(clean_dlg_q8) / float(dur_s)
            if len(clean_dlg_q8) >= 8 and cps > float(PACING_GATE_THRESHOLDS["max_chars_per_sec_blocker"]) and "Q8" not in overrides:
                _block("Q8", "Q8_UNSPEAKABLE_RATE", "shot",
                       "镜 #%d 台词语速物理不可演（%d 字 / %.1fs = %.1f 字/秒 > %.1f 字/秒上限），必致配音超速或截尾" % (
                           sno, len(clean_dlg_q8), dur_s, cps, float(PACING_GATE_THRESHOLDS["max_chars_per_sec_blocker"])),
                       "将台词拆为两镜或压缩至 %d 字以内（或延长镜长）" % max(6, int(dur_s * 4.5)),
                       shot_no=sno, shot_id=sid, field="dialogue")
            elif len(clean_dlg_q8) >= 8 and cps > float(PACING_GATE_THRESHOLDS["max_chars_per_sec_warn"]) and "Q8" not in overrides:
                _warn("Q8", "Q8_FAST_SPEECH_RATE", "shot",
                      "镜 #%d 台词语速偏快（%d 字 / %.1fs = %.1f 字/秒），建议精简至 4.5 字/秒以内" % (sno, len(clean_dlg_q8), dur_s, cps),
                      "精简口语短打或适当增加镜长", shot_no=sno)

        # ---------- O6 Q9: 180° 轴线跳变与连续静态站桩大头照检查 ----------
        sh_size_u = str(sh.get("size") or "").strip().upper()
        sh_move_s = str(sh.get("move") or "固定").strip()
        is_neutral_bridge = sh_size_u in ("WS", "LS", "ECU") or bool(cont.get("is_cutaway"))
        if scno > 0:
            side_map = scene_char_side.setdefault(scno, {})
            if is_neutral_bridge:
                side_map.clear()
            else:
                cur_side = str(cont.get("screen_side") or "").strip().lower()
                cur_subj = str(cont.get("speaker") or (sh_chars[0] if sh_chars else "")).strip()
                if cur_subj and cur_side in ("left", "right"):
                    prev_rec = side_map.get(cur_subj)
                    if prev_rec is not None and prev_rec[0] != cur_side and "Q9" not in overrides:
                        _block("Q9", "Q9_AXIS_180_FLIP", "shot",
                               "场 %d 镜 #%d 角色「%s」画内站位由 %s 突变为 %s（无中性过渡镜，180° 越轴跳切）" % (
                                   scno, sno, cur_subj, prev_rec[0], cur_side),
                               "保持同场角色 screen_side 站位一致，或在变位前插入全景/空镜/过轴中性过渡镜",
                               shot_no=sno, shot_id=sid, field="screen_side")
                    side_map[cur_subj] = (cur_side, sno)

        if dialogue and sh_size_u in ("MCU", "MS", "CU") and sh_move_s == "固定":
            cur_sig = (sh_size_u, sh_move_s)
            if cur_sig == static_streak_sig:
                static_streak += 1
                static_streak_shots.append(sno)
            else:
                static_streak = 1
                static_streak_sig = cur_sig
                static_streak_shots = [sno]
            if static_streak >= int(PACING_GATE_THRESHOLDS["max_static_streak_blocker"]) and enough_for_ep_block and "Q9" not in overrides:
                _block("Q9", "Q9_STATIC_PPT_STREAK", "shot",
                       "连续 %d 镜（镜 %s）均为相同景别 %s + 固定机位站桩对口型，呈现静态 PPT 观感" % (
                           static_streak, ",".join(str(x) for x in static_streak_shots[-4:]), sh_size_u),
                       "在连镜中插入过肩反打、特写切镜、手部/道具细节插入镜或微推运镜",
                       shot_no=sno, shot_id=sid, field="size")
            elif static_streak == int(PACING_GATE_THRESHOLDS["max_static_streak_warn"]) and "Q9" not in overrides:
                _warn("Q9", "Q9_MONOTONOUS_TALKING_HEADS", "shot",
                      "连续 3 镜（镜 %s）均为 %s + 固定机位对白，建议切换景别或插反应镜打破单调" % (
                          ",".join(str(x) for x in static_streak_shots[-3:]), sh_size_u),
                      "插入 OTS / 听者反应镜 / 道具特写", shot_no=sno)
        else:
            static_streak = 0
            static_streak_sig = ("", "")
            static_streak_shots = []

        # ---------- O6 Q10: 跨场/跨集不可逆道具状态回退 + 同场服装状态漂移 ----------
        if isinstance(props, dict) and not bool(cont.get("is_flashback")):
            for pk, pv in props.items():
                pk_norm = str(pk or "").strip().lower()
                pvs = str(pv or "").strip().lower()
                seen_ep = episode_props_history.setdefault(pk_norm, set())
                seen_sc = scene_props_history.get(scno, {}).get(pk_norm, set()) if scno > 0 else set()
                if pvs and seen_ep and "Q10" not in overrides:
                    for terminal_set, initial_set in _IRREVERSIBLE_REGRESSIONS:
                        hit_term = next((ov for ov in seen_ep if ov in terminal_set), None)
                        # 同场内已由 Q5 拦截；此处专抓跨场/跨集回退，避免重复报双条
                        hit_same_scene = any(ov in terminal_set for ov in seen_sc)
                        if hit_term and (not hit_same_scene) and pvs in initial_set:
                            _block("Q10", "Q10_CROSS_SCENE_PROP_REGRESSION", "shot",
                                   "镜 #%d（场 %d）道具「%s」跨场/跨集状态倒退：前序状态已为 %s，本镜非闪回却恢复为 %s" % (
                                       sno, scno, pk, hit_term, pvs),
                                   "保持不可逆道具战损/损毁状态连贯，或显式标记 is_flashback=true",
                                   shot_no=sno, shot_id=sid, field="props_state")
                if pvs:
                    seen_ep.add(pvs)

        costume_id = str(cont.get("costume_state_id") or "").strip()
        if costume_id and scno > 0 and not bool(cont.get("costume_change_event")) and "Q10" not in overrides:
            sc_cm = scene_costume_map.setdefault(scno, {})
            subj_c = str(cont.get("speaker") or (sh_chars[0] if sh_chars else "")).strip()
            if subj_c:
                if subj_c in sc_cm and sc_cm[subj_c] != costume_id:
                    _block("Q10", "Q10_COSTUME_DRIFT_IN_SCENE", "shot",
                           "场 %d 镜 #%d 角色「%s」服装槽位从 %s 突变为 %s（无换装事件标记）" % (
                               scno, sno, subj_c, sc_cm[subj_c], costume_id),
                           "统一同场角色服装槽位，或显式标注 costume_change_event=true",
                           shot_no=sno, shot_id=sid, field="costume_state_id")
                sc_cm.setdefault(subj_c, costume_id)

    # Q7 集级音色碰撞预警（>=3 名不同角色撞用同一音色）
    voice_to_chars: Dict[str, List[str]] = {}
    for cname, cinfo in char_by_name.items():
        vk = str((cinfo or {}).get("voice_key") or "").strip()
        if vk:
            voice_to_chars.setdefault(vk, []).append(cname)
    for vk, cnames in voice_to_chars.items():
        if len(cnames) >= 3:
            _warn("Q7", "Q7_VOICE_COLLISION", "episode",
                  "音色 %s 被 %d 名角色共用（%s），易造成观众串台与念书稿感；建议调用一键差异化分配音色" % (vk, len(cnames), "、".join(cnames[:5])))

    # Q2 集级跨画风混剪拦截（即使未配 style_lock，只要同集出现 >=2 个互斥桶即硬阻断）
    if len(episode_buckets) >= 2:
        desc = " vs ".join("%s(镜%s)" % (k, ",".join(str(x) for x in bucket_to_shots.get(k, [])[:5]))
                           for k in sorted(episode_buckets))
        _block("Q2", "Q2_MIXED_STYLES_IN_EPISODE", "episode",
               "同集混入 %d 种互斥画风（%s），合成后将出现严重画风撕裂" % (len(episode_buckets), desc),
               "全集必须统一为同一画风锁后重生成冲突镜头")

    # ---------- O6 Q8/Q10 集级节奏密度、开场静音、慢开场与平收左移拦截 ----------
    if shot_list and not is_silent_art:
        if dlg_shots_q8 > 0 and total_dur_q8 > 0.1:
            dlg_ratio_q8 = dlg_dur_q8 / total_dur_q8
            if dlg_ratio_q8 < float(PACING_GATE_THRESHOLDS["min_dialogue_ratio"]):
                msg_r = "哑剧灌水拦截：有对白时长仅占 %.1f%%（%d/%d 镜），低于红线 %.0f%%（付费前左移拦截 R1）" % (
                    dlg_ratio_q8 * 100.0, dlg_shots_q8, len(shot_list),
                    float(PACING_GATE_THRESHOLDS["min_dialogue_ratio"]) * 100.0,
                )
                if enough_for_ep_block:
                    _block("Q8", "Q8_LOW_DIALOGUE_DENSITY", "episode", msg_r,
                           "精简冗余空镜并补齐对手戏短打对白，使有台词时长占比 ≥ 50%")
                else:
                    _warn("Q8", "Q8_LOW_DIALOGUE_DENSITY", "episode", msg_r,
                          "建议提高对白镜头密度至 ≥ 50%")
            open_lim = float(
                PACING_GATE_THRESHOLDS["max_opening_mute_fast_hook_sec"]
                if narrative_pacing == "fast_hook"
                else PACING_GATE_THRESHOLDS["max_opening_mute_sec"]
            )
            if opening_mute_q8 > open_lim:
                msg_o = "开场静音过长（%.1fs > %.1fs），违背黄金 3 秒钩子律（付费前左移拦截 R1）" % (opening_mute_q8, open_lim)
                if enough_for_ep_block:
                    _block("Q8", "Q8_OPENING_MUTE_TOO_LONG", "episode", msg_o,
                           "把首句冲突台词提前至前 3 秒内，压缩开场纯空镜时长")
                else:
                    _warn("Q8", "Q8_OPENING_MUTE_TOO_LONG", "episode", msg_o,
                          "建议将首句对白提前至前 3 秒内")
            avg_dlg_q8 = sum(dlg_durs_q8) / float(len(dlg_durs_q8))
            if avg_dlg_q8 > float(PACING_GATE_THRESHOLDS["max_avg_dialogue_shot_sec"]):
                _warn("Q8", "Q8_AVG_DIALOGUE_TOO_SLOW", "episode",
                      "对白镜平均时长偏长（%.2fs > %.1fs，对齐 R4），易导致节奏拖沓" % (
                          avg_dlg_q8, float(PACING_GATE_THRESHOLDS["max_avg_dialogue_shot_sec"])),
                      "拆短长对白镜，控制在 2.4–3.8s/镜")

        # Q10 慢热开场与平淡收尾黑名单检测（共用 dialect / retention 词表）
        from film.script import retention as _ret_q10
        from film.suppliers import dialect as _dia_q10
        first_sh = shot_list[0]
        first_txt = "%s %s" % (str(first_sh.get("prompt") or ""), str(first_sh.get("dialogue") or ""))
        first_ov = set(str(x).strip().upper() for x in ((first_sh.get("continuity") or {}).get("director_override_rules") or []))
        hit_slow = next((w for w in _dia_q10.SLOW_OPENING_SLOP if w in first_txt), None)
        if hit_slow and "Q10" not in first_ov:
            msg_s = "开篇首镜命中慢热套话「%s」，违背黄金 3 秒强钩子原则" % hit_slow
            if enough_for_ep_block:
                _block("Q10", "Q10_SLOW_OPENING_CLICHE", "shot", msg_s,
                       "删除铺垫独白/缓慢日出开场，首镜直接切入冲突或悬念瞬间",
                       shot_no=int(first_sh.get("shot_no") or 1), shot_id=first_sh.get("id"))
            else:
                _warn("Q10", "Q10_SLOW_OPENING_CLICHE", "shot", msg_s, shot_no=int(first_sh.get("shot_no") or 1))

        last_sh = shot_list[-1]
        last_txt = "%s %s" % (str(last_sh.get("prompt") or ""), str(last_sh.get("dialogue") or ""))
        last_ov = set(str(x).strip().upper() for x in ((last_sh.get("continuity") or {}).get("director_override_rules") or []))
        hit_flat = next((w for w in _ret_q10._FLAT_ENDING_BLACKLIST if w in last_txt), None)
        if hit_flat and "Q10" not in last_ov:
            msg_f = "集尾终镜命中平淡收尾黑名单「%s」，缺失断章钩子将严重拉低下一集完播" % hit_flat
            if enough_for_ep_block:
                _block("Q10", "Q10_FLAT_ENDING_CLICHE", "shot", msg_f,
                       "改写集尾为反转/质问/危机打断/身份炸弹等悬念卡点",
                       shot_no=int(last_sh.get("shot_no") or len(shot_list)), shot_id=last_sh.get("id"))
            else:
                _warn("Q10", "Q10_FLAT_ENDING_CLICHE", "shot", msg_f, shot_no=int(last_sh.get("shot_no") or len(shot_list)))

    checks = [
        {"rule": "Q1", "name": "占位词与脏数据", "pass": rule_hits["Q1"] == 0, "issues": rule_hits["Q1"]},
        {"rule": "Q2", "name": "全剧唯一画风锁", "pass": rule_hits["Q2"] == 0, "issues": rule_hits["Q2"]},
        {"rule": "Q3", "name": "角色定妆与音画闭环", "pass": rule_hits["Q3"] == 0, "issues": rule_hits["Q3"]},
        {"rule": "Q4", "name": "场景与时空锚点", "pass": rule_hits["Q4"] == 0, "issues": rule_hits["Q4"]},
        {"rule": "Q5", "name": "时序状态机与防重复", "pass": rule_hits["Q5"] == 0, "issues": rule_hits["Q5"]},
        {"rule": "Q6", "name": "肖像风控前置脱敏", "pass": rule_hits["Q6"] == 0, "issues": rule_hits["Q6"]},
        {"rule": "Q7", "name": "音画表演合一", "pass": rule_hits["Q7"] == 0, "issues": rule_hits["Q7"]},
        {"rule": "Q8", "name": "台词可说性与节奏密度", "pass": rule_hits["Q8"] == 0, "issues": rule_hits["Q8"]},
        {"rule": "Q9", "name": "180°轴线与防静态站桩", "pass": rule_hits["Q9"] == 0, "issues": rule_hits["Q9"]},
        {"rule": "Q10", "name": "钩子断章与跨场服化道连续性", "pass": rule_hits["Q10"] == 0, "issues": rule_hits["Q10"]},
    ]
    return {
        "ok": len(blockers) == 0,
        "blockers": blockers,
        "warnings": warnings,
        "checks": checks,
        "checked_shots": len(shot_list),
        "style_lock": style_lock,
        "detected_style_buckets": sorted(episode_buckets),
    }
