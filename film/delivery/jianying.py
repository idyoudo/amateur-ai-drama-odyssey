"""Wave 2 剪映专业版原生草稿（draft_content.json / draft_meta_info.json）与 FCPXML 1.9 导出器。

商业闭环定位（「AI 80 分预制 → 剪映/达芬奇 15 分钟精修出 95 分」）：
- 头部红果/番茄工坊从不裸发 AI 直出成片，而是导出结构化时间线 + Clean Feed 无字幕纯净母版 + 4 轨独立 WAV Stems；
- 本模块纯 Python 0 外部依赖，生成微秒级精确时间轴（1s = 1,000,000 μs），兼容剪映专业版与达芬奇/Premiere。
"""
import hashlib
import json
import time
from typing import Any, Dict, List, Optional, Sequence
from xml.sax.saxutils import escape as _xml_esc

US_PER_SEC = 1000000


def _det_uuid(seed: str) -> str:
    h = hashlib.sha256(seed.encode("utf-8")).hexdigest()
    return "%s-%s-%s-%s-%s" % (h[:8], h[8:12], h[12:16], h[16:20], h[20:32])


def _sec_to_us(sec: float) -> int:
    return max(0, int(round(float(sec or 0.0) * US_PER_SEC)))


def build_jianying_draft(
    project_title: str,
    episode_no: int,
    width: int = 1080,
    height: int = 1920,
    fps: int = 24,
    clips: Optional[Sequence[Dict[str, Any]]] = None,
    subtitle_cues: Optional[Sequence[Dict[str, Any]]] = None,
    stems_map: Optional[Dict[str, str]] = None,
    clean_feed_relpath: str = "",
) -> Dict[str, Dict[str, Any]]:
    """生成剪映专业版草稿字典：{"draft_content": {...}, "draft_meta_info": {...}}。"""
    w = max(2, int(width or 1080))
    h = max(2, int(height or 1920))
    fps_i = max(12, int(fps or 24))
    ratio_str = "9:16" if h > w else "16:9"
    draft_id = _det_uuid("aado-jy-%s-ep%d" % (project_title, int(episode_no)))
    now_us = int(time.time() * US_PER_SEC)

    videos_mat: List[Dict[str, Any]] = []
    audios_mat: List[Dict[str, Any]] = []
    texts_mat: List[Dict[str, Any]] = []

    video_segments: List[Dict[str, Any]] = []
    t_cur_us = 0
    for idx, cl in enumerate(clips or [], start=1):
        sno = int(cl.get("shot_no") or idx)
        dur_us = max(400000, _sec_to_us(float(cl.get("duration") or 3.0)))
        mat_id = _det_uuid("jy-vid-%s-%d-%d" % (draft_id, sno, idx))
        seg_id = _det_uuid("jy-vseg-%s-%d-%d" % (draft_id, sno, idx))
        rel_path = str(cl.get("rel_path") or ("media/shot_%03d.mp4" % sno))
        is_photo = rel_path.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))
        videos_mat.append({
            "id": mat_id,
            "type": "photo" if is_photo else "video",
            "material_name": "S%02d_%03d" % (int(cl.get("scene_no") or 1), sno),
            "path": rel_path,
            "width": w,
            "height": h,
            "duration": dur_us,
            "has_audio": False,
        })
        video_segments.append({
            "id": seg_id,
            "material_id": mat_id,
            "source_timerange": {"start": 0, "duration": dur_us},
            "target_timerange": {"start": t_cur_us, "duration": dur_us},
            "volume": 0.0,
            "speed": 1.0,
            "visible": True,
        })
        t_cur_us += dur_us

    # 若未传逐镜切片但有 Clean Feed 母版，至少挂入整集 Clean Feed 主轨
    if not video_segments and clean_feed_relpath:
        total_fb_us = max(1000000, sum(_sec_to_us(float(c.get("end") or 0.0)) for c in (subtitle_cues or [])[-1:]))
        mat_id = _det_uuid("jy-clean-%s" % draft_id)
        videos_mat.append({
            "id": mat_id,
            "type": "video",
            "material_name": "CleanFeed_EP%02d" % int(episode_no),
            "path": clean_feed_relpath,
            "width": w,
            "height": h,
            "duration": total_fb_us,
            "has_audio": True,
        })
        video_segments.append({
            "id": _det_uuid("jy-clean-seg-%s" % draft_id),
            "material_id": mat_id,
            "source_timerange": {"start": 0, "duration": total_fb_us},
            "target_timerange": {"start": 0, "duration": total_fb_us},
            "volume": 1.0,
            "speed": 1.0,
            "visible": True,
        })
        t_cur_us = total_fb_us

    total_us = max(t_cur_us, 1000000)

    # 4 轨独立音频分轨（对白 / 环境底噪 / 配乐 BGM / 拟音 SFX）
    audio_tracks: List[Dict[str, Any]] = []
    stem_specs = [
        ("dialogue", "Track1_Dialogue_对白", 1.0),
        ("ambience", "Track2_Ambience_环境底噪", 0.72),
        ("bgm", "Track3_BGM_配乐", 0.55),
        ("sfx", "Track4_SFX_动作拟音", 0.85),
    ]
    stems = stems_map or {}
    for skey, sname, vol in stem_specs:
        spath = str(stems.get(skey) or "").strip()
        if not spath:
            continue
        amat_id = _det_uuid("jy-aud-%s-%s" % (draft_id, skey))
        aseg_id = _det_uuid("jy-aseg-%s-%s" % (draft_id, skey))
        audios_mat.append({
            "id": amat_id,
            "type": "extract_music" if skey == "dialogue" else "music",
            "name": sname,
            "path": spath,
            "duration": total_us,
        })
        audio_tracks.append({
            "id": _det_uuid("jy-atrk-%s-%s" % (draft_id, skey)),
            "type": "audio",
            "name": sname,
            "segments": [{
                "id": aseg_id,
                "material_id": amat_id,
                "source_timerange": {"start": 0, "duration": total_us},
                "target_timerange": {"start": 0, "duration": total_us},
                "volume": vol,
                "speed": 1.0,
            }],
        })

    # 字幕轨（精确微秒级对齐）
    text_segments: List[Dict[str, Any]] = []
    for ci, cue in enumerate(subtitle_cues or [], start=1):
        tx = str(cue.get("text") or "").strip()
        if not tx:
            continue
        st_us = _sec_to_us(float(cue.get("start") or 0.0))
        ed_us = max(st_us + 200000, _sec_to_us(float(cue.get("end") or 0.0)))
        dur_us = ed_us - st_us
        tmat_id = _det_uuid("jy-txt-%s-%d" % (draft_id, ci))
        tseg_id = _det_uuid("jy-tseg-%s-%d" % (draft_id, ci))
        texts_mat.append({
            "id": tmat_id,
            "type": "subtitle",
            "content": json.dumps({"text": tx, "styles": [{"fill": {"content": {"solid": {"color": [1.0, 1.0, 1.0]}}}, "size": 7.0}]}, ensure_ascii=False),
            "text": tx,
            "font_size": 7.0,
        })
        text_segments.append({
            "id": tseg_id,
            "material_id": tmat_id,
            "target_timerange": {"start": st_us, "duration": dur_us},
            "visible": True,
        })

    tracks: List[Dict[str, Any]] = [
        {
            "id": _det_uuid("jy-vtrk-%s" % draft_id),
            "type": "video",
            "name": "Main_Video",
            "segments": video_segments,
        }
    ]
    tracks.extend(audio_tracks)
    if text_segments:
        tracks.append({
            "id": _det_uuid("jy-ttrk-%s" % draft_id),
            "type": "text",
            "name": "Subtitles_ZH",
            "segments": text_segments,
        })

    draft_content = {
        "schema_version": "aado.jianying.v1",
        "id": draft_id,
        "name": "%s_EP%02d" % (project_title, int(episode_no)),
        "version": 360000,
        "fps": fps_i,
        "duration": total_us,
        "canvas_config": {
            "width": w,
            "height": h,
            "ratio": ratio_str,
        },
        "materials": {
            "videos": videos_mat,
            "audios": audios_mat,
            "texts": texts_mat,
        },
        "tracks": tracks,
        "clean_feed_path": clean_feed_relpath,
    }

    draft_meta_info = {
        "draft_id": draft_id,
        "draft_name": "%s_EP%02d" % (project_title, int(episode_no)),
        "draft_resolution": "%dx%d" % (w, h),
        "draft_fps": fps_i,
        "tm_duration": total_us,
        "tm_draft_create": now_us,
        "tm_draft_modified": now_us,
        "aado_stems": list(stems.keys()),
    }
    return {"draft_content": draft_content, "draft_meta_info": draft_meta_info}


def build_fcpxml(
    project_title: str,
    episode_no: int,
    width: int = 1080,
    height: int = 1920,
    fps: int = 24,
    clips: Optional[Sequence[Dict[str, Any]]] = None,
    subtitle_cues: Optional[Sequence[Dict[str, Any]]] = None,
) -> str:
    """生成 FCPXML 1.9 标准时间线（DaVinci Resolve / Premiere Pro / Final Cut Pro 通用）。"""
    w = max(2, int(width or 1080))
    h = max(2, int(height or 1920))
    fps_i = max(12, int(fps or 24))
    title = _xml_esc("%s EP%02d" % (project_title, int(episode_no)))

    def _frames(sec: float) -> int:
        return max(1, int(round(float(sec or 0.0) * fps_i)))

    assets_xml = []
    spine_xml = []
    t_frames = 0
    for idx, cl in enumerate(clips or [], start=1):
        sno = int(cl.get("shot_no") or idx)
        f_dur = _frames(float(cl.get("duration") or 3.0))
        rid = "r_clip_%d" % idx
        src = _xml_esc(str(cl.get("rel_path") or ("media/shot_%03d.mp4" % sno)))
        nm = _xml_esc("Shot_%03d_S%02d" % (sno, int(cl.get("scene_no") or 1)))
        assets_xml.append(
            '    <asset id="%s" name="%s" src="file://./%s" start="0/%ds" duration="%d/%ds" hasVideo="1" format="r1"/>'
            % (rid, nm, src, fps_i, f_dur, fps_i)
        )
        spine_xml.append(
            '          <asset-clip name="%s" ref="%s" offset="%d/%ds" duration="%d/%ds" start="0/%ds"/>'
            % (nm, rid, t_frames, fps_i, f_dur, fps_i, fps_i)
        )
        t_frames += f_dur

    titles_xml = []
    for ci, cue in enumerate(subtitle_cues or [], start=1):
        tx = str(cue.get("text") or "").strip()
        if not tx:
            continue
        f_st = max(0, int(round(float(cue.get("start") or 0.0) * fps_i)))
        f_ed = max(f_st + 4, int(round(float(cue.get("end") or 0.0) * fps_i)))
        titles_xml.append(
            '          <title name="Sub_%03d" lane="1" offset="%d/%ds" duration="%d/%ds"><text><text-style>%s</text-style></text></title>'
            % (ci, f_st, fps_i, f_ed - f_st, fps_i, _xml_esc(tx))
        )

    total_frames = max(fps_i, t_frames)
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<fcpxml version="1.9">',
        '  <resources>',
        '    <format id="r1" name="FFVideoFormat%dx%dp%d" frameDuration="1/%ds" width="%d" height="%d"/>' % (w, h, fps_i, fps_i, w, h),
    ]
    lines.extend(assets_xml)
    lines.extend([
        '  </resources>',
        '  <library>',
        '    <event name="%s">' % title,
        '      <project name="%s">' % title,
        '        <sequence format="r1" duration="%d/%ds">' % (total_frames, fps_i),
        '          <spine>',
    ])
    lines.extend(spine_xml)
    lines.extend(titles_xml)
    lines.extend([
        '          </spine>',
        '        </sequence>',
        '      </project>',
        '    </event>',
        '  </library>',
        '</fcpxml>',
        '',
    ])
    return "\n".join(lines)
