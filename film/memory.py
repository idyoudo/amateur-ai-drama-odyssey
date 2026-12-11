"""长篇连贯性：四层记忆（C1）+ 因果链变更记录（C2）。

来源：huohuo-drama 的四层连贯性记忆（全局快照 / 上一章结尾 / 更早章节摘要 / 关键词账本，各设硬上限）
与因果链 Change Record（每场记录 触发→过程→结果）。纯确定性实现，不依赖付费 LLM。

用途：跨集生成时把「当前状态」注入提示词，保证 6 集 × 30 分钟长篇的人物/设定/伏笔不跑偏。
"""
# 四层各自的硬上限（控制提示词长度，防止上下文膨胀）
LAYER_LIMITS = {
    "global_snapshot": 1,      # 全局状态快照：只保留最新一份
    "prev_tail": 1,            # 上一集结尾：只保留一份
    "earlier_digest": 5,       # 更早章节摘要：最多 5 条
    "keyword_ledger": 40,      # 关键词检索账本：最多 40 条
}

CHANGE_FIELDS = ("trigger", "process", "result")   # 因果链三段


class MemoryError(Exception):
    """记忆层非法（fail-closed）。"""


def make_memory():
    return {"global_snapshot": {}, "prev_tail": "", "earlier_digest": [], "keyword_ledger": []}


def update_memory(mem, episode, outline=None, change_records=None, keywords=None):
    """按一集内容更新四层记忆（就地，各自截断到硬上限）。返回新记忆。"""
    import copy as _copy
    m = _copy.deepcopy(mem)
    # 全局快照：最新一集的状态
    if outline is not None:
        m["global_snapshot"] = {"episode": episode,
                                "scenes": len(outline.get("scenes", [])),
                                "form": outline.get("form"),
                                "last_event": (outline["scenes"][-1]["event"] if outline.get("scenes") else "")}
    # 上一集结尾 ← 把原 prev_tail 挤入更早摘要
    if m.get("prev_tail") and m["global_snapshot"].get("episode", 0) > 1:
        m["earlier_digest"].append(m["prev_tail"])
        m["earlier_digest"] = m["earlier_digest"][-LAYER_LIMITS["earlier_digest"]:]
    if outline and outline.get("scenes"):
        m["prev_tail"] = "第%d集结尾：%s" % (episode, outline["scenes"][-1]["event"])
    # 关键词账本
    for kw in (keywords or []):
        if kw not in m["keyword_ledger"]:
            m["keyword_ledger"].append(kw)
    m["keyword_ledger"] = m["keyword_ledger"][-LAYER_LIMITS["keyword_ledger"]:]
    return m


def assemble_context(mem):
    """把四层记忆装配成可注入提示词的状态文本（受硬上限约束）。"""
    parts = []
    gs = mem.get("global_snapshot") or {}
    if gs:
        parts.append("【全局状态】第%s集约%s场，形态%s，最新事件：%s" % (
            gs.get("episode"), gs.get("scenes"), gs.get("form"), gs.get("last_event")))
    if mem.get("prev_tail"):
        parts.append("【上一集结尾】" + mem["prev_tail"])
    if mem.get("earlier_digest"):
        parts.append("【更早摘要】" + "；".join(mem["earlier_digest"]))
    if mem.get("keyword_ledger"):
        parts.append("【关键词账本】" + "、".join(mem["keyword_ledger"]))
    return "\n".join(parts)


def validate_memory(mem):
    """记忆层不变量（fail-closed）。返回违规列表，空 = 合规。"""
    v = []
    for layer, limit in LAYER_LIMITS.items():
        val = mem.get(layer)
        if val is None:
            v.append("缺记忆层 %s" % layer)
            continue
        n = 1 if isinstance(val, (dict, str)) else len(val)
        if n > limit:
            v.append("记忆层 %s 超上限：%d > %d" % (layer, n, limit))
    return v


def make_change_record(scene_no, trigger, process, result):
    """C2 因果链变更记录：每场「触发→过程→结果」。"""
    return {"scene_no": scene_no, "trigger": trigger, "process": process, "result": result}


def validate_change_record(rec):
    """因果链三段齐备（fail-closed）。返回违规列表，空 = 合规。"""
    v = []
    for f in CHANGE_FIELDS:
        if not rec.get(f):
            v.append("因果链缺 %s（场 %s）" % (f, rec.get("scene_no")))
    return v


def audit_change_records(records):
    """跨章审计：返回未闭合（结果为空）与断链（场号不连续）清单。支持多集（episode 递增时 scene_no 允许从 1 重置）。"""
    issues = []
    prev_scene = None
    prev_ep = None
    for r in records:
        ep = r.get("episode")
        sc = r.get("scene_no")
        if not r.get("result"):
            issues.append({"episode": ep, "scene_no": sc, "issue": "结果未闭合"})
        if prev_scene is not None:
            same_ep = (ep == prev_ep)
            if same_ep and sc not in (None, prev_scene + 1):
                issues.append({"episode": ep, "scene_no": sc, "issue": "场号断链（上一场 %s）" % prev_scene})
            elif not same_ep and ep is not None and prev_ep is not None and sc not in (None, 1):
                issues.append({"episode": ep, "scene_no": sc, "issue": "跨集场号未从1起始（第%s集场%s）" % (ep, sc)})
        prev_scene = sc if sc is not None else prev_scene
        prev_ep = ep if ep is not None else prev_ep
    return issues


# ---------------------------------------------------------------------------
# 500 集长篇工业化 O(1) 滚动记忆（Rolling Memory — 5 槽位硬上限）
# 确保第 1 集与第 500 集注入提示词的记忆长度保持 O(1) 恒定，不随集数线性膨胀。
# ---------------------------------------------------------------------------

ROLLING_LIMITS = {
    "world_bible_chars": 500,      # 槽1：世界观/主线圣经摘要（固定不膨胀）
    "arc_summary_chars": 450,      # 槽2：当前 10 集单元 Arc 摘要
    "prev_ep_tail_chars": 450,     # 槽3：上一集精确结尾悬念与情绪落点
    "entity_ledger_max": 16,       # 槽4：实体状态账本（核心主角 pin + LRU 淘汰）
    "open_foreshadowing_max": 10,  # 槽5：未回收伏笔账本（解决即出队，满槽 FIFO）
    "total_prompt_chars_max": 2400,
}


def _clip(text, limit):
    s = (text or "").strip()
    if len(s) <= limit:
        return s
    return s[: max(0, limit - 1)] + "…"


def init_rolling_memory(world_bible="", pinned_entities=None):
    """初始化 5 槽位 O(1) 滚动记忆。"""
    pinned = []
    for name in (pinned_entities or []):
        n = str(name).strip()
        if n and n not in pinned:
            pinned.append(n)
    return {
        "version": 2,
        "last_episode": 0,
        "current_arc": 1,
        "world_bible": _clip(world_bible, ROLLING_LIMITS["world_bible_chars"]),
        "arc_summary": "",
        "prev_ep_tail": "",
        "pinned_entities": pinned[:6],
        "entity_ledger": {n: {"status": "出场待定", "last_ep": 0} for n in pinned[:6]},
        "open_foreshadowing": [],
        "story_state_graph": {
            "entity_locations": {},
            "prop_states": {},
            "relations": [],
        },
    }


def advance_rolling_memory(
    mem,
    episode_no,
    ep_outline=None,
    arc_summary=None,
    entities_seen=None,
    new_hooks=None,
    resolved_hooks=None,
    prop_updates=None,
    costume_updates=None,
):
    """每完成一集推进一次滚动记忆，严格执行 5 槽位硬上限（O(1) 空间与提示词预算）。"""
    import copy as _copy

    m = _copy.deepcopy(mem) if isinstance(mem, dict) else init_rolling_memory()
    m.setdefault("version", 2)
    m.setdefault("pinned_entities", [])
    m.setdefault("entity_ledger", {})
    m.setdefault("open_foreshadowing", [])

    ep_no = max(1, int(episode_no or 1))
    arc_no = ((ep_no - 1) // 10) + 1
    m["last_episode"] = ep_no

    # 跨 Arc 时重置/刷新单元摘要，避免多 Arc 摘要无限累加
    if arc_summary is not None:
        m["arc_summary"] = _clip(arc_summary, ROLLING_LIMITS["arc_summary_chars"])
    elif arc_no != m.get("current_arc"):
        m["arc_summary"] = _clip("进入第 %d 单元（第 %d–%d 集）" % (arc_no, (arc_no - 1) * 10 + 1, arc_no * 10),
                                 ROLLING_LIMITS["arc_summary_chars"])
    m["current_arc"] = arc_no

    # 槽3：上一集精确结尾悬念（优先取 ending_cliffhanger，其次取最后一场 event）
    if isinstance(ep_outline, dict):
        cliff = (ep_outline.get("ending_cliffhanger") or "").strip()
        scenes = ep_outline.get("scenes") or []
        last_ev = (scenes[-1].get("event") if scenes and isinstance(scenes[-1], dict) else "") or ""
        tail_parts = []
        if last_ev:
            tail_parts.append(last_ev)
        if cliff and cliff not in last_ev:
            tail_parts.append("集尾卡点：" + cliff)
        if tail_parts:
            m["prev_ep_tail"] = _clip("第%d集收尾：%s" % (ep_no, "；".join(tail_parts)),
                                      ROLLING_LIMITS["prev_ep_tail_chars"])
        # 自动从最后一场提取未显式传入的钩子
        if not new_hooks and cliff:
            new_hooks = [cliff[:48]]
        # 自动提取本集出场实体（兼容 short_drama 的 dialogue_turns/characters/speaker 与旧版 dialogue 列表）
        if entities_seen is None and scenes:
            auto_ents = {}
            for sc in scenes:
                if not isinstance(sc, dict):
                    continue
                ev_brief = (sc.get("event") or "活跃")[:28]
                for turn in (sc.get("dialogue_turns") or []):
                    sp = (turn.get("speaker") if isinstance(turn, dict) else "") or ""
                    if sp and sp not in ("旁白", "画外音", "主角", "配角"):
                        auto_ents[sp] = ev_brief
                for line in (sc.get("dialogue") or []):
                    sp = (line.get("speaker") if isinstance(line, dict) else "") or ""
                    if sp and sp not in ("旁白", "画外音", "主角", "配角"):
                        auto_ents[sp] = ev_brief
                for cn in (sc.get("characters") or []):
                    nm = str(cn or "").strip()
                    if nm and nm not in ("旁白", "画外音", "主角", "配角") and nm not in auto_ents:
                        auto_ents[nm] = ev_brief
                sp_single = str(sc.get("speaker") or "").strip()
                if sp_single and sp_single not in ("旁白", "画外音", "主角", "配角") and sp_single not in auto_ents:
                    auto_ents[sp_single] = ev_brief
            entities_seen = auto_ents

    # 槽4：实体状态账本（核心主角 pin + 其余按 last_ep LRU 淘汰至上限）
    ledger = dict(m.get("entity_ledger") or {})
    if isinstance(entities_seen, dict):
        for name, st in entities_seen.items():
            nm = str(name).strip()
            if nm:
                ledger[nm] = {"status": _clip(str(st or "活跃"), 32), "last_ep": ep_no}
    elif isinstance(entities_seen, (list, tuple)):
        for name in entities_seen:
            nm = str(name).strip()
            if nm:
                prev_st = (ledger.get(nm) or {}).get("status") or "活跃"
                ledger[nm] = {"status": prev_st, "last_ep": ep_no}

    pinned_set = set(m.get("pinned_entities") or [])
    max_ent = ROLLING_LIMITS["entity_ledger_max"]
    if len(ledger) > max_ent:
        # 先保 pinned，再按 last_ep 降序保留最近活跃实体
        kept = {}
        for nm in m.get("pinned_entities") or []:
            if nm in ledger:
                kept[nm] = ledger[nm]
        others = [(nm, info) for nm, info in ledger.items() if nm not in pinned_set]
        others.sort(key=lambda x: (-int(x[1].get("last_ep") or 0), x[0]))
        for nm, info in others:
            if len(kept) >= max_ent:
                break
            kept[nm] = info
        ledger = kept
    m["entity_ledger"] = ledger

    # 槽5：未回收伏笔账本（先剔除已解决，再追加新伏笔并截断到上限）
    hooks = list(m.get("open_foreshadowing") or [])
    if resolved_hooks:
        res_set = [str(r).strip() for r in resolved_hooks if str(r).strip()]
        hooks = [h for h in hooks if not any(r in (h.get("hook") or "") for r in res_set)]
    for hk in (new_hooks or []):
        txt = _clip(str(hk), 48)
        if txt and not any(h.get("hook") == txt for h in hooks):
            hooks.append({"ep": ep_no, "hook": txt})
    m["open_foreshadowing"] = hooks[-ROLLING_LIMITS["open_foreshadowing_max"]:]

    # Wave 2 / O6 结构化 Story State Graph（O(1) 实体位置/道具状态/服装状态/关系图，防 50+ 集吃设定）
    ssg = dict(m.get("story_state_graph") or {})
    ent_locs = dict(ssg.get("entity_locations") or {})
    prop_states = dict(ssg.get("prop_states") or {})
    costume_states = dict(ssg.get("costume_states") or {})
    rels = list(ssg.get("relations") or [])
    if isinstance(ep_outline, dict):
        for sc in (ep_outline.get("scenes") or []):
            if not isinstance(sc, dict):
                continue
            sc_loc = str(sc.get("location") or sc.get("location_id") or "").strip()[:24]
            sc_chars = [str(c).strip() for c in (sc.get("characters") or []) if str(c).strip() and str(c).strip() not in ("旁白", "画外音", "主角", "配角")]
            for sp_t in (sc.get("dialogue_turns") or []):
                sp_n = str((sp_t.get("speaker") if isinstance(sp_t, dict) else "") or "").strip()
                if sp_n and sp_n not in ("旁白", "画外音", "主角", "配角") and sp_n not in sc_chars:
                    sc_chars.append(sp_n)
            if sc_loc:
                for cn in sc_chars[:6]:
                    ent_locs[cn] = {"location": sc_loc, "ep": ep_no}
            # 补齐 prop_states 与 costume_states 真实写入（消除原空壳）
            sc_props = sc.get("props_state") or sc.get("prop_states") or {}
            if isinstance(sc_props, dict):
                for pk, pv in sc_props.items():
                    pkn = _clip(str(pk).strip(), 24)
                    pvn = _clip(str(pv).strip(), 24)
                    if pkn and pvn:
                        prop_states[pkn] = {"state": pvn, "ep": ep_no}
            sc_costumes = sc.get("costume_states") or sc.get("costumes") or {}
            if isinstance(sc_costumes, dict):
                for ck, cv in sc_costumes.items():
                    ckn = _clip(str(ck).strip(), 24)
                    cvn = _clip(str(cv).strip(), 28)
                    if ckn and cvn:
                        costume_states[ckn] = {"costume": cvn, "ep": ep_no}
            if len(sc_chars) >= 2:
                pair_key = "%s↔%s" % (sc_chars[0], sc_chars[1])
                ev_rel = _clip(str(sc.get("conflict") or sc.get("event") or "同场交锋"), 22)
                rels = [r for r in rels if r.get("pair") != pair_key]
                rels.append({"pair": pair_key, "state": ev_rel, "ep": ep_no})
    if isinstance(prop_updates, dict):
        for pk, pv in prop_updates.items():
            pkn = _clip(str(pk).strip(), 24)
            pvn = _clip(str(pv).strip(), 24)
            if pkn and pvn:
                prop_states[pkn] = {"state": pvn, "ep": ep_no}
    if isinstance(costume_updates, dict):
        for ck, cv in costume_updates.items():
            ckn = _clip(str(ck).strip(), 24)
            cvn = _clip(str(cv).strip(), 28)
            if ckn and cvn:
                costume_states[ckn] = {"costume": cvn, "ep": ep_no}
    if len(ent_locs) > 16:
        top_el = sorted(ent_locs.items(), key=lambda kv: (-int((kv[1] or {}).get("ep") or 0), kv[0]))[:16]
        ent_locs = dict(top_el)
    ssg["entity_locations"] = ent_locs
    ssg["prop_states"] = dict(list(prop_states.items())[-16:])
    ssg["costume_states"] = dict(list(costume_states.items())[-16:])
    ssg["relations"] = rels[-10:]
    m["story_state_graph"] = ssg

    # 确保槽1也受限
    m["world_bible"] = _clip(m.get("world_bible") or "", ROLLING_LIMITS["world_bible_chars"])
    return m


def update_story_state_graph(
    mem,
    *,
    prop_states=None,
    costume_states=None,
    entity_locations=None,
    ep_no=0,
):
    """更新滚动记忆中的结构化 Story State Graph（供 O2 局部图编辑与分镜状态回写使用）。"""
    import copy as _copy
    m = _copy.deepcopy(mem) if isinstance(mem, dict) else init_rolling_memory()
    ssg = dict(m.get("story_state_graph") or {})
    ps = dict(ssg.get("prop_states") or {})
    cs = dict(ssg.get("costume_states") or {})
    el = dict(ssg.get("entity_locations") or {})
    ep_i = int(ep_no or m.get("last_ep") or 0)
    if isinstance(prop_states, dict):
        for k, v in prop_states.items():
            kn, vn = _clip(str(k).strip(), 24), _clip(str(v).strip(), 24)
            if kn and vn:
                ps[kn] = {"state": vn, "ep": ep_i}
    if isinstance(costume_states, dict):
        for k, v in costume_states.items():
            kn, vn = _clip(str(k).strip(), 24), _clip(str(v).strip(), 28)
            if kn and vn:
                cs[kn] = {"costume": vn, "ep": ep_i}
    if isinstance(entity_locations, dict):
        for k, v in entity_locations.items():
            kn, vn = _clip(str(k).strip(), 24), _clip(str(v).strip(), 24)
            if kn and vn:
                el[kn] = {"location": vn, "ep": ep_i}
    ssg["prop_states"] = dict(list(ps.items())[-16:])
    ssg["costume_states"] = dict(list(cs.items())[-16:])
    ssg["entity_locations"] = dict(list(el.items())[-16:])
    m["story_state_graph"] = ssg
    return m


def assemble_rolling_context(mem, active_entities=None):
    """将 5 槽位滚动记忆装配为 O(1) 严格控长的提示词上下文块（≤2400 字）。"""
    if not isinstance(mem, dict):
        return ""
    parts = []
    if mem.get("world_bible"):
        parts.append("【世界观圣经】" + _clip(mem["world_bible"], ROLLING_LIMITS["world_bible_chars"]))
    if mem.get("arc_summary"):
        parts.append("【当前单元第%d卷】%s" % (int(mem.get("current_arc") or 1), _clip(mem["arc_summary"], ROLLING_LIMITS["arc_summary_chars"])))
    if mem.get("prev_ep_tail"):
        parts.append("【上集承接】" + _clip(mem["prev_ep_tail"], ROLLING_LIMITS["prev_ep_tail_chars"]))

    ledger = mem.get("entity_ledger") or {}
    if ledger:
        want = set(active_entities or []) | set(mem.get("pinned_entities") or [])
        ranked = sorted(
            ledger.items(),
            key=lambda kv: (0 if kv[0] in want else 1, -int((kv[1] or {}).get("last_ep") or 0), kv[0]),
        )[:10]
        ent_txt = "；".join("%s(%s)" % (k, (v or {}).get("status", "活跃")) for k, v in ranked)
        parts.append("【人物当前状态】" + _clip(ent_txt, 380))

    hooks = mem.get("open_foreshadowing") or []
    if hooks:
        hk_txt = "；".join("E%s:%s" % (h.get("ep", "?"), h.get("hook", "")) for h in hooks[-6:])
        parts.append("【待回收伏笔】" + _clip(hk_txt, 320))

    ssg = mem.get("story_state_graph") or {}
    if isinstance(ssg, dict):
        el_map = ssg.get("entity_locations") or {}
        if el_map:
            el_txt = "；".join("%s@%s(E%s)" % (k, (v or {}).get("location", ""), (v or {}).get("ep", "?")) for k, v in list(el_map.items())[:8])
            parts.append("【状态图·角色位置】" + _clip(el_txt, 240))
        ps_map = ssg.get("prop_states") or {}
        if ps_map:
            ps_txt = "；".join(
                "%s=%s(E%s)" % (k, (v.get("state") if isinstance(v, dict) else str(v)), (v.get("ep", "?") if isinstance(v, dict) else "?"))
                for k, v in list(ps_map.items())[:8]
            )
            parts.append("【状态图·核心道具】" + _clip(ps_txt, 220))
        cs_map = ssg.get("costume_states") or {}
        if cs_map:
            cs_txt = "；".join(
                "%s穿%s(E%s)" % (k, (v.get("costume") if isinstance(v, dict) else str(v)), (v.get("ep", "?") if isinstance(v, dict) else "?"))
                for k, v in list(cs_map.items())[:8]
            )
            parts.append("【状态图·角色服装】" + _clip(cs_txt, 220))
        rel_list = ssg.get("relations") or []
        if rel_list:
            rl_txt = "；".join("%s:%s" % (r.get("pair", ""), r.get("state", "")) for r in rel_list[-4:])
            parts.append("【状态图·关系动向】" + _clip(rl_txt, 220))

    out = "\n".join(parts)
    return _clip(out, ROLLING_LIMITS["total_prompt_chars_max"])


def validate_rolling_memory(mem):
    """校验 5 槽位滚动记忆不变量（fail-closed）。"""
    v = []
    if not isinstance(mem, dict):
        return ["rolling_memory 非字典"]
    if len(mem.get("world_bible") or "") > ROLLING_LIMITS["world_bible_chars"]:
        v.append("world_bible 超上限")
    if len(mem.get("arc_summary") or "") > ROLLING_LIMITS["arc_summary_chars"]:
        v.append("arc_summary 超上限")
    if len(mem.get("prev_ep_tail") or "") > ROLLING_LIMITS["prev_ep_tail_chars"]:
        v.append("prev_ep_tail 超上限")
    if len(mem.get("entity_ledger") or {}) > ROLLING_LIMITS["entity_ledger_max"]:
        v.append("entity_ledger 超上限")
    if len(mem.get("open_foreshadowing") or []) > ROLLING_LIMITS["open_foreshadowing_max"]:
        v.append("open_foreshadowing 超上限")
    ctx = assemble_rolling_context(mem)
    if len(ctx) > ROLLING_LIMITS["total_prompt_chars_max"]:
        v.append("装配上下文超上限：%d > %d" % (len(ctx), ROLLING_LIMITS["total_prompt_chars_max"]))
    return v
