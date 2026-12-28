"""Anonymous, proxy-independent transport for public character LoRAs."""
import hashlib
import json
import re
import time
from urllib.parse import quote, unquote, urljoin, urlsplit

import httpx

CIVIT = ("civitai.red", "civitai.com")
HUB = ("hf-mirror.com", "huggingface.co")
MAX_FILE = 512 * 1024 * 1024
PART = 2 * 1024 * 1024
_backoff = {}


class Unavailable(RuntimeError):
    """No working public source within the current request budget."""


class Restricted(Unavailable):
    """The publisher requires authorization."""


def client():
    return httpx.Client(trust_env=False, follow_redirects=False, timeout=httpx.Timeout(12, connect=4),
                        headers={"Accept-Encoding": "identity"})


def _host(url):
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    if (parsed.scheme != "https" or parsed.port not in (443, None)
            or parsed.username is not None or parsed.password is not None
            or not (host in (*CIVIT, *HUB, "civitaiarchive.com")
                    or host.endswith((".civitai.com", ".civitai.red", ".r2.cloudflarestorage.com",
                                      ".hf.co", ".huggingface.co")))):
        raise ValueError("不支持的 LoRA 下载域名")
    return host


def _status(reply, host):
    if reply.status_code in (401, 403):
        raise Restricted("该来源要求登录或拒绝请求")
    if reply.status_code == 429:
        retry = reply.headers.get("retry-after", "")
        delay = int(retry) if retry.isdecimal() and len(retry) < 7 else 180
        _backoff[host] = time.monotonic() + min(3600, max(delay, 30))
        raise Unavailable("来源限流")
    reply.raise_for_status()


def request_json(session, hosts, path, params=None):
    for host in hosts:
        if time.monotonic() < _backoff.get(host, 0):
            continue
        try:
            reply = session.get("https://" + host + path, params=params)
            _status(reply, host)
            data = reply.json()
            if not isinstance(data, (list, dict)):
                raise ValueError("invalid JSON response")
            return data
        except Restricted:
            raise
        except httpx.TransportError:
            _backoff[host] = time.monotonic() + 90
        except (httpx.HTTPError, ValueError, Unavailable):
            continue
    raise Unavailable("公开元数据接口暂不可用")


def transfer(session, url, destination, digest, deadline):
    """Use a single short-lived redirect per file. Verify every byte range."""
    expected_size = None
    offset = 0
    checksum = hashlib.sha256()
    redirects = 0
    if destination.is_symlink():
        raise ValueError("临时文件路径非法")
    if destination.is_file():
        if destination.stat().st_size > MAX_FILE:
            raise ValueError("临时文件大小非法")
        with destination.open("rb") as existing:
            for block in iter(lambda: existing.read(PART), b""):
                offset += len(block)
                checksum.update(block)
        if checksum.hexdigest() == digest.lower():
            return "verified-cache"
    with destination.open("ab") as stream:
        while expected_size is None or offset < expected_size:
            host = _host(url)
            if time.monotonic() >= deadline or _backoff.get(host, 0) > time.monotonic():
                raise Unavailable("下载时间已到或来源限流")
            end = min(offset + PART, expected_size or MAX_FILE) - 1
            with session.stream("GET", url, headers={"Range": f"bytes={offset}-{end}"}) as reply:
                if reply.is_redirect:
                    redirects += 1
                    if redirects > 4:
                        raise Unavailable("重定向过多")
                    url = urljoin(url, reply.headers["location"])
                    continue
                _status(reply, host)
                if reply.status_code == 206:
                    match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", reply.headers.get("content-range", ""))
                    if not match:
                        raise ValueError("缺少区段边界")
                    start, last, size = map(int, match.groups())
                    if start != offset or not start <= last <= end or last >= size:
                        raise ValueError("错误的区段边界")
                    if last != min(end, size - 1):
                        raise ValueError("服务器截短了区段")
                    stop = last + 1
                elif reply.status_code == 200:
                    size = stop = int(reply.headers.get("content-length", 0))
                    if offset:
                        stream.seek(0)
                        stream.truncate()
                        offset = 0
                        checksum = hashlib.sha256()
                else:
                    raise ValueError("不支持区段续传")
                if not 8 < size <= MAX_FILE or expected_size not in (None, size):
                    raise ValueError("权重大小不符")
                expected_size = size
                for block in reply.iter_raw():
                    if time.monotonic() >= deadline:
                        raise Unavailable("下载超时")
                    offset += len(block)
                    if offset > stop:
                        raise ValueError("数据超出区段")
                    stream.write(block)
                    checksum.update(block)
                if offset != stop:
                    raise ValueError("未收到完整区段")
    if checksum.hexdigest() != digest.lower():
        raise ValueError("SHA-256 不匹配")
    return host

def _hub_path(repo, revision, path):
    if not isinstance(repo, str) or not re.fullmatch(r"[\w.-]+/[\w.-]+", repo, re.ASCII):
        raise ValueError("无效 HF 仓库")
    if not isinstance(revision, str) or not re.fullmatch(r"(?:[0-9a-f]{40}|main)", revision):
        raise ValueError("无效 HF 版本")
    if (not isinstance(path, str) or not path.lower().endswith(".safetensors")
            or any(piece in ("", ".", "..") for piece in (repo + "/" + path).split("/"))
            or any(symbol in path for symbol in ("\\", "\x00", "?", "#", "%", ":"))):
        raise ValueError("无效 HF 文件路径")
    return "/" + repo + "/resolve/" + revision + "/" + quote(path, safe="/")


def _public_copies(session, record):
    version = int(record["version_id"])
    model = int(record["model_id"])
    page = session.get(f"https://civitaiarchive.com/models/{model}", params={"modelVersionId": version})
    _status(page, "civitaiarchive.com")
    marker = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', page.text, re.S)
    if not marker:
        return []
    details = json.loads(marker[1])["props"]["pageProps"]["model"]["version"]
    if str(details.get("id")) != str(version) or str(details.get("model_id")) != str(model):
        return []
    paths = []
    for item in details.get("files", []):
        if (str(item.get("id")) != str(record["file_id"]) or item.get("deleted_at")
                or str(item.get("model_version_id")) != str(version)
                or str(item.get("sha256")).lower() != record["sha256"].lower()):
            continue
        for link in item.get("mirrors", []):
            location = urlsplit(link.get("url", ""))
            if location.scheme != "https" or location.netloc != "huggingface.co":
                continue
            parts = unquote(location.path).strip("/").split("/", 4)
            if len(parts) != 5 or parts[2] != "resolve":
                continue
            try:
                path = _hub_path("/".join(parts[:2]), parts[3], parts[4])
            except ValueError:
                continue
            if path not in paths:
                paths.append(path)
    return paths[:3]


def _try(session, url, destination, digest, deadline):
    try:
        return transfer(session, url, destination, digest, deadline)
    except Restricted:
        destination.unlink(missing_ok=True)
        raise
    except (KeyError, ValueError, httpx.HTTPError, Unavailable) as error:
        if isinstance(error, (KeyError, ValueError)) or not destination.exists() or not destination.stat().st_size:
            destination.unlink(missing_ok=True)
        if isinstance(error, httpx.TransportError):
            failed = error.request.url.host if getattr(error, "_request", None) is not None else _host(url)
            _backoff[failed] = time.monotonic() + 60
        return None


def download(session, record, destination, *, timeout=300):
    deadline = time.monotonic() + timeout
    digest = record["sha256"]
    if "repo" in record:
        paths = [_hub_path(record["repo"], record["revision"], record["path"])]
    else:
        version = int(record["version_id"])
        for host in CIVIT:
            endpoint = f"https://{host}/api/download/models/{version}?type=Model&format=SafeTensor"
            origin = _try(session, endpoint, destination, digest, deadline)
            if origin:
                return origin
        if time.monotonic() >= deadline:
            raise Unavailable("本次下载预算已用完")
        paths = _public_copies(session, record)
    for path in paths:
        for host in HUB:
            if time.monotonic() >= deadline:
                break
            origin = _try(session, "https://" + host + path, destination, digest, deadline)
            if origin:
                return host
    raise Unavailable("未找到能够通过摘要校验的公开文件")

def hf_records(session, name, series, stage):
    from .hf_candidates import candidates as match_hub
    query = " ".join(str(name).split("(")[0].strip("_ ").replace("_", " ").split())
    if not query or len(query) > 80:
        return []
    models = request_json(session, HUB, "/api/models", {"search": query, "limit": 40,
                                                        "full": "true", "cardData": "true"})
    if not isinstance(models, list):
        raise Unavailable("HF 检索未返回清单")
    results = []
    inspected = 0
    for row in models:
        if not isinstance(row, dict) or row.get("private") or row.get("gated") or row.get("disabled"):
            continue
        repo = row.get("id", "")
        if not isinstance(repo, str) or not re.fullmatch(r"[\w.-]+/[\w.-]+", repo, re.ASCII) or ".." in repo:
            continue
        card = row.get("cardData") or {}
        if not isinstance(card, dict) or not card.get("base_model"):
            continue
        if not (card.get("trigger_words") or card.get("instance_prompt")):
            continue
        inspected += 1
        if inspected > 4:
            break
        try:
            info = request_json(session, HUB, "/api/models/" + repo, {"blobs": "true"})
        except Unavailable:
            continue
        if isinstance(info, dict) and info.get("id") == repo:
            results.extend(match_hub(info, stage, name, series))
    return results
