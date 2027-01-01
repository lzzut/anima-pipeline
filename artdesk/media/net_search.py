"""Network search across Hugging Face / hf-mirror, Civitai / civitai.red, GitHub, and built-in catalog."""
from __future__ import annotations

import csv
import json
import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote, unquote, urljoin, urlsplit

import httpx

from .. import bridge
from ..core import authoring, required_actors
from . import catalog, personal, sources

SEARCH_TIMEOUT = httpx.Timeout(7.0, connect=5.0, read=7.0, write=5.0)
WF_FETCH_TIMEOUT = httpx.Timeout(12.0, connect=6.0, read=12.0, write=5.0)
MAX_RESULTS = 40
VALID_KINDS = (
    "loras",
    "diffusion_models",
    "checkpoints",
    "text_encoders",
    "vae",
    "controlnet",
    "model_patches",
    "upscale_models",
    "clip_vision",
    "custom_nodes",
    "workflows",
)
KIND_LABELS = {
    "loras": "LoRA 权重",
    "diffusion_models": "扩散模型",
    "checkpoints": "整合模型",
    "text_encoders": "文本编码器",
    "vae": "VAE",
    "controlnet": "ControlNet",
    "model_patches": "模型补丁",
    "upscale_models": "超分模型",
    "clip_vision": "视觉编码器",
    "custom_nodes": "自定义节点",
    "workflows": "开源工作流",
}
CIVITAI_TYPE_MAP = {
    "loras": "LORA",
    "checkpoints": "Checkpoint",
    "controlnet": "Controlnet",
    "vae": "VAE",
    "upscale_models": "Upscaler",
    "workflows": "Workflows",
}
BASE_MODEL_HINTS = (
    "Anima 2.9B",
    "Anima Base",
    "Anima 3.8B",
    "Illustrious",
    "Animagine XL 4.0",
    "NoobAI",
    "SDXL 1.0",
    "Pony",
    "Flux.1 D",
    "MOSS SFT",
    "Krea 2",
    "SD 1.5",
)
WORKFLOW_AI_DISCLAIMER = (
    "⚠️ 质量风险提醒：由 AI 自动搭建的工作流质量无法保障——即便节点连接通过校验、"
    "能够正常运行，其采样器、调度器、Shift、CFG、编码器搭配或提示词格式也未必契合"
    "该底模的最佳配方，出图质量可能无法保障。建议仅作基础连通测试，优先使用模型作者发布的官方工作流。"
)
ALLOWED_WF_HOSTS = {
    "huggingface.co",
    "hf-mirror.com",
    "raw.githubusercontent.com",
    "civitai.com",
    "civitai.red",
}
ALLOWED_SOURCE_PAGE_HOSTS = {
    "github.com",
    "huggingface.co",
    "hf-mirror.com",
    "civitai.com",
    "civitai.red",
}
OFFICIAL_TEMPLATES_URL = "https://github.com/Comfy-Org/workflow_templates"
_SRC_MOSS = {"label": "Comfy-Org/MOSS-Image", "url": "https://huggingface.co/Comfy-Org/MOSS-Image", "mirror_url": "https://hf-mirror.com/Comfy-Org/MOSS-Image"}
_SRC_ANIMA = {"label": "circlestone-labs/Anima", "url": "https://huggingface.co/circlestone-labs/Anima", "mirror_url": "https://hf-mirror.com/circlestone-labs/Anima"}
_SRC_ANIMA29 = {"label": "Gazingstars123/Anima-2.9B", "url": "https://huggingface.co/Gazingstars123/Anima-2.9B", "mirror_url": "https://hf-mirror.com/Gazingstars123/Anima-2.9B"}
_SRC_ANIMA38 = {"label": "GumGum10/comfyui-anima-3-8B", "url": "https://github.com/GumGum10/comfyui-anima-3-8B", "mirror_url": ""}
_SRC_FLOW = {"label": "KeithZ117/Comfyui-anima-sampler", "url": "https://github.com/KeithZ117/Comfyui-anima-sampler", "mirror_url": ""}
_SRC_KREA = {"label": "Comfy-Org/Krea-2", "url": "https://huggingface.co/Comfy-Org/Krea-2", "mirror_url": "https://hf-mirror.com/Comfy-Org/Krea-2"}
_SRC_ANIMAGINE = {"label": "cagliostrolab/animagine-xl-4.0", "url": "https://huggingface.co/cagliostrolab/animagine-xl-4.0", "mirror_url": "https://hf-mirror.com/cagliostrolab/animagine-xl-4.0"}
_SRC_NOVA = {"label": "Nova Anime XL (Civitai #376130)", "url": "https://civitai.com/models/376130", "mirror_url": "https://civitai.red/models/376130"}
ROUTE_SOURCES = {
    "moss_anima29": [_SRC_MOSS, _SRC_ANIMA29, _SRC_ANIMA],
    "moss-krea": [_SRC_MOSS, _SRC_KREA],
    "moss_anima38": [_SRC_MOSS, _SRC_ANIMA38],
    "moss-gem": [_SRC_MOSS, _SRC_ANIMA],
    "api": [_SRC_ANIMA29, _SRC_ANIMA],
    "anima_flow": [_SRC_FLOW, _SRC_ANIMA29],
    "anima29_krea": [_SRC_ANIMA29, _SRC_KREA],
    "moss_base_layout_gem": [_SRC_MOSS, _SRC_ANIMA],
    "nova_xl": [_SRC_NOVA],
    "animagine_xl": [_SRC_ANIMAGINE],
    "moss_anima_base": [_SRC_MOSS, _SRC_ANIMA],
    "krea_anima29": [_SRC_KREA, _SRC_ANIMA29],
    "krea-gem": [_SRC_KREA, _SRC_ANIMA],
    "krea_moss": [_SRC_KREA, _SRC_MOSS],
}
UPSTREAM_WORKFLOW_SOURCES = {
    **{rid: ROUTE_SOURCES[rid][0] for rid in ROUTE_SOURCES},
    "anima29_img2img": _SRC_ANIMA,
    "anima_flow_img2img": _SRC_FLOW,
    "animagine_xl_img2img": _SRC_ANIMAGINE,
}
_MODEL_ALIASES = {
    "千问": "qwen",
    "通义千问": "qwen",
    "阿尼玛": "anima",
    "万象": "wan",
    "星流": "flux",
    "弗洛克斯": "flux",
    "克瑞亚": "krea",
    "光辉": "illustrious",
    "小马": "pony",
    "摩斯": "moss",
    "超分": "upscale",
    "放大": "esrgan",
    "姿态": "openpose",
    "骨架": "openpose",
    "控图": "controlnet",
}
_BROAD_TOKENS = {
    "qwen", "anima", "flux", "moss", "krea", "sdxl", "sd", "clip", "t5",
    "vae", "lora", "controlnet", "openpose", "esrgan", "illustrious", "pony",
    "noobai", "wan", "anime", "model", "encoder", "text", "base",
}
_DATA_DIR = Path(__file__).resolve().parents[1] / "data"
_BUNDLED_WF_ROOT = bridge.ROOT / "assets" / "workflows"


def _client(timeout):
    return sources._client(timeout)


def _norm(text):
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", str(text or "").casefold())


def _stem(filename):
    text = str(filename or "").strip()
    return re.sub(r"\.(?:safetensors|gguf|ckpt|pt|pth|bin|json)$", "", text, flags=re.I)


def _tokens(text):
    cleaned = re.sub(r"[^a-z0-9\u4e00-\u9fff.]+", " ", str(text or "").casefold())
    out = []
    for part in cleaned.split():
        p = part.strip(".")
        if p and p not in out:
            out.append(p)
    return out


def _file_kind_guess(filename):
    low = filename.lower()
    if "vae" in low:
        return "vae"
    if any(tok in low for tok in ("qwen", "t5xxl", "umt5", "clip_l", "clip_g", "text_encoder", "tokenizer")):
        if "vae" not in low:
            return "text_encoders"
    if "clip_vision" in low or "sigclip" in low:
        return "clip_vision"
    if any(tok in low for tok in ("controlnet", "control_net", "openpose", "cn_")):
        return "controlnet"
    if "lllite" in low or "model_patch" in low:
        return "model_patches"
    if any(tok in low for tok in ("esrgan", "animesharp", "upscale", "ultrasharp", "remacri")):
        return "upscale_models"
    if "lora" in low:
        return "loras"
    return ""


def _version_tags(text):
    src = str(text or "")
    tags = []
    patterns = (
        (r"(?i)qwen[_ -]?3\.5[_ -]?9b", "3.5-9B"),
        (r"(?i)qwen[_ -]?3\.5[_ -]?4b|qwen35[_ -]?4b", "3.5-4B"),
        (r"(?i)qwen[_ -]?3[_ -]?vl[_ -]?4b|qwen3vl[_ -]?4b", "3-VL-4B"),
        (r"(?i)qwen[_ -]?3[_ -]?0?6b|0\.6b|06b", "0.6B"),
        (r"(?i)\b(\d+(?:\.\d+)?b)\b", None),
        (r"(?i)\b(v\d+(?:\.\d+)+)\b", None),
        (r"(?i)(w4a8|gptq|fp8|fp16|bf16|int8|int4|convrot|gguf|q4_k_m|q5_k_m|q8_0|opt|base)", None),
    )
    for pat, fixed in patterns:
        for match in re.finditer(pat, src):
            label = fixed if fixed else match.group(1).upper()
            if label not in tags:
                tags.append(label)
    return tags[:6]


def _compact_version_key(filename, kind):
    stem = _stem(filename)
    if re.search(r"(?i)(?:^|[_-])0*\d+-of-0*\d+$", stem):
        return ""
    low = stem.lower()
    if kind == "text_encoders":
        for pat, tok in (
            (r"qwen[_ -]?3[_ -]?06b(?:[_ -]?base)?", "3_06b"),
            (r"qwen[_ -]?3\.5[_ -]?9b", "3.5_9b"),
            (r"qwen[_ -]?3[_ -]?vl[_ -]?4b|qwen3vl[_ -]?4b", "3vl_4b"),
            (r"qwen[_ -]?3\.5[_ -]?4b|qwen35[_ -]?4b", "35_4b"),
        ):
            if re.search(pat, low):
                return tok
    tags = _version_tags(stem)
    if tags:
        return tags[0].lower()
    return stem[:24]


def _infer_base_model(text, tags=()):
    blob = " ".join([str(text or ""), *(str(t) for t in tags)]).lower()
    checks = (
        (("anima-2.9b", "anima 2.9b", "anima_29", "anima29", "anima-29"), "Anima 2.9B"),
        (("anima-3.8b", "anima 3.8b", "anima_38", "anima38", "anima-gem"), "Anima 3.8B"),
        (("anima-base", "anima base"), "Anima Base"),
        (("animagine-xl-4", "animagine xl 4", "animagine4"), "Animagine XL 4.0"),
        (("illustrious", "ilv190", "nova anime xl", "novaanimexl"), "Illustrious"),
        (("noobai", "noob-ai", "noob_ai"), "NoobAI"),
        (("pony",), "Pony"),
        (("flux",), "Flux.1 D"),
        (("moss",), "MOSS SFT"),
        (("krea",), "Krea 2"),
        (("sdxl", "sd_xl"), "SDXL 1.0"),
        (("sd15", "sd 1.5", "sd-1-5"), "SD 1.5"),
        (("anima",), "Anima 2.9B"),
    )
    for needles, label in checks:
        if any(needle in blob for needle in needles):
            return label
    return ""


@lru_cache(maxsize=1)
def _character_aliases():
    mapping = {}
    def add(zh, en):
        zh_clean = str(zh or "").strip()
        en_clean = re.sub(r"\s*\([^)]*\)\s*", "", str(en or "")).replace("_", " ").strip().lower()
        if zh_clean and en_clean and re.search(r"[\u4e00-\u9fff]", zh_clean):
            mapping.setdefault(zh_clean, [])
            if en_clean not in mapping[zh_clean]:
                mapping[zh_clean].append(en_clean)
    for card in required_actors.ALL:
        add(card.get("name"), card.get("alias") or card.get("name_en") or "")
        for alt in card.get("aliases") or ():
            if re.search(r"[\u4e00-\u9fff]", alt) and card.get("alias"):
                add(alt, card["alias"])
    cast_csv = _DATA_DIR / "cast_index.csv"
    if cast_csv.is_file():
        with cast_csv.open(encoding="utf-8-sig", newline="") as fh:
            for row in csv.reader(fh):
                if len(row) >= 2:
                    add(row[0], row[1].split("_(")[0])
    men_psv = _DATA_DIR / "men.psv"
    if men_psv.is_file():
        with men_psv.open(encoding="utf-8") as fh:
            for row in csv.reader(fh, delimiter="|"):
                if len(row) >= 4:
                    add(row[3], row[0].split("_(")[0])
    return mapping


def _expand_query(kind, query):
    raw = str(query or "").strip()
    terms = [raw]
    low = raw.lower()
    for zh, en in _MODEL_ALIASES.items():
        if zh in raw and en not in terms:
            terms.append(en)
    if kind in ("loras", "workflows", "checkpoints"):
        aliases = _character_aliases()
        for zh, ens in aliases.items():
            if zh == raw or (len(zh) >= 2 and zh in raw):
                for en in ens[:2]:
                    if en not in terms:
                        terms.append(en)
    # Build ASCII search term for remote APIs
    ascii_terms = [t for t in terms if re.search(r"[a-z0-9]", t, re.I) and not re.search(r"[\u4e00-\u9fff]", t)]
    api_query = ascii_terms[0] if ascii_terms else raw
    # Replace known Chinese aliases inside mixed query
    if api_query == raw and re.search(r"[\u4e00-\u9fff]", raw):
        replaced = raw
        for zh, en in _MODEL_ALIASES.items():
            replaced = replaced.replace(zh, f" {en} ")
        replaced = re.sub(r"\s+", " ", replaced).strip()
        if re.search(r"[a-z0-9]", replaced, re.I):
            api_query = re.sub(r"[\u4e00-\u9fff]+", " ", replaced).strip() or raw
    return {"raw": raw, "terms": terms, "api_query": api_query, "norm_raw": _norm(raw)}


def _curated_weights():
    rows = []
    for filename, repo_spec in catalog.REPOS.items():
        parts = repo_spec.split("/")
        if len(parts) < 2:
            continue
        author, repo, *subfolders = parts
        folder_guess = _file_kind_guess(filename) or (subfolders[-1] if subfolders and subfolders[-1] in sources.ASSET_FOLDERS else "diffusion_models")
        if subfolders and subfolders[-1] in ("difussion_models", "diffusion_models"):
            folder_guess = "diffusion_models"
        rel = "/".join([*subfolders, quote(filename)])
        rows.append({
            "id": f"builtin:{folder_guess}:{filename}",
            "kind": folder_guess,
            "name": filename,
            "filename": filename,
            "repo": f"{author}/{repo}",
            "source_label": "画笺核验清单",
            "site": "hf",
            "url": f"https://huggingface.co/{author}/{repo}/blob/main/{rel}",
            "mirror_url": f"https://hf-mirror.com/{author}/{repo}/blob/main/{rel}",
            "version_tags": _version_tags(filename),
            "version_key": _compact_version_key(filename, folder_guess),
            "base_model": _infer_base_model(f"{repo} {filename}"),
            "size": 0,
            "safe_download": filename.lower().endswith((".safetensors", ".gguf")),
            "verified": True,
            "note": "官方/画笺验证配套文件",
        })
    rows.append({
        "id": "builtin:checkpoints:novaAnimeXL_ilV190.safetensors",
        "kind": "checkpoints",
        "name": "novaAnimeXL_ilV190.safetensors",
        "filename": "novaAnimeXL_ilV190.safetensors",
        "repo": "Civitai #376130",
        "source_label": "画笺核验清单",
        "site": "civitai",
        "url": "https://civitai.com/models/376130",
        "mirror_url": "https://civitai.red/models/376130",
        "version_tags": ["IL-v19.0", "XL"],
        "version_key": "il_v190",
        "base_model": "Illustrious",
        "size": 0,
        "safe_download": False,
        "verified": True,
        "note": "前往页面选择 Illustrious v19.0 版本核对下载",
    })
    return rows


def _curated_loras():
    rows = []
    for card in required_actors.ALL:
        ref = str(card.get("ref") or "")
        is_hf = "huggingface.co/" in ref
        is_civ = "civitai.com/" in ref
        dl_url = ""
        mirror_url = ""
        site = "hf" if is_hf else "civitai" if is_civ else ""
        if is_hf:
            dl_url = ref.rstrip("/") + "/resolve/main/" + quote(card["file"])
            mirror_url = dl_url.replace("https://huggingface.co/", "https://hf-mirror.com/", 1)
        elif is_civ:
            dl_url = ref
            mirror_url = ref.replace("https://civitai.com/", "https://civitai.red/", 1)
        base = "Anima 2.9B" if card.get("direct29", True) else "Anima Base"
        rows.append({
            "id": f"builtin:lora:{card['key']}",
            "kind": "loras",
            "name": f"{card['name']} ({card.get('alias', '')}) · {card['file']}",
            "title": card["name"],
            "filename": card["file"],
            "repo": card.get("alias", ""),
            "source_label": "画笺核验角色卡",
            "site": site,
            "url": dl_url or ref,
            "mirror_url": mirror_url or ref,
            "version_tags": [base, "28→40 自动迁移" if not card.get("direct29", True) else "直用"],
            "version_key": base.lower().replace(" ", "_"),
            "base_model": base,
            "size": int(card.get("size") or 0),
            "sha256": card.get("sha256", ""),
            "trigger": card.get("trigger", ""),
            "aliases": list(card.get("aliases") or ()),
            "safe_download": bool(is_hf or is_civ) and card["file"].lower().endswith(".safetensors"),
            "verified": True,
            "note": f"作品：{card.get('series', '')}",
        })
    return rows


def _curated_nodes():
    grouped = {}
    for node_name, url in catalog.KNOWN_NODE_REPOS.items():
        grouped.setdefault(url, []).append(node_name)
    rows = []
    for url, node_names in grouped.items():
        repo_name = "/".join(urlsplit(url).path.strip("/").split("/")[:2])
        rows.append({
            "id": f"builtin:node:{repo_name}",
            "kind": "custom_nodes",
            "name": repo_name,
            "filename": "",
            "repo": repo_name,
            "node_types": node_names,
            "source_label": "画笺节点清单",
            "site": "github" if "github.com" in url else "hf",
            "url": url,
            "mirror_url": "",
            "clone_cmd": f"git clone {url}.git" if "github.com" in url and not url.endswith(".git") else "",
            "version_tags": node_names[:4],
            "base_model": "",
            "size": 0,
            "safe_download": False,
            "verified": True,
            "note": "包含节点：" + "、".join(node_names[:6]),
        })
    return rows


def _curated_workflows():
    rows = []
    if not _BUNDLED_WF_ROOT.is_dir():
        return rows
    for sub, label in (("artdesk", "画笺内置路线"), ("img2img", "画笺图生图模板")):
        folder = _BUNDLED_WF_ROOT / sub
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.json")):
            stem = path.stem
            src = UPSTREAM_WORKFLOW_SOURCES.get(stem, _SRC_ANIMA)
            rows.append({
                "id": f"builtin:wf:{sub}/{path.name}",
                "kind": "workflows",
                "name": f"{stem}.json",
                "filename": path.name,
                "builtin_path": f"{sub}/{path.name}",
                "repo": src["label"],
                "author_repo": src["label"],
                "source_label": label,
                "site": "builtin",
                "url": "",
                "mirror_url": "",
                "page_url": src["url"],
                "mirror_page_url": src["mirror_url"],
                "version_tags": ["图生图" if sub == "img2img" else "官方内置"],
                "base_model": _infer_base_model(stem),
                "size": path.stat().st_size,
                "safe_import": True,
                "verified": True,
                "note": f"已开箱即用 · 上游参考 {src['label']}（可选查阅）",
            })
    return rows


def _local_installed_sets(directory):
    installed = set()
    by_name = set()
    if not directory:
        return installed, by_name
    try:
        root, files, _ = catalog.scan(directory)
        for row in files:
            name = catalog.logical(row.get("file", "")).split("/")[-1].lower()
            if name:
                installed.add((row.get("kind", ""), name))
                by_name.add(name)
        if root and (root / "upscale_models").is_dir():
            for path in (root / "upscale_models").rglob("*"):
                if path.is_file() and path.suffix.lower() in catalog.MODEL_FILES:
                    installed.add(("upscale_models", path.name.lower()))
                    by_name.add(path.name.lower())
    except (OSError, ValueError):
        pass
    return installed, by_name


def _hf_hosts(prefer, probes):
    hf_probe = (probes or {}).get("hf") or {}
    if prefer == "origin":
        return [("https://huggingface.co", "huggingface.co")]
    if prefer == "mirror":
        return [("https://hf-mirror.com", "hf-mirror.com"), ("https://huggingface.co", "huggingface.co")]
    if hf_probe.get("origin_ok"):
        return [("https://huggingface.co", "huggingface.co"), ("https://hf-mirror.com", "hf-mirror.com")]
    return [("https://hf-mirror.com", "hf-mirror.com"), ("https://huggingface.co", "huggingface.co")]


def _civ_hosts(prefer, probes):
    civ_probe = (probes or {}).get("civitai") or {}
    if prefer == "origin":
        return [("https://civitai.com", "civitai.com")]
    if prefer == "mirror":
        return [("https://civitai.red", "civitai.red"), ("https://civitai.com", "civitai.com")]
    if civ_probe.get("origin_ok"):
        return [("https://civitai.com", "civitai.com"), ("https://civitai.red", "civitai.red")]
    return [("https://civitai.red", "civitai.red"), ("https://civitai.com", "civitai.com")]


def _search_hf(kind, api_query, prefer, probes):
    results = []
    used_source = ""
    hosts = _hf_hosts(prefer, probes)
    data = None
    for base, label in hosts:
        try:
            with _client(SEARCH_TIMEOUT) as client:
                resp = client.get(f"{base}/api/models", params={"search": api_query, "limit": 20, "full": "true"})
                if resp.status_code == 200:
                    payload = resp.json()
                    if isinstance(payload, list):
                        data = payload
                        used_source = label
                        break
        except (httpx.HTTPError, ValueError):
            continue
    if not data:
        return results, used_source
    for repo in data:
        if not isinstance(repo, dict):
            continue
        repo_id = str(repo.get("id") or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+", repo_id):
            continue
        tags = repo.get("tags") if isinstance(repo.get("tags"), list) else []
        siblings = repo.get("siblings") if isinstance(repo.get("siblings"), list) else []
        base_model = _infer_base_model(repo_id, tags)
        for sib in siblings:
            rfile = str((sib or {}).get("rfilename") or "")
            if not rfile or ".." in rfile.split("/"):
                continue
            fname = rfile.split("/")[-1]
            low = rfile.lower()
            if kind == "workflows":
                if not low.endswith(".json") or any(skip in fname.lower() for skip in ("config.json", "tokenizer.json", "vocab.json", "model_index.json", "generation_config.json", "special_tokens", "added_tokens", "preprocessor")):
                    continue
                if "workflow" not in low and "comfy" not in low and "api" not in low:
                    continue
                encoded = "/".join(quote(seg, safe="") for seg in rfile.split("/"))
                results.append({
                    "id": f"hf-wf:{repo_id}:{rfile}",
                    "kind": "workflows",
                    "name": fname,
                    "filename": fname,
                    "repo": repo_id,
                    "repo_url": f"https://huggingface.co/{repo_id}",
                    "source_label": f"HF · {used_source}",
                    "site": "hf",
                    "url": f"https://huggingface.co/{repo_id}/resolve/main/{encoded}",
                    "mirror_url": f"https://hf-mirror.com/{repo_id}/resolve/main/{encoded}",
                    "page_url": f"https://huggingface.co/{repo_id}/blob/main/{encoded}",
                    "mirror_page_url": f"https://hf-mirror.com/{repo_id}/blob/main/{encoded}",
                    "version_tags": _version_tags(f"{repo_id} {fname}"),
                    "base_model": base_model,
                    "size": int(((sib.get("lfs") or {}).get("size") or 0)) if isinstance(sib, dict) else 0,
                    "safe_import": True,
                    "verified": False,
                    "downloads": int(repo.get("downloads") or 0),
                    "note": f"源仓库 {repo_id}",
                })
                continue
            if not low.endswith((".safetensors", ".gguf", ".ckpt", ".pth", ".pt")):
                continue
            guessed = _file_kind_guess(rfile)
            repo_low = f"{repo_id} {' '.join(str(t) for t in tags)}".lower()
            if kind == "loras" and guessed and guessed != "loras":
                continue
            if kind == "text_encoders" and guessed not in ("text_encoders", "") and "text_encoder" not in low and "qwen" not in repo_low and "t5" not in repo_low:
                continue
            if kind == "vae" and guessed != "vae" and "vae" not in repo_low:
                continue
            if kind == "controlnet" and guessed != "controlnet" and "controlnet" not in repo_low and "openpose" not in repo_low:
                continue
            if kind == "upscale_models" and guessed != "upscale_models" and not any(k in repo_low for k in ("upscal", "esrgan", "animesharp")):
                continue
            if kind == "clip_vision" and guessed != "clip_vision" and "vision" not in repo_low:
                continue
            encoded = "/".join(quote(seg, safe="") for seg in rfile.split("/"))
            safe_dl = low.endswith((".safetensors", ".gguf")) and (not low.endswith(".gguf") or kind in ("diffusion_models", "text_encoders"))
            results.append({
                "id": f"hf:{repo_id}:{rfile}",
                "kind": kind,
                "name": fname,
                "filename": fname,
                "repo": repo_id,
                "source_label": f"HF · {used_source}",
                "site": "hf",
                "url": f"https://huggingface.co/{repo_id}/blob/main/{encoded}",
                "mirror_url": f"https://hf-mirror.com/{repo_id}/blob/main/{encoded}",
                "version_tags": _version_tags(f"{repo_id} {rfile}"),
                "version_key": _compact_version_key(fname, kind),
                "base_model": base_model,
                "size": int(((sib.get("lfs") or {}).get("size") or 0)) if isinstance(sib, dict) else 0,
                "safe_download": safe_dl,
                "verified": False,
                "downloads": int(repo.get("downloads") or 0),
                "note": f"仓库 {repo_id}" + ("" if safe_dl else " · 非 SafeTensors/GGUF，请前往源站核对"),
            })
            if len(results) >= 60:
                return results, used_source
    return results, used_source


def _search_civitai(kind, api_query, prefer, probes):
    ctype = CIVITAI_TYPE_MAP.get(kind)
    if not ctype:
        return [], ""
    results = []
    used_source = ""
    data = None
    for base, label in _civ_hosts(prefer, probes):
        try:
            with _client(SEARCH_TIMEOUT) as client:
                resp = client.get(f"{base}/api/v1/models", params={"query": api_query, "types": ctype, "limit": 16})
                if resp.status_code == 200:
                    payload = resp.json()
                    if isinstance(payload, dict) and isinstance(payload.get("items"), list):
                        data = payload["items"]
                        used_source = label
                        break
        except (httpx.HTTPError, ValueError):
            continue
    if not data:
        return results, used_source
    for item in data:
        if not isinstance(item, dict):
            continue
        model_id = item.get("id")
        model_name = str(item.get("name") or "")
        versions = item.get("modelVersions") if isinstance(item.get("modelVersions"), list) else []
        for ver in versions[:4]:
            if not isinstance(ver, dict):
                continue
            vid = ver.get("id")
            if not isinstance(vid, int) or vid <= 0:
                continue
            ver_name = str(ver.get("name") or "")
            base_model = str(ver.get("baseModel") or "").strip()
            trained = ver.get("trainedWords") if isinstance(ver.get("trainedWords"), list) else []
            files = ver.get("files") if isinstance(ver.get("files"), list) else []
            picked = next((f for f in files if isinstance(f, dict) and str(f.get("name") or "").lower().endswith((".safetensors", ".gguf", ".json"))), files[0] if files else None)
            fname = str((picked or {}).get("name") or f"civitai-{vid}.safetensors")
            size_kb = float((picked or {}).get("sizeKB") or 0)
            sha256 = str((((picked or {}).get("hashes") or {}).get("SHA256")) or "").lower()
            if not re.fullmatch(r"[0-9a-f]{64}", sha256):
                sha256 = ""
            if kind == "workflows":
                results.append({
                    "id": f"civ-wf:{vid}",
                    "kind": "workflows",
                    "name": f"{model_name} · {ver_name}".strip(" ·"),
                    "filename": fname if fname.lower().endswith(".json") else "",
                    "repo": f"Civitai #{model_id}",
                    "source_label": f"Civitai · {used_source}",
                    "site": "civitai",
                    "url": f"https://civitai.com/models/{model_id}?modelVersionId={vid}",
                    "mirror_url": f"https://civitai.red/models/{model_id}?modelVersionId={vid}",
                    "page_url": f"https://civitai.com/models/{model_id}?modelVersionId={vid}",
                    "mirror_page_url": f"https://civitai.red/models/{model_id}?modelVersionId={vid}",
                    "version_tags": [t for t in [ver_name, base_model] if t][:4],
                    "base_model": base_model,
                    "size": int(size_kb * 1024),
                    "safe_import": False,
                    "verified": False,
                    "note": "请在 Civitai 页面确认并下载工作流 JSON 后点「导入 JSON」",
                })
            else:
                low = fname.lower()
                safe_dl = low.endswith((".safetensors", ".gguf")) and (not low.endswith(".gguf") or kind in ("diffusion_models", "text_encoders"))
                results.append({
                    "id": f"civ:{vid}",
                    "kind": kind,
                    "name": f"{model_name} · {ver_name}".strip(" ·"),
                    "title": model_name,
                    "filename": fname,
                    "repo": f"Civitai #{model_id}",
                    "source_label": f"Civitai · {used_source}",
                    "site": "civitai",
                    "url": f"https://civitai.com/models/{model_id}?modelVersionId={vid}",
                    "mirror_url": f"https://civitai.red/models/{model_id}?modelVersionId={vid}",
                    "target": str(vid),
                    "version_tags": [t for t in [base_model, ver_name, *_version_tags(fname)] if t][:5],
                    "version_key": _compact_version_key(fname, kind),
                    "base_model": base_model,
                    "size": int(size_kb * 1024),
                    "sha256": sha256,
                    "trigger": ", ".join(str(w) for w in trained[:5]),
                    "safe_download": safe_dl,
                    "verified": False,
                    "note": (f"触发词：{', '.join(str(w) for w in trained[:3])}" if trained else f"底模：{base_model or '未标注'}") + ("" if safe_dl else " · 非 SafeTensors/GGUF"),
                })
            if len(results) >= 48:
                return results, used_source
    return results, used_source


def _search_github(kind, api_query):
    if kind not in ("custom_nodes", "workflows"):
        return [], ""
    q = f"{api_query} comfyui workflow" if kind == "workflows" else f"{api_query} comfyui"
    try:
        with _client(SEARCH_TIMEOUT) as client:
            resp = client.get(
                "https://api.github.com/search/repositories",
                params={"q": q, "sort": "stars", "per_page": 10},
                headers={"Accept": "application/vnd.github+json"},
            )
            if resp.status_code != 200:
                return [], ""
            payload = resp.json()
    except (httpx.HTTPError, ValueError):
        return [], ""
    items = payload.get("items") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        return [], ""
    rows = []
    for repo in items:
        if not isinstance(repo, dict):
            continue
        full = str(repo.get("full_name") or "").strip()
        html = str(repo.get("html_url") or "").strip()
        if not full or not html.startswith("https://github.com/"):
            continue
        desc = str(repo.get("description") or "").strip()[:140]
        stars = int(repo.get("stargazers_count") or 0)
        rows.append({
            "id": f"gh:{full}",
            "kind": kind,
            "name": full,
            "filename": "",
            "repo": full,
            "source_label": "GitHub 开源仓库",
            "site": "github",
            "url": html,
            "mirror_url": "",
            "page_url": html,
            "mirror_page_url": "",
            "clone_cmd": f"git clone {html}.git" if kind == "custom_nodes" else "",
            "version_tags": [f"★ {stars}"] + (_version_tags(f"{full} {desc}")[:2]),
            "base_model": _infer_base_model(f"{full} {desc}"),
            "size": 0,
            "safe_download": False,
            "safe_import": False,
            "verified": False,
            "stars": stars,
            "note": desc or "开源项目，请点击查看仓库 README 与工作流文件",
        })
    return rows, "api.github.com"


def _haystack(item):
    parts = [
        item.get("name", ""),
        item.get("title", ""),
        item.get("filename", ""),
        item.get("repo", ""),
        item.get("base_model", ""),
        item.get("note", ""),
        item.get("trigger", ""),
        *(item.get("aliases") or ()),
        *(item.get("node_types") or ()),
        *(item.get("version_tags") or ()),
    ]
    return " ".join(str(p) for p in parts).casefold()


def _matches_fuzzy(item, terms):
    hay = _haystack(item)
    hay_norm = _norm(hay)
    for term in terms:
        t_low = term.casefold()
        t_norm = _norm(term)
        if not t_norm:
            continue
        if t_low in hay or t_norm in hay_norm:
            return True
        toks = _tokens(term)
        if len(toks) > 1 and all(_norm(tok) in hay_norm for tok in toks):
            return True
    return False


def _is_exact_name_match(item, query):
    q_norm = _norm(query)
    if not q_norm:
        return False
    candidates = [
        item.get("filename", ""),
        _stem(item.get("filename", "")),
        item.get("name", ""),
        item.get("title", ""),
        item.get("repo", ""),
        *(item.get("node_types") or ()),
    ]
    return any(_norm(c) == q_norm for c in candidates if c)


def _base_matches(candidate_base, target_base):
    c_norm = _norm(candidate_base)
    t_norm = _norm(target_base)
    if not c_norm or not t_norm:
        return False
    return c_norm == t_norm or t_norm in c_norm or c_norm in t_norm


def _is_broad_query(raw_query, terms):
    raw_toks = _tokens(raw_query)
    expanded_toks = []
    for t in terms:
        expanded_toks.extend(_tokens(t))
    if not raw_toks:
        return True
    # Single family token like "千问" / "qwen" / "anima" / "flux"
    if len(raw_toks) == 1:
        tok = expanded_toks[-1] if expanded_toks else raw_toks[0]
        if tok in _BROAD_TOKENS or raw_toks[0] in _MODEL_ALIASES:
            return True
        if len(_norm(raw_query)) <= 4 and not re.search(r"\d", raw_query):
            return True
    return False


def search_assets(data, *, directory="", state_dir=None, probes=None) -> dict:
    kind = str(data.get("kind") or "loras").strip()
    if kind not in VALID_KINDS:
        raise ValueError("不支持的检索类型。")
    query = str(data.get("query") or "").strip()
    if not 1 <= len(query) <= 160:
        raise ValueError("请输入 1–160 个字符的文件名或关键词。")
    if authoring._contains_credential(query) or authoring._contains_local_path(query):
        raise ValueError("检索关键词中不能包含密钥或本机绝对路径。")
    mode = str(data.get("mode") or "fuzzy").strip()
    if mode not in ("fuzzy", "exact"):
        raise ValueError("检索模式仅支持 fuzzy 或 exact。")
    filter_text = str(data.get("filter_text") or "").strip()
    if len(filter_text) > 100 or authoring._contains_credential(filter_text) or authoring._contains_local_path(filter_text):
        raise ValueError("过滤条件无效。")
    prefer = str(data.get("prefer") or "auto").strip()
    if prefer not in ("auto", "mirror", "origin"):
        raise ValueError("源站偏好仅支持 auto、mirror 或 origin。")

    expanded = _expand_query(kind, query)
    installed_pairs, installed_names = _local_installed_sets(directory)
    sources_used = []
    candidates = []

    if kind == "custom_nodes":
        candidates.extend(_curated_nodes())
        gh_rows, gh_src = _search_github(kind, expanded["api_query"])
        if gh_src:
            sources_used.append(gh_src)
        candidates.extend(gh_rows)
    elif kind == "workflows":
        candidates.extend(_curated_workflows())
        hf_rows, hf_src = _search_hf(kind, expanded["api_query"], prefer, probes)
        if hf_src:
            sources_used.append(hf_src)
        candidates.extend(hf_rows)
        civ_rows, civ_src = _search_civitai(kind, expanded["api_query"], prefer, probes)
        if civ_src:
            sources_used.append(civ_src)
        candidates.extend(civ_rows)
        gh_rows, gh_src = _search_github(kind, expanded["api_query"])
        if gh_src:
            sources_used.append(gh_src)
        candidates.extend(gh_rows)
    elif kind == "loras":
        candidates.extend(_curated_loras())
        candidates.extend([r for r in _curated_weights() if r["kind"] == "loras"])
        hf_rows, hf_src = _search_hf(kind, expanded["api_query"], prefer, probes)
        if hf_src:
            sources_used.append(hf_src)
        candidates.extend(hf_rows)
        civ_rows, civ_src = _search_civitai(kind, expanded["api_query"], prefer, probes)
        if civ_src:
            sources_used.append(civ_src)
        candidates.extend(civ_rows)
    else:
        candidates.extend([r for r in _curated_weights() if r["kind"] == kind])
        hf_rows, hf_src = _search_hf(kind, expanded["api_query"], prefer, probes)
        if hf_src:
            sources_used.append(hf_src)
        candidates.extend(hf_rows)
        if kind in CIVITAI_TYPE_MAP:
            civ_rows, civ_src = _search_civitai(kind, expanded["api_query"], prefer, probes)
            if civ_src:
                sources_used.append(civ_src)
            candidates.extend(civ_rows)

    # Deduplicate while preserving curated/verified entries first
    deduped = []
    seen = set()
    for item in candidates:
        sig = (item.get("site", ""), (item.get("filename") or item.get("repo") or item.get("name", "")).casefold(), item.get("base_model", "").casefold(), item.get("id", "").split(":")[0] if item.get("site") == "civitai" else "")
        key = (item.get("filename", "").casefold(), item.get("repo", "").casefold(), item.get("base_model", "").casefold()) if item.get("filename") else (item.get("site", ""), item.get("url", ""), item.get("name", "").casefold())
        if key in seen:
            continue
        seen.add(key)
        fname_low = str(item.get("filename") or "").split("/")[-1].lower()
        item["installed"] = bool(fname_low and ((kind, fname_low) in installed_pairs or (kind == "loras" and fname_low in installed_names)))
        deduped.append(item)

    matched = [item for item in deduped if _matches_fuzzy(item, expanded["terms"])]

    # Collect version / base model facets across fuzzy matches
    available_versions = []
    available_bases = []
    for item in matched:
        vkey = item.get("version_key") or ""
        if vkey and vkey not in available_versions:
            available_versions.append(vkey)
        for vtag in item.get("version_tags") or ():
            if vtag and vtag not in available_versions and len(available_versions) < 10:
                pass
        base = item.get("base_model") or ""
        if base and base not in available_bases:
            available_bases.append(base)

    needs_refine = False
    refine_hint = ""
    quick_filters = []
    final_items = matched

    if mode == "exact":
        if kind == "loras":
            exact_name_hits = [item for item in matched if _is_exact_name_match(item, query)]
            if exact_name_hits:
                final_items = [i for i in exact_name_hits if not filter_text or _base_matches(i.get("base_model", ""), filter_text)]
            elif filter_text:
                final_items = [item for item in matched if _base_matches(item.get("base_model", ""), filter_text)]
                if not final_items and len(matched) >= 1:
                    refine_hint = f"未找到适配底模「{filter_text}」的精确匹配；当前检出底模分支：{', '.join(available_bases[:6]) or '未标注'}。"
            elif len(matched) > 1 or (_is_broad_query(query, expanded["terms"]) and matched):
                final_items = []
                needs_refine = True
                quick_filters = available_bases[:8]
                refine_hint = "精确搜索检出多个底模/版本：请补充完整模型名（如文件名），或在右侧填入完整适配底模名（如 Anima 2.9B / Illustrious / SDXL 1.0）后重新检索。"
            else:
                final_items = [item for item in matched if _is_exact_name_match(item, query)]
        elif kind == "custom_nodes":
            exact_hits = [item for item in matched if _is_exact_name_match(item, query)]
            final_items = exact_hits if exact_hits else [item for item in matched if _norm(query) in _norm(item.get("repo", "")) or _norm(query) in _norm(" ".join(item.get("node_types") or ()))]
        elif kind == "workflows":
            if filter_text:
                final_items = [item for item in matched if _base_matches(item.get("base_model", ""), filter_text) or _norm(filter_text) in _norm(_haystack(item))]
            else:
                exact_hits = [item for item in matched if _is_exact_name_match(item, query)]
                final_items = exact_hits if exact_hits else matched
        else:
            exact_name_hits = [item for item in matched if _is_exact_name_match(item, query)]
            if exact_name_hits:
                final_items = exact_name_hits
            elif filter_text:
                ft_toks = _tokens(filter_text)
                final_items = [
                    item for item in matched
                    if all(_norm(t) in _norm(_haystack(item)) for t in ft_toks)
                ]
            elif len(matched) > 1 and _is_broad_query(query, expanded["terms"]):
                final_items = []
                needs_refine = True
                quick_filters = available_versions[:8]
                refine_hint = "精确搜索检测到多个版本/量化分支：请补充详细版本号（例如 3_06b / 3.5_9b / 3vl_4b）或完整文件名后再锁定下载。"
            elif len(matched) > 1:
                req_toks = [t for t in _tokens(expanded["api_query"]) if t not in _BROAD_TOKENS]
                if req_toks:
                    final_items = [
                        item for item in matched
                        if all(_norm(t) in _norm(f"{item.get('filename', '')} {item.get('name', '')}") for t in req_toks)
                    ]
                else:
                    final_items = []
                    needs_refine = True
                    quick_filters = available_versions[:8]
                    refine_hint = "当前关键词过于宽泛，请补充具体版本号或完整文件名以精确锁定。"
    else:
        if filter_text:
            ft_norm = _norm(filter_text)
            final_items = [
                item for item in matched
                if _base_matches(item.get("base_model", ""), filter_text) or ft_norm in _norm(_haystack(item))
            ]
        if kind == "loras" and len(final_items) > 1:
            quick_filters = available_bases[:8]
            if len(available_bases) >= 2:
                refine_hint = "模糊搜索检出多个底模版本，可点击下方底模或填写完整模型名并切换「精确搜索」以锁定可用 LoRA。"
            else:
                refine_hint = "检出多个候选版本，建议核对触发词与适配底模，或输入完整模型名精确锁定。"
        elif kind != "custom_nodes" and kind != "workflows" and len(final_items) > 1:
            quick_filters = available_versions[:8]
            refine_hint = "检出多个版本/量化分支，可补充详细版本号（如点击下方标签）并切换「精确搜索」精确锁定文件。"

    final_items.sort(key=lambda r: (
        not r.get("verified", False),
        not r.get("installed", False),
        -(r.get("stars") or 0),
        -(r.get("downloads") or 0),
        str(r.get("filename") or r.get("name") or ""),
    ))

    out = {
        "kind": kind,
        "kind_label": KIND_LABELS[kind],
        "query": query,
        "expanded_query": expanded["api_query"],
        "mode": mode,
        "filter_text": filter_text,
        "prefer": prefer,
        "sources_used": sources_used,
        "total": len(final_items),
        "items": final_items[:MAX_RESULTS],
        "needs_refine": needs_refine,
        "refine_hint": refine_hint,
        "quick_filters": quick_filters,
        "available_base_models": available_bases[:10],
        "available_versions": available_versions[:10],
    }
    if kind == "workflows":
        out["ai_fallback_disclaimer"] = WORKFLOW_AI_DISCLAIMER
        out["no_workflow_found"] = len(final_items) == 0
    return out


def _safe_wf_filename(name):
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", str(name or "workflow.json")).strip(". ")
    if not cleaned.lower().endswith(".json"):
        cleaned += ".json"
    if len(cleaned) > 118:
        cleaned = cleaned[:113] + ".json"
    return cleaned


def _fetch_remote_wf(url):
    current = str(url or "").strip()
    for hop in range(6):
        parsed = urlsplit(current)
        host = (parsed.hostname or "").lower()
        if parsed.scheme != "https" or host not in ALLOWED_WF_HOSTS or parsed.username or parsed.password:
            raise ValueError("仅支持从 Hugging Face、hf-mirror、GitHub raw 或 Civitai 安全导入工作流 JSON。")
        if host == "huggingface.co" and "/blob/" in parsed.path:
            current = current.replace("/blob/", "/resolve/", 1)
            parsed = urlsplit(current)
        with _client(WF_FETCH_TIMEOUT) as client, client.stream("GET", current) as resp:
            if resp.status_code in (301, 302, 303, 307, 308):
                loc = resp.headers.get("location")
                if not loc or hop == 5:
                    raise ValueError("工作流重定向异常，已中止导入。")
                current = urljoin(current, loc)
                continue
            if resp.status_code != 200:
                raise ValueError(f"无法读取远程工作流（HTTP {resp.status_code}）。")
            chunks = []
            size = 0
            for chunk in resp.iter_bytes(chunk_size=65536):
                size += len(chunk)
                if size > personal.MAX_BYTES:
                    raise ValueError("工作流文件超过 5 MB 上限，已中止。")
                chunks.append(chunk)
            return b"".join(chunks)
    raise ValueError("工作流重定向次数过多，已中止。")


def _valid_page_url(url):
    text = str(url or "").strip()
    if not text or len(text) > 512:
        return ""
    try:
        parsed = urlsplit(text)
    except ValueError:
        return ""
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or host not in ALLOWED_SOURCE_PAGE_HOSTS or parsed.username or parsed.password:
        return ""
    return text


def _record_workflow_source(sources_meta_path, flow_id, repo, page_url, mirror_page_url=""):
    if not sources_meta_path or not flow_id:
        return
    clean_page = _valid_page_url(page_url)
    clean_mirror = _valid_page_url(mirror_page_url)
    if not clean_page and not clean_mirror:
        return
    meta_file = Path(sources_meta_path)
    existing = {}
    if meta_file.is_file():
        try:
            loaded = json.loads(meta_file.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing = loaded
        except (OSError, ValueError):
            existing = {}
    existing[flow_id] = {
        "repo": str(repo or "")[:120],
        "page_url": clean_page or clean_mirror,
        "mirror_page_url": clean_mirror,
    }
    meta_file.parent.mkdir(parents=True, exist_ok=True)
    tmp = meta_file.with_suffix(".tmp")
    tmp.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(meta_file)


def import_remote_workflow(data, state_workflows_dir, sources_meta_path=None):
    root = Path(state_workflows_dir)
    builtin_path = str(data.get("builtin_path") or "").strip()
    if builtin_path:
        norm_rel = builtin_path.replace("\\", "/")
        parts = norm_rel.split("/")
        if len(parts) != 2 or parts[0] not in ("artdesk", "img2img") or not parts[1].endswith(".json") or ".." in parts:
            raise ValueError("内置工作流路径无效。")
        target = (_BUNDLED_WF_ROOT / parts[0] / parts[1]).resolve()
        if not target.is_relative_to(_BUNDLED_WF_ROOT.resolve()) or not target.is_file():
            raise ValueError("未找到对应内置工作流文件。")
        raw_text = target.read_text(encoding="utf-8-sig")
        name = _safe_wf_filename(parts[1])
        stored = personal.store_flow(root, name, raw_text)
        src = UPSTREAM_WORKFLOW_SOURCES.get(Path(parts[1]).stem, _SRC_ANIMA)
        _record_workflow_source(sources_meta_path, stored["id"], src["label"], src["url"], src["mirror_url"])
        return {"id": stored["id"], "name": name}
    remote_url = str(data.get("url") or "").strip()
    if not remote_url:
        raise ValueError("缺少工作流来源地址。")
    raw_bytes = _fetch_remote_wf(remote_url)
    personal.decode(raw_bytes)
    fname = _safe_wf_filename(data.get("filename") or unquote(urlsplit(remote_url).path.split("/")[-1]) or "workflow.json")
    stored = personal.store_flow(root, fname, raw_bytes.decode("utf-8-sig"))
    page_url = data.get("page_url") or remote_url.replace("/resolve/", "/blob/", 1)
    mirror_page_url = data.get("mirror_page_url") or ""
    _record_workflow_source(sources_meta_path, stored["id"], data.get("repo") or "", page_url, mirror_page_url)
    return {"id": stored["id"], "name": fname}


def build_workflow_prompt(data, *, directory=""):
    op = str(data.get("op") or "prompt").strip()
    model_file = str(data.get("model_file") or "").strip()
    model_kind = str(data.get("model_kind") or "diffusion_models").strip()
    if model_kind not in ("diffusion_models", "checkpoints"):
        model_kind = "diffusion_models"
    if model_file and (authoring._contains_credential(model_file) or authoring._contains_local_path(model_file) or len(model_file) > 180):
        raise ValueError("模型名称请仅填写文件名，不要包含本机绝对路径或密钥。")

    local_models = []
    local_tes = []
    local_vaes = []
    if directory:
        try:
            _, files, _ = catalog.scan(directory)
            for row in files:
                name = catalog.logical(row.get("file", "")).split("/")[-1]
                k = row.get("kind", "")
                if k in ("diffusion_models", "checkpoints") and name not in local_models:
                    local_models.append(name)
                elif k == "text_encoders" and name not in local_tes:
                    local_tes.append(name)
                elif k == "vae" and name not in local_vaes:
                    local_vaes.append(name)
        except (OSError, ValueError):
            pass

    if op == "import_json":
        raw_text = str(data.get("content") or "").strip()
        raw_text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text, flags=re.I).strip()
        if not raw_text:
            raise ValueError("请先粘贴 AI 生成的 ComfyUI 工作流 JSON。")
        parsed = personal.decode(raw_text.encode("utf-8"))
        # Support wrapper {"workflow": {...}} or {"prompt": {...}}
        if isinstance(parsed.get("workflow"), dict) and parsed["workflow"]:
            parsed = parsed["workflow"]
        name_base = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(model_file).stem if model_file else "ai_generated")[:48] or "ai_generated"
        fname = _safe_wf_filename(f"ai_{name_base}.json")
        return {"parsed": parsed, "name": fname, "content": json.dumps(parsed, ensure_ascii=False, indent=2), "disclaimer": WORKFLOW_AI_DISCLAIMER}

    target_name = model_file or (local_models[0] if local_models else "<你的模型文件名.safetensors>")
    loader = "CheckpointLoaderSimple" if model_kind == "checkpoints" else "UNETLoader"
    te_note = ("本机已有文本编码器：" + "、".join(local_tes[:8])) if local_tes else "文本编码器请按该模型官方说明填写对应 .safetensors 文件名"
    vae_note = ("本机已有 VAE：" + "、".join(local_vaes[:6])) if local_vaes else "VAE 请按该模型官方说明填写对应 .safetensors 文件名"

    web_prompt = (
        f"请帮我为模型「{target_name}」搭建一份可直接导入画笺/ComfyUI 的最小可用 **API 格式** JSON 工作流"
        f"（仅使用 {loader}、CLIPLoader/DualCLIPLoader、VAELoader、CLIPTextEncode、EmptyLatentImage/EmptySD3LatentImage、"
        f"KSampler、VAEDecode、SaveImage 等标准原生节点，batch_size=1，不要子图或注释，不要编造本机绝对路径）。"
        f"{te_note}；{vae_note}。"
        f"请只输出单个合法 JSON 对象（节点 ID 为字符串键，值含 class_type 与 inputs），"
        f"并附上该模型建议的步数、CFG、采样器与调度器说明。（已知悉：AI 搭建的工作流质量无法保障，仅作连通测试。）"
    )
    api_prompt = (
        "请只输出一个 JSON 对象，格式为 "
        '{"v":1,"intent":"search","message":"一句话说明所用节点与参数假设（提醒质量无法保障）","workflow":{...ComfyUI API 格式节点字典...}}。\n'
        f"目标模型：{target_name}（加载器：{loader}）。{te_note}；{vae_note}。\n"
        "约束：仅使用 ComfyUI 标准原生节点（不含子图、不含外部插件、不含本机绝对路径、batch_size=1、含 SaveImage 节点）。"
    )
    return {
        "disclaimer": WORKFLOW_AI_DISCLAIMER,
        "web_prompt": web_prompt,
        "api_prompt": api_prompt,
        "model_file": target_name,
        "model_kind": model_kind,
        "local_models": local_models[:24],
        "local_text_encoders": local_tes[:12],
        "local_vaes": local_vaes[:12],
    }
