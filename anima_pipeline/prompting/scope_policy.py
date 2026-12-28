"""Production eligibility is resolved before the character card or prompt is requested."""
from __future__ import annotations

import calendar
import datetime
import hashlib
import json
import os
import time
from pathlib import Path
from uuid import uuid4

from anima_pipeline import config as cfg
from anima_pipeline.characters import character_gate as gate
from .model_scope import ScopeRejected, choose_identity, identity_key
from . import community_lora as community

CUTOFFS = {"base": (2025, 9, 30), "anima29": (2026, 7, 31),
           "nova_xl": (2024, 12, 31), "animagine_xl": (2025, 1, 7)}
COOLDOWN_SECONDS = 7 * 86400
XL = {"nova_xl", "animagine_xl"}


def catalog_path():
    return Path(os.getenv("SCENE_LORAS", Path(cfg.__file__).resolve().parents[1] / "scene_loras"))


def _pair(candidate):
    return candidate.get("name_en") or candidate.get("name"), candidate.get("series_en") or candidate.get("series")


def _latest_debut(candidate):
    name, _ = _pair(candidate)
    dates = (candidate.get("debut_date") or candidate.get("debut_year"),
             cfg.char_debut_date(name) or cfg.char_debut_year(name))
    result = []
    for value in dates:
        if not value:
            continue
        parsed = gate.parse_debut_date(value)
        if not parsed:
            return None
        year, month, day = parsed
        try:
            if month is None:
                result.append((year, 12, 31))
            elif day is None:
                result.append((year, month, calendar.monthrange(year, month)[1]))
            else:
                datetime.date(year, month, day)
                result.append((year, month, day))
        except ValueError:
            return None
    if len(result) == 2 and result[0][0] == result[1][0]:
        explicit = [value for value in dates if value]
        if any(gate.parse_debut_date(value)[1] for value in explicit):
            result = [item for item, value in zip(result, explicit) if gate.parse_debut_date(value)[1]]
    return max(result) if result else None


def _verified_direct(path, name, series):
    if not path.is_file():
        return set()
    rows = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(rows, list):
        raise ValueError("recognition.json 必须是逐角色验收列表")
    result = set()
    for row in rows:
        if (identity_key(row["name"], row["series"]) == identity_key(name, series)
                and row.get("evidence") and isinstance(row.get("direct"), list)):
            result.update(row["direct"])
    return result


def native_map(candidate, stages, catalog):
    name, series = _pair(candidate)
    if not name or not series:
        raise ScopeRejected("缺少角色或作品标签")
    when = _latest_debut(candidate)
    known = _verified_direct(catalog / "recognition.json", name, series)
    person = gate.danbooru_profile(name)
    title = gate.series_profile(series)
    minimum = cfg.CHAR_POP_OLD_MIN if when and when[0] <= cfg.CHAR_POP_OLD_YEAR else cfg.CHAR_POP_NEW_MIN
    popular = (person["is_character"] and person["posts"] >= minimum and
               title["is_copyright"] and title["posts"] >= cfg.SERIES_MIN_POSTS)
    result = {}
    for stage in stages:
        if stage in CUTOFFS:
            result[stage] = bool(when and when <= CUTOFFS[stage] and (popular or stage in known))
        else:
            result[stage] = stage in known
    return result


class ScopePending(ScopeRejected):
    """No evidence yet: reject the current attempt without storing a negative verdict."""


def choose(candidate, stages, entries, seed, catalog=None):
    actual = tuple("anima29" if stage == "flow" else stage for stage in stages)
    name, series = _pair(candidate)
    direct = native_map(candidate, actual, catalog or catalog_path())
    records = community.index(actual) if community.enabled() else {}
    counts = community.totals(records)
    pending = community.resolve(entries, actual, name, series, direct, records, counts, seed)
    try:
        selected = choose_identity(stages=actual, name=name, series=series, direct=direct,
                                   entries=entries, seed=seed, community_counts=counts)
    except ScopeRejected as error:
        if pending:
            raise ScopePending("社区尚未核实，不写入人物冷却") from error
        raise
    return {stage: selected[base] for stage, base in zip(stages, actual) if base in selected}, direct


def _cooldown_file():
    return Path(os.getenv("SCENE_SCOPE_STATE", Path(cfg.BASE) / "output" / "scene_scope" / "cooldown.json"))


def _key(profile, candidate):
    return json.dumps([profile.id, *identity_key(*_pair(candidate))], ensure_ascii=False)


def _read_state(path, now):
    if not path.is_file():
        return {}
    records = json.loads(path.read_text(encoding="utf-8-sig"))
    return {key: value for key, value in records.items() if value["until"] > now}


def _inventory(entries, catalog):
    registry = (catalog or catalog_path()) / "recognition.json"
    snapshot = [registry.read_bytes().hex() if registry.is_file() else "", entries]
    return hashlib.sha256(json.dumps(snapshot, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def reject(profile, candidate, reason, *, now=None, inventory=""):
    now = time.time() if now is None else now
    path = _cooldown_file()
    records = _read_state(path, now)
    key = _key(profile, candidate)
    if key not in records or records[key].get("inventory") != inventory:
        records[key] = {"until": now + COOLDOWN_SECONDS, "reason": str(reason), "name": _pair(candidate)[0], "inventory": inventory}
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix("." + uuid4().hex + ".tmp")
    temporary.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def exclusions(routes, entries, now=None):
    rows = _read_state(_cooldown_file(), time.time() if now is None else now)
    unavailable = {}
    inventory = _inventory(entries, None)
    for key in rows:
        if rows[key].get("inventory") != inventory:
            continue
        route, series, name = json.loads(key)
        unavailable.setdefault(rows[key]["name"], set()).add(route)
    return {pair for pair, blocked in unavailable.items() if routes and set(routes) <= blocked}

def route_admission(profile, candidate, entries, seed, catalog=None):
    inventory = _inventory(entries, catalog)
    current = _read_state(_cooldown_file(), time.time()).get(_key(profile, candidate))
    if current and current.get("inventory") == inventory:
        raise ScopeRejected("该人物在本路线冷却中")
    try:
        return choose(candidate, profile.stages, entries, seed, catalog)
    except ScopePending:
        raise
    except ScopeRejected as error:
        reject(profile, candidate, error, inventory=inventory)
        raise


def legacy_exclusion(record, now=None):
    if not isinstance(record, dict) or not matches_gate_exception(record.get("gate_reason", "")):
        return True
    try:
        rejected = datetime.datetime.fromisoformat(record["rejected_at"]).timestamp()
    except (ValueError, TypeError, KeyError):
        return True
    return (time.time() if now is None else now) < rejected + COOLDOWN_SECONDS


def matches_gate_exception(reason):
    if str(reason).startswith(("手工禁用", "体型×主题拒绝", "模型黑名单", "未知工作流")):
        return False
    return any(fragment in str(reason) for fragment in (
        "角色级出道", "晚于", "danbooru 无", "不是 danbooru", "只拿到作品级",
        "作品标签", " 投稿 ", "角色投稿", "作品级信息", "无角色标签"))
