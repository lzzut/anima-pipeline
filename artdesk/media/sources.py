"""Hugging Face / Civitai 网络来源探测与 LoRA 限域下载；不访问浏览器凭据或 cookie。"""
from __future__ import annotations

import hashlib, json, math, os, re, shutil, tempfile
from contextlib import suppress
from itertools import islice
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urljoin, urlsplit

import httpx

from . import classify, imports

MAX_BYTES = 600 * 1024 * 1024
MAX_LORA_ASSET_BYTES = 2 * 1024 * 1024 * 1024
MAX_MODEL_ASSET_BYTES = imports.MAX_SIZE
MAX_HEADER = 8 * 1024 * 1024
MAX_RANK = 1024
MAX_REDIRECTS = 5
PROBE_TIMEOUT = 4.0
DOWNLOAD_TIMEOUT = httpx.Timeout(10.0, connect=10.0, read=60.0, write=30.0)
_EXT = ".safetensors"
_ASSET_EXTS = (".safetensors", ".gguf")
_DISK_MARGIN = 64 * 1024 * 1024
ASSET_FOLDERS = {
    "character": "loras/characters",
    "style": "loras/styles",
    "loras": "loras/characters",
    "diffusion_models": "diffusion_models",
    "checkpoints": "checkpoints",
    "text_encoders": "text_encoders",
    "vae": "vae",
    "controlnet": "controlnet",
    "model_patches": "model_patches",
    "upscale_models": "upscale_models",
    "clip_vision": "clip_vision",
}
_LORA_KINDS = {"character", "style", "loras"}
_GITHUB_PROBE = "https://api.github.com/rate_limit"
_SITE = {
    "hf": {"origin": "huggingface.co", "mirror": "hf-mirror.com", "probe": "/api/models?limit=1",
           "hosts": {"huggingface.co", "hf-mirror.com", "cdn-lfs.huggingface.co", "cdn-lfs.hf-mirror.com",
                     "cdn-lfs.hf.co", "cdn-lfs-us-1.hf.co", "cdn-lfs-eu-1.hf.co",
                     "cas-bridge.xethub.hf.co", "cas-server.xethub.hf.co", "transfer.xethub.hf.co"},
           "suffixes": (".xethub.hf.co",)},
    "civitai": {"origin": "civitai.com", "mirror": "civitai.red", "probe": "/api/v1/models?limit=1",
                "hosts": {"civitai.com", "www.civitai.com", "civitai.red", "www.civitai.red",
                          "image.civitai.com", "cdn.civitai.com"},
                "suffixes": (".r2.cloudflarestorage.com",)},
}


class _Unreachable(Exception):
    pass


class _NoAuth(httpx.Auth):
    def auth_flow(self, request):
        yield request


def _client(timeout):
    # trust_env=True 支持系统代理；no-op auth 阻止 httpx 读取 ~/.netrc；每跳新建 client 不共享 cookie。
    return httpx.Client(timeout=timeout, follow_redirects=False, trust_env=True,
                        auth=_NoAuth(), headers={"Accept-Encoding": "identity", "User-Agent": "ArtDesk/1.0"})


def _site(site):
    if not isinstance(site, str) or site not in _SITE: raise ValueError("不支持的站点，仅支持 hf 或 civitai。")
    return _SITE[site]


def probe(site) -> dict:
    cfg = _site(site)
    origin, mirror = (f"https://{cfg['origin']}{cfg['probe']}", f"https://{cfg['mirror']}{cfg['probe']}")
    origin_ok, reason = _probe(origin)
    mirror_ok, _ = _probe(mirror)
    if origin_ok: msg = "原站可用；" + ("公开镜像也可用。" if mirror_ok else "公开镜像暂不可用。")
    elif reason == "restricted": msg = "原站拒绝访问（可能需登录、权限、同意条款或稍后再试），请回官网处理，不要用镜像绕过。"
    elif reason == "network" and mirror_ok: msg = "原站网络不可达；匿名下载可尝试公开镜像。"
    elif reason == "network": msg = "原站和公开镜像均不可达，请检查网络或系统代理后重试。"
    else: msg = "原站检测未通过，请稍后重试或回官网查看。"
    return {"origin_ok": origin_ok, "mirror_ok": mirror_ok, "origin": origin, "mirror": mirror, "message": msg}


def _probe(url):
    try:
        with _client(httpx.Timeout(PROBE_TIMEOUT)) as client, client.stream("GET", url) as resp:
            if not 200 <= resp.status_code < 300:
                return False, "restricted" if resp.status_code in (401, 403, 429) else "http"
            head = next(islice(resp.iter_bytes(chunk_size=1024), 1), b"").lstrip()
            if not head.startswith((b"{",b"[")):
                return False, "http"
            return True, "ok"
    except (httpx.HTTPError, httpx.InvalidURL):
        return False, "network"


_WIN_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}
_SAFE_NAME = re.compile(r"^[^<>:\"/\\|?*\x00-\x1f\x7f]{1,180}\.safetensors$")


def _valid_seg(seg):
    return bool(seg) and seg not in (".", "..") and not any(c in "/\\" or ord(c) < 32 or ord(c) == 127 for c in seg)


def _safe_name(name):
    stem = name[:-len(_EXT)] if name.endswith(_EXT) else ""
    if (not _SAFE_NAME.fullmatch(name) or name.startswith(".")
            or stem.split(".")[0].strip().upper() in _WIN_RESERVED):
        raise ValueError("仅支持安全的 .safetensors LoRA 文件名，已拒绝。")
    return name


def _hf_target(target):
    try:
        p = urlsplit(target.strip()) if isinstance(target, str) else None
    except ValueError:
        p = None
    parts = [unquote(x) for x in p.path.split("/")[1:]] if p else []
    if not (p and p.scheme == "https" and p.netloc.lower() == "huggingface.co" and not p.query and not p.fragment
            and len(parts) >= 5 and parts[2] in ("resolve", "blob") and parts[3] == "main"
            and all(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}", x) for x in parts[:2])
            and all(_valid_seg(x) for x in parts[4:])):
        raise ValueError("仅支持 https://huggingface.co/组织/仓库/(resolve|blob)/main/文件.safetensors，且路径需安全。")
    path = "/" + "/".join(quote(x, safe="") for x in (*parts[:2], "resolve", "main", *parts[4:]))
    return {"origin": "https://huggingface.co" + path, "mirror": "https://hf-mirror.com" + path, "name": _safe_name(parts[-1])}


def _vid(value):
    text = str(value).strip() if not isinstance(value, bool) else ""
    if not re.fullmatch(r"[0-9]{1,20}", text) or int(text) <= 0: raise ValueError("C 站模型版本 ID 必须是正整数。")
    return str(int(text))


def _civ_urls(vid):
    api = f"/api/download/models/{vid}"
    return {"origin": "https://civitai.com" + api, "mirror": "https://civitai.red" + api, "name": f"civitai-{vid}.safetensors"}


def _civ_target(target):
    if isinstance(target, bool) or not isinstance(target, (int, str)): raise ValueError("C 站目标必须是模型版本 ID 或官方链接。")
    text = str(target).strip()
    if re.fullmatch(r"[0-9]{1,20}", text): return _civ_urls(_vid(text))
    m = re.fullmatch(r"(?:https://civitai\.com)?/api/download/models/([0-9]{1,20})/?", text)
    if m: return _civ_urls(_vid(m.group(1)))
    if not re.fullmatch(r"(?:https://civitai\.com)?/models/[0-9]{1,20}(?:/[^/?#]+)?\?[^#]*", text):
        raise ValueError("仅支持 C 站版本 ID、官方 /api/download/models/数字 或带 modelVersionId 的 models 页面链接。")
    vals = parse_qs(urlsplit(text).query, keep_blank_values=True).get("modelVersionId", [])
    if len(vals) != 1: raise ValueError("models 页面链接需携带唯一的 modelVersionId 参数。")
    return _civ_urls(_vid(vals[0]))


def download(site, target, *, token, origin_ok, directory, progress) -> dict:
    _site(site)
    spec = _hf_target(target) if site == "hf" else _civ_target(target)
    token = "" if token is None else token
    if not isinstance(token, str) or len(token)>1024 or any(not 33 <= ord(c) <= 126 for c in token.strip()):
        raise ValueError("访问令牌格式无效，请重新复制本机只读令牌。")
    token = token.strip()
    if token and (token.startswith("sk-") or (site == "civitai" and token.startswith("hf_"))):
        raise ValueError("请检查令牌所属站点，不能使用其他平台的密钥。")
    if token and not origin_ok:
        raise ValueError("使用访问令牌前必须先检测原站成功；请检查系统代理并回官网确认登录/权限，令牌不会发送给镜像。")
    try:
        root = Path(directory).resolve(strict=True)
    except (OSError, TypeError, RuntimeError):
        raise ValueError("下载目录无效或不存在，请选择本机已有文件夹。") from None
    if not root.is_dir(): raise ValueError("下载目录无效或不是文件夹。")
    if progress is not None and not callable(progress): raise ValueError("progress 必须是可调用回调。")
    name = _safe_name(spec["name"])
    if os.path.lexists(root / name): raise ValueError("目标文件已存在，已拒绝覆盖。")
    try:
        return _fetch(site, spec["origin"], True, name, token, root, progress)
    except _Unreachable:
        if token: raise ValueError("无法连接原站；使用访问令牌时不会改用镜像，请检查系统代理后重试。") from None
    try:
        return _fetch(site, spec["mirror"], False, name, "", root, progress)
    except _Unreachable:
        raise ValueError("无法连接原站和公开镜像，请检查网络或系统代理后重试。") from None


def _redirect(current, location, cfg):
    if not location or "\r" in location or "\n" in location:
        raise ValueError("下载重定向信息无效，已中止。")
    try:
        nxt = urlsplit(urljoin(current, location))
        host, port = (nxt.hostname or "").lower(), nxt.port
    except ValueError:
        raise ValueError("下载重定向地址无效，已中止。") from None
    allowed = host in cfg["hosts"] or any(host.endswith(s) and len(host) > len(s) for s in cfg["suffixes"])
    if nxt.scheme != "https" or not allowed or nxt.username or nxt.password or port not in (None, 443):
        raise ValueError("下载被重定向到不受信任的地址，已中止。请使用官网原始链接。")
    return nxt.geturl()


def _sha(headers, allow_etag):
    raw = headers.get("x-linked-etag") or (headers.get("etag") if allow_etag else "") or ""
    val = raw.strip().removeprefix("W/").strip().strip('"').lower()
    return val if re.fullmatch(r"[0-9a-f]{64}", val) else None


_HTTP_HINT = {
    401: "请回官网系统浏览器登录并确认授权/条款，再填入本机只读令牌重试；不要用镜像绕过。",
    403: "可能需登录、同意模型条款/申请权限，或令牌权限不足；请回官网处理，不要用镜像绕过。",
    429: "请求过于频繁，请稍后重试；不要用镜像绕过。",
    407: "系统代理要求认证，请检查本机代理设置后重试。",
}


def _fetch(site, url, official, name, token, root, progress):
    cfg, tmp, expected = _site(site), None, None
    try:
        for hop in range(MAX_REDIRECTS + 1):
            auth = {"Authorization": f"Bearer {token}"} if official and token and hop == 0 else {}
            with _client(DOWNLOAD_TIMEOUT) as client, client.stream("GET", url, headers=auth) as resp:
                if official and expected is None:
                    expected = _sha(resp.headers, resp.status_code == 200)
                if resp.status_code in (301, 302, 303, 307, 308):
                    if hop == MAX_REDIRECTS: raise ValueError("重定向次数过多，已中止下载。")
                    url = _redirect(url, resp.headers.get("location"), cfg)
                    continue
                if resp.status_code != 200:
                    hint = _HTTP_HINT.get(resp.status_code, "请核对官网链接、版本和权限，或稍后重试；不要用镜像绕过。")
                    raise ValueError(f"{'原站' if official else '镜像'}下载失败（HTTP {resp.status_code}）：{hint}")
                raw_len = resp.headers.get("content-length")
                if raw_len is not None and (not raw_len.strip().isdigit() or int(raw_len) > MAX_BYTES):
                    raise ValueError("文件大小无效或超过 600 MiB 限制，已中止下载。")
                declared = int(raw_len) if raw_len is not None else None
                fd, tmp = tempfile.mkstemp(prefix=".lora-", suffix=".part", dir=root)
                hasher, count = hashlib.sha256(), 0
                with os.fdopen(fd, "wb") as out:
                    for chunk in resp.iter_bytes(chunk_size=1024 * 1024):
                        count += len(chunk)
                        if count > MAX_BYTES: raise ValueError("文件超过 600 MiB 限制，已中止下载。")
                        hasher.update(chunk)
                        out.write(chunk)
                        if progress and chunk: progress(count, declared or 0)
                if (declared is not None and count != declared) or count == 0:
                    raise ValueError("下载数据不完整或为空，请重试。")
                break
        _validate_lora(tmp, count)
        digest = hasher.hexdigest()
        if expected is not None and digest != expected:
            raise ValueError("文件 SHA-256 与官方校验值不一致，已删除并中止下载。")
        final = root / name
        if os.path.lexists(final): raise ValueError("目标文件已存在，为避免覆盖已中止下载。")
        os.replace(tmp, final)
        tmp = None
        return {"file": name, "sha256": digest, "source": cfg["origin" if official else "mirror"]}
    except (httpx.InvalidURL, UnicodeError):
        raise ValueError("下载地址无效，已中止。") from None
    except httpx.HTTPError:
        raise _Unreachable() from None
    except OSError:
        raise ValueError("写入目标目录失败，请检查磁盘空间和目录权限。") from None
    finally:
        if tmp is not None:
            with suppress(OSError):
                os.unlink(tmp)


_TYPES = {"BOOL", "U8", "I8", "F8_E5M2", "F8_E4M3", "I16", "U16", "F16", "BF16", "I32", "U32", "F32", "I64", "U64", "F64"}
_LORA_KEY = re.compile(r"^(.*?)(?:\.)?(lora_down|lora_up|lora_A|lora_B)\.weight$")


def _validate_lora(path, size):
    with open(path, "rb") as fh:
        head = fh.read(8)
        hlen = int.from_bytes(head, "little") if len(head) == 8 else 0
        if not 2 <= hlen <= MAX_HEADER or 8 + hlen > size: raise ValueError("LoRA 文件头长度异常，已拒绝。")
        try: header = json.loads(fh.read(hlen).decode("utf-8"))
        except (UnicodeDecodeError, ValueError, RecursionError): raise ValueError("LoRA 文件头不是有效的 safetensors JSON，已拒绝。") from None
    if not isinstance(header, dict): raise ValueError("LoRA 文件头格式无效，已拒绝。")
    limit, pairs = size - 8 - hlen, {}
    slices = []
    for key, info in header.items():
        if key == "__metadata__": continue
        if not isinstance(info, dict): raise ValueError("LoRA 文件头字段缺失，已拒绝。")
        dtype, shape, offs = info.get("dtype"), info.get("shape"), info.get("data_offsets")
        if (not isinstance(dtype, str) or dtype not in _TYPES or not isinstance(shape, list)
                or not isinstance(offs, list) or len(offs) != 2 or any(type(x) is not int or x < 0 for x in shape)
                or any(type(x) is not int for x in offs) or not (0 <= offs[0] <= offs[1] <= limit)):
            raise ValueError("LoRA 文件头形状或偏移量无效，已拒绝。")
        unit = 1 if dtype.startswith("F8") or dtype in ("U8","I8","BOOL") else 2 if dtype.endswith("16") else 4 if dtype.endswith("32") else 8
        if len(shape) > 4 or offs[1] - offs[0] != math.prod(shape) * unit:
            raise ValueError("LoRA 声明的张量尺寸与文件内容不符。")
        slices.append(tuple(offs))
        shape = tuple(shape)
        if key == "alpha" or key.endswith(".alpha"): continue
        m = _LORA_KEY.match(key)
        if not m: raise ValueError("文件包含非 LoRA 权重张量，不是纯 LoRA 文件。")
        kind = "down" if m.group(2) in ("lora_down", "lora_A") else "up"
        slot = pairs.setdefault(m.group(1), {})
        if kind in slot: raise ValueError("LoRA 张量 key 重复，已拒绝。")
        slot[kind] = shape
    cursor = 0
    for start, end in sorted(slices):
        if start != cursor: raise ValueError("LoRA 数据范围不连续。")
        cursor = end
    if cursor != limit: raise ValueError("LoRA 文件数据不完整。")
    if not pairs: raise ValueError("文件中没有有效的 LoRA 张量。")
    for pair in pairs.values():
        down, up = pair.get("down"), pair.get("up")
        if (down is None or up is None or len(down) != len(up) or len(down) not in (2, 4) or down[0] != up[1]
                or not 1 <= down[0] <= MAX_RANK or any(x <= 0 for x in down + up)):
            raise ValueError("LoRA 张量不是成对受支持的低秩结构，已拒绝。")


def probe_github() -> dict:
    origin_ok, reason = _probe(_GITHUB_PROBE)
    if origin_ok:
        msg = "GitHub API 可达，可实时检索开源工作流与节点插件仓库。"
    elif reason == "restricted":
        msg = "GitHub API 暂时限流或拒绝访问，仍可使用内置节点清单与 HF/Civitai 检索。"
    else:
        msg = "GitHub API 暂不可达（如需检索开源仓库请检查系统代理）；内置清单仍可用。"
    return {"origin_ok": origin_ok, "mirror_ok": False, "origin": _GITHUB_PROBE, "mirror": "", "message": msg}


def probe_all() -> dict:
    return {"hf": probe("hf"), "civitai": probe("civitai"), "github": probe_github()}


def _safe_asset_name(name, kind):
    if not isinstance(name, str) or not name or name.startswith(".") or name.endswith((" ", ".")):
        raise ValueError("仅支持安全的 .safetensors / .gguf 文件名，已拒绝。")
    if len(name) > 210 or re.search(r'[<>:"/\\|?*\x00-\x1f\x7f]', name):
        raise ValueError("文件名含非法字符，已拒绝。")
    low = name.lower()
    if low.endswith((".ckpt", ".pth", ".pt", ".bin", ".pkl", ".pickle")):
        raise ValueError("为防止反序列化代码执行，暂不支持直接下载 .ckpt/.pth/.pt/.bin 文件；请仅下载 SafeTensors 或 GGUF，或回官方页面核验后手动放入对应目录。")
    ext = next((item for item in _ASSET_EXTS if low.endswith(item)), "")
    if not ext:
        raise ValueError("仅支持安全的 .safetensors 或 .gguf 权重文件，已拒绝。")
    stem = name[:-len(ext)]
    if stem.split(".")[0].strip().upper() in _WIN_RESERVED:
        raise ValueError("文件名属于系统保留名称，已拒绝。")
    if ext == ".gguf" and kind not in ("diffusion_models", "text_encoders"):
        raise ValueError("GGUF 格式仅允许下载到 diffusion_models 或 text_encoders 目录。")
    return name


def _hf_asset_target(target, kind):
    try:
        p = urlsplit(target.strip()) if isinstance(target, str) else None
    except ValueError:
        p = None
    host = (p.netloc or "").lower() if p else ""
    parts = [unquote(x) for x in p.path.split("/")[1:]] if p else []
    if not (p and p.scheme == "https" and host in ("huggingface.co", "hf-mirror.com")
            and not p.query and not p.fragment
            and len(parts) >= 5 and parts[2] in ("resolve", "blob")
            and re.fullmatch(r"[A-Za-z0-9._-]{1,64}", parts[3])
            and all(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}", x) for x in parts[:2])
            and all(_valid_seg(x) for x in parts[4:])):
        raise ValueError("仅支持 Hugging Face 或 hf-mirror.com 的标准权重链接（resolve/blob）。")
    rev = parts[3]
    path = "/" + "/".join(quote(x, safe="") for x in (*parts[:2], "resolve", rev, *parts[4:]))
    return {
        "origin": "https://huggingface.co" + path,
        "mirror": "https://hf-mirror.com" + path,
        "name": _safe_asset_name(parts[-1], kind),
    }


def _civ_asset_target(target, kind, filename=""):
    spec = _civ_target(target)
    if filename:
        spec["name"] = _safe_asset_name(filename, kind)
    else:
        spec["name"] = _safe_asset_name(spec["name"], kind)
    return spec


def _validate_asset_file(path, size, name, kind):
    if kind in _LORA_KINDS and name.lower().endswith(".safetensors"):
        try:
            _validate_lora(path, size)
            return
        except ValueError as err:
            with open(path, "rb") as fh:
                _, header = imports.read_header(fh, name, size)
            lowered = {k.lower() for k in (header or {}) if k != "__metadata__"}
            if classify.detect_lora(lowered) in ("lora", "locon", "lycoris"):
                return
            raise err
    with open(path, "rb") as fh:
        imports.read_header(fh, name, size)


def _fetch_asset(site, url, official, name, kind, token, root, max_bytes, expected_sha, progress):
    cfg, tmp, expected = _site(site), None, expected_sha
    try:
        for hop in range(MAX_REDIRECTS + 1):
            auth = {"Authorization": f"Bearer {token}"} if official and token and hop == 0 else {}
            with _client(DOWNLOAD_TIMEOUT) as client, client.stream("GET", url, headers=auth) as resp:
                if official and expected is None:
                    expected = _sha(resp.headers, resp.status_code == 200)
                if resp.status_code in (301, 302, 303, 307, 308):
                    if hop == MAX_REDIRECTS:
                        raise ValueError("重定向次数过多，已中止下载。")
                    url = _redirect(url, resp.headers.get("location"), cfg)
                    continue
                if resp.status_code != 200:
                    hint = _HTTP_HINT.get(resp.status_code, "请核对官网链接、版本和权限，或稍后重试；不要用镜像绕过。")
                    raise ValueError(f"{'原站' if official else '镜像'}下载失败（HTTP {resp.status_code}）：{hint}")
                raw_len = resp.headers.get("content-length")
                if raw_len is not None and (not raw_len.strip().isdigit() or int(raw_len) > max_bytes):
                    limit_mb = max_bytes / (1024 * 1024)
                    label = f"{limit_mb / 1024:.0f} GiB" if limit_mb >= 1024 else f"{limit_mb:.0f} MiB"
                    raise ValueError(f"文件大小无效或超过 {label} 限制，已中止下载。")
                declared = int(raw_len) if raw_len is not None else None
                free_bytes = shutil.disk_usage(root).free
                if declared is not None and free_bytes < declared + _DISK_MARGIN:
                    raise ValueError("目标磁盘剩余空间不足（需至少预留 64 MiB 缓冲），已中止下载。")
                if free_bytes < _DISK_MARGIN:
                    raise ValueError("目标磁盘剩余空间不足，已中止下载。")
                fd, tmp = tempfile.mkstemp(prefix=".asset-", suffix=".part", dir=root)
                hasher, count = hashlib.sha256(), 0
                with os.fdopen(fd, "wb") as out:
                    for chunk in resp.iter_bytes(chunk_size=1024 * 1024):
                        count += len(chunk)
                        if count > max_bytes:
                            raise ValueError("文件超出允许大小上限，已中止下载。")
                        hasher.update(chunk)
                        out.write(chunk)
                        if progress and chunk:
                            progress(count, declared or 0)
                if (declared is not None and count != declared) or count == 0:
                    raise ValueError("下载数据不完整或为空，请重试。")
                break
        _validate_asset_file(tmp, count, name, kind)
        digest = hasher.hexdigest()
        if expected is not None and digest != expected:
            raise ValueError("文件 SHA-256 与校验值不一致，已删除并中止下载。")
        final = root / name
        if os.path.lexists(final):
            raise ValueError("目标文件已存在，为避免覆盖已中止下载。")
        os.replace(tmp, final)
        tmp = None
        return {"filename": name, "kind": kind, "sha256": digest, "size": count,
                "source": cfg["origin" if official else "mirror"]}
    except (httpx.InvalidURL, UnicodeError):
        raise ValueError("下载地址无效，已中止。") from None
    except httpx.HTTPError:
        raise _Unreachable() from None
    except OSError:
        raise ValueError("写入目标目录失败，请检查磁盘空间和目录权限。") from None
    finally:
        if tmp is not None:
            with suppress(OSError):
                os.unlink(tmp)


def download_asset(site, kind, target, *, model_root, filename="", token="", origin_ok=False,
                   prefer="auto", expected_sha256="", progress=None) -> dict:
    _site(site)
    if kind not in ASSET_FOLDERS:
        raise ValueError("不支持的下载类型。")
    if prefer not in ("auto", "mirror", "origin"):
        raise ValueError("不支持的下载源策略。")
    token = "" if token is None else token
    if not isinstance(token, str) or len(token) > 1024 or any(not 33 <= ord(c) <= 126 for c in token.strip()):
        raise ValueError("访问令牌格式无效，请重新复制本机只读令牌。")
    token = token.strip()
    if token and (token.startswith("sk-") or (site == "civitai" and token.startswith("hf_"))):
        raise ValueError("请检查令牌所属站点，不能使用其他平台的密钥。")
    if token and not origin_ok:
        raise ValueError("使用访问令牌前必须先检测原站成功；令牌不会发送给镜像。")
    expected_sha = None
    if expected_sha256:
        cleaned = str(expected_sha256).strip().lower()
        if not re.fullmatch(r"[0-9a-f]{64}", cleaned):
            raise ValueError("expected_sha256 必须是 64 位十六进制摘要。")
        expected_sha = cleaned
    spec = _hf_asset_target(target, kind) if site == "hf" else _civ_asset_target(target, kind, filename=filename)
    name = _safe_asset_name(spec["name"], kind)
    try:
        base = Path(model_root).resolve(strict=True)
    except (OSError, TypeError, RuntimeError):
        raise ValueError("模型根目录无效或不存在，请先在右上角小齿轮配置 ComfyUI 目录。") from None
    destination = (base / ASSET_FOLDERS[kind]).resolve()
    if not destination.is_relative_to(base):
        raise ValueError("下载目录不在本机模型目录内，已拒绝。")
    destination.mkdir(parents=True, exist_ok=True)
    if os.path.lexists(destination / name):
        raise ValueError("目标文件已存在，已拒绝覆盖。")
    if progress is not None and not callable(progress):
        raise ValueError("progress 必须是可调用回调。")
    max_bytes = MAX_LORA_ASSET_BYTES if kind in _LORA_KINDS else MAX_MODEL_ASSET_BYTES
    if token:
        attempts = [(spec["origin"], True)]
    elif prefer == "origin":
        attempts = [(spec["origin"], True)]
    elif prefer == "mirror":
        attempts = [(spec["mirror"], False), (spec["origin"], True)]
    elif origin_ok:
        attempts = [(spec["origin"], True), (spec["mirror"], False)]
    else:
        attempts = [(spec["mirror"], False), (spec["origin"], True)]
    last_unreachable = False
    for url, official in attempts:
        try:
            result = _fetch_asset(site, url, official, name, kind, token if official else "",
                                  destination, max_bytes, expected_sha, progress)
            result["file"] = (Path(ASSET_FOLDERS[kind]) / name).as_posix()
            return result
        except _Unreachable:
            last_unreachable = True
            if token and official:
                raise ValueError("无法连接原站；使用访问令牌时不会改用镜像，请检查系统代理后重试。") from None
    if last_unreachable:
        raise ValueError("无法连接所选下载源，请检查网络或系统代理，或切换镜像/原站重试。")
    raise ValueError("下载未完成。")
