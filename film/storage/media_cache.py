"""媒体资产本地持久化缓存（防百炼/供应商 24h 临时签名链接过期）。

将外部生成的图片 / 视频 / 配音 URL 按内容 sha256 原子落盘到 MEDIA_DIR，
对外统一暴露稳定相对路径 `/media/{kind}/{sha[:2]}/{sha}{ext}`。
"""
import base64
import hashlib
import mimetypes
import os
import tempfile
from urllib.parse import urlparse

_EXT_BY_CT = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/webp": ".webp",
    "video/mp4": ".mp4",
    "video/quicktime": ".mov",
    "video/webm": ".webm",
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/ogg": ".ogg",
}

_SAFE_KINDS = ("image", "video", "audio", "portrait", "episode", "media")


def media_dir():
    d = os.environ.get("MEDIA_DIR", "").strip()
    if d:
        return d
    return os.path.join(os.getcwd(), "out", "media_cache")


def is_media_url(u):
    s = str(u or "").strip()
    return s.startswith(("http://", "https://", "/media/"))


def is_remote_url(u):
    s = str(u or "").strip()
    return s.startswith(("http://", "https://"))


def _guess_ext(url, content_type, default_ext):
    ct = (content_type or "").split(";", 1)[0].strip().lower()
    if ct in _EXT_BY_CT:
        return _EXT_BY_CT[ct]
    path = urlparse(url or "").path
    _, ext = os.path.splitext(path)
    ext = ext.lower()
    if ext in (".png", ".jpg", ".jpeg", ".webp", ".mp4", ".mov", ".webm", ".mp3", ".wav", ".ogg"):
        return ".jpg" if ext == ".jpeg" else ext
    return default_ext


def persist_remote_media(url, kind="image", default_ext=".png", timeout=90):
    """拉取远程临时媒体并按 sha256 原子落盘，返回稳定 `/media/...` 路径；失败回退原 URL。"""
    s = str(url or "").strip()
    if not s or s.startswith("/media/") or not is_remote_url(s):
        return s
    k = kind if kind in _SAFE_KINDS else "media"
    try:
        import httpx
        with httpx.Client(trust_env=False, timeout=timeout, follow_redirects=True) as client:
            r = client.get(s)
            if r.status_code != 200 or not r.content:
                return s
            data = r.content
            ext = _guess_ext(s, r.headers.get("content-type", ""), default_ext)
    except Exception:  # noqa: BLE001
        return s

    digest = hashlib.sha256(data).hexdigest()
    root = media_dir()
    sub = os.path.join(root, k, digest[:2])
    os.makedirs(sub, exist_ok=True)
    fname = "%s%s" % (digest, ext)
    dst = os.path.join(sub, fname)
    if not os.path.exists(dst):
        fd, tmp = tempfile.mkstemp(prefix=".tmp_", dir=sub)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            os.replace(tmp, dst)
        except Exception:  # noqa: BLE001
            try:
                os.unlink(tmp)
            except OSError:
                pass
            return s
    return "/media/%s/%s/%s" % (k, digest[:2], fname)


def persist_local_media(src_path, kind="episode", default_ext=".mp4"):
    """将本地生成文件按内容 sha256 原子归档到 MEDIA_DIR，返回 `/media/{kind}/{sha[:2]}/{sha}{ext}`。"""
    if not src_path or not os.path.isfile(src_path):
        return ""
    k = kind if kind in _SAFE_KINDS else "media"
    _, ext = os.path.splitext(src_path)
    ext = (ext or default_ext).lower()
    h = hashlib.sha256()
    with open(src_path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    digest = h.hexdigest()
    root = media_dir()
    sub = os.path.join(root, k, digest[:2])
    os.makedirs(sub, exist_ok=True)
    fname = "%s%s" % (digest, ext)
    dst = os.path.join(sub, fname)
    if not os.path.exists(dst):
        import shutil
        fd, tmp = tempfile.mkstemp(prefix=".tmp_", dir=sub)
        os.close(fd)
        try:
            shutil.copyfile(src_path, tmp)
            os.replace(tmp, dst)
        except Exception:  # noqa: BLE001
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
    return "/media/%s/%s/%s" % (k, digest[:2], fname)


def local_media_path(rel_path):
    """把 `/media/...` 或相对路径解析为安全本地路径，防目录穿越。"""
    rel = str(rel_path or "").strip()
    if rel.startswith("/media/"):
        rel = rel[len("/media/"):]
    rel = rel.lstrip("/")
    if not rel or ".." in rel.split("/"):
        return None
    root = os.path.realpath(media_dir())
    full = os.path.realpath(os.path.join(root, rel))
    if not (full == root or full.startswith(root + os.sep)):
        return None
    return full if os.path.isfile(full) else None


def resolve_for_provider(url, allow_data_uri=True):
    """将 `/media/...` 转为供应商可访问的公网 URL（配置 PUBLIC_BASE_URL）或图像 data URI。"""
    s = str(url or "").strip()
    if not s.startswith("/media/"):
        return s
    base = (os.environ.get("AADO_PUBLIC_BASE_URL") or os.environ.get("PUBLIC_BASE_URL") or "").strip().rstrip("/")
    if base:
        return base + s
    if allow_data_uri:
        p = local_media_path(s)
        if p and os.path.getsize(p) <= 6 * 1024 * 1024:
            mime, _ = mimetypes.guess_type(p)
            if mime and mime.startswith("image/"):
                with open(p, "rb") as f:
                    b64 = base64.b64encode(f.read()).decode("ascii")
                return "data:%s;base64,%s" % (mime, b64)
    return s
