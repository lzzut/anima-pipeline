"""Local output index; no image is opened during directory scans."""
import hashlib
import io
import os
import re
import threading
import time
from pathlib import Path
from uuid import uuid4

from PIL import Image, ImageOps

from . import catalog

TYPES = {".png":"image/png", ".jpeg":"image/jpeg", ".jpg":"image/jpeg", ".webp":"image/webp", ".avif":"image/avif", ".bmp":"image/bmp"}
LEVELS = {"thumb":352, "preview":1440}
_CACHE_LIMIT = 768 * 1024 * 1024
_KEY_RE = re.compile(r"^[a-f0-9]{32}$")
_MAX_DELETE = 100
_SLOTS = threading.BoundedSemaphore(3)
_LOCKS = [threading.Lock() for _ in range(32)]
_INDEX_LOCK = threading.Lock()
_FILES = {}
_LAST_TRIM = 0


def _images(root, depth=0):
    try:
        with os.scandir(root) as entries:
            for item in entries:
                if item.name.startswith(".") or item.is_symlink():
                    continue
                try:
                    if item.is_dir(follow_symlinks=False):
                        if depth < 2 and not getattr(item, "is_junction", lambda: False)():
                            yield from _images(Path(item.path), depth+1)
                    elif item.is_file(follow_symlinks=False) and Path(item.name).suffix.lower() in TYPES:
                        yield Path(item.path), item.stat(follow_symlinks=False)
                except OSError:
                    continue
    except OSError:
        return


def _jobs(root):
    for path in root.glob("*/images/final.png"):
        try:
            if path.is_file() and path.resolve().is_relative_to(root):
                yield path, path.stat()
        except OSError:
            continue


def index(directory, jobs):
    roots = [("工作台", jobs.resolve(), True)]
    if directory:
        try:
            roots.append(("ComfyUI", (catalog.model_root(directory).parent / "output").resolve(), False))
        except (OSError, ValueError):
            pass
    items, lookup = [], {}
    for source, root, internal in roots:
        for path, stat in (_jobs(root) if internal else _images(root)):
            if not stat.st_size:
                continue
            key = hashlib.sha256(f"{path}|{stat.st_size}|{stat.st_mtime_ns}".encode()).hexdigest()[:32]
            if key in lookup:
                continue
            lookup[key] = root, path, stat.st_size, stat.st_mtime_ns
            relative = path.relative_to(root)
            folder = "" if internal or len(relative.parts)==1 else relative.parent.as_posix()
            name = path.parents[1].name[:12]+".png" if internal else path.name
            items.append([key, name, source, folder, stat.st_mtime_ns//1_000_000, stat.st_size,
                          int(getattr(stat, "st_birthtime", stat.st_ctime)*1000)])
    with _INDEX_LOCK:
        global _FILES
        _FILES = lookup
    return {"items":items, "configured":len(roots)>1, "version":1}


def clear():
    with _INDEX_LOCK:
        _FILES.clear()


def _find(key):
    with _INDEX_LOCK:
        entry = _FILES.get(key)
    if not entry:
        raise FileNotFoundError
    root, path, size, modified = entry
    stat = path.stat()
    if (stat.st_size,stat.st_mtime_ns)!=(size,modified) or not path.resolve().is_relative_to(root):
        raise FileNotFoundError
    return path


def _trim(folder):
    global _LAST_TRIM
    now = time.monotonic()
    with _INDEX_LOCK:
        if _LAST_TRIM and now-_LAST_TRIM<300:
            return
        _LAST_TRIM = now
    files = []
    for item in folder.glob("*.jpg"):
        try:
            stat=item.stat()
            files.append((stat.st_mtime_ns,stat.st_size,item))
        except OSError:
            continue
    total=sum(size for _,size,_ in files)
    if total > _CACHE_LIMIT:
        for _,size,item in sorted(files):
            if total < _CACHE_LIMIT*.8:
                break
            try:
                item.unlink()
                total-=size
            except OSError:
                continue


def preview(state, key, level):
    path=_find(key)
    if level=="full":
        return path, TYPES[path.suffix.lower()]
    if level not in LEVELS:
        raise FileNotFoundError
    folder=state/"gallery-cache"
    target=folder/f"{key}_{level}.jpg"
    with _LOCKS[int(key[:2],16)%len(_LOCKS)]:
        if not target.is_file():
            with _SLOTS:
                side=LEVELS[level]
                try:
                    with Image.open(path) as original:
                        if original.width*original.height > 48_000_000:
                            raise ValueError("原图过大，请直接打开原图")
                        original.draft("RGB",(side,side))
                        original.thumbnail((side,side),Image.Resampling.LANCZOS,reducing_gap=2)
                        image=ImageOps.exif_transpose(original).convert("RGB")
                        buffer=io.BytesIO()
                        image.save(buffer,"JPEG",quality=82 if level=="thumb" else 90)
                except Image.DecompressionBombError:
                    raise ValueError("原图过大，请直接打开原图") from None
                folder.mkdir(parents=True,exist_ok=True)
                temp=folder/(uuid4().hex+".tmp")
                try:
                    temp.write_bytes(buffer.getvalue())
                    temp.replace(target)
                finally:
                    temp.unlink(missing_ok=True)
                _trim(folder)
    return target, "image/jpeg"


def delete(state, keys):
    if not isinstance(keys, list) or not 1 <= len(keys) <= _MAX_DELETE:
        raise ValueError(f"每次请选择 1 至 {_MAX_DELETE} 张图片")
    unique = []
    seen = set()
    for key in keys:
        if not isinstance(key, str) or not _KEY_RE.fullmatch(key):
            raise ValueError("图片标识无效")
        if key not in seen:
            seen.add(key)
            unique.append(key)
    cache_dir = state / "gallery-cache"
    deleted, failed = [], []
    for key in unique:
        with _INDEX_LOCK:
            entry = _FILES.get(key)
        if not entry:
            failed.append({"key": key, "error": "图片不在当前索引中，请刷新图库"})
            continue
        root, path, size, modified = entry
        try:
            if path.is_symlink():
                failed.append({"key": key, "error": "拒绝删除符号链接文件"})
                continue
            stat = path.stat(follow_symlinks=False)
            if (stat.st_size, stat.st_mtime_ns) != (size, modified):
                failed.append({"key": key, "error": "文件已在磁盘变动，请刷新图库后重试"})
                continue
            if not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
                failed.append({"key": key, "error": "文件路径超出图库范围"})
                continue
            path.unlink()
            for level in LEVELS:
                (cache_dir / f"{key}_{level}.jpg").unlink(missing_ok=True)
            with _INDEX_LOCK:
                if _FILES.get(key) == entry:
                    _FILES.pop(key, None)
            deleted.append(key)
        except OSError:
            failed.append({"key": key, "error": "文件无法删除，可能已被移动、占用或无权限"})
    return {"deleted": deleted, "failed": failed}
