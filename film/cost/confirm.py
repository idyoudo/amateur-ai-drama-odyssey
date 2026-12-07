"""生成前成本确认闸（C6，源自 Nomi 最佳实践 / DramaClaw review 环）。

预演确认：花额度前把「即将生成的付费镜头」逐条摊开、给单价与合计，
经人工/批量点头才执行；与 M14 超预算熔断（事后）形成事前+事中双层。
"""

# 单位成本锚点（元；用于预估，实际以供应商账单为准）
UNIT_COST = {"image": 0.5, "video": 8.0, "tts": 0.2, "music": 2.0, "lipsync": 20.0}


def preview_cost(items):
    """items: [{kind, count, seconds?}] → 逐项预估 + 合计。

    video/lipsync 按秒（seconds）计；image/tts/music 按次。
    """
    rows = []
    total = 0.0
    for it in items:
        kind = it.get("kind")
        unit = UNIT_COST.get(kind, 0)
        if kind in ("video", "lipsync"):
            cost = unit * float(it.get("seconds", 0))
        else:
            cost = unit * int(it.get("count", 0))
        rows.append({"kind": kind, "count": it.get("count"), "seconds": it.get("seconds"),
                     "unit_cost": unit, "cost_cny": round(cost, 2)})
        total += cost
    return {"items": rows, "total_cny": round(total, 2),
            "requires_confirmation": any(r["cost_cny"] > 0 for r in rows)}


def validate_confirmation(confirmed, threshold_cny=50.0, preview=None):
    """确认闸：合计超阈值须显式确认，否则拒绝执行（fail-closed）。"""
    v = []
    total = (preview or {}).get("total_cny", 0)
    if total > threshold_cny and not confirmed:
        v.append("预估 ¥%.2f 超阈值 ¥%.2f，须显式确认后才执行" % (total, threshold_cny))
    return v


# 商业视频模型参考单价目录（元/秒，用于混编预算预估；实际账单以厂商当期为准，支持用户覆盖）
VIDEO_MODEL_PRICES_CNY_PER_SEC = (
    ("veo-3.1", 2.2),
    ("veo", 2.2),
    ("seedance-2-5", 2.0),
    ("seedance-2-0", 1.8),
    ("seedance", 1.8),
    ("kling-v3", 1.5),
    ("kling-3", 1.5),
    ("kling", 1.5),
    ("viduq2", 1.2),
    ("vidu", 1.2),
    ("wan3.0", 1.0),
    ("wan2.6", 0.8),
    ("wan", 1.0),
)
DEFAULT_VIDEO_PRICE_PER_SEC = 1.2


def model_video_price_per_sec(model_name, custom_prices=None):
    """查询指定视频模型的估算单价（元/秒），优先匹配用户自定义单价。"""
    m = str(model_name or "").strip().lower()
    if isinstance(custom_prices, dict):
        for k, v in custom_prices.items():
            if k and str(k).strip().lower() == m:
                try:
                    return max(0.0, float(v))
                except (TypeError, ValueError):
                    pass
    for prefix, price in VIDEO_MODEL_PRICES_CNY_PER_SEC:
        if prefix in m:
            return price
    return DEFAULT_VIDEO_PRICE_PER_SEC


def estimate_mixed_fleet_cost(shots, default_cfg, policy, profiles_by_id, custom_prices=None):
    """按镜头自动分类 + 混编路由策略，逐档计算预算并与「纯主方案 / 全片顶流」横向对比。"""
    from film.suppliers import route as sup_route
    pol = policy if isinstance(policy, dict) else {}
    cap_cny = float(pol.get("budget_cap_cny") or 5000.0)
    warn_pct = int(pol.get("warn_pct") or 80)
    default_model = (default_cfg or {}).get("model") or "wan3.0-video"
    default_price = model_video_price_per_sec(default_model, custom_prices)
    premium_ref_price = 2.0

    tiers = {}
    for meta in sup_route.SHOT_ROUTING_TIERS:
        tiers[meta["id"]] = {
            "tier": meta["id"],
            "label": meta["label"],
            "recommend": meta["recommend"],
            "shots": 0,
            "seconds": 0,
            "takes": max(1, min(4, int((pol.get("tier_takes") or {}).get(meta["id"]) or 1))),
            "model": default_model,
            "profile_name": (default_cfg or {}).get("profile_name") or "当前主方案",
            "routed": False,
            "fallback": False,
            "unit_price_per_sec": default_price,
            "cost_cny": 0.0,
        }

    total_seconds = 0
    mixed_total = 0.0
    for sh in (shots or []):
        dur = max(3, min(15, int(sh.get("duration") or 5)))
        total_seconds += dur
        r = sup_route.resolve_video_route(sh, default_cfg or {}, pol, profiles_by_id or {})
        t = tiers[r["tier"]]
        vid_model = (r.get("video_cfg") or {}).get("model") or default_model
        unit_p = model_video_price_per_sec(vid_model, custom_prices)
        shot_cost = dur * unit_p * r["takes"]
        t["shots"] += 1
        t["seconds"] += dur
        t["takes"] = r["takes"]
        t["model"] = vid_model
        t["profile_name"] = r["profile_name"]
        t["routed"] = r["routed"]
        t["fallback"] = r["fallback"]
        t["unit_price_per_sec"] = unit_p
        t["cost_cny"] = round(t["cost_cny"] + shot_cost, 2)
        mixed_total += shot_cost

    all_default_cny = round(total_seconds * default_price, 2)
    all_premium_cny = round(total_seconds * premium_ref_price, 2)
    mixed_total = round(mixed_total, 2)
    saved_pct = round((1.0 - mixed_total / all_premium_cny) * 100.0, 1) if all_premium_cny > 0 else 0.0
    ratio_pct = round((mixed_total / cap_cny) * 100.0, 1) if cap_cny > 0 else 0.0
    level = "over" if mixed_total > cap_cny else ("warn" if ratio_pct >= warn_pct else "ok")
    return {
        "total_shots": len(shots or []),
        "total_seconds": total_seconds,
        "tiers": [tiers[m["id"]] for m in sup_route.SHOT_ROUTING_TIERS],
        "mixed_total_cny": mixed_total,
        "all_default_cny": all_default_cny,
        "all_premium_cny": all_premium_cny,
        "saved_vs_all_premium_pct": saved_pct,
        "budget_cap_cny": cap_cny,
        "warn_pct": warn_pct,
        "budget_ratio_pct": ratio_pct,
        "budget_level": level,
        "price_note": "单价为 2026 参考估算值（元/秒），实际以各供应商账单为准",
    }
