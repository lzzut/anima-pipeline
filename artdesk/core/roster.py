"""Offline character suggestions, scoped to the actual stages of a workflow."""
import csv
import json
import re
from functools import lru_cache
from pathlib import Path

from ..bridge import CATALOG, cfg, identity_key, policy
from . import required_actors

TAG_TABLE_DATE = (2025, 1, 3)
INDEX = Path(__file__).resolve().parents[1] / "data" / "cast_index.csv"
XL = {"nova_xl", "animagine_xl"}


@lru_cache(maxsize=1)
def names():
    rows = {}
    with INDEX.open(encoding="utf-8-sig", newline="") as source:
        for name, tag, title, copyright_tag in csv.reader(source):
            person = policy.gate.danbooru_profile(tag)
            work = policy.gate.series_profile(copyright_tag)
            if not person["is_character"] or not work["is_copyright"]:
                continue
            if work["posts"] < cfg.SERIES_MIN_POSTS or person["posts"] < 2 * max(cfg.CHAR_POP_OLD_MIN, cfg.CHAR_POP_NEW_MIN):
                continue
            rows[tag] = dict(label=name, name=name, name_en=re.sub(r"[.!?;]", "", tag.split("_(")[0]).replace("_", " "),
                             series=title, series_en=re.sub(r"[.!?;]", "", copyright_tag).replace("_", " "),
                             tag=tag, copyright=copyright_tag, posts=person["posts"])
    return rows


@lru_cache(maxsize=1)
def portraits():
    with INDEX.with_name("people.psv").open(encoding="utf-8", newline="") as source:
        return {label: (zh, en) for label, zh, en in csv.reader(source, delimiter="|")}


@lru_cache(maxsize=1)
def men():
    output = {}
    with INDEX.with_name("men.psv").open(encoding="utf-8", newline="") as stream:
        for tag, series, title, name, traits, english in csv.reader(stream, delimiter="|"):
            person = policy.gate.danbooru_profile(tag)
            work = policy.gate.series_profile(title)
            if not person["is_character"] or not work["is_copyright"]:
                continue
            if work["posts"] < cfg.SERIES_MIN_POSTS or person["posts"] < max(cfg.CHAR_POP_OLD_MIN, cfg.CHAR_POP_NEW_MIN):
                continue
            output["tag:"+tag] = dict(name=name, label=name, name_en=tag.split("_(")[0].replace("_"," "),
                series=series, series_en=title.replace("_"," "), tag=tag, copyright=title, posts=person["posts"],
                gender="male", traits=traits, traits_en=english)
    return output


def characters(details):
    by_name = {actor["name"]: (key, actor) for key, actor in details.items()}
    cards = {}
    for tag, actor in names().items():
        key, extra = by_name.get(actor["name"], ("tag:" + tag, {}))
        zh, en = portraits().get(actor["name"], ("", ""))
        if not zh or not en:
            continue
        item = {**actor, **extra, "traits": zh, "traits_en": en}
        item["series"] = re.sub(r"[!！?？]", "", item["series"])
        if item["name"] == "C.C.":
            item["name"] = "CC"
        cards[key] = item
    cards.update(men())
    return cards


def evidence():
    path = CATALOG / "recognition.json"
    entries = json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else []
    records = {}
    for entry in entries:
        if not entry.get("evidence"):
            continue
        key = identity_key(entry["name"], entry["series"])
        direct, weak = records.setdefault(key, (set(), set()))
        direct.update(entry.get("direct", []))
        weak.update(entry.get("weak", []))
    return records


def stages(profile):
    return tuple("anima29" if name == "flow" else name for name in profile.stages)


def scope(actor, records):
    keys = {identity_key(actor["tag"], actor["copyright"]), identity_key(actor["name_en"], actor["series_en"])}
    direct, weak = set(), set()
    for key in keys:
        if key in records:
            direct.update(records[key][0])
            weak.update(records[key][1])
    estimate = {name for name in ("base", "anima29") if policy.CUTOFFS.get(name, ()) >= TAG_TABLE_DATE}
    return direct, weak, estimate


def lists(cards, profiles, route_examples=None, weak_examples=None):
    records = evidence()
    route_examples = route_examples or {}
    weak_examples = weak_examples or {}
    output = {profile.id: {} for profile in profiles}
    ranked = sorted(cards.items(), key=lambda pair: -pair[1]["posts"])
    for key, actor in ranked:
        direct, weak, estimate = scope(actor, records)
        weak.update(weak_examples.get(key, ()))
        for profile in profiles:
            required = set(stages(profile))
            if required & (XL | weak):
                continue
            if profile.id in route_examples.get(key, ()):
                label = "同路线实图"
            elif required <= direct:
                label = "各阶段有记录"
            elif required <= (direct | estimate):
                label = "含投稿量估计"
            elif required.intersection({"base", "anima29", "anima38", "gem"}) and actor.get("traits") and actor.get("traits_en"):
                label = "双段外观引导 · 未逐人实测"
            else:
                continue
            output[profile.id][key] = label
    return output


def available(profiles):
    cards = characters({})
    routes = lists(cards, profiles, weak_examples={key: {"anima38"} for key, actor in cards.items() if actor["name"] == "长离"})
    for card in required_actors.CARDS:
        if card.get("native_base_name"):
            key = card["key"]
            cards[key] = {**card, "label": card["name"], "name_en": card["alias"], "series": "崩坏：星穹铁道",
                          "series_en": "Honkai: Star Rail", "tag": card["native_base_tag"],
                          "copyright": "honkai:_star_rail", "posts": 3158, "native_variant": True,
                          "models": ["anima29", "flow"], "weight": None, "requires": False}
            for profile in profiles:
                stages_for_route = set(stages(profile))
                if stages_for_route.intersection(set(card["native_stages"])):
                    routes[profile.id][key] = "原生知更鸟 + 变装外观卡"
    return cards, routes


def validate(form, profile):
    if not form.get("cast_keys"):
        return
    cards, routes = available([profile])
    allowed = routes[profile.id]
    for index, field in enumerate(("name", "name2")[:form["people"]]):
        key = form.get("cast_keys", {}).get(field)
        if not key:
            continue
        actor = cards.get(key)
        if not actor or key not in allowed:
            raise ValueError("这条工作流没有该人物的可用词卡，请重新选人或加载匹配的人物 LoRA")
        if (form[field] != actor["name"] or form[field + "_en"] != actor["name_en"]
                or (not index and (form["series"] != actor["series"] or form["series_en"] != actor["series_en"]))):
            raise ValueError("人物已变更，请重新选择词条")
        form[field.replace("name", "traits")] = actor["traits"]
        form[field.replace("name", "traits") + "_en"] = actor["traits_en"]
        form["gender2" if index else "gender"] = actor.get("gender","female")
        if index:
            form["series2"], form["series2_en"] = actor["series"], actor["series_en"]
