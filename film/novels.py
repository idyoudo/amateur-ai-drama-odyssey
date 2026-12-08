"""小说 TXT 导入：编码识别、章节/字数/作者/标题解析。"""
import codecs
import re

CJK_RE = re.compile(r"[一-鿿]")
CHAPTER_RE = re.compile(
    r"^\s*(?:第[0-9零〇一二三四五六七八九十百千万两]+[章回节卷部集][^\n]{0,40}"
    r"|Chapter\s+\d+[^\n]{0,60}"
    r"|\d{1,4}[、.．]\s*\S[^\n]{0,38})\s*$",
    re.I | re.M,
)
AUTHOR_RE = re.compile(r"(?:作\s*者|Author)\s*[:：]\s*(.+)")
SYNOPSIS_RE = re.compile(r"(?:【\s*(?:内容简介|简介|故事简介)\s*】|(?:内容简介|简介)\s*[:：])\s*\n?(.+)")


def extract_chapter_slice(text, episode=1, total_episodes=1, max_chars=2200):
    """按章节精确抽取第 episode 集对应的原著文本（无章节标记时按比例切分，控制 token 上限）。"""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return ""
    matches = list(CHAPTER_RE.finditer(text))
    if matches:
        n_ch = len(matches)
        ep = max(1, int(episode or 1))
        tot = max(1, int(total_episodes or 1))
        ch_start = min(n_ch - 1, int((ep - 1) * n_ch / float(tot)))
        ch_end = min(n_ch, max(ch_start + 1, int(ep * n_ch / float(tot))))
        s_pos = matches[ch_start].start()
        e_pos = matches[ch_end].start() if ch_end < n_ch else len(text)
        return text[s_pos:e_pos].strip()[:max_chars]
    tot = max(1, int(total_episodes or 1))
    chunk = max(max_chars, len(text) // tot)
    start = min(max(0, (max(1, int(episode or 1)) - 1) * chunk), max(0, len(text) - max_chars))
    return text[start:start + max_chars].strip()


def decode_bytes(data):
    """按常见中文编码依次尝试，并统一归一化换行为 \n；返回 (text, encoding)。"""
    if data.startswith(codecs.BOM_UTF16_LE) or data.startswith(codecs.BOM_UTF16_BE):
        try:
            return data.decode("utf-16").replace("\r\n", "\n").replace("\r", "\n"), "utf-16"
        except UnicodeDecodeError:
            pass
    for enc in ("utf-8-sig", "gb18030"):
        try:
            text = data.decode(enc)
            return text.replace("\r\n", "\n").replace("\r", "\n"), enc.replace("-sig", "")
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n"), "utf-8(replace)"


def _filename_title(filename):
    name = (filename or "未命名小说").rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    return re.sub(r"\.txt$", "", name, flags=re.I)[:80] or "未命名小说"


_GENRE_KEYWORDS = [
    ("治愈/成长", ("钓鱼", "童年", "小男孩", "乡下", "村庄", "爷爷", "奶奶", "外婆", "校园", "放学", "成长", "温暖", "阳光", "微笑", "春天")),
    ("奇幻/逆袭", ("魔法", "巫师", "霍格沃茨", "修炼", "灵气", "修仙", "仙界", "飞剑", "异能", "觉醒", "系统", "重生", "副本", "魔法学院", "魔杖")),
    ("古装/权谋", ("皇上", "太后", "王爷", "宰相", "朝堂", "宫廷", "嫡女", "庶女", "圣旨", "江湖", "镖局", "将军", "侯府")),
    ("都市/言情", ("总裁", "豪门", "离婚", "闪婚", "白月光", "替身", "霸总", "未婚夫", "婚约", "甜宠", "暗恋", "前夫")),
    ("科幻/末世", ("星际", "飞船", "机甲", "末世", "丧尸", "赛博", "人工智能", "量子", "时空", "废土", "基地")),
    ("悬疑/推理", ("命案", "尸体", "侦探", "凶手", "失忆", "密室", "法医", "刑警", "真相", "血迹", "嫌疑人", "失踪")),
]


def infer_genre(text, title=""):
    """基于原著前 3000 字做确定性题材分类（避免治愈/奇幻/言情小说全被硬编码为‘悬疑’）。"""
    probe = ("%s %s" % (title or "", (text or "")[:3000])).strip()
    if not probe:
        return "都市/剧情"
    best_g, best_score = "", 0
    for genre, kws in _GENRE_KEYWORDS:
        sc = sum(probe.count(k) for k in kws)
        if sc > best_score:
            best_g, best_score = genre, sc
    return best_g if best_score >= 2 else "都市/剧情"


def parse_novel(text, filename=""):
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = text.splitlines()
    nonempty = [(i, ln.strip()) for i, ln in enumerate(lines) if ln.strip()]
    chapter_titles = [m.group(0).strip() for m in CHAPTER_RE.finditer(text)]

    title = ""
    for _, ln in nonempty[:3]:
        if AUTHOR_RE.search(ln):
            continue
        if CHAPTER_RE.match(ln):
            break
        if 1 <= len(ln) <= 40:
            cleaned = re.sub(r"^[#*\s_~]+|[#*\s_~]+$", "", ln).strip("《》「」【】 \t")
            title = re.sub(r"^[#*\s_~]+|[#*\s_~]+$", "", cleaned).strip()
            break
    title = title or _filename_title(filename)

    author = ""
    for _, ln in nonempty[:40]:
        m = AUTHOR_RE.search(ln)
        if m:
            author = m.group(1).strip()[:60]
            break

    char_count = len(CJK_RE.findall(text))
    if char_count < 50:  # 英文/拼音文本按词计数
        char_count = len(re.findall(r"[A-Za-z0-9']+", text))
    words_wan = round(char_count / 10000.0, 1)

    logline = ""
    first_chapter = CHAPTER_RE.search(text)
    preamble = text[:first_chapter.start()] if first_chapter else text[:1200]
    syn_m = SYNOPSIS_RE.search(preamble)
    if syn_m:
        logline = " ".join(syn_m.group(1).split())[:120]
    body = text[first_chapter.end():] if first_chapter else text
    if not logline:
        for para in re.split(r"\n\s*\n", body):
            p = " ".join(para.split())
            if not p or p == title or AUTHOR_RE.search(p) or CHAPTER_RE.match(p):
                continue
            if len(p) >= 20:
                logline = p[:120]
                break

    start = 0
    if first_chapter:
        start = first_chapter.end()
    excerpt = " ".join(text[start:start + 400].split())[:300]
    if not logline:
        logline = excerpt[:120]

    return {
        "title": title,
        "author": author,
        "chapters": max(1, len(chapter_titles)),
        "chapter_count_raw": len(chapter_titles),
        "chapter_titles": chapter_titles[:200],
        "char_count": char_count,
        "words_wan": words_wan,
        "logline": logline,
        "excerpt": excerpt,
        "inferred_genre": infer_genre(text, title=title),
    }
