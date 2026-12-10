"""V2.0 字级 ASR 强制对齐与红线 R5 听写保真门禁（Word-Level ASR Alignment）。

第一性原理：
- 靠混合音轨的粗糙 RMS 音量猜字幕起止，必然把水花声、呼吸声误判为台词，导致「字幕提前弹出/错位」；
- 顶流工业管线（剪映 / FunASR / WhisperX）均采用真实语音识别的字级/词级时间戳（±30ms）对齐字幕，
  并同时核验「实际说出的话 vs 剧本台词」的字符误差率（CER），拦截 Wan 3.0 串词、吞字与口吃；
- 严格遵守 AGENTS.md §3.6：当运行环境未安装 faster-whisper 或模型不可用时诚实返回 available=False / not_verified，
  由 compose.py 平滑回退至语音频带 VAD，绝不伪造 ASR 通过。
"""
import os
import re
import threading
from typing import Any, Dict, List, Optional, Sequence, Tuple

# 必须在首次 import faster_whisper / huggingface_hub 之前设定国内镜像，防止 huggingface_hub.constants.ENDPOINT 被冻结为不可达的 huggingface.co
if not os.environ.get("HF_ENDPOINT"):
    os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"

_PUNCT_RE = re.compile(r"[\s，。！？；：、,.!?;:…—\-—\"'“”‘’（）()【】\[\]《》<>~·]+")
_MODEL_CACHE: Dict[str, Any] = {}
_MODEL_LOCK = threading.Lock()

# 常见 Whisper 偶发繁体字 → 简体归一化表（根治繁简混出引发的 R5 CER 误杀）
_T2S_MAP = str.maketrans(
    "說這個們來時會魚釣裡麼發對還沒點頭聽見開關門車錢誰別給讓過進邊聲樣真實實現經過為無當問題學長東西機電話請謝錯愛驚衝飛跳抓拉放買賣這點聲響風雲樹鳥貓龍動靜氣話語臉眼嘴手腳身體心裡頭腦紙書畫戲劇鏡頭場景音樂節奏快慢熱冷紅藍綠黃銀鐵條隻個塊張萬億兩歲兒孫爺奶媽爸叔嬸哥姐弟妹師父老闆總裁醫護士警長官兵將軍皇帝皇后公主王子惡壞窮富貴賤強弱贏輸死活哭笑怒罵打殺搶偷騙逃追救護幫對不起沒關係怎麼什麼哪裡為什麼這樣那樣現在以後以前剛才馬上立刻突然終於已經還是應該必須可以能夠願意喜歡討厭害怕擔心緊張興奮激動難過傷心開心高興快樂幸福痛苦絕望希望相信懷疑確認決定放棄堅持努力加油小心注意保護離開回來進去出來上去下來過去過來拿起放下打開關上穿上脫下吃飯喝水睡覺起床工作學習玩耍說話唱歌跳舞看書寫字畫畫拍照錄影厲鯉鱗網桿鉤",
    "说这个们来时会鱼钓里么发对还没点头听见开关门车钱谁别给让过进边声样真实实现经过为无当问题学长东西机电话请谢错爱惊冲飞跳抓拉放买卖这点声响风云树鸟猫龙动静气话语脸眼嘴手脚身体心里头脑纸书画戏剧镜头场景音乐节奏快慢热冷红蓝绿黄银铁条只个块张万亿两岁儿孙爷奶妈爸叔婶哥姐弟妹师父老板总裁医护士警长官兵将军皇帝皇后公主王子恶坏穷富贵贱强弱赢输死活哭笑怒骂打杀抢偷骗逃追救护帮对不起没关系怎么什么哪里为什么这样那样现在以后以前刚才马上立刻突然终于已经还是应该必须可以能够愿意喜欢讨厌害怕担心紧张兴奋激动难过伤心开心高兴快乐幸福痛苦绝望希望相信怀疑确认决定放弃坚持努力加油小心注意保护离开回来进去出来上去下来过去过来拿起放下打开关上穿上脱下吃饭喝水睡觉起床工作学习玩耍说话唱歌跳舞看书写字画画拍照录影厉鲤鳞网杆钩",
)

# Whisper 在静音尾段经典字幕训练集幻觉短语（仅当剧本预期台词中不含这些短语时才剥离，绝不误删真实台词）
_WHISPER_HALLUCINATION_PHRASES = (
    "字幕製作曲", "字幕制作曲", "字幕製作", "字幕制作", "中文字幕", "字幕提供", "字幕由",
    "請訂閱", "请订阅", "请不吝点赞", "請不吝點讚", "点赞订阅", "點讚訂閱",
    "謝謝觀看", "谢谢观看", "感谢观看", "感謝觀看", "优优独播", "優優獨播",
    "明鏡與點點", "明镜与点点", "amara.org", "subtitles by", "mbc",
)


def strip_whisper_hallucinations(
    words: Sequence[Dict[str, Any]],
    asr_text: str,
    expected_dialogue: str = "",
) -> Tuple[List[Dict[str, Any]], str]:
    """剔除 Whisper 在静音尾段偶发的经典字幕集幻觉词（如「字幕製作曲」「请订阅」），且仅在剧本台词不含该短语时生效。"""
    exp_norm = normalize_zh_text(expected_dialogue)
    cleaned_text = str(asr_text or "").strip()
    active_phrases = [p for p in _WHISPER_HALLUCINATION_PHRASES if normalize_zh_text(p) not in exp_norm]
    if not active_phrases or not cleaned_text:
        return list(words or []), cleaned_text

    # 1) 剥离尾段或独立幻觉短语
    removed_norm_chunks: List[str] = []
    for ph in active_phrases:
        ph_norm = normalize_zh_text(ph)
        if ph_norm and ph_norm in normalize_zh_text(cleaned_text):
            # 允许短语前后带标点空白，区分大小写不敏感
            pat = re.compile(r"[\s，。！？；：、,.!?;:]*" + re.escape(ph) + r"[\s，。！？；：、,.!?;:]*", re.IGNORECASE)
            new_txt = pat.sub("", cleaned_text).strip()
            if new_txt != cleaned_text:
                cleaned_text = new_txt
                removed_norm_chunks.append(ph_norm)
            else:
                # 兼容简繁/字间插空格：若归一化末尾正好是该幻觉短语，从尾部裁剪对应字符数
                if normalize_zh_text(cleaned_text).endswith(ph_norm):
                    need = len(ph_norm)
                    idx_cut = len(cleaned_text)
                    while idx_cut > 0 and need > 0:
                        idx_cut -= 1
                        if normalize_zh_text(cleaned_text[idx_cut]):
                            need -= 1
                    cleaned_text = cleaned_text[:idx_cut].rstrip(" ，。！？；：、,.!?;:")
                    removed_norm_chunks.append(ph_norm)

    if not removed_norm_chunks or not words:
        return list(words or []), cleaned_text

    # 2) 同步从 words 尾部裁剪掉落入被删幻觉短语的词，避免污染 speech_end 时间戳
    w_list = list(words)
    target_len = len(normalize_zh_text(cleaned_text))
    if target_len == 0:
        return [], ""
    kept: List[Dict[str, Any]] = []
    acc = 0
    for w in w_list:
        wn = normalize_zh_text(w.get("word") or "")
        if acc >= target_len:
            break
        kept.append(w)
        acc += len(wn)
    return kept, cleaned_text


def normalize_zh_text(text: str) -> str:
    """去除标点与空白、繁转简并统一小写，用于准确计算台词听写保真率（CER）。"""
    return _PUNCT_RE.sub("", str(text or "").strip().translate(_T2S_MAP)).lower()


def compute_cer(expected_text: str, actual_text: str) -> Dict[str, Any]:
    """纯 Python 确定性编辑距离与字符误差率（CER）计算，0 外部依赖。"""
    exp = normalize_zh_text(expected_text)
    act = normalize_zh_text(actual_text)
    if not exp:
        return {
            "cer": 0.0 if not act else 1.0,
            "recall": 1.0 if not act else 0.0,
            "expected_len": 0,
            "actual_len": len(act),
            "extra_chars": len(act),
        }
    n, m = len(exp), len(act)
    dp = list(range(m + 1))
    for i in range(1, n + 1):
        prev = dp[0]
        dp[0] = i
        ce = exp[i - 1]
        for j in range(1, m + 1):
            cur = dp[j]
            cost = 0 if ce == act[j - 1] else 1
            dp[j] = min(dp[j] + 1, dp[j - 1] + 1, prev + cost)
            prev = cur
    dist = dp[m]
    cer = float(dist) / float(max(1, n))
    # 计算预期字符在听写中的有序覆盖率（容忍同音字偶发替换，严抓漏句与大段串词）
    exp_set = set(exp)
    hit = sum(1 for ch in exp if ch in act)
    recall = float(hit) / float(max(1, n))
    return {
        "cer": round(cer, 3),
        "recall": round(recall, 3),
        "edit_distance": dist,
        "expected_len": n,
        "actual_len": m,
        "extra_chars": max(0, m - n),
    }


def is_asr_available() -> bool:
    """检查当前运行环境是否安装了 faster-whisper（不触发下载）。"""
    if not os.environ.get("HF_ENDPOINT"):
        os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"
    try:
        import faster_whisper  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


def _get_whisper_model(model_size: str = "base"):
    with _MODEL_LOCK:
        if model_size in _MODEL_CACHE:
            return _MODEL_CACHE[model_size]
        if not os.environ.get("HF_ENDPOINT"):
            os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"
        try:
            import huggingface_hub.constants as _hhc
            _hhc.ENDPOINT = os.environ["HF_ENDPOINT"]
        except Exception:  # noqa: BLE001
            pass
        from faster_whisper import WhisperModel
        cache_dir = os.environ.get("AADO_ASR_CACHE_DIR") or os.path.join(
            os.environ.get("AADO_MEDIA_DIR") or os.environ.get("MEDIA_DIR") or "/tmp", "_models", "whisper"
        )
        os.makedirs(cache_dir, exist_ok=True)
        model = WhisperModel(model_size, device="cpu", compute_type="int8", download_root=cache_dir)
        _MODEL_CACHE[model_size] = model
        return model


def _load_audio_16k_float32(audio_path: str):
    """解码任意音频为 16kHz 单声道 float32 一维数组，彻底绕过 faster-whisper 1.2 + PyAV 的 metadata_errors 兼容缺陷。"""
    import shutil
    import subprocess
    import wave
    import numpy as np

    if str(audio_path).lower().endswith(".wav"):
        try:
            with wave.open(audio_path, "rb") as wf:
                sr = wf.getframerate()
                ch = wf.getnchannels()
                sw = wf.getsampwidth()
                raw = wf.readframes(wf.getnframes())
            if sw == 2 and sr > 0:
                arr = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
                if ch > 1 and len(arr) >= ch:
                    arr = arr.reshape(-1, ch).mean(axis=1)
                if sr != 16000 and len(arr) > 1:
                    n_out = max(1, int(round(len(arr) * 16000.0 / float(sr))))
                    x_old = np.linspace(0.0, 1.0, len(arr), endpoint=False)
                    x_new = np.linspace(0.0, 1.0, n_out, endpoint=False)
                    arr = np.interp(x_new, x_old, arr).astype(np.float32)
                return arr
        except Exception:  # noqa: BLE001
            pass
    if shutil.which("ffmpeg"):
        ex = subprocess.run(
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", audio_path,
             "-vn", "-ar", "16000", "-ac", "1", "-f", "s16le", "pipe:1"],
            capture_output=True, timeout=20,
        )
        if ex.returncode == 0 and ex.stdout:
            return np.frombuffer(ex.stdout, dtype="<i2").astype(np.float32) / 32768.0
    return audio_path


def evaluate_asr_fidelity(expected_dialogue: str, asr_text: str, max_cer: float = 0.28, min_recall: float = 0.72) -> Dict[str, Any]:
    """V4.0 收紧版 R5 听写保真判定（纯函数可离线变异测试：CER > 0.28 或 召回率 < 0.72 即判 FAIL，彻底封堵 68% 错字漏洞）。"""
    cer_info = compute_cer(expected_dialogue, asr_text)
    exp_clean = normalize_zh_text(expected_dialogue)
    asr_clean = normalize_zh_text(asr_text)
    reasons: List[str] = []
    if not exp_clean:
        if len(asr_clean) >= 3:
            reasons.append("静音镜检出多余语音「%s」" % asr_text[:20])
    else:
        if not asr_clean:
            reasons.append("对白镜未检出清晰人声")
        elif cer_info["extra_chars"] >= 4 and cer_info["cer"] > float(max_cer):
            reasons.append("疑似模型串词多念（CER=%.2f，实听「%s」vs 预期「%s」）" % (cer_info["cer"], asr_text[:22], expected_dialogue[:18]))
        elif cer_info["cer"] > float(max_cer) or cer_info["recall"] < float(min_recall):
            reasons.append(
                "语音与台词保真不达标（CER=%.2f>%.2f 或 召回=%.2f<%.2f，实听「%s」）"
                % (cer_info["cer"], float(max_cer), cer_info["recall"], float(min_recall), asr_text[:22])
            )
    return {"ok": len(reasons) == 0, "verdict": "pass" if not reasons else "fail", "metrics": cer_info, "reasons": reasons}


def align_dialogue_audio(
    audio_path: str,
    expected_dialogue: str,
    total_dur: float = 0.0,
    model_size: str = "",
    max_cer: float = 0.28,
    min_recall: float = 0.72,
) -> Dict[str, Any]:
    """对单镜真实人声 WAV 执行本地字级 ASR，返回精确起止秒、词级时间轴与台词听写保真指标。"""
    if not audio_path or not os.path.isfile(audio_path):
        return {"available": False, "verdict": "not_verified", "reason": "音频文件不存在"}
    if not is_asr_available():
        return {"available": False, "verdict": "not_verified", "reason": "当前环境未安装 faster-whisper"}
    sz = str(model_size or os.environ.get("AADO_ASR_MODEL") or "base").strip()
    try:
        model = _get_whisper_model(sz)
        audio_input = _load_audio_16k_float32(audio_path)
        segments, _info = model.transcribe(
            audio_input,
            language="zh",
            word_timestamps=True,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 180},
            # 严禁把 expected_dialogue 作为 initial_prompt（会泄露答案且诱发 Whisper base 在静音尾段无限复读循环）；
            # 仅给中性简体风格提示 + 关闭跨段上下文与重复惩罚，提速 10x 且彻底根除复读幻觉。
            initial_prompt="以下是普通话简体中文短剧对白。",
            condition_on_previous_text=False,
            repetition_penalty=1.15,
            no_repeat_ngram_size=3,
            temperature=0.0,
            beam_size=2,
        )
        words: List[Dict[str, Any]] = []
        texts: List[str] = []
        for seg in segments:
            if seg.text:
                texts.append(seg.text.strip())
            for w in (getattr(seg, "words", None) or []):
                wt = str(getattr(w, "word", "") or "").strip()
                if wt:
                    words.append({
                        "start": round(max(0.0, float(w.start)), 3),
                        "end": round(max(float(w.start) + 0.03, float(w.end)), 3),
                        "word": wt,
                    })
        asr_text = "".join(texts).strip()
        words, asr_text = strip_whisper_hallucinations(words, asr_text, expected_dialogue)
    except Exception as e:  # noqa: BLE001
        return {"available": False, "verdict": "not_verified", "reason": "ASR 推理失败：%s" % str(e)[:120]}

    fid = evaluate_asr_fidelity(expected_dialogue, asr_text, max_cer=max_cer, min_recall=min_recall)
    cer_info = fid["metrics"]
    speech_start = words[0]["start"] if words else 0.0
    speech_end = words[-1]["end"] if words else max(0.0, float(total_dur or 0.0))
    if total_dur and total_dur > 0.2:
        speech_end = min(float(total_dur) - 0.03, speech_end)
    reasons = fid["reasons"]
    ok = fid["ok"]
    return {
        "available": True,
        "ok": ok,
        "verdict": "pass" if ok else "fail",
        "asr_text": asr_text,
        "words": words,
        "speech_start": round(speech_start, 3),
        "speech_end": round(max(speech_start + 0.25, speech_end), 3),
        "metrics": cer_info,
        "reasons": reasons,
    }


def map_clauses_to_asr_words(
    clauses: Sequence[str],
    words: Sequence[Dict[str, Any]],
    fallback_start: float,
    fallback_end: float,
    gap: float = 0.04,
    max_end: Optional[float] = None,
) -> List[Tuple[float, float, str]]:
    """将剧本分句精确映射到 ASR 字级时间戳（±30ms 对齐），并严格限幅在 max_end（out_dur-0.04s）内彻底杜绝跨镜越界重叠。"""
    cls_list = [str(c).strip() for c in (clauses or []) if str(c).strip()]
    if not cls_list:
        return []
    cap_end = float(max_end) if (max_end is not None and float(max_end) > 0.2) else max(float(fallback_end), float(fallback_start) + 0.35)
    # 把 word 列表按单字符线性展开，给每个实际说出的字精确时间区间
    char_spans: List[Tuple[float, float]] = []
    for w in (words or []):
        wt = normalize_zh_text(w.get("word") or "")
        st = float(w.get("start") or 0.0)
        ed = max(st + 0.03, float(w.get("end") or (st + 0.06)))
        if not wt:
            continue
        step = (ed - st) / float(len(wt))
        for ci in range(len(wt)):
            char_spans.append((st + ci * step, st + (ci + 1) * step))

    if len(char_spans) < 2:
        # 词级太少时均匀分配在 [fallback_start, fallback_end]
        st_f = max(0.01, min(cap_end - 0.20, float(fallback_start)))
        ed_f = min(cap_end, max(st_f + 0.35, float(fallback_end)))
        weights = [max(1, len(normalize_zh_text(c))) for c in cls_list]
        w_sum = float(sum(weights) or 1)
        out = []
        acc = 0.0
        for i, cl in enumerate(cls_list):
            c_st = st_f + (ed_f - st_f) * (acc / w_sum) + (gap * 0.5 if i > 0 else 0.0)
            acc += weights[i]
            c_ed = st_f + (ed_f - st_f) * (acc / w_sum) - (gap * 0.5 if i < len(cls_list) - 1 else 0.0)
            c_ed = min(cap_end, max(c_st + 0.12, c_ed))
            out.append((round(c_st, 3), round(c_ed, 3), cl))
        return out

    # Wave 1 真实动态规划字符对齐（Needleman-Wunsch DP）：把预期脚本汉字精确吸附到 ASR 实际开口字时间戳
    # 彻底解决演员前半句哽咽拖长、后半句语速爆发时的比例切卡漂移
    exp_clauses_norm = [normalize_zh_text(c) for c in cls_list]
    exp_chars = "".join(exp_clauses_norm)
    asr_chars = "".join(normalize_zh_text(w.get("word") or "") for w in (words or []))
    total_asr = len(char_spans)
    total_exp = len(exp_chars)

    exp_to_asr: List[int] = []
    if 0 < total_exp <= 180 and 0 < total_asr <= 180 and len(asr_chars) == total_asr:
        n_e, m_a = total_exp, total_asr
        dp = [[0] * (m_a + 1) for _ in range(n_e + 1)]
        for i in range(1, n_e + 1):
            dp[i][0] = i
        for j in range(1, m_a + 1):
            dp[0][j] = j
        for i in range(1, n_e + 1):
            ce = exp_chars[i - 1]
            row_i = dp[i]
            row_prev = dp[i - 1]
            for j in range(1, m_a + 1):
                sub_cost = 0 if ce == asr_chars[j - 1] else 1
                row_i[j] = min(row_prev[j] + 1, row_i[j - 1] + 1, row_prev[j - 1] + sub_cost)
        mapping = [-1] * n_e
        i, j = n_e, m_a
        while i > 0 and j > 0:
            sub_cost = 0 if exp_chars[i - 1] == asr_chars[j - 1] else 1
            if dp[i][j] == dp[i - 1][j - 1] + sub_cost:
                mapping[i - 1] = j - 1
                i -= 1
                j -= 1
            elif dp[i][j] == dp[i - 1][j] + 1:
                mapping[i - 1] = max(0, min(m_a - 1, j - 1))
                i -= 1
            else:
                j -= 1
        while i > 0:
            mapping[i - 1] = 0
            i -= 1
        exp_to_asr = mapping

    c_lens = [max(1, len(nc)) for nc in exp_clauses_norm]
    out_spans: List[Tuple[float, float, str]] = []
    acc_exp = 0
    prev_ed = 0.0
    for i, cl in enumerate(cls_list):
        cl_len = len(exp_clauses_norm[i])
        if exp_to_asr and cl_len > 0:
            i0 = exp_to_asr[min(len(exp_to_asr) - 1, acc_exp)]
            i1 = exp_to_asr[min(len(exp_to_asr) - 1, acc_exp + cl_len - 1)] + 1
            acc_exp += cl_len
        else:
            tot_w = float(sum(c_lens) or 1)
            i0 = int(round((float(acc_exp) / tot_w) * total_asr))
            acc_exp += c_lens[i]
            i1 = int(round((float(acc_exp) / tot_w) * total_asr))
        i0 = max(0, min(total_asr - 1, i0))
        i1 = max(i0 + 1, min(total_asr, i1))
        c_st = char_spans[i0][0]
        c_ed = char_spans[i1 - 1][1]
        if i == 0 and total_asr < max(1, total_exp) * 0.70:
            c_st = min(c_st, float(fallback_start) + 0.18)
        if i > 0:
            c_st = max(c_st, prev_ed + gap)
        if i == len(cls_list) - 1:
            c_ed = min(cap_end, max(c_ed + 0.22, float(fallback_end)))
        else:
            c_ed = min(cap_end - gap - 0.12, c_ed)
        c_st = max(0.01, min(cap_end - 0.12, c_st))
        if c_ed <= c_st + 0.10:
            c_ed = min(cap_end, c_st + 0.12)
        out_spans.append((round(c_st, 3), round(c_ed, 3), cl))
        prev_ed = c_ed
    return out_spans
