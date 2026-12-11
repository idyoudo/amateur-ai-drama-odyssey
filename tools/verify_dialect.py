#!/usr/bin/env python3
"""O5 模型方言编译器与 Anti-Slop 独立复测（24 组跨厂商矩阵 + 5 项负样本变异测试）。"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from film import preflight_qc
from film.script import retention, table_read
from film.suppliers import dialect

passed = 0
failed = 0


def check(name: str, cond: bool, detail: str = ""):
    global passed, failed
    if cond:
        passed += 1
    else:
        failed += 1
        print("FAIL:", name, detail)


def main():
    # 0. SSOT 统一词表检查
    check("ssot_retention_ai_slop", retention._AI_LECTURE_BLACKLIST is dialect.DIALOGUE_AI_SLOP)
    check("ssot_table_read_ai_slop", table_read._AI_CLICHE_PATTERNS is dialect.DIALOGUE_AI_SLOP)
    check("ssot_slow_opening", retention._SLOW_OPENING_BLACKLIST is dialect.SLOW_OPENING_SLOP)
    check("ssot_table_read_slow_opening", table_read._SLOW_OPENING_PATTERNS is dialect.SLOW_OPENING_SLOP)

    # 1. 6 厂商 × 4 类镜头 = 24 组确定性矩阵回归
    vendors = ("wan3", "kling4", "kling3", "seedance", "vidu", "veo")
    shot_cases = (
        ("dialogue_tts_r2v", {
            "prompt": "【多图参考强锁定：图1主角】保持图1人物外貌服装与场景光影不变，跟随音频1（Audio 1）只说这一句：“你在撒谎”，情绪饱满递进，严禁在画面中生成任何中英文字幕或水印。",
            "audio_mode": "tts_r2v",
            "has_audio_url": True,
            "ref_count": 2,
            "move": "固定",
            "size": "MCU",
            "duration": 5,
        }),
        ("action_multi_ref", {
            "prompt": "保持 @frame_1 首帧构图与 @image_1 主体道具一致，雨夜巷口主角翻身夺下铁箱，压迫感拉满，8k masterpiece。",
            "audio_mode": "",
            "has_audio_url": False,
            "ref_count": 3,
            "move": "跟",
            "size": "MS",
            "duration": 5,
        }),
        ("silent_establishing", {
            "prompt": "冷蓝雨夜老码头全景，雾气漫过湿滑石阶，电影感平滑运镜，严禁镜内切镜。",
            "audio_mode": "",
            "has_audio_url": False,
            "ref_count": 1,
            "move": "推",
            "size": "WS",
            "duration": 4,
        }),
        ("emotional_closeup", {
            "prompt": "【2.5D 动态漫藏嘴构图锁】女主指节发白捏皱审讯记录，瞳孔骤缩，眼神复杂，严禁露出脚部地面。",
            "audio_mode": "first_frame_tts",
            "has_audio_url": False,
            "ref_count": 1,
            "move": "固定",
            "size": "CU",
            "duration": 4,
        }),
    )

    for vnd in vendors:
        for case_name, kw in shot_cases:
            c1 = dialect.compile_video_dialect(
                kw["prompt"], vnd,
                negative_prompt="watermark, text, " + ("bad hands, " * 60),
                ref_count=kw["ref_count"],
                audio_mode=kw["audio_mode"],
                has_audio_url=kw["has_audio_url"],
                style_lock="guoman_3d",
                move=kw["move"],
                size=kw["size"],
                duration=kw["duration"],
            )
            c2 = dialect.compile_video_dialect(
                kw["prompt"], vnd,
                negative_prompt="watermark, text, " + ("bad hands, " * 60),
                ref_count=kw["ref_count"],
                audio_mode=kw["audio_mode"],
                has_audio_url=kw["has_audio_url"],
                style_lock="guoman_3d",
                move=kw["move"],
                size=kw["size"],
                duration=kw["duration"],
            )
            p_out = c1["prompt"]
            tag = "matrix_%s_%s" % (vnd, case_name)
            # 字节级确定性
            check(tag + "_deterministic", c1 == c2)
            # 零内部工程标签泄漏
            check(tag + "_no_internal_bracket", "【多图参考" not in p_out and "【2.5D" not in p_out, p_out)
            # 跨厂商标记严隔离
            if vnd != "kling4":
                check(tag + "_no_kling_tag", "@frame_1" not in p_out and "@image_" not in p_out, p_out)
            else:
                if kw["ref_count"] >= 2:
                    check(tag + "_has_kling_omni_tag", "@frame_1" in p_out and "@image_1" in p_out, p_out)
            if not (vnd == "wan3" and kw["audio_mode"] == "tts_r2v" and kw["has_audio_url"]):
                check(tag + "_no_wan_audio_tag", "Audio 1" not in p_out, p_out)
            else:
                check(tag + "_has_wan_audio_tag", "Audio 1" in p_out, p_out)
            # 无占位词 & 无原始 IP 名
            check(tag + "_no_placeholder", preflight_qc._has_placeholder(p_out) == "", p_out)
            check(tag + "_no_raw_ip", preflight_qc._find_raw_ip_name(p_out) == "", p_out)
            # negative_prompt 长度受控
            check(tag + "_neg_bounded", len(c1["negative_prompt"]) <= 400)

    # 2. 生图方言（Gemini / Seedream / Wan Image）
    img_raw = "【2.5D 动态漫藏嘴构图锁】国漫3D精致画风，青年警探推门进入审讯室，严禁露出脚部地面，严禁在画面中生成任何中英文字幕或水印，8k masterpiece。"
    gm = dialect.compile_image_dialect(img_raw, "gemini", style_lock="guoman_3d", is_animatic=True)
    check("img_gemini_no_bracket", "【2.5D" not in gm["prompt"], gm["prompt"])
    check("img_gemini_positive_framing", "严禁露出脚部地面" not in gm["prompt"] and "纯净无边框无文字" in gm["prompt"], gm["prompt"])
    check("img_gemini_slop_stripped", "masterpiece" in [x.lower() for x in gm["stripped_slop_tokens"]])

    # 3. 五大强制负样本变异测试
    # 负样本 1：堆砌 AI-slop 废词（剥离且动作完整）
    neg1 = dialect.compile_video_dialect(
        "女警迅速拔枪指向走廊尽头，8k, masterpiece, trending on artstation, 情绪饱满递进, 压迫感拉满, 极致大片感。",
        "seedance", duration=4,
    )
    check("neg1_slop_stripped", "女警迅速拔枪指向走廊尽头" in neg1["prompt"] and "masterpiece" not in neg1["prompt"].lower() and "压迫感拉满" not in neg1["prompt"], neg1["prompt"])
    check("neg1_slop_audited", len(neg1["stripped_slop_tokens"]) >= 4, str(neg1["stripped_slop_tokens"]))

    # 负样本 2：guoman_3d 锁下混入 photorealistic raw photo（清除且过 Q2）
    neg2 = dialect.compile_image_dialect(
        "国漫3D精致渲染，冷蓝雨夜审讯室，photorealistic raw photo, dslr photo，青年审讯官皱眉翻开档案。",
        "seedream", style_lock="guoman_3d",
    )
    check("neg2_conflict_stripped", "photorealistic" not in neg2["prompt"].lower() and "raw photo" not in neg2["prompt"].lower(), neg2["prompt"])
    bks = preflight_qc._detect_style_buckets(neg2["prompt"])
    check("neg2_passes_q2_bucket", "realistic" not in bks, str(bks))

    # 负样本 3：Kling 4.0 降级到 Seedance 2.5（零 @image_1 泄漏且单图省 ratio）
    kling_base = {
        "prompt": "保持 @frame_1 首帧构图与 @image_1 主体一致，主角急转身冲出门外。",
        "negative_prompt": "watermark",
        "reference_images": ["https://example.com/frame1.png"],
        "duration": 4,
        "ratio": "9:16",
        "audio_mode": "first_frame_tts",
    }
    fb_sd = dialect.recompile_video_payload_for_vendor(
        kling_base,
        {"api_url": "https://ark.cn-beijing.volces.com/api/v3", "model": "doubao-seedance-2-5-260628"},
        style_lock="guoman_3d",
        move="跟",
        size="MS",
    )
    check("neg3_fallback_no_kling_leak", "@frame_1" not in fb_sd["prompt"] and "@image_1" not in fb_sd["prompt"], fb_sd["prompt"])
    check("neg3_fallback_single_frame_no_ratio", "ratio" not in fb_sd, str(fb_sd))
    check("neg3_fallback_seedance_beat", "[0s-4s]" in fb_sd["prompt"], fb_sd["prompt"])

    # 负样本 4：含已知高危 IP 名输入（输出 0 泄漏）
    neg4 = dialect.compile_video_dialect(
        "哈利·波特与伏地魔在现代审讯室对峙，甩出证物袋。",
        "kling4", ref_count=1, move="推", size="MCU", duration=4,
    )
    check("neg4_ip_scrubbed", preflight_qc._find_raw_ip_name(neg4["prompt"]) == "" and "哈利" not in neg4["prompt"] and "伏地魔" not in neg4["prompt"], neg4["prompt"])

    # 负样本 5：2000 字超长 prompt（截断后安全锁与核心动作仍保留）
    long_p = "主角推门闯入暗室发现保险柜已被撬开，" + ("雨滴敲打玻璃窗发出细碎声响，" * 160)
    neg5 = dialect.compile_video_dialect(long_p, "wan3", move="推", size="MS", duration=5, max_chars=420)
    check("neg5_long_truncated", len(neg5["prompt"]) <= 440, str(len(neg5["prompt"])))
    check("neg5_guard_preserved", "单镜头一镜到底" in neg5["prompt"] and "纯净无文字画面" in neg5["prompt"], neg5["prompt"])
    check("neg5_action_preserved", "主角推门闯入暗室" in neg5["prompt"], neg5["prompt"])

    # 用户手动覆写模式不误删创作者词
    ov = dialect.compile_image_dialect("主角特写，masterpiece 质感，眼神冷峻", "gemini", user_override=True)
    check("user_override_preserved", "masterpiece" in ov["prompt"], ov["prompt"])

    print("verify_dialect: %d passed, %d failed" % (passed, failed))
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
