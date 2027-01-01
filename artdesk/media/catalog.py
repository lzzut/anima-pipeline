"""Public references and runtime inventory. No published workflow is downloaded."""
import json
import math
from functools import lru_cache
import os
import re
from pathlib import Path
from urllib.parse import quote

from ..core import authoring, required_actors
from ..pose import skeleton
from ..bridge import assets, CATALOG

NAMES = {
    "anima29": "Anima 2.9B", "flow": "Anima Flow", "base": "Anima Base",
    "anima38": "Anima 3.8B", "gem": "Anima-Gem 3.8B", "moss": "MOSS SFT",
    "layout": "MOSS Base 布局", "turbo": "Krea 2 Turbo", "krea": "Krea 2 Anime Turbo",
    "nova_xl": "Nova Anime XL", "animagine_xl": "Animagine XL 4.0"
}
ROOTS = ("diffusion_models", "checkpoints", "text_encoders", "vae", "loras", "unet", "clip", "clip_vision", "controlnet", "model_patches")
MODEL_FILES = (".safetensors", ".ckpt", ".gguf", ".pt", ".pth", ".bin")
KINDS = {"unet": "diffusion_models", "clip": "text_encoders"}
KEYS = {"unet_name": "diffusion_models", "ckpt_name": "checkpoints",
        "vae_name": "vae", "clip_name": "text_encoders", "qwen35_model": "text_encoders",
        "model_name": "diffusion_models", "lora_name": "loras", "control_net_name": "controlnet"}
FIELD_TO_KIND = {
    **KEYS,
    "clip_name1": "text_encoders",
    "clip_name2": "text_encoders",
    "clip_name3": "text_encoders",
    "clip_name4": "text_encoders",
    "upscale_model": "upscale_models",
    "clip_vision": "clip_vision",
    "model_patch": "model_patches",
    "ipadapter_file": "model_patches",
}
NODE_TO_KIND = {
    "UNETLoader": "diffusion_models",
    "UnetLoaderGGUF": "diffusion_models",
    "Anima38BV2Loader": "diffusion_models",
    "CheckpointLoaderSimple": "checkpoints",
    "CheckpointLoader": "checkpoints",
    "CLIPLoader": "text_encoders",
    "DualCLIPLoader": "text_encoders",
    "TripleCLIPLoader": "text_encoders",
    "AnimaQwen35Loader": "text_encoders",
    "VAELoader": "vae",
    "LoraLoader": "loras",
    "LoraLoaderModelOnly": "loras",
    "AnimaLoRARemapTagLoader": "loras",
    "ControlNetLoader": "controlnet",
    "DiffControlNetLoader": "controlnet",
    "ModelPatchLoader": "model_patches",
    "AnimaLLLiteApply": "model_patches",
    "UpscaleModelLoader": "upscale_models",
    "CLIPVisionLoader": "clip_vision",
}
PLUGINS = {
    "AnimaLoRARemapTagLoader": "https://github.com/shin131002/ComfyUI-Anima-Remap",
    "AnimaFlowCorrectiveSampler": "https://github.com/KeithZ117/Comfyui-anima-sampler",
    **dict.fromkeys(("Anima38BV2Loader", "AnimaQwen35Loader", "Anima38BV2Prompt"),
                    "https://github.com/GumGum10/comfyui-anima-3-8B")
}
KNOWN_NODE_REPOS = {
    **PLUGINS,
    "UnetLoaderGGUF": "https://github.com/city96/ComfyUI-GGUF",
    "CLIPLoaderGGUF": "https://github.com/city96/ComfyUI-GGUF",
    "ACN_AdvancedControlNetApply": "https://github.com/Kosinkadink/ComfyUI-Advanced-ControlNet",
    "ControlNetInpaintingAliMamaApply": "https://github.com/alimama-creative/SDXL_EcomID_ComfyUI",
    "AnimaLLLiteApply": "https://huggingface.co/circlestone-labs/Anima",
    "AnimaRoleRefKVApply": "https://github.com/GumGum10/comfyui-anima-3-8B",
    "FaceDetailer": "https://github.com/ltdrdata/ComfyUI-Impact-Pack",
    "UltimateSDUpscale": "https://github.com/ssitu/ComfyUI_UltimateSDUpscale",
    "IPAdapterUnifiedLoader": "https://github.com/cubiq/ComfyUI_IPAdapter_plus",
    "ImageRemoveBackground+": "https://github.com/cubiq/ComfyUI_essentials",
    "DWPreprocessor": "https://github.com/Fannovel16/comfyui_controlnet_aux",
    "OpenposePreprocessor": "https://github.com/Fannovel16/comfyui_controlnet_aux",
    "RgthreeBypasser": "https://github.com/rgthree/rgthree-comfy",
    "ImageResizeKJ": "https://github.com/kijai/ComfyUI-KJNodes",
    "Note": "https://github.com/Comfy-Org/ComfyUI",
}
REPOS = {
    "Anima-2.9B-preview-v1_int8_convrot.safetensors": "Gazingstars123/Anima-2.9B",
    "anima-base-v1.0.safetensors": "circlestone-labs/Anima/split_files/diffusion_models",
    "qwen_3_06b_base.safetensors": "circlestone-labs/Anima/split_files/text_encoders",
    "qwen_image_vae.safetensors": "circlestone-labs/Anima/split_files/vae",
    "Anima-Gem-3.8B-v1.safetensors": "aivv73/Anima-Gem-3.8B",
    "Anima-3.8B-v1.1.safetensors": "lylogummy/Anima-3.8B/difussion_models",
    "qwen35_4b.safetensors": "lylogummy/Anima-3.8B/text_encoders",
    "krea2_anime_tuned_turbo_fp8_scaled.safetensors": "ricecake/Krea-2-Anime-tuned-Turbo",
    "animagine-xl-4.0-opt.safetensors": "cagliostrolab/animagine-xl-4.0",
}
for family, files in {
    "Comfy-Org/MOSS-Image": ("moss_image_sft_int8_convrot", "moss_image_base_int8_convrot",
                            "qwen3.5_9b_w4a8_gptq", "flux2-vae_small"),
    "Comfy-Org/Krea-2": ("krea2_turbo_fp8_scaled", "qwen3vl_4b_int8_convrot", "krea2_retroanime"),
}.items():
    for stem in files:
        kind = ("text_encoders" if stem.startswith("qwen") else "vae" if "vae" in stem else
                "loras" if stem == "krea2_retroanime" else "diffusion_models")
        REPOS[stem + ".safetensors"] = family + "/" + kind


def reference(name):
    if name == "novaAnimeXL_ilV190.safetensors":
        return {"site": "civitai", "path": "/models/376130", "note": "选择 Illustrious v19.0，核对文件名"}
    source = REPOS.get(name)
    if not source:
        return {}
    author, repo, *folders = source.split("/")
    suffix = "/".join([*folders, quote(name)])
    return {"site": "hf", "path": f"/{author}/{repo}/blob/main/{suffix}"}


def options(spec):
    if not isinstance(spec, (list, tuple)) or not spec:
        return None
    if isinstance(spec[0], list):
        return spec[0]
    if spec[0] == "COMBO" and len(spec) > 1 and isinstance(spec[1], dict):
        return spec[1].get("options")
    return None


def logical(name):
    return str(name).replace("\\", "/")


def check_graph(graph, info):
    """Resolve unique subfolders and check the exact live node contract before submission."""
    problems = []
    for node in graph.values():
        kind, values = node["class_type"], node["inputs"]
        if kind not in info:
            problems.append("缺少节点：" + kind)
            continue
        spec = info[kind].get("input", {})
        required = spec.get("required", {})
        missing = required.keys() - values.keys()
        if kind == "TextEncodeMOSSImageEdit" and required.get("images", [None])[0] == "COMFY_AUTOGROW_V3" and "images.image_0" in values:
            missing.discard("images")
        if missing:
            problems.append(f"{kind} 缺少参数：" + "、".join(sorted(missing)))
        fields = {**required, **spec.get("optional", {})}
        for key, value in list(values.items()):
            if not isinstance(value, str):
                continue
            choices = options(fields.get(key))
            if choices is None or value in choices:
                continue
            exact = [item for item in choices if logical(item) == logical(value)]
            if not exact and key in KEYS and key != "lora_name":
                exact = [item for item in choices if logical(item).split("/")[-1] == value]
            if len(exact) == 1:
                values[key] = exact[0]
            else:
                problems.append(("同名文件不唯一" if exact else "节点未识别") + f"：{kind}.{key} · {value}")
    return list(dict.fromkeys(problems))


def dependencies(graph):
    return {(KEYS[key], value) for node in graph.values() for key, value in node["inputs"].items()
            if key in KEYS and isinstance(value, str) and value.endswith(".safetensors")}


def field_kind(node_type, field):
    if field == "model_name":
        return NODE_TO_KIND.get(node_type, "diffusion_models")
    return FIELD_TO_KIND.get(field)


def structured_missing(graph, info=None, disk_files=None):
    """Collect all missing custom nodes and missing model/weight files without aborting early."""
    if not isinstance(graph, dict):
        return []
    info_dict = info if isinstance(info, dict) else None
    disk_pairs = set()
    disk_names = {}
    if disk_files:
        for row in disk_files:
            k = row.get("kind", "")
            fn = logical(row.get("file", "")).split("/")[-1].lower()
            if k and fn:
                disk_pairs.add((k, fn))
                disk_names.setdefault(k, set()).add(fn)
    seen = set()
    missing = []
    for node in graph.values():
        if not isinstance(node, dict):
            continue
        kind = node.get("class_type", "")
        values = node.get("inputs") or {}
        if not isinstance(kind, str) or not kind:
            continue
        if info_dict is not None and kind not in info_dict:
            key_id = ("node", "custom_nodes", kind.lower())
            if key_id not in seen:
                seen.add(key_id)
                missing.append({
                    "item_type": "node",
                    "search_kind": "custom_nodes",
                    "node_type": kind,
                    "field": "",
                    "exact_name": kind,
                    "query": kind,
                    "repo": KNOWN_NODE_REPOS.get(kind, ""),
                    "label": f"缺少节点：{kind}",
                })
            continue
        spec = (info_dict.get(kind) or {}).get("input", {}) if info_dict is not None else {}
        fields = {**(spec.get("required") or {}), **(spec.get("optional") or {})}
        for field, value in values.items():
            if not isinstance(value, str) or not value.strip():
                continue
            asset_kind = field_kind(kind, field)
            if not asset_kind:
                continue
            basename = logical(value).split("/")[-1]
            if basename in ("CHARACTER_LORA.safetensors",) or not re.search(r"\.(?:safetensors|gguf|ckpt|pt|pth|bin)$", basename, re.I):
                continue
            is_missing = False
            if info_dict is not None and kind in info_dict:
                choices = options(fields.get(field))
                if choices is not None and value not in choices:
                    exact = [item for item in choices if logical(item) == logical(value)]
                    if not exact and field != "lora_name":
                        exact = [item for item in choices if logical(item).split("/")[-1] == basename]
                    if not exact:
                        is_missing = True
                elif choices is None and disk_files is not None:
                    if (asset_kind, basename.lower()) not in disk_pairs:
                        is_missing = True
            elif disk_files is not None:
                if (asset_kind, basename.lower()) not in disk_pairs:
                    is_missing = True
            if is_missing:
                key_id = ("model", asset_kind, basename.lower())
                if key_id not in seen:
                    seen.add(key_id)
                    ref = reference(basename)
                    missing.append({
                        "item_type": "model",
                        "search_kind": asset_kind,
                        "node_type": kind,
                        "field": field,
                        "exact_name": basename,
                        "query": basename,
                        "repo": ref.get("path", ""),
                        "site": ref.get("site", ""),
                        "label": f"缺少权重：{basename}（{asset_kind}）",
                    })
    return missing


def model_root(directory):
    if not directory:
        return None
    root = Path(directory).expanduser()
    if not root.is_absolute() or str(root).startswith(("\\\\", "//")):
        raise ValueError("请填写本机 ComfyUI 或 models 目录的绝对路径")
    root = root if root.name.lower() == "models" else root / "models"
    if not root.is_dir():
        raise ValueError("找不到 models 目录，请检查 ComfyUI 安装位置")
    return root.resolve()


def _extra_lora_roots(roots):
    locations = CATALOG / "roots.json"
    if not locations.is_file():
        return []
    known = {entry.resolve() for entry in roots}
    extras = []
    for location in json.loads(locations.read_text(encoding="utf-8-sig")):
        extra = Path(location)
        if not extra.is_absolute() or not extra.is_dir():
            continue
        resolved = extra.resolve()
        if resolved in known:
            continue
        known.add(resolved)
        extras.append(extra)
    return extras


def scan(directory):
    root = model_root(directory)
    files = []
    lora_roots = []
    if root:
        lora_roots.append(root / "loras")
        for sub in ROOTS:
            section = root / sub
            if not section.is_dir():
                continue
            for base, _, names in os.walk(section, followlinks=False):
                for name in names:
                    if not name.lower().endswith(MODEL_FILES):
                        continue
                    path = Path(base) / name
                    try:
                        size = path.stat().st_size
                    except OSError:
                        continue
                    if size:
                        files.append(dict(kind=KINDS.get(sub, sub), file=path.relative_to(section).as_posix(),
                                          folder=sub, size=size))
        extras = _extra_lora_roots(lora_roots)
        lora_roots.extend(extras)
        for extra in extras:
            for path in extra.rglob("*.safetensors"):
                if path.is_file() and path.stat().st_size:
                    files.append(dict(kind="loras", file=path.relative_to(extra).as_posix(),
                                      folder="额外挂载", size=path.stat().st_size))
    return root, files, lora_roots


def lora_revision(directory, state):
    import hashlib
    rows = []
    def record(prefix, path, base):
        try:
            info = path.stat()
            rows.append((prefix, path.relative_to(base).as_posix(), info.st_size, info.st_mtime_ns))
        except (OSError, ValueError):
            return
    try:
        root = model_root(directory)
    except (OSError, ValueError, TypeError):
        root = None
    if root:
        base = root / "loras"
        record("roots", CATALOG / "roots.json", CATALOG)
        for folder, _, names in os.walk(base, followlinks=False):
            for name in names:
                if name.lower().endswith(MODEL_FILES):
                    record("loras", Path(folder) / name, base)
        try:
            extras = _extra_lora_roots([base])
        except (OSError, ValueError, TypeError):
            extras = []
        for extra in extras:
            try:
                for path in extra.rglob("*.safetensors"):
                    record("extra", path, extra)
            except (OSError, ValueError):
                continue
    if state:
        try:
            base = Path(state) / "catalog"
            for folder, _, names in os.walk(base, followlinks=False):
                for name in names:
                    if name.lower().endswith(".json"):
                        record("catalog", Path(folder) / name, base)
        except (OSError, TypeError, ValueError):
            pass
    rows.sort()
    digest = hashlib.sha256(b"lora-revision\0")
    for row in rows:
        digest.update("\0".join(map(str, row)).encode("utf-8", "surrogatepass") + b"\n")
    return digest.hexdigest()[:16]



@lru_cache(maxsize=128)
def _layers(path, size, modified):
    try:
        with path.open("rb") as stream:
            length = int.from_bytes(stream.read(8), "little")
            if not 0 < length <= min(20_000_000, size - 8):
                return 0
            header = json.loads(stream.read(length))
        indices = {int(match[1]) for key in header
                   if (match := re.search(r"(?:^|[._])blocks[._](\d+)[._]", key)) and "llm_adapter" not in key}
        mapped = set(range(40)) - {2, 5, 8, 11, 14, 17, 21, 24, 27, 30, 33, 36}
        if indices == mapped:
            return 40
        return len(indices) if indices == set(range(len(indices))) else 0
    except (ValueError, OSError, TypeError):
        return 0


def _check_community(entries, roots):
    by_hash = {card["sha256"]: card for card in required_actors.COMMUNITY}
    for key, entry in list(entries.items()):
        card = by_hash.get(entry.get("sha256"))
        if not card:
            continue
        paths = [root / entry["file"] for root in roots if (root / entry["file"]).is_file()]
        if len(paths) != 1:
            del entries[key]
            continue
        path = paths[0]
        stat = path.stat()
        layers = _layers(path, stat.st_size, stat.st_mtime_ns)
        if layers not in ((40,) if card["direct29"] else (28, 40)):
            del entries[key]
        else:
            entries[key] = dict(entry, source_layers=layers)


def inventory(directory, state):
    root, files, roots = scan(directory)
    default, styles = assets.catalogs(CATALOG)
    custom, additions = assets.catalogs(state / "catalog")
    default.update(custom)
    by_size = {}
    for item in files:
        if item["kind"] == "loras" and item["file"].lower().endswith(".safetensors"):
            by_size.setdefault(item["size"], []).append(item["file"])
    registered = {entry.get("sha256") for entry in default.values()}
    for card in required_actors.ALL:
        if card["sha256"] in registered or card["key"] in default:
            continue
        candidates = by_size.get(card["size"], ())
        for filename in sorted(candidates, key=lambda name: (Path(name).name != card["file"], name)):
            paths = [base / filename for base in roots if (base / filename).is_file()]
            try:
                if len(paths) != 1 or not assets.matches_file(paths[0], card):
                    continue
            except OSError:
                continue
            default[card["key"]] = dict(kind="character", name=card["name"],
                series=card["series_en"], aliases=card["aliases"], file=filename,
                trigger=card["trigger"], weight=0.85, clip_weight=0.0, models=["anima29"], sha256=card["sha256"])
            break
    styles.update({key: value for key, value in additions.items() if key not in assets.STYLE_PRESETS})
    if {logical(entry["file"]).casefold() for entry in default.values()} & {
            logical(entry["file"]).casefold() for entry in styles.values()}:
        raise ValueError("人物与画风登记冲突，请核对同名文件")
    people, looks = assets.installed_assets((default, styles), roots) if roots else ({}, {})
    _check_community(people, roots)
    index = {logical(entry["file"]).casefold(): (kind, key, entry)
             for kind, entries in (("character", people), ("style", looks)) for key, entry in entries.items()}
    for row in files:
        if row["kind"] != "loras":
            continue
        if logical(row["file"]) == skeleton.WEIGHT:
            row.update(role="pose", name="MOSS SFT 姿态控制", models=["moss"])
            continue
        result = index.get(row["file"].casefold())
        if result:
            kind, key, entry = result
            row.update(role=kind, key=key, name=entry["name"], models=entry.get("models", [entry.get("stage")]),
                       gender=entry.get("gender","female"), series=entry.get("series", ""), aliases=entry.get("aliases", []), weight=entry["weight"])
        else:
            row["role"] = "unknown"
    return files, (people, looks)


def register(data, directory, state):
    import hashlib
    import tempfile
    files, _ = inventory(directory, state)
    filename = data.get("file", "")
    row = next((item for item in files if item["kind"] == "loras" and item["file"] == filename), None)
    if not row or row["role"] != "unknown" or not filename.lower().endswith(".safetensors"):
        raise ValueError("只能登记扫描到的未分类 SafeTensors 文件")
    role = data["role"]
    stage = data["model"]
    if role not in ("character", "style") or stage not in NAMES or stage == "flow":
        raise ValueError("选择 LoRA 类型和实际底模")
    for tag in ("name","trigger","series","aliases","direction"):
        authoring.check_text(data.get(tag, ""))
        if re.search(r"(?i)sk-|hf_|https?://|[a-z]:[\\/]|<lora:|[\r\n]",data.get(tag,"")):
            raise ValueError("登记内容请只填人物、画风和标签，不填写链接、路径或令牌")
    weight = float(data["weight"])
    if not math.isfinite(weight) or not 0 < weight <= 2:
        raise ValueError("推荐权重需在 0 到 2 之间")
    entry = dict(kind=role, name=data["name"].strip(), file=filename, trigger=data["trigger"].strip(),
                 weight=weight, clip_weight=0.6 if stage.endswith("_xl") else 0.0)
    if role == "character":
        entry.update(models=[stage], gender=data.get("gender","female"), aliases=[part.strip() for part in data.get("aliases", "").split(",") if part.strip()])
        if data.get("series", "").strip():
            entry["series"] = data["series"].strip()
    else:
        entry.update(stage=stage, direction=data["direction"].strip(),
                     position="prefix" if entry["trigger"] else "none")
    name = "user_" + hashlib.sha256(filename.encode()).hexdigest()[:22] + ".json"
    relative = Path(role + "s") / name
    with tempfile.TemporaryDirectory() as temp:
        preview = Path(temp) / relative
        preview.parent.mkdir()
        preview.write_text(json.dumps(entry, ensure_ascii=False), encoding="utf-8")
        assets.catalogs(temp)
    target = state / "catalog" / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(entry, ensure_ascii=False), encoding="utf-8")
