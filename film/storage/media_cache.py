"""媒体资产本地持久化缓存（防百炼/供应商 24h 临时签名链接过期）。

将外部生成的图片 / 视频 / 配音 URL 按内容 sha256 原子落盘到 MEDIA_DIR，
对外统一暴露稳定相对路径 `/media/{kind}/{sha[:2]}/{sha}{ext}`。
"""
import base64
import hashlib
import ipaddress
import mimetypes
import os
import socket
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


_MAX_REMOTE_MEDIA_BYTES = 200 * 1024 * 1024  # 200 MB 流式防 OOM 上限
_BLOCKED_HOSTS = frozenset({
    "localhost", "localhost.localdomain", "metadata.google.internal",
    "metadata.goog", "instance-data",
})


def _is_private_or_local_ip(ip_str):
    try:
        ip = ipaddress.ip_address(str(ip_str).strip("[]"))
    except ValueError:
        return False
    return bool(
        ip.is_private or ip.is_loopback or ip.is_link_local
        or ip.is_multicast or ip.is_reserved or ip.is_unspecified
    )


def is_safe_remote_url(u):
    """SSRF 护栏：仅允许公网 http(s) URL，拒绝 localhost / 私有网段 / 云元数据 169.254.169.254。"""
    s = str(u or "").strip()
    try:
        p = urlparse(s)
    except Exception:  # noqa: BLE001
        return False
    if p.scheme not in ("http", "https") or not p.hostname:
        return False
    host = p.hostname.strip().lower()
    if host in _BLOCKED_HOSTS or host.endswith(".local") or host.endswith(".internal"):
        return False
    if _is_private_or_local_ip(host):
        return False
    try:
        infos = socket.getaddrinfo(host, p.port or (443 if p.scheme == "https" else 80), type=socket.SOCK_STREAM)
        for info in infos:
            addr = info[4][0]
            if _is_private_or_local_ip(addr):
                return False
    except OSError:
        pass
    return True


def is_path_within_media_dir(path):
    """LFI 护栏：严格校验路径经 realpath 归一化后位于 media_dir() 内。"""
    if not path:
        return False
    try:
        root = os.path.realpath(media_dir())
        target = os.path.realpath(str(path))
        return os.path.commonpath([root, target]) == root and os.path.isfile(target)
    except Exception:  # noqa: BLE001
        return False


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


def persist_remote_media(url, kind="image", default_ext=".png", timeout=90, retries=3, strict=False):
    """拉取远程临时媒体（或解码 data:image/...;base64,...）并按 sha256 原子落盘，带指数退避重试；strict=True 时失败抛错绝不把过期链接写入库。"""
    import time as _t
    s = str(url or "").strip()
    if not s or s.startswith("/media/"):
        return s
    k = kind if kind in _SAFE_KINDS else "media"
    data = b""
    ext = default_ext
    last_err = ""
    if s.startswith("data:") and ";base64," in s:
        try:
            header, b64_part = s.split(";base64,", 1)
            mime = header[len("data:"):].strip().lower()
            ext = _EXT_BY_CT.get(mime, default_ext)
            data = base64.b64decode(b64_part)
        except Exception as e:  # noqa: BLE001
            last_err = "data URI base64 解码失败：%s" % str(e)[:100]
            data = b""
    elif not is_remote_url(s):
        return s
    elif not is_safe_remote_url(s):
        last_err = "拒绝访问内网/本地或非法远程 URL（SSRF 拦截）"
    else:
        for att in range(max(1, int(retries))):
            try:
                import httpx
                with httpx.Client(trust_env=False, timeout=timeout, follow_redirects=True) as client:
                    if hasattr(client, "stream"):
                        with client.stream("GET", s) as r:
                            if r.status_code == 200:
                                cl_hdr = r.headers.get("content-length")
                                if cl_hdr and cl_hdr.isdigit() and int(cl_hdr) > _MAX_REMOTE_MEDIA_BYTES:
                                    last_err = "远程文件超过大小上限(%dMB)" % (_MAX_REMOTE_MEDIA_BYTES // (1024 * 1024))
                                    break
                                buf = bytearray()
                                too_big = False
                                for chunk in r.iter_bytes():
                                    buf.extend(chunk)
                                    if len(buf) > _MAX_REMOTE_MEDIA_BYTES:
                                        too_big = True
                                        break
                                if too_big:
                                    last_err = "远程文件流超过大小上限(%dMB)" % (_MAX_REMOTE_MEDIA_BYTES // (1024 * 1024))
                                    break
                                if buf:
                                    data = bytes(buf)
                                    ext = _guess_ext(s, r.headers.get("content-type", ""), default_ext)
                                    break
                            last_err = "HTTP %d" % r.status_code
                    else:
                        r = client.get(s)
                        if r.status_code == 200 and r.content and len(r.content) <= _MAX_REMOTE_MEDIA_BYTES:
                            data = r.content
                            ext = _guess_ext(s, r.headers.get("content-type", ""), default_ext)
                            break
                        last_err = "HTTP %d (bytes=%d)" % (r.status_code, len(r.content or b""))
            except Exception as e:  # noqa: BLE001
                last_err = str(e)[:120]
            if att + 1 < retries:
                _t.sleep(min(6.0, 0.8 * (2 ** att)))
    if not data:
        if strict:
            raise RuntimeError("远程媒体持久化下载失败(%s)：%s" % (k, last_err or "空响应"))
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
        except Exception as e:  # noqa: BLE001
            try:
                os.unlink(tmp)
            except OSError:
                pass
            if strict:
                raise RuntimeError("本地媒体原子落盘失败：%s" % str(e)[:120])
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
