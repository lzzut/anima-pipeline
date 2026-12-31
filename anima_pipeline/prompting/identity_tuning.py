"""Per-model character LoRA settings for already eligible local weights."""
import json
import re
from pathlib import Path

from .scene_assets import CHARACTER_MODELS


_KNOWN_WEIGHT_RANGE = (0.55, 0.65)
_OTHER_WEIGHT_RANGE = (0.80, 0.95)
_KNOWN_CLIP_RANGE = (0.35, 0.50)
_OTHER_CLIP_RANGE = (0.65, 0.85)
_WEAK_WEIGHT_RANGE = (0.75, 0.85)
_WEAK_CLIP_RANGE = (0.55, 0.70)


def _clamp(value, bounds):
    lower, upper = bounds
    return max(lower, min(upper, value))


def _tune_entry(entry, known, is_xl, weak=False):
    if weak:
        bounds = _WEAK_WEIGHT_RANGE
    else:
        bounds = _KNOWN_WEIGHT_RANGE if known else _OTHER_WEIGHT_RANGE
    tuned = {**entry, "weight": _clamp(entry.get("weight", 0.8), bounds)}
    if is_xl and entry.get("clip_weight"):
        if weak:
            clip_bounds = _WEAK_CLIP_RANGE
        else:
            clip_bounds = _KNOWN_CLIP_RANGE if known else _OTHER_CLIP_RANGE
        tuned["clip_weight"] = _clamp(entry["clip_weight"], clip_bounds)
    return tuned


def _lock_table(pairs):
    locks = {}
    for model, hashes in pairs:
        if model not in CHARACTER_MODELS or model in locks or not isinstance(hashes, list):
            raise ValueError("outfit_locks.json 需要按实际底模分别登记文件指纹列表")
        if any(not isinstance(item, str) or not re.fullmatch("[a-fA-F0-9]{64}", item) for item in hashes):
            raise ValueError("outfit_locks.json 文件指纹必须是完整 SHA-256")
        locks[model] = {item.lower() for item in hashes}
    return locks


def _load_outfit_locks(catalog):
    path = Path(catalog) / "outfit_locks.json"
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return {}
    locks = json.loads(raw, object_pairs_hook=_lock_table)
    if not isinstance(locks, dict):
        raise ValueError("outfit_locks.json 必须是按实际底模分组的对象")
    return locks


def tune(selection, native_scope, catalog, weak_stages=()):
    person = selection.get("character_lora")
    entries = {selection["route_id"]: person} if person else selection.get("actors")
    if not entries:
        return selection
    locks = _load_outfit_locks(catalog)
    weak_models = {weak_stages} if isinstance(weak_stages, str) else set(weak_stages or ())
    actors = {}
    preserve = False
    for stage, entry in entries.items():
        model = "anima29" if stage == "flow" else stage
        known = native_scope.get(model) is True
        weak = known and model in weak_models
        actors[stage] = _tune_entry(entry, known, bool(person), weak)
        digest = entry.get("sha256") or ""
        if digest.lower() in locks.get(model, ()):
            preserve = True
    updated = {"character_lora": actors[selection["route_id"]]} if person else {"actors": actors}
    return {**selection, **updated, "preserve_outfit": preserve}
