"""Local phrase selection and stage-specific assembly."""
import re
from collections.abc import Mapping

from .lexicon import MOODS, WORDS


GROUPS = {
    "focus": {"label": "眼神情绪", "choices": WORDS["focus"]},
    "space": {"label": "空间透视", "choices": WORDS["space"]},
    "motion": {"label": "发丝衣料", "choices": WORDS["motion"]},
    "illumination": {"label": "光影照明", "choices": WORDS["illumination"]},
    "surface": {"label": "质感笔触", "choices": WORDS["surface"]},
    "palette": {"label": "色彩调性", "choices": WORDS["palette"]},
}


BUNDLES = {
    "morning_calm": {
        "label": "晨光静望",
        "choices": {
            "focus": "calm",
            "space": "layers",
            "illumination": "side",
            "palette": "cream",
        },
    },
    "breeze_bright": {
        "label": "微风轻悦",
        "choices": {
            "focus": "bright",
            "motion": "breeze",
            "surface": "wash",
            "palette": "vivid",
        },
    },
    "dusk_thought": {
        "label": "暮色凝思",
        "choices": {
            "focus": "pensive",
            "motion": "still",
            "illumination": "rim",
            "palette": "dusk",
        },
    },
    "mist_distant": {
        "label": "冷雾远眺",
        "choices": {
            "focus": "distant",
            "space": "vanish",
            "surface": "flat",
            "palette": "mist",
        },
    },
}


def choose(selections) -> list[tuple[str, str, str]]:
    """按 GROUPS 顺序解析已选栏目，返回 (中文短句, 英文描述, 英文短tag)。"""
    if not isinstance(selections, Mapping):
        raise ValueError("词条组合需为分组对象")
    available = {"mood": {"choices": MOODS}, **GROUPS}
    for key in selections:
        if key not in available:
            raise ValueError(f"未知栏目：{key!r}")
    picked = []
    for key, group in available.items():
        if key not in selections:
            continue
        option = selections[key]
        if not isinstance(option, str) or option not in group["choices"]:
            raise ValueError(f"未知选项：{key}={option!r}")
        label, zh, en, tag = group["choices"][option]
        if key == "mood":
            zh = label + "，" + zh
        picked.append((zh, en, tag))
    return picked


def additions(form):
    mode = form.get("writing", "offline")
    if mode == "offline":
        return []
    if mode == "bundle":
        recipe = form.get("bundle")
        if recipe not in BUNDLES:
            raise ValueError("请选择一套本地组合")
        selections = BUNDLES[recipe]["choices"]
    elif mode in ("panel", "web", "api", "lexicon"):
        selections = form.get("mix", {})
    else:
        raise ValueError("未知写稿方式")
    items = choose(selections)
    if mode == "panel" and not items:
        raise ValueError("请至少选择一个词条，或切回本地预设")
    if selections.get("space") == "low_view" and form.get("angle") != "low":
        raise ValueError("低视角词条需要仰视机位，请调整视角或取消该词条")
    if selections.get("motion") == "still" and form.get("pose") in ("running", "walking"):
        raise ValueError("衣发静止与行走或奔跑冲突，请更换动势")
    return items


def compose(draft, items):
    if not items:
        return draft
    for stage, section in draft.items():
        if stage == "people":
            continue
        if stage in ("layout", "moss"):
            section["prompt"] += "；".join(item[0] for item in items) + "。"
        elif stage in ("nova_xl", "animagine_xl"):
            section["tags"] += ", " + ", ".join(item[2] for item in items)
        elif stage in ("krea", "turbo"):
            section["prompt"] += " " + "; ".join(item[1] for item in items).capitalize() + "."
        else:
            section["tags"] += ", " + ", ".join(item[2] for item in items)
            field = {"anima29":"relations", "flow":"relations", "anima38":"scene", "gem":"description", "base":"caption"}[stage]
            limit = {"base":110, "flow":140, "anima29":150, "gem":160, "anima38":175}[stage]
            budget = limit - len(re.findall(r"[a-zA-Z0-9]+", section[field]))
            for _, description, _tag in items:
                cost = len(re.findall(r"[a-zA-Z0-9]+", description))
                if cost <= budget:
                    section[field] += " " + description.capitalize() + "."
                    budget -= cost
    return draft
