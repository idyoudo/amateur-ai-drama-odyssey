"""工作室级双层跨项目资产库服务（O7 / M15-T02）。

严格遵循五角色选举硬约束（Copy-on-Import 不可变快照 + 画风桶强隔离 + 主角撞脸警告 + 防篡改校验）：
1. 入库准入：强制 qc_passed == True，绝不把未过审废稿收入母库；
2. 不可变版本：同一 asset_key 升级永远新增 version+1 记录，绝不原地覆写历史版本（v1 永久只读）；
3. Copy-on-Import 隔离：导入目标项目一律深拷贝独立快照，双向隔离（改项目不污母库、母库升 v2 不穿透老项目）；
4. 画风桶硬拦截：跨互斥画风（如 guoman_3d → photoreal）默认拒导（防隐形 Q2 混剪）；
5. 磁盘完整性保护：存在 verified_hash 时校验物理文件 SHA-256，磁盘被篡改即拒绝复用旧通过结论；
6. 幂等导入：同一 (project_id, vault_asset_id) 重复导入多次仅落盘 1 份，绝不产生脏副本。
"""
import copy
import hashlib
import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm.attributes import flag_modified

from film import preflight_qc
from film.jobs import db as jobs_db
from film.storage import media_cache

VALID_VAULT_ASSET_TYPES = ("character", "location", "prop", "style_card")

# 角色进母库时剥离的剧作私有状态字段（防止旧剧口癖/人设弧光/记忆污染新剧）
_STRIP_CHARACTER_PRIVATE_KEYS = (
    "rolling_memory", "episode_history", "speech_quirks", "story_arc", "arc_notes",
)


class VaultError(ValueError):
    """资产母库确定性校验异常（映射到 HTTP 422）。"""

    def __init__(self, message: str, code: str = "VAULT_ERROR"):
        super().__init__(message)
        self.code = code


def compute_file_sha256(local_path: str) -> str:
    if not local_path or not os.path.isfile(local_path):
        return ""
    h = hashlib.sha256()
    with open(local_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def compute_payload_sha256(payload: Dict[str, Any], file_sha256: str = "") -> str:
    raw = json.dumps(payload or {}, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256((raw + "|" + str(file_sha256 or "")).encode("utf-8")).hexdigest()


def sanitize_vault_payload(asset_type: str, raw_payload: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """深拷贝并剥离剧作私有状态，确保母库快照纯净且跨剧无污染。"""
    p = copy.deepcopy(raw_payload) if isinstance(raw_payload, dict) else {}
    if asset_type == "character":
        for k in _STRIP_CHARACTER_PRIVATE_KEYS:
            p.pop(k, None)
        bib = p.get("bible")
        if isinstance(bib, dict):
            per = bib.get("persona")
            if isinstance(per, dict):
                per.pop("speech_style", None)
                per.pop("flaw_contrast", None)
    return p


def check_style_compatibility(vault_style_key: str, target_style_key: str) -> Tuple[bool, str]:
    """校验母库资产画风与目标项目画风桶是否兼容（防 Q2 跨画风混剪）。"""
    vs = str(vault_style_key or "").strip()
    ts = str(target_style_key or "").strip()
    if not vs or not ts:
        return True, ""
    if vs.lower() == ts.lower():
        return True, ""
    vb = preflight_qc._detect_style_buckets("", explicit_style=vs)
    tb = preflight_qc._detect_style_buckets("", explicit_style=ts)
    if vb and tb and not (vb <= tb):
        return False, "画风桶冲突：母库资产画风(%s/%s) 与目标项目画风(%s/%s)互斥，禁止跨画风混剪" % (
            vs, ",".join(sorted(vb)), ts, ",".join(sorted(tb))
        )
    return True, ""


def verify_asset_file_integrity(vault_row: jobs_db.StudioAsset) -> Tuple[bool, str]:
    """校验母库资产物理媒体文件 SHA-256 与 verified_hash 是否一致（防磁盘静默篡改）。"""
    vh = str(vault_row.verified_hash or "").strip()
    if not vh:
        return True, ""
    mu = str(vault_row.media_url or "").strip()
    local_p = media_cache.local_media_path(mu) if mu else ""
    if not local_p or not os.path.isfile(local_p):
        return False, "母库媒体文件缺失或路径不可达，无法验证哈希完整性（verified_hash=%s）" % vh[:12]
    actual = compute_file_sha256(local_p)
    if actual != vh:
        return False, "母库媒体文件已被篡改（实测 sha256=%s != verified_hash=%s），拒绝复用旧质检结论" % (
            actual[:12], vh[:12]
        )
    return True, ""


def _slug_key(asset_type: str, name: str) -> str:
    clean = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff_-]+", "_", str(name or "").strip()).strip("_")[:48]
    return "%s:%s" % (asset_type, clean or "unnamed")


def promote_to_vault(
    session,
    *,
    asset_type: str,
    name: str,
    payload: Optional[Dict[str, Any]],
    style_key: str,
    qc_passed: bool,
    asset_key: str = "",
    aesthetic_preset: str = "",
    is_lead_character: bool = False,
    media_url: str = "",
    source_project_id: Optional[int] = None,
) -> jobs_db.StudioAsset:
    """将已过审资产发布为工作室母库不可变版本（同一 asset_key 自动升 version，绝不覆写旧版）。"""
    atype = str(asset_type or "").strip().lower()
    if atype not in VALID_VAULT_ASSET_TYPES:
        raise VaultError("非法资产类型：%r（允许 %s）" % (asset_type, VALID_VAULT_ASSET_TYPES), "INVALID_TYPE")
    if not bool(qc_passed):
        raise VaultError("未通过 VLM/质检验收（qc_passed=False）的资产禁止收入工作室母库", "QC_NOT_PASSED")
    nm = str(name or "").strip()
    if not nm:
        raise VaultError("资产名称不能为空", "EMPTY_NAME")
    sk = str(style_key or "").strip()
    if not sk:
        raise VaultError("入库资产必须标注明确画风锁（style_key）", "MISSING_STYLE_KEY")

    akey = str(asset_key or "").strip() or _slug_key(atype, nm)
    clean_payload = sanitize_vault_payload(atype, payload)
    mu = str(media_url or clean_payload.get("portrait_url") or clean_payload.get("image_key") or "").strip()
    local_p = media_cache.local_media_path(mu) if mu else ""
    v_hash = compute_file_sha256(local_p) if local_p else ""
    c_hash = compute_payload_sha256(clean_payload, v_hash)

    existing = session.scalars(
        select(jobs_db.StudioAsset)
        .where(jobs_db.StudioAsset.asset_key == akey)
        .order_by(jobs_db.StudioAsset.version.desc())
    ).first()
    next_ver = (int(existing.version) + 1) if existing is not None else 1

    used_pids = [int(source_project_id)] if source_project_id else []
    row = jobs_db.StudioAsset(
        asset_key=akey,
        asset_type=atype,
        name=nm,
        version=next_ver,
        style_key=sk,
        aesthetic_preset=str(aesthetic_preset or "").strip(),
        is_lead_character=bool(is_lead_character),
        qc_passed=True,
        content_sha256=c_hash,
        verified_hash=v_hash,
        media_url=mu or None,
        payload=clean_payload,
        used_project_ids=used_pids,
    )
    session.add(row)
    session.flush()
    return row


def import_from_vault(
    session,
    *,
    vault_asset_id: int,
    target_project_id: int,
    allow_lead_reuse: bool = False,
    force_style_mismatch: bool = False,
) -> Dict[str, Any]:
    """从工作室母库按 Copy-on-Import 不可变快照幂等导入至目标项目。"""
    vrow = session.get(jobs_db.StudioAsset, int(vault_asset_id))
    if vrow is None:
        raise VaultError("母库资产 #%s 不存在" % vault_asset_id, "NOT_FOUND")
    if not vrow.qc_passed:
        raise VaultError("母库资产未通过质检标记，禁止导入", "QC_NOT_PASSED")

    ok_hash, hash_err = verify_asset_file_integrity(vrow)
    if not ok_hash:
        raise VaultError(hash_err, "INTEGRITY_FAILED")

    proj = session.get(jobs_db.Project, int(target_project_id))
    if proj is None:
        raise VaultError("目标项目 #%s 不存在" % target_project_id, "PROJECT_NOT_FOUND")

    pm = dict(proj.source_meta or {})
    vc = dict(pm.get("visual_constitution") or {}) if isinstance(pm.get("visual_constitution"), dict) else {}
    target_style = str(vc.get("style_key") or proj.style or "").strip()

    ok_style, style_err = check_style_compatibility(vrow.style_key, target_style)
    warnings: List[str] = []
    if not ok_style:
        if not force_style_mismatch:
            raise VaultError(style_err, "STYLE_MISMATCH")
        warnings.append(style_err + "（已强制导入并标记待风格迁移重绘）")

    used_pids = [int(x) for x in (vrow.used_project_ids or [])]
    other_pids = [pid for pid in used_pids if pid != int(target_project_id)]
    if vrow.asset_type == "character" and vrow.is_lead_character and other_pids:
        if not allow_lead_reuse:
            raise VaultError(
                "主演撞脸拦截：主角「%s」已用于项目 %s，跨独立新剧复用主演脸极易串戏；确认同系列续季请传 allow_lead_reuse=true"
                % (vrow.name, other_pids),
                "LEAD_COLLISION",
            )
        warnings.append("主演撞脸预警：主角「%s」曾参演项目 %s（已确认续季继承）" % (vrow.name, other_pids))

    origin_tag = {
        "vault_asset_id": vrow.id,
        "asset_key": vrow.asset_key,
        "version": vrow.version,
        "content_sha256": vrow.content_sha256,
        "verified_hash": vrow.verified_hash,
        "needs_style_redraw": not ok_style,
    }
    snap = copy.deepcopy(vrow.payload or {})
    deduplicated = False
    imported_ref: Dict[str, Any] = {}

    if vrow.asset_type == "character":
        # 幂等检查：(project_id, vault_asset_id) 已存在则直接返回原记录，不重复建行
        chars = session.scalars(
            select(jobs_db.Character).where(jobs_db.Character.project_id == int(target_project_id))
        ).all()
        dup = next(
            (c for c in chars if ((c.source_meta or {}).get("vault_origin") or {}).get("vault_asset_id") == vrow.id),
            None,
        )
        if dup is not None:
            deduplicated = True
            imported_ref = {"character_id": dup.id, "name": dup.name}
        else:
            meta_copy = copy.deepcopy(snap)
            if vrow.media_url and not meta_copy.get("portrait_url"):
                meta_copy["portrait_url"] = vrow.media_url
            meta_copy["vault_origin"] = origin_tag
            ch = jobs_db.Character(
                project_id=int(target_project_id),
                name=vrow.name,
                voice_key=str(snap.get("voice_key") or "v1"),
                status="待重绘" if not ok_style else "已定妆",
                source_meta=meta_copy,
            )
            session.add(ch)
            session.flush()
            imported_ref = {"character_id": ch.id, "name": ch.name}

    elif vrow.asset_type == "location":
        locs = list(pm.get("locations") or [])
        dup = next(
            (x for x in locs if isinstance(x, dict) and ((x.get("vault_origin") or {}).get("vault_asset_id") == vrow.id)),
            None,
        )
        if dup is not None:
            deduplicated = True
            imported_ref = {"location_id": dup.get("location_id"), "name": dup.get("name")}
        else:
            loc_copy = copy.deepcopy(snap)
            loc_copy.setdefault("name", vrow.name)
            loc_copy.setdefault("location_id", "LOC_V%d" % vrow.id)
            if vrow.media_url and not loc_copy.get("image_key"):
                loc_copy["image_key"] = vrow.media_url
            loc_copy["vault_origin"] = origin_tag
            locs.append(loc_copy)
            pm["locations"] = locs
            proj.source_meta = pm
            flag_modified(proj, "source_meta")
            imported_ref = {"location_id": loc_copy["location_id"], "name": loc_copy["name"]}

    elif vrow.asset_type == "prop":
        props = list(pm.get("props") or [])
        dup = next(
            (x for x in props if isinstance(x, dict) and ((x.get("vault_origin") or {}).get("vault_asset_id") == vrow.id)),
            None,
        )
        if dup is not None:
            deduplicated = True
            imported_ref = {"prop_id": dup.get("prop_id"), "name": dup.get("name")}
        else:
            prop_copy = copy.deepcopy(snap)
            prop_copy.setdefault("name", vrow.name)
            prop_copy.setdefault("prop_id", "PROP_V%d" % vrow.id)
            if vrow.media_url and not prop_copy.get("image_key"):
                prop_copy["image_key"] = vrow.media_url
            prop_copy["vault_origin"] = origin_tag
            props.append(prop_copy)
            pm["props"] = props
            proj.source_meta = pm
            flag_modified(proj, "source_meta")
            imported_ref = {"prop_id": prop_copy["prop_id"], "name": prop_copy["name"]}

    elif vrow.asset_type == "style_card":
        cur_origin = (vc.get("vault_origin") or {})
        if cur_origin.get("vault_asset_id") == vrow.id:
            deduplicated = True
        else:
            vc.update(copy.deepcopy(snap))
            vc["style_key"] = vrow.style_key
            vc["vault_origin"] = origin_tag
            pm["visual_constitution"] = vc
            if vrow.aesthetic_preset:
                pm["aesthetic_preset"] = vrow.aesthetic_preset
            proj.source_meta = pm
            flag_modified(proj, "source_meta")
        imported_ref = {"style_key": vrow.style_key}

    if int(target_project_id) not in used_pids:
        used_pids.append(int(target_project_id))
        vrow.used_project_ids = used_pids
        flag_modified(vrow, "used_project_ids")

    session.flush()
    return {
        "vault_asset_id": vrow.id,
        "asset_key": vrow.asset_key,
        "version": vrow.version,
        "asset_type": vrow.asset_type,
        "target_project_id": int(target_project_id),
        "deduplicated": deduplicated,
        "imported": imported_ref,
        "warnings": warnings,
    }


def serialize_vault_asset(row: jobs_db.StudioAsset) -> Dict[str, Any]:
    return {
        "id": row.id,
        "asset_key": row.asset_key,
        "asset_type": row.asset_type,
        "name": row.name,
        "version": row.version,
        "style_key": row.style_key,
        "aesthetic_preset": row.aesthetic_preset,
        "is_lead_character": bool(row.is_lead_character),
        "qc_passed": bool(row.qc_passed),
        "content_sha256": row.content_sha256,
        "verified_hash": row.verified_hash,
        "media_url": row.media_url or "",
        "payload": row.payload or {},
        "used_project_ids": list(row.used_project_ids or []),
    }
