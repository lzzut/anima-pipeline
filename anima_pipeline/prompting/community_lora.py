"""Read public character adapter metadata, then check only the selected file."""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import struct
import time
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from uuid import uuid4

import httpx

from anima_pipeline import config as cfg
from .community_match import candidates, unique_count
from .model_scope import identity_key

FAMILIES = {
    "Anima": ("base", "anima29", "anima38", "gem"),
    "Krea 2": ("krea", "turbo", "raw"),
    "MOSS Image": ("moss", "moss_turbo", "layout"),
    "Illustrious": ("nova_xl",),
    "SDXL 1.0": ("animagine_xl",),
}
ENDPOINT = "https://civitai.com/api/v1/models"
CACHE_TTL = 86400
MAX_FILE = 512 * 1024 * 1024


def cache_root():
    return Path(os.getenv("SCENE_COMMUNITY_DIR", Path(cfg.BASE) / "output" / "community"))


def enabled():
    return os.environ.get("SCENE_COMMUNITY", "0").strip().lower() in ("1", "on", "true")


def _snapshot_path(family):
    return cache_root() / (family.replace(" ", "_") + ".json")


def snapshot(family):
    try:
        value = json.loads(_snapshot_path(family).read_text(encoding="utf8"))
        if (value["family"] != family or value["version"] != 2
                or not 0 <= time.time() - value["fetched"] < CACHE_TTL):
            return {}
        return value["records"]
    except (ValueError, TypeError, KeyError, OSError):
        return {}


def refresh(client, family, *, pages=3):
    records = {stage: [] for stage in FAMILIES[family]}
    params = {"types": "LORA", "tag": "character", "baseModels": family, "limit": 100, "nsfw": "false"}
    seen = set()
    for _ in range(min(6, max(1, pages))):
        result = client.get(ENDPOINT, params=params)
        result.raise_for_status()
        body = result.json()
        items = body["items"]
        if not isinstance(items, list):
            raise ValueError("invalid community response")
        for stage in records:
            records[stage].extend(candidates(items, stage))
        cursor = (body.get("metadata") or {}).get("nextCursor")
        if not cursor or cursor in seen or not items:
            break
        seen.add(cursor)
        params["cursor"] = cursor
    path = _snapshot_path(family)
    path.parent.mkdir(exist_ok=True, parents=True)
    temp = path.with_suffix("." + uuid4().hex + ".tmp")
    temp.write_text(json.dumps(dict(version=2, family=family, fetched=time.time(), records=records),
                               ensure_ascii=False), encoding="utf8")
    temp.replace(path)
    return records


def index(stages, *, force=False, pages=3):
    records = {}
    if not enabled():
        return records
    with httpx.Client(timeout=httpx.Timeout(9, connect=4), follow_redirects=False) as client:
        for family, group in FAMILIES.items():
            if not set(group).intersection(stages):
                continue
            current = {} if force else snapshot(family)
            if not current:
                try:
                    current = refresh(client, family, pages=pages)
                except (OSError, ValueError, KeyError, TypeError, httpx.HTTPError) as exc:
                    print(f"[社区] {family} 未能核实：{type(exc).__name__}，不开放该底模的范围")
                    continue
            records.update(current)
    return records


def totals(records):
    return {stage: unique_count(rows) for stage, rows in records.items()}


def _approved_url(url):
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    return (parsed.scheme == "https" and parsed.port in (None, 443) and not parsed.username
            and not parsed.password and (host == "civitai.com" or host.endswith(".civitai.com")
            or host.endswith(".civitai.red") or host.endswith(".r2.cloudflarestorage.com")))


def _download(client, record, destination):
    version = int(record["version_id"])
    url = f"https://civitai.com/api/download/models/{version}?type=Model&format=SafeTensor"
    for _ in range(4):
        if not _approved_url(url):
            raise ValueError("下载源不在许可域名中")
        with client.stream("GET", url, follow_redirects=False) as response:
            if response.is_redirect:
                url = urljoin(url, response.headers["location"])
                continue
            response.raise_for_status()
            if int(response.headers.get("content-length", 0)) > MAX_FILE:
                raise ValueError("文件过大")
            digest = hashlib.sha256()
            with destination.open("xb") as stream:
                for chunk in response.iter_bytes(256 * 1024):
                    if stream.tell() + len(chunk) > MAX_FILE:
                        raise ValueError("文件过大")
                    digest.update(chunk)
                    stream.write(chunk)
            if digest.hexdigest() != record["sha256"].lower():
                raise ValueError("下载摘要不匹配")
            return
    raise ValueError("下载重定向次数超限")


def _weights(path):
    size = path.stat().st_size
    with path.open("rb") as stream:
        length = struct.unpack("<Q", stream.read(8))[0]
        if not 2 <= length <= min(32 * 1024 * 1024, size - 8):
            raise ValueError("无效 SafeTensors 文件头")
        data = json.loads(stream.read(length))
    data.pop("__metadata__", None)
    return data, size - length - 8


def validate_file(path, expected_sha, checkpoint, stage):
    if not path.is_file() or path.is_symlink() or not 8 < path.stat().st_size <= MAX_FILE:
        raise ValueError("找不到有效的权重文件")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    if digest.hexdigest() != expected_sha.lower():
        raise ValueError("文件摘要错误")
    source, payload_size = _weights(path)
    base, _ = _weights(checkpoint)
    target = {}
    for key, info in base.items():
        if not key.endswith(".weight"):
            continue
        token = key.removesuffix(".weight").removeprefix("model.diffusion_model.").removeprefix("net.")
        target[token.replace(".", "_")] = info["shape"]
    offsets = []
    pairs = {}
    for key, spec in source.items():
        shape = spec["shape"]
        start, end = spec["data_offsets"]
        width = {"F16": 2, "BF16": 2, "F32": 4}.get(spec["dtype"])
        if not width or not all(type(dim) is int and 0 < dim <= 131072 for dim in shape):
            raise ValueError("不支持的张量类型")
        if start < 0 or end - start != math.prod(shape) * width or end > payload_size:
            raise ValueError("权重数据长度不符")
        offsets.append((start, end))
        if key.endswith(".alpha") and math.prod(shape) == 1:
            continue
        match = re.fullmatch(r"(.+)\.lora_(down|up|A|B)\.weight", key)
        if not match:
            raise ValueError("只接受标准 LoRA 配对张量")
        pair = pairs.setdefault(match[1], {})
        side = "down" if match[2] in ("down", "A") else "up"
        if side in pair:
            raise ValueError("重复张量")
        pair[side] = shape
    previous = 0
    for start, end in sorted(offsets):
        if start != previous:
            raise ValueError("权重数据范围不连续")
        previous = end
    if previous != payload_size:
        raise ValueError("权重文件尾部异常")
    matched = 0
    for layer, pair in pairs.items():
        if set(pair) != {"up", "down"}:
            raise ValueError("权重未成对")
        down, up = pair["down"], pair["up"]
        if len(down) not in (2, 4) or len(up) != len(down) or down[0] != up[1]:
            raise ValueError("秩或维度不兼容")
        if layer.startswith(("lora_te1_", "lora_te2_")) and stage in ("nova_xl", "animagine_xl"):
            continue
        token = layer.removeprefix("lora_unet_").removeprefix("diffusion_model.").removeprefix("net.")
        shape = target.get(token.replace(".", "_"))
        if not shape or shape[:2] != [up[0], down[1]]:
            raise ValueError("与当前底模的层或矩阵维度不匹配")
        matched += 1
    if not matched:
        raise ValueError("没有底模适配层")
    return matched


def _roots():
    if not cfg.COMFY_DIR:
        return []
    roots = [Path(cfg.COMFY_DIR) / "models"]
    if os.environ.get("SCENE_MODEL_ROOTS"):
        roots.extend(Path(value) for value in os.environ["SCENE_MODEL_ROOTS"].split(os.pathsep) if value)
    return roots


def _checkpoint(stage, roots):
    from anima_pipeline.rendering.scene_graphs import UNET_FILES
    from anima_pipeline.rendering.sdxl_graphs import ROUTE_MODELS
    files = {**UNET_FILES, **ROUTE_MODELS, "anima38": "Anima-3.8B-v1.1.safetensors",
             "gem": "Anima-Gem-3.8B-v1.safetensors", "moss_turbo": "moss_image_anime_turbo.safetensors"}
    for root in roots:
        for directory in ("diffusion_models", "unet", "checkpoints"):
            path = root / directory / files[stage]
            if path.is_file():
                return path
    raise ValueError("底模不可用")


def _safe_record(record, stage):
    return (record.get("target") == stage and type(record.get("version_id")) is int
            and record["version_id"] > 0 and re.fullmatch("[0-9a-fA-F]{64}", record.get("sha256", ""))
            and 0 < record.get("size_bytes", 0) <= MAX_FILE
            and re.fullmatch(r"[ \w.,()'\\-]{1,140}", record.get("trigger", ""))
            and record["trigger"].strip() and ".safetensors" not in record["trigger"].lower())


def acquire(record, stage, roots):
    if not roots or not _safe_record(record, stage):
        raise ValueError("缺少权重目录或候选元数据不符")
    checkpoint = _checkpoint(stage, roots)
    digest = record["sha256"].lower()
    relative = f"community_characters/{stage}/{digest}.safetensors"
    directory = roots[0] / "loras"
    target = directory / relative
    if not target.resolve().is_relative_to(directory.resolve()):
        raise ValueError("权重路径非法")
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        temp = target.with_suffix("." + uuid4().hex + ".part")
        try:
            with httpx.Client(timeout=httpx.Timeout(30, connect=6), follow_redirects=False) as client:
                _download(client, record, temp)
            validate_file(temp, digest, checkpoint, stage)
            temp.replace(target)
        finally:
            temp.unlink(missing_ok=True)
    else:
        validate_file(target, digest, checkpoint, stage)
    return dict(id=f"community_{stage}_{digest[:16]}", kind="character", name=record["name"],
                series=record["series"], models=[stage], verified_models=[stage], sha256=digest,
                file=relative, trigger=record["trigger"].strip(), weight=0.75, clip_weight=0.0,
                source_model_id=record["model_id"], source_version_id=record["version_id"],
                validation="file_and_architecture")


def specific(name, series, stage):
    family = next(key for key, group in FAMILIES.items() if stage in group)
    term = str(name).split("(")[0].strip("_ ").replace("_", " ")
    if not term or len(term) > 80:
        return []
    with httpx.Client(timeout=httpx.Timeout(9, connect=4), follow_redirects=False) as client:
        reply = client.get(ENDPOINT, params=dict(types="LORA", query=term, limit=40, nsfw="false", baseModels=family))
        reply.raise_for_status()
        return [row for row in candidates(reply.json()["items"], stage)
                if identity_key(row["name"], row["series"]) == identity_key(name, series)]


def find_current(name, series, stage, rows):
    requested = identity_key(name, series)
    matches = [row for row in rows if requested == identity_key(row["name"], row["series"])]
    if not matches:
        matches = specific(name, series, stage)
    for match in matches[:2]:
        try:
            return acquire(match, stage, _roots())
        except (ValueError, KeyError, TypeError, OSError, httpx.HTTPError, struct.error) as error:
            print(f"[社区] {stage} 候选未通过文件检查：{type(error).__name__}")
    return None


def resolve(entries, stages, name, series, direct, records, counts, seed):
    if not enabled():
        return
    key = identity_key(name, series)
    if not all(key):
        return
    for stage in stages:
        if not direct.get(stage) and counts.get(stage, 0) < 20:
            return
    for stage in stages:
        local = next((entry for entry in entries.values()
                      if stage in entry.get("verified_models", ()) and stage in entry.get("models", ())
                      and key in {identity_key(alias, entry.get("series", ""))
                                  for alias in [entry.get("name"), *entry.get("aliases", [])]}), None)
        if local or stage not in records:
            continue
        if direct.get(stage) and stage not in ("nova_xl", "animagine_xl") and not records[stage]:
            continue
        try:
            entry = find_current(name, series, stage, records[stage])
        except (OSError, ValueError, KeyError, TypeError, httpx.HTTPError, struct.error) as exc:
            print(f"[社区] {stage} 查询失败：{type(exc).__name__}")
            continue
        if entry is not None:
            entries[entry["id"]] = entry


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="只刷新社区公开索引，不下载模型文件")
    parser.add_argument("--pages", type=int, choices=range(1, 7), default=3)
    options = parser.parse_args()
    summary = totals(index([stage for group in FAMILIES.values() for stage in group],
                           force=True, pages=options.pages))
    print(json.dumps(summary, ensure_ascii=False))
