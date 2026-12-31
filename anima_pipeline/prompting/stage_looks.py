"""Seeded selection from the existing 2.9B pool. The renderer owns the actual tags."""
import random
import re

from anima_pipeline import config as cfg

SUPPORTED = frozenset({"anima29", "flow", "anima38", "base", "gem"})


def choices(series=""):
    return list(dict.fromkeys(cfg.anima_artist_combos(series or "")[1]))


def attach(selection, key="off", *, seed=0, series="", debut=None):
    if key in ("", None, "off"):
        return selection
    targets = [stage for stage in selection["stages"] if stage in SUPPORTED]
    if not targets or selection.get("style_lora"):
        if key == "auto":
            return selection
        raise ValueError("该组合无适配的 Anima 阶段，或已挂载画风 LoRA，请关闭画风标签")
    pool = choices(series)
    generator = random.Random("look:" + str(seed))
    if key == "auto":
        year = re.match(r"^([0-9]{4})", str(debut or ""))
        force = year and int(year[1]) <= cfg.FORCE_ARTIST_MAX_YEAR
        if not force and generator.random() >= cfg.ARTIST_TAG_PROB:
            return selection
        key = "random"
    if key == "random":
        if not pool:
            return selection
        key = str(generator.randrange(len(pool))+1)
    if not str(key).isdigit() or not 1 <= int(key) <= len(pool):
        raise ValueError("画风组编号不在配置池内")
    return {**selection, "look": {"id": int(key), "targets": targets, "tags": pool[int(key)-1]}}


def apply(prompts, selection):
    look = selection.get("look")
    if not look:
        return prompts
    if (selection.get("style_lora") or look["tags"] not in choices()
            or not set(look["targets"]) <= SUPPORTED.intersection(prompts)):
        raise ValueError("画风配置已变化，请重新选择")
    output = dict(prompts)
    for stage in look["targets"]:
        if not isinstance(prompts[stage], dict) or "@" in prompts[stage]["positive"]:
            raise ValueError("正文已包含画风标签或为旧格式，请在关闭画风组时回放")
        output[stage] = {**prompts[stage], "positive": look["tags"] + ", " + prompts[stage]["positive"]}
    return output
