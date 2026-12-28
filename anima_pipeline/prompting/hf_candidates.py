import re
import unicodedata
from .model_scope import identity_key, normalize
_TARGETS = frozenset({"base", "anima29", "anima38", "gem", "turbo", "krea", "raw", "moss", "moss_turbo", "layout", "nova_xl", "animagine_xl"})
_REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}/[A-Za-z0-9][A-Za-z0-9._-]{0,95}")
_FILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _().+-]*(?:/[A-Za-z0-9][A-Za-z0-9 _().+-]*)*\.safetensors", re.IGNORECASE)
_NON_IDENTITY = frozenset({"lora", "locon", "character", "characters", "anime", "manga", "model", "checkpoint", "version", "style", "art", "artist", "illustration", "person", "people", "human", "girl", "boy", "1girl", "1boy", "solo", "pack", "bundle", "collection", "set", "group", "multiple", "various", "assorted", "duo", "couple", "real", "anima", "anima29", "anima38", "krea", "krea2", "moss", "mossimage", "image", "nova", "novaxl", "novaanimexl", "xl", "animagine", "animaginexl", "sdxl", "base", "gem", "turbo", "raw", "layout", "sft", "test", "sample", "masterpiece", "quality", "best", "safetensors", "fp16", "bf16", "fp32", "diffusers", "peft", "adapter", "texttoimage"})
_BAD_TAG = re.compile(r"(?i)\b(?:style|artstyle|artist|concept art|nsfw|explicit|nude|nudity|porn|pornographic|hentai|r[ -]?18|adult(?: content)?|sexual content|mature(?: content)?|real|celebrity|celebrities|actress|actor|singer|musician|politician|influencer|youtuber|streamer|live action|irl|realperson|realpeople|pack|bundle|collection|compilation|multiple|various|assorted|group|set|mix|characters|duo|couple|all in one|all-in-one)\b")
_BAD_PROMPT = re.compile(r"(?i)\b(?:nsfw|explicit|nude|nudity|porn|pornographic|hentai|r[ -]?18|adult(?: content)?|sexual content|mature(?: content)?|real|celebrity|celebrities|actress|actor|singer|musician|politician|influencer|youtuber|streamer|live action|irl|realperson|realpeople|pack|bundle|collection|compilation|multiple|various|assorted|group|set|mix|characters|duo|couple|all in one|all-in-one)\b")
_LORA = re.compile(r"(?i)(?<![a-z0-9])lora(?![a-z0-9])")
_ANIMA_CLAIM = re.compile(r"(?<![a-z0-9])anima(?: ?29| ?38|2\.9|3\.8)?(?![a-z0-9])")
_KREA_CLAIM = re.compile(r"(?<![a-z0-9])krea(?: ?2(?:\.0)?)?(?![a-z0-9])")
_MOSS_IMAGE = re.compile(r"(?<![a-z0-9])moss image(?![a-z0-9])")
_NOVA = re.compile(r"(?<![a-z0-9])nova(?: anime)? xl(?![a-z0-9])")
_ANIMAGINE = re.compile(r"(?<![a-z0-9])animagine(?: xl)?(?![a-z0-9])")
_UNSUPPORTED = re.compile(r"(?<![a-z0-9])(?:sdxl|sd ?1\.5|sd ?2\.1|sd15|sd21|stable ?diffusion|pony|illustrious|flux(?:\.\d+)?|pixart|kolors|hunyuan|qwen ?image|krea ?1(?:\.0)?)(?![a-z0-9])")
def _fold(text): return " ".join(unicodedata.normalize("NFKC", str(text)).replace("\\", "").casefold().replace("_", " ").replace("-", " ").split())
def _clean(text): return " ".join(unicodedata.normalize("NFKC", str(text)).replace("\\", "").split())
def _word(text, word): return re.search(r"(?<![a-z0-9])" + re.escape(word) + r"(?![a-z0-9])", text) is not None
def _pieces(text): return [piece.strip() for piece in re.split(r"[,，\r\n]+", text) if piece.strip()]
def _string_list(value): return value if isinstance(value, list) and all(isinstance(item, str) for item in value) else None
def _texts(value):
    if isinstance(value, str): return [value]
    return [] if value is None else _string_list(value)
def _safe_trigger(text):
    if not 0 < len(text) <= 200 or not text.isascii(): return False
    return re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 '._():;/\-]*", text) is not None and ".." not in text and "//" not in text
def _evidence(text, norm_name, norm_series, project_key):
    match = re.fullmatch(r"(.+?)\s*\(([^()]+)\)", _clean(text))
    if match is None:
        token = normalize(text)
        if token == norm_name and identity_key(text, norm_series) == project_key: return "name"
        return "series" if token == norm_series else None
    base_name, base_series = normalize(match.group(1)), normalize(match.group(2))
    if base_name == norm_name and base_series == norm_series: return "match" if identity_key(text, norm_series) == project_key else "conflict"
    if base_name == norm_name or base_series == norm_series: return "conflict"
    if not base_name or not base_series or base_name in _NON_IDENTITY or base_series in _NON_IDENTITY or re.fullmatch(r"v?\d+(?:\.\d+)*", base_series): return None
    return "other"
def _anima_markers(text):
    markers = set()
    if re.search(r"(?<![\d.])(?:2\.9|2 9)(?!\d)(?!\.\d)|(?<![a-z0-9])anima ?29(?![a-z0-9])", text): markers.add("anima29")
    if re.search(r"(?<![\d.])(?:3\.8|3 8)(?!\d)(?!\.\d)|(?<![a-z0-9])anima ?38(?![a-z0-9])", text): markers.add("anima38")
    if re.search(r"(?<![a-z0-9])gem(?![a-z0-9])", text): markers.add("gem")
    if re.search(r"(?<![a-z0-9])base(?![a-z0-9])", text): markers.add("base")
    return markers
def _anima_target(folded):
    tokens = folded.split()
    if not tokens or (tokens[0] != "anima" and re.fullmatch(r"anima(?:29|38|2\.9|3\.8)", tokens[0]) is None): return None
    markers = _anima_markers(folded)
    if len(markers) != 1: return None
    rest = re.sub(r"(?<![\d.])(?:2\.9|2 9|3\.8|3 8)(?!\d)(?!\.\d)|(?<![a-z0-9])(?:gem|base)(?![a-z0-9])", " ", " ".join(tokens[1:]))
    leftover = [token for token in rest.split() if token not in {"model", "checkpoint", "diffusion", "version"}]
    return None if leftover and not all(token.isdigit() for token in leftover) else next(iter(markers))
def _krea_target(folded, descriptor):
    exact = re.fullmatch(r"krea ?2(?:\.0)?", folded) is not None
    if not exact and (folded != "krea" or not re.search(r"(?<![a-z0-9])krea ?2(?:\.0)?(?![a-z0-9])", descriptor)): return None
    if _word(descriptor, "raw"):
        return None if _word(descriptor, "turbo") else ("raw" if _word(descriptor, "anime") else None)
    if _word(descriptor, "anime"): return "krea" if _word(descriptor, "turbo") else None
    return "turbo"
def _moss_target(folded, descriptor):
    tokens = folded.split()
    if folded == "moss":
        if not _word(descriptor, "moss image"): return None
        flags = set()
    elif tokens[:2] != ["moss", "image"]: return None
    else:
        flags = set(tokens[2:]) - {"model"}
        if not flags <= {"base", "sft", "turbo"}: return None
    if "base" in flags: return "layout" if len(flags) == 1 else None
    if _word(descriptor, "base"): return "layout"
    return "moss_turbo" if "turbo" in flags or _word(descriptor, "turbo") else "moss"
def _resolve_target(base_model, descriptor):
    canonical = {"circlestone-labs/anima": "anima base", "gazingstars123/anima-2.9b": "anima 2.9",
                 "lylogummy/anima-3.8b": "anima 3.8", "aivv73/anima-gem-3.8b": "anima gem",
                 "openmoss-team/moss-image-sft": "moss image sft",
                 "openmoss-team/moss-image-base": "moss image base",
                 "ricecake/krea-2-anime-tuned-turbo": "krea 2 anime turbo"}
    folded = _fold(canonical.get(base_model.casefold(), base_model))
    target = _anima_target(folded)
    if target is None: target = _krea_target(folded, descriptor)
    if target is None: target = _moss_target(folded, descriptor)
    if target is None and re.fullmatch(r"nova (?:anime )?xl(?: v?\d+(?:\.\d+)*)?", folded): target = "nova_xl"
    if target is None and re.fullmatch(r"animagine(?: xl)?(?: v?\d+(?:\.\d+)*)?", folded): target = "animagine_xl"
    return target
def _architecture_conflict(descriptor, target):
    if _UNSUPPORTED.search(descriptor): return True
    markers = _anima_markers(descriptor)
    if _ANIMA_CLAIM.search(descriptor) and target not in ("base", "anima29", "anima38", "gem"): return True
    if _KREA_CLAIM.search(descriptor) and target not in ("turbo", "krea", "raw"): return True
    if _MOSS_IMAGE.search(descriptor) and target not in ("moss", "moss_turbo", "layout"): return True
    if _NOVA.search(descriptor) and target != "nova_xl": return True
    if _ANIMAGINE.search(descriptor) and target != "animagine_xl": return True
    return target in ("base", "anima29", "anima38", "gem") and any(marker != target for marker in markers)
def _base_values(value):
    values = [value] if isinstance(value, str) else _string_list(value)
    return values if values and all(item.strip() for item in values) else None
def _file_data(entry):
    if not isinstance(entry, dict): return None
    path, lfs, size = entry.get("rfilename"), entry.get("lfs"), entry.get("size")
    if not isinstance(path, str) or len(path) > 255 or ".." in path or _FILE.fullmatch(path) is None: return None
    if not isinstance(lfs, dict) or isinstance(size, bool) or not isinstance(size, int) or size <= 0 or isinstance(lfs.get("size"), bool) or not isinstance(lfs.get("size"), int) or lfs.get("size") != size: return None
    digest = lfs.get("sha256")
    if not isinstance(digest, str) or re.fullmatch(r"[0-9a-fA-F]{64}", digest) is None: return None
    return path, digest.lower(), size
def candidates(info, target, name, series):
    if not isinstance(info, dict) or not isinstance(target, str) or target not in _TARGETS: return []
    if not isinstance(name, str) or not isinstance(series, str) or not name.strip() or not series.strip(): return []
    norm_name, norm_series = normalize(name), normalize(series)
    project_key = identity_key(name, series)
    if not norm_name or not norm_series or project_key != (norm_series, norm_name): return []
    repo, revision = info.get("id"), info.get("sha")
    if info.get("gated") is not False or info.get("private") is not False or info.get("disabled", False) is not False: return []
    if not isinstance(repo, str) or _REPO.fullmatch(repo) is None or ".." in repo: return []
    if not isinstance(revision, str) or re.fullmatch(r"[0-9a-fA-F]{40}", revision) is None: return []
    tags, card = _string_list(info.get("tags")), info.get("cardData")
    if tags is None or not isinstance(card, dict): return []
    card_tags = _string_list(card.get("tags", []))
    if card_tags is None: return []
    repo_name, all_tags = repo.split("/", 1)[1], tags + card_tags
    lora_seen = False
    for tag in [repo_name] + all_tags:
        if _BAD_TAG.search(_fold(tag)): return []
        lora_seen = lora_seen or _LORA.search(_fold(tag)) is not None
    if not lora_seen: return []
    trigger_texts = _texts(card.get("trigger_words"))
    prompt = card.get("instance_prompt")
    if trigger_texts is None or not isinstance(prompt, (str, type(None))): return []
    trigger_values = trigger_texts + ([] if prompt is None else [prompt])
    confirmed_name = confirmed_series = False; selected_trigger = None
    sources = [(tag, False) for tag in all_tags] + [(value, True) for value in trigger_values]
    for text, is_trigger in sources:
        for piece in _pieces(text):
            kind = _evidence(piece, norm_name, norm_series, project_key)
            if kind in ("conflict", "other") or (is_trigger and _BAD_PROMPT.search(_fold(piece))): return []
            confirmed_name = confirmed_name or kind in ("match", "name")
            confirmed_series = confirmed_series or kind in ("match", "series")
            if is_trigger and selected_trigger is None and kind in ("match", "name"):
                candidate_trigger = _clean(piece).strip(" -–—|,;:._")
                if _safe_trigger(candidate_trigger): selected_trigger = candidate_trigger
    if not confirmed_name or not confirmed_series or selected_trigger is None: return []
    base_values, siblings = _base_values(card.get("base_model")), info.get("siblings")
    if base_values is None or not isinstance(siblings, list): return []
    output, seen = [], set()
    for sibling in siblings:
        file_data = _file_data(sibling)
        if file_data is None: continue
        path, digest, size = file_data; descriptor = _fold(repo_name + " " + path)
        if _architecture_conflict(descriptor, target): continue
        if any(_resolve_target(base_model, descriptor) != target for base_model in base_values): continue
        if digest in seen: continue
        seen.add(digest)
        output.append({"name": name, "series": series, "target": target, "sha256": digest, "size_bytes": size, "trigger": selected_trigger, "repo": repo, "revision": revision.lower(), "path": path})
    return output
