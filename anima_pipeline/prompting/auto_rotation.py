"""Rolling identities for automatic generation; the manual CLI does not use this module."""
import json
import random
from collections.abc import Mapping
from pathlib import Path
from uuid import uuid4

from .model_scope import identity_key, normalize


def same_person(left, right):
    def key(item):
        return identity_key(item.get("name_en") or item.get("name"), item.get("series_en") or item.get("series"))
    left_work, left_name = key(left)
    right_work, right_name = key(right)
    if not left_name or not right_name:
        return False
    if left_name == right_name and (not left_work or not right_work or left_work == right_work):
        return True
    return bool(left.get("name") and left.get("series") and
                normalize(left["name"]) == normalize(right.get("name")) and
                normalize(left["series"]) == normalize(right.get("series")))


def recent(records, limit=35):
    picked = []
    for item in reversed(records):
        if not isinstance(item, dict) or item.get("status") == "gate_rejected":
            continue
        if not (item.get("name_en") or item.get("name")):
            continue
        if not any(same_person(item, prior) for prior in picked):
            picked.append(item)
        if len(picked) == limit:
            break
    return picked[::-1]


def excluded_names(history):
    return [item.get("name_en") or item["name"] for item in history]


def repeated(candidate, history):
    return any(same_person(candidate, item) for item in history)


def record(candidate, route):
    fields = ("name", "name_en", "series", "series_en", "theme")
    return {**{key: candidate.get(key) for key in fields}, "route": route}


def save(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix("." + uuid4().hex + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def history_path():
    from anima_pipeline import config as cfg
    return Path(cfg.BASE) / "output" / "automatic" / "rotation.json"


def history():
    path = history_path()
    try:
        rows = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return []
    if not isinstance(rows, list):
        raise ValueError("自动轮换记录格式有误")
    return recent(rows)


def remember(candidate, route):
    save(history_path(), recent([*history(), record(candidate, route)]))


_PROFILES = {
    "api": ("anima29", "anima29"), "anima_flow": ("anima29", "anima29"),
    "nova_xl": ("xl", "xl"), "animagine_xl": ("xl", "xl"),
    "moss_anima29": ("moss", "anima29"), "moss_anima38": ("moss", "anima38"),
    "moss-gem": ("moss", "gem"), "moss-krea": ("moss", "krea"),
    "anima29_krea": ("anima29", "krea"), "krea-gem": ("krea", "gem"),
    "krea_anima29": ("krea", "anima29"), "krea_moss": ("krea", "moss"),
    "moss_anima_base": ("moss", "anima29"), "moss_base_layout_gem": ("moss", "gem"),
}
_RECENCY = (24, 6, 3, 2, 1)


def _profile(route):
    key = route.lower()
    if key in _PROFILES:
        return _PROFILES[key]
    tokens = key.replace("-", "_").split("_")
    return tokens[0], tokens[-1]


def _conflict(current, previous):
    current_starter, current_finish = _profile(current)
    previous_starter, previous_finish = _profile(previous)
    score = 120 if current.lower() == previous.lower() else 0
    score += 50 if current_starter == previous_starter else 0
    score += 18 if current_finish == previous_finish else 0
    score += 10 if {current_finish, previous_finish} == {"anima38", "gem"} else 0
    return score


def _history_route(record):
    if isinstance(record, str):
        return record or None
    if not isinstance(record, Mapping):
        return None
    route = record.get("route")
    if isinstance(route, str) and route:
        return route
    return None


def rank_routes(routes, history, seed):
    recent = []
    for record in (history or ())[-len(_RECENCY):]:
        route = _history_route(record)
        if route:
            recent.append(route)
    generator = random.Random(f"spacing:{seed}")

    def priority(route):
        score = sum(weight * _conflict(route, prior) for weight, prior in zip(_RECENCY, reversed(recent)))
        return score + generator.random() * (680 if len(recent) >= 3 else 180)
    return sorted(routes, key=priority)


def planning_hint(history, fixed_theme=False):
    works = list(dict.fromkeys(row.get("series_en") for row in reversed(history[-3:]) if row.get("series_en")))
    themes = list(dict.fromkeys(row.get("theme") for row in reversed(history[-2:]) if row.get("theme")))
    if not works and not themes:
        return ""
    parts = []
    if works:
        parts.append("近期作品：" + "、".join(works))
    if themes and not fixed_theme:
        parts.append("近期主题：" + "、".join(themes))
    return "\n" + "；".join(parts) + "。条件相当时优先换作品或主题，不强制改动衣装与构图，不放宽人物门槛。"
