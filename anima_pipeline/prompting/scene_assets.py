"""Explicitly bound character and style adapters. No automatic downloads."""
import json
import hashlib
from functools import lru_cache
import re
from pathlib import Path

CHARACTER_MODELS = {"base", "anima29", "anima38", "gem", "moss", "layout", "moss_turbo",
                    "krea", "turbo", "raw", "nova_xl", "animagine_xl"}


@lru_cache(maxsize=128)
def _digest(path, size, modified):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def matches_file(path, item):
    if not path.is_file() or path.stat().st_size == 0:
        return False
    expected = item.get("sha256")
    if not expected:
        return True
    stat = path.stat()
    return _digest(path.resolve(), stat.st_size, stat.st_mtime_ns) == expected.lower()


STYLE_PRESETS = {
    "watercolor": ("turbo", "airy-anime-watercolor.safetensors", "airy anime watercolor style", "suffix", "透明水彩，保留纸纹和通透留白，减弱硬描边。"),
    "woodblock": ("turbo", "golden-woodblock-ukiyo.safetensors", "golden woodblock ukiyo style", "suffix", "金色木版、靛蓝色块和刻线，保留主体轮廓。"),
    "retro": ("turbo", "krea2_retroanime.safetensors", "Purple retro anime style", "suffix", "复古紫调赛璐璐，清晰轮廓，直接描述实际色块。"),
    "gouache": ("moss", "MOSS-Image-Gouache-LoRA-ComfyUI.safetensors", "moss_vgouache_style", "prefix", "复古水粉插画，以暖色不透明笔触塑造体积，不叠摄影风。"),
    "seinen": ("moss", "MOSS-Image-Anime-LoRA-ComfyUI.safetensors", "", "none", "青年漫画的动作轮廓和戏剧性光影，明确日系动画人物与空间。不另加训练触发词。"),
}

AUTO_STYLE_IDS = ("watercolor", "woodblock", "retro")


def _key(name):
    return re.sub(r"[\s_\\()]+", "", name).casefold()


def _same_style_file(value, expected):
    return isinstance(value, str) and value.replace("\\", "/").casefold() == expected.casefold()


def _builtin_style(key, entry):
    if key not in AUTO_STYLE_IDS or not isinstance(entry, dict):
        return False
    stage, filename, *_ = STYLE_PRESETS[key]
    if entry.get("id", key) != key or entry.get("name", key) != key:
        return False
    return entry.get("stage") == stage and _same_style_file(entry.get("file"), filename)


def auto_style_id(entry, styles=None):
    """Return the built-in whitelisted ID only when ID, real file and stage all match."""
    if not isinstance(entry, dict):
        return None
    if styles is not None:
        keys = [key for key, item in styles.items() if item is entry]
        if not keys:
            keys = [key for key in AUTO_STYLE_IDS if key in styles and styles[key] == entry]
        if len(keys) != 1 or keys[0] not in AUTO_STYLE_IDS:
            return None
        key = keys[0]
        return key if _builtin_style(key, entry) else None
    key = entry.get("id", entry.get("name"))
    return key if key in AUTO_STYLE_IDS and _builtin_style(key, entry) else None


def style_fits(profile, entry):
    if not isinstance(entry, dict):
        return False
    stage = entry.get("stage")
    return stage in profile.stages or (stage == "turbo" and "krea" in profile.stages)


def auto_style_keys(profile, styles):
    return [key for key in AUTO_STYLE_IDS
            if isinstance(styles.get(key), dict) and _builtin_style(key, styles[key])
            and style_fits(profile, styles[key])]


def is_auto_style(profile, entry, styles=None):
    return auto_style_id(entry, styles) is not None and style_fits(profile, entry)


def _file(entry):
    name = entry.get("file", "")
    if not isinstance(name, str) or not name.lower().endswith(".safetensors") or ":" in name:
        raise ValueError("LoRA 必须是 ComfyUI 中的相对 safetensors 文件名")
    if any(piece.strip(" .") == "" for piece in re.split(r"[/\\]", name)):
        raise ValueError("LoRA 相对路径非法")
    return name.replace("\\", "/")


def catalogs(directory=None):
    styles = {name: dict(name=name, stage=stage, file=filename, trigger=trigger,
                         direction=direction, position=position, weight=1.0)
              for name, (stage, filename, trigger, position, direction) in STYLE_PRESETS.items()}
    identities = {}
    if directory is None:
        return identities, styles
    for category, target in (("characters", identities), ("styles", styles)):
        folder = Path(directory) / category
        for path in sorted(folder.glob("*.json")):
            entry = json.loads(path.read_text(encoding="utf-8-sig"))
            if not isinstance(entry, dict) or entry.get("kind") != category[:-1]:
                raise ValueError(f"{path.name} 与所在 LoRA 分类不符")
            common = {"kind", "file", "name", "trigger", "weight", "clip_weight"}
            fields = {"models", "aliases", "series", "verified_models", "sha256", "gender"} if category == "characters" else {"stage", "position", "direction"}
            if set(entry) - common - fields:
                raise ValueError(f"{path.name} 含分类之外的字段，请分开登记人物与画风")
            entry["file"] = _file(entry)
            entry["id"] = path.stem
            if path.stem in target:
                raise ValueError("重复的 LoRA ID：" + path.stem)
            if not isinstance(entry.get("name"), str) or not entry["name"].strip():
                raise ValueError("缺少角色或画风名：" + path.name)
            for key in ("weight", "clip_weight"):
                value = entry.get(key, 0.8 if key == "weight" else 0.0)
                if type(value) not in (int, float) or not (0 <= value <= 2) or (key == "weight" and value == 0):
                    raise ValueError(f"{path.name} 的 {key} 非法")
                entry[key] = value
            trigger = entry.get("trigger", "")
            if not isinstance(trigger, str) or any(term in trigger for term in ("<", ">", "\n", ".safetensors")):
                raise ValueError("触发词非法：" + path.name)
            if category == "characters":
                if entry.get("gender", "female") not in ("male", "female"):
                    raise ValueError("人物性别无效：" + path.name)
                allowed = entry.get("models")
                if not isinstance(allowed, list) or not allowed or not all(isinstance(model, str) for model in allowed) or not set(allowed) <= CHARACTER_MODELS:
                    raise ValueError("人物必须明确登记兼容底模：" + path.name)
                verified = entry.get("verified_models", [])
                if not isinstance(verified, list) or any(stage not in allowed for stage in verified):
                    raise ValueError("实图验收底模不在兼容范围：" + path.name)
                if "series" in entry and (not isinstance(entry["series"], str) or not _key(entry["series"])):
                    raise ValueError("人物作品名无效：" + path.name)
                if "sha256" in entry and not re.fullmatch("[a-fA-F0-9]{64}", str(entry["sha256"])):
                    raise ValueError("权重指纹无效：" + path.name)
                if verified and (not entry.get("series") or not entry.get("sha256")):
                    raise ValueError("实图验收需同时登记作品和文件指纹：" + path.name)
                if set(allowed) - {"nova_xl", "animagine_xl"} and entry["clip_weight"]:
                    raise ValueError("非 XL 人物 LoRA 仅支持模型权重：" + path.name)
                if not trigger.strip():
                    raise ValueError("缺少人物触发词：" + path.name)
                aliases = entry.get("aliases", [])
                if not isinstance(aliases, list) or any(not isinstance(item, str) or not _key(item) for item in aliases):
                    raise ValueError("角色别名必须为非空名称的列表")
            else:
                if entry.get("stage") not in {"moss", "turbo", "nova_xl", "animagine_xl"}:
                    raise ValueError("画风未登记适配底模：" + path.name)
                if entry.get("position") not in {"prefix", "suffix", "none"} or not isinstance(entry.get("direction"), str) or not entry["direction"].strip():
                    raise ValueError("缺少画风的写作方法或触发位置")
                if bool(trigger.strip()) != (entry["position"] != "none"):
                    raise ValueError("画风触发词与触发位置冲突")
                entry["trigger"] = trigger
            target[path.stem] = entry
    if {entry["file"].casefold() for entry in styles.values()} & {entry["file"].casefold() for entry in identities.values()}:
        raise ValueError("同一 LoRA 不能既是人物又是画风")
    return identities, styles

def installed_assets(assets, roots):
    """Use actual local weights for selection; the running server is checked separately."""
    def installed(group):
        return {key: item for key, item in group.items()
                if any(matches_file(root / item["file"], item) for root in roots)}

    identities, styles = assets
    return installed(identities), installed(styles) if roots else styles


def _find(entries, value):
    if not value:
        return None
    if value in entries:
        return entries[value]
    matches = [item for item in entries.values()
               if item["file"].casefold() == value.replace("\\", "/").casefold()]
    if len(matches) != 1:
        raise ValueError("LoRA 未登记、权重缺失或匹配不唯一，请检查 --list-loras 和 --lora-root")
    return matches[0]


def characters_for(profile, name, entries):
    if not profile.requires_character_lora or not name or not _key(name):
        return []
    return [item for item in entries.values() if profile.id in item["models"]
            and _key(name) in {_key(alias) for alias in [item["name"], *item.get("aliases", [])]}]


def select(profile, identities, styles, *, character=None, character_lora=None,
           style=None, style_lora=None, style_branch=None, seed=0):
    matches = characters_for(profile, character, identities)
    person = _find(identities, character_lora)
    if profile.requires_character_lora:
        if person is None and len(matches) == 1:
            person = matches[0]
        if not person or person not in matches:
            raise ValueError("XL 需要 --character 及兼容的人物 LoRA，请检查 --lora-root；多项匹配时指定 --character-lora")
    elif person and (not character or _key(character) not in
                     {_key(alias) for alias in [person["name"], *person.get("aliases", [])]}):
        raise ValueError("人物 LoRA 与指定角色不匹配")
    if style is not None and style_lora:
        raise ValueError("--style 与 --style-lora 只选其一")

    if style_branch not in {None, "none", "style_lora"}:
        raise ValueError("未知画风分支")
    disabled = style == "none" or style_branch == "none"
    look = _find(styles, style_lora or (None if style == "none" else style))
    if look is None and not disabled and (profile.style_only or style_branch == "style_lora"):
        keys = auto_style_keys(profile, styles)
        if keys:
            index = 0 if seed is None else int(seed)
            look = styles[keys[index % len(keys)]]
        elif profile.style_only:
            raise ValueError("画风专线没有可自动选用的兼容内置画风，请显式手选画风")
        else:
            raise ValueError("没有可自动选用的兼容内置画风，请显式手选画风")
    if (style_branch == "none" and look) or (style_branch == "style_lora" and not look):
        raise ValueError("画风开关与选择冲突")
    if profile.style_only and not look:
        raise ValueError("画风专线必须选择兼容的画风 LoRA（内置项可自动准入，其余仅手选）")
    stages = profile.stages
    if look:
        if look["stage"] == "turbo" and "krea" in stages:
            stages = tuple("turbo" if stage == "krea" else stage for stage in stages)
        if look["stage"] not in stages:
            raise ValueError("该画风与本路线的绘图模型不兼容")
        if person and _file(person).casefold() == _file(look).casefold():
            raise ValueError("人物和画风不能使用同一权重")
    if person and not profile.requires_character_lora:
        mapped = {"anima29" if stage == "flow" else stage for stage in stages}
        if not mapped.intersection(person["models"]):
            raise ValueError("人物 LoRA 未登记本路线的实际底模")
    return stages, person, look
