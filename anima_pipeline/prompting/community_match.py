from __future__ import annotations

import math
import re
import unicodedata

from .model_scope import identity_key as _identity_key, normalize as _normalize_identity

_TARGETS = frozenset(
    {
        "base",
        "anima29",
        "anima38",
        "gem",
        "turbo",
        "krea",
        "raw",
        "moss",
        "moss_turbo",
        "layout",
        "nova_xl",
        "animagine_xl",
    }
)

_TARGET_FAMILIES = {
    "base": "anima",
    "anima29": "anima",
    "anima38": "anima",
    "gem": "anima",
    "turbo": "krea",
    "raw": "krea",
    "layout": "moss",
    "krea": "krea",
    "moss": "moss",
    "moss_turbo": "moss",
    "nova_xl": "nova",
    "animagine_xl": "animagine",
}

_WHITESPACE_PATTERN = re.compile(r"\s+")
_TITLE_SPLIT_PATTERN = re.compile(r"\s*[|｜]\s*|\s+[-–—]\s+")
_COMMA_SPLIT_PATTERN = re.compile(r"[,，、]")
_TRAILING_GROUP_PATTERN = re.compile(r"\s*[\(\[\{]\s*([^()\[\]{}]*?)\s*[\)\]\}]\s*$")
_QUALIFIED_PATTERN = re.compile(r"([^()]+?)\s*\(\s*([^()]+?)\s*\)")
_NAME_PATTERN = re.compile(r"[a-z0-9][a-z0-9 '._-]*")
_SERIES_PATTERN = re.compile(r"[a-z0-9][a-z0-9 '._:;!?/\-]*")
_FILE_NAME_PATTERN = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9 _().+\-]*\.safetensors", re.IGNORECASE
)
_TRIGGER_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9 '()._:;/\-]*")
_COLLECTION_SEPARATOR_PATTERN = re.compile(r"[&+/]|\b(?:and|vs|feat|featuring|with|x)\b")

_ANIMA_29_PATTERN = re.compile(
    r"(?<![\d.])(?:2\.9|2_9)(?!\d)(?!\.\d)|(?<![a-z0-9])anima[ _-]?29(?![a-z0-9])",
    re.IGNORECASE,
)
_ANIMA_38_PATTERN = re.compile(
    r"(?<![\d.])(?:3\.8|3_8)(?!\d)(?!\.\d)|(?<![a-z0-9])anima[ _-]?38(?![a-z0-9])",
    re.IGNORECASE,
)
_ANIMA_MARKER_PATTERNS = {
    "anima29": _ANIMA_29_PATTERN,
    "anima38": _ANIMA_38_PATTERN,
    "gem": re.compile(r"(?<![a-z0-9])gem(?![a-z0-9])", re.IGNORECASE),
    "base": re.compile(r"(?<![a-z0-9])base(?![a-z0-9])", re.IGNORECASE),
    "turbo": re.compile(r"(?<![a-z0-9])turbo(?![a-z0-9])", re.IGNORECASE),
    "raw": re.compile(r"(?<![a-z0-9])raw(?![a-z0-9])", re.IGNORECASE),
    "layout": re.compile(r"(?<![a-z0-9])layout(?![a-z0-9])", re.IGNORECASE),
}
_ANIMA_STANDALONE_PATTERN = re.compile(r"(?<![a-z0-9])anima(?![a-z0-9])", re.IGNORECASE)
_ANIMA_ATTACHED_PATTERN = re.compile(
    r"(?<![a-z0-9])anima[ _-]?(?:29|38|2\.9|3\.8)(?![a-z0-9])", re.IGNORECASE
)

_KREA2_PATTERN = re.compile(
    r"(?<![a-z0-9])krea[ _-]*2(?:\.0)?(?![a-z0-9])", re.IGNORECASE
)
_KREA_TOKEN_PATTERN = re.compile(r"(?<![a-z0-9])krea(?![a-z0-9])", re.IGNORECASE)
_KREA1_PATTERN = re.compile(
    r"(?<![a-z0-9])krea[ _-]*1(?:\.0)?(?![a-z0-9])", re.IGNORECASE
)
_MOSS_IMAGE_PATTERN = re.compile(
    r"(?<![a-z0-9])moss[ _-]+image(?![a-z0-9])", re.IGNORECASE
)
_TURBO_WORD_PATTERN = re.compile(r"(?<![a-z0-9])turbo(?![a-z0-9])", re.IGNORECASE)
_NOVA_FAMILY_PATTERN = re.compile(
    r"(?<![a-z0-9])nova[ _-]+(?:anime[ _-]+)?xl(?![a-z0-9])", re.IGNORECASE
)
_ANIMAGINE_FAMILY_PATTERN = re.compile(
    r"(?<![a-z0-9])animagine(?:[ _-]*xl)?(?![a-z0-9])", re.IGNORECASE
)
_UNSUPPORTED_ARCH_PATTERN = re.compile(
    r"(?<![a-z0-9])(?:sdxl|sd[ _-]?1\.5|sd[ _-]?2\.1|sd15|sd21|stable[ _-]+diffusion|"
    r"pony|illustrious|flux(?:\.\d+)?|pixart|kolors|hunyuan|qwen[ _-]?image)(?![a-z0-9])",
    re.IGNORECASE,
)
_NOVA_BASE_PATTERN = re.compile(r"nova (?:anime )?xl(?: (?:v)?\d+(?:\.\d+)*)?")
_ANIMAGINE_BASE_PATTERN = re.compile(r"animagine ?xl(?: (?:v)?\d+(?:\.\d+)*)?")

_BASE_EXTRA_WORDS = frozenset({"model", "checkpoint", "diffusion", "version"})
_NOISE_WORDS = frozenset(
    {
        "anima",
        "base",
        "gem",
        "turbo",
        "raw",
        "layout",
        "krea",
        "moss",
        "image",
        "nova",
        "xl",
        "animagine",
        "sdxl",
        "pony",
        "illustrious",
        "flux",
        "sd",
        "lora",
        "locon",
        "model",
        "checkpoint",
        "version",
        "ver",
        "v",
        "anime",
        "manga",
        "character",
        "characters",
        "safetensor",
        "safetensors",
        "fp16",
        "bf16",
        "fp32",
        "final",
        "release",
        "official",
        "new",
        "fixed",
        "fix",
    }
)
_GENERIC_LABELS = frozenset(
    {
        "character",
        "characters",
        "anime",
        "manga",
        "game",
        "model",
        "lora",
        "style",
        "art",
        "artstyle",
        "illustration",
        "fanart",
        "original",
        "originalcharacter",
        "unknown",
        "test",
        "sample",
        "girl",
        "girls",
        "boy",
        "boys",
        "1girl",
        "1boy",
        "solo",
        "person",
        "people",
        "human",
        "pack",
        "bundle",
        "collection",
        "compilation",
        "set",
        "group",
        "multiple",
        "various",
        "assorted",
        "duo",
        "couple",
        "real",
        "realperson",
        "realpeople",
        "reallife",
        "realworld",
        "celebrity",
        "celebrities",
        "actress",
        "actor",
        "singer",
        "musician",
        "politician",
        "influencer",
        "youtuber",
        "streamer",
        "liveaction",
        "irl",
        "anima",
        "anima29",
        "anima38",
        "krea",
        "krea2",
        "moss",
        "mossimage",
        "mossimageturbo",
        "nova",
        "novaxl",
        "novaanimexl",
        "xl",
        "animagine",
        "animaginexl",
        "sdxl",
        "pony",
        "illustrious",
        "flux",
        "base",
        "gem",
        "turbo",
        "raw",
        "layout",
        "checkpoint",
        "safetensor",
        "safetensors",
        "trained",
        "trigger",
        "version",
        "final",
        "release",
        "new",
        "official",
    }
)

_STYLE_PATTERN = re.compile(
    r"\b(?:style|artstyle|artist|concept\s+art)\b", re.IGNORECASE
)
_REAL_PATTERN = re.compile(
    r"\b(?:real|celebrity|celebrities|actress|actor|singer|musician|politician|"
    r"influencer|youtuber|streamer|live\s+action|irl)\b",
    re.IGNORECASE,
)
_COLLECTION_PATTERN = re.compile(
    r"\b(?:pack|bundle|collection|compilation|multiple|various|assorted|group|set|"
    r"mix|characters|duo|couple|all[ -]in[ -]one)\b",
    re.IGNORECASE,
)
_NSFW_PATTERN = re.compile(
    r"\b(?:nsfw|explicit|nude|nudity|porn|pornographic|hentai|r[ -]?18|"
    r"adult\s+content|sexual\s+content|mature\s+content)\b",
    re.IGNORECASE,
)
_URL_PATTERN = re.compile(
    r"(?:https?://|ftp://|www\.|://|mailto:|javascript:|data:|vbscript:)",
    re.IGNORECASE,
)
_DANGER_PATTERNS = (
    re.compile(r"<[^>]*>"),
    re.compile(r"<\||\[/?INST\]|<<SYS>>", re.IGNORECASE),
    re.compile(
        r"\b(?:ignore|disregard|forget|override)\b[^.;\n]{0,40}"
        r"\b(?:previous|above|prior|instructions?|prompts?|rules?|directions?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:system|developer)\s+(?:prompt|message|instructions?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:jailbreak|prompt\s+injection|developer\s+mode|do\s+anything\s+now)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:eval|exec)\s*\(|__import__|os\.system|subprocess|powershell|"
        r"cmd\.exe|rm\s+-rf|drop\s+table|union\s+select",
        re.IGNORECASE,
    ),
    re.compile(
        r"\.\.[\\/]|[\\/](?:etc|bin|usr|home|root|tmp)[\\/]", re.IGNORECASE
    ),
    re.compile(r"[{}`$\\]"),
)


def _clean_display_text(text: object) -> str:
    if not isinstance(text, str):
        return ""
    normalized = unicodedata.normalize("NFKC", text).replace("\\", "")
    return _WHITESPACE_PATTERN.sub(" ", normalized).strip()


def _clean_tag_label(text: object) -> str:
    cleaned = _clean_display_text(text).replace("_", " ")
    cleaned = _WHITESPACE_PATTERN.sub(" ", cleaned).strip()
    return cleaned.strip(" -–—|,;:._").strip().casefold()


def _clean_trigger_text(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text).replace("\\", "")
    normalized = _WHITESPACE_PATTERN.sub(" ", normalized).strip()
    return normalized.strip(" -–—|,;:._")


def _fold_model_label(text: object) -> str:
    normalized = _clean_display_text(text).casefold()
    normalized = normalized.replace("_", " ").replace("-", " ")
    return _WHITESPACE_PATTERN.sub(" ", normalized).strip()


def _split_commas(text: str) -> list[str]:
    return [
        piece.strip() for piece in _COMMA_SPLIT_PATTERN.split(text) if piece.strip()
    ]


def _is_noise_token(token: str) -> bool:
    if token in _NOISE_WORDS or token.isdigit():
        return True
    if re.fullmatch(r"v\d+(?:\.\d+)*", token):
        return True
    if re.fullmatch(r"ver\d+(?:\.\d+)*", token):
        return True
    if re.fullmatch(r"\d+(?:\.\d+)+", token):
        return True
    if re.fullmatch(r"anima(?:29|38|2\.9|3\.8)", token):
        return True
    if re.fullmatch(r"krea2(?:\.0)?", token):
        return True
    if re.fullmatch(r"animaginexl", token):
        return True
    if re.fullmatch(r"nova(?:anime)?xl", token):
        return True
    if re.fullmatch(r"mossimage(?:turbo)?", token):
        return True
    return False


def _is_noise_segment(segment: object) -> bool:
    normalized = _clean_display_text(segment).casefold()
    normalized = re.sub(r"[^a-z0-9.]+", " ", normalized)
    tokens = [token.strip(".") for token in normalized.split() if token.strip(".")]
    if not tokens:
        return True
    if not all(_is_noise_token(token) for token in tokens):
        return False
    return any(
        any(character.isalpha() for character in token) or "." in token
        for token in tokens
    )


def _strip_trailing_noise_groups(text: str) -> str:
    working = _clean_display_text(text)
    while working:
        match = _TRAILING_GROUP_PATTERN.search(working)
        if match is None:
            break
        if not _is_noise_segment(match.group(1)):
            break
        prefix = working[: match.start()].rstrip(" -_|,:;")
        if not prefix:
            break
        working = prefix
    return working


def _parse_qualified_piece(piece: str) -> tuple[str, str] | None:
    if not isinstance(piece, str):
        return None
    cleaned_piece = _strip_trailing_noise_groups(piece)
    match = _QUALIFIED_PATTERN.fullmatch(cleaned_piece)
    if match is None:
        return None
    name = _clean_tag_label(match.group(1))
    series = _clean_tag_label(match.group(2))
    if not name or not series:
        return None
    return (name, series)


def _anima_variant_markers(text: object) -> set[str]:
    folded = _clean_display_text(text).casefold()
    markers = set()
    for marker_target, pattern in _ANIMA_MARKER_PATTERNS.items():
        if pattern.search(folded):
            markers.add(marker_target)
    return markers


def _anima_base_markers(base_folded: str) -> set[str] | None:
    tokens = base_folded.split()
    if not tokens:
        return None
    first_token = tokens[0]
    if first_token == "anima":
        remainder = [
            token for token in tokens[1:] if token not in _BASE_EXTRA_WORDS
        ]
    elif re.fullmatch(r"anima(?:29|38|2\.9|3\.8)", first_token):
        remainder = []
    else:
        return None
    if remainder:
        remainder_text = " ".join(remainder)
        for pattern in _ANIMA_MARKER_PATTERNS.values():
            remainder_text = pattern.sub(" ", remainder_text)
        leftover = _WHITESPACE_PATTERN.sub(" ", remainder_text).strip()
        if leftover:
            markers_with_context = _anima_variant_markers(base_folded)
            if not (leftover.isdigit() and markers_with_context):
                return None
    return _anima_variant_markers(base_folded)


def _krea_base_status(base_folded: str) -> str:
    if re.fullmatch(r"krea ?2(?:\.0)?", base_folded):
        return "exact"
    if base_folded == "krea":
        return "generic"
    if base_folded.startswith("krea") or base_folded.startswith("flux"):
        return "invalid"
    return "none"


def _moss_base_status(base_folded: str) -> str:
    tokens = base_folded.split()
    if tokens[:2] == ["moss", "image"]:
        remainder = set(tokens[2:])
        if not remainder <= {"turbo", "base", "model"}:
            return "invalid"
        if "turbo" in remainder and "base" in remainder:
            return "invalid"
        if "turbo" in remainder:
            return "turbo"
        return "base"
    if base_folded == "moss":
        return "generic"
    if tokens and tokens[0].startswith("moss"):
        return "invalid"
    return "none"


def _family_claims(text: object) -> list[tuple[str, str | None]]:
    folded = _clean_display_text(text).casefold()
    if not folded:
        return []
    claims = []
    has_anima = (
        _ANIMA_STANDALONE_PATTERN.search(folded) is not None
        or _ANIMA_ATTACHED_PATTERN.search(folded) is not None
    )
    if has_anima:
        markers = _anima_variant_markers(folded)
        if markers:
            for marker in sorted(markers):
                claims.append(("anima", marker))
        else:
            claims.append(("anima", None))
    if _UNSUPPORTED_ARCH_PATTERN.search(folded):
        claims.append(("unsupported", None))
    if _KREA2_PATTERN.search(folded):
        claims.append(("krea", "krea"))
    elif _KREA_TOKEN_PATTERN.search(folded):
        if _KREA1_PATTERN.search(folded):
            claims.append(("unsupported", None))
        else:
            claims.append(("krea", None))
    if _MOSS_IMAGE_PATTERN.search(folded):
        if _TURBO_WORD_PATTERN.search(folded):
            claims.append(("moss", "moss_turbo"))
        else:
            claims.append(("moss", None))
    if _NOVA_FAMILY_PATTERN.search(folded):
        claims.append(("nova", None))
    if _ANIMAGINE_FAMILY_PATTERN.search(folded):
        claims.append(("animagine", None))
    return claims


def _claims_conflict(
    claims: list[tuple[str, str | None]], resolved: str
) -> bool:
    family = _TARGET_FAMILIES[resolved]
    for claim_family, claim_variant in claims:
        if claim_family == "unsupported":
            return True
        if claim_family != family:
            return True
        if claim_family == "anima" and claim_variant is not None:
            if claim_variant != resolved:
                return True
        if claim_family == "moss" and claim_variant == "moss_turbo":
            if resolved != "moss_turbo":
                return True
    return False


def _title_noise_compatible(noise_segments: list[str], resolved: str) -> bool:
    claims = []
    bare_markers = set()
    for segment in noise_segments:
        segment_claims = _family_claims(segment)
        if segment_claims:
            claims.extend(segment_claims)
        else:
            bare_markers.update(_anima_variant_markers(segment))
    if _claims_conflict(claims, resolved):
        return False
    family = _TARGET_FAMILIES[resolved]
    if family == "anima" and bare_markers:
        return bare_markers == {resolved}
    if family == "moss" and "turbo" in bare_markers and resolved != "moss_turbo":
        return False
    return True


def _version_architecture_conflict(
    version_name: str, file_name: str, resolved: str
) -> bool:
    claims = _family_claims(version_name + " " + file_name)
    if _claims_conflict(claims, resolved):
        return True
    if _TARGET_FAMILIES[resolved] == "anima":
        markers = _anima_variant_markers(version_name) | _anima_variant_markers(
            file_name
        )
        if any(marker != resolved for marker in markers):
            return True
    return False


def _resolve_target(
    base_model: str, version_name: str, file_name: str
) -> str | None:
    base_folded = _fold_model_label(base_model)
    anima_markers = _anima_base_markers(base_folded)
    if anima_markers is not None:
        markers = set(anima_markers)
        markers.update(_anima_variant_markers(version_name))
        markers.update(_anima_variant_markers(file_name))
        if len(markers) != 1:
            return None
        marker = next(iter(markers))
        return marker if marker in ('base', 'anima29', 'anima38', 'gem') else None
    krea_status = _krea_base_status(base_folded)
    if krea_status in ("exact", "generic"):
        descriptor = (version_name + " " + file_name).lower()
        if krea_status == "generic" and not _KREA2_PATTERN.search(descriptor):
            return None
        if "raw" in descriptor and "turbo" in descriptor:
            return None
        if "raw" in descriptor:
            return "raw" if "anime" in descriptor else None
        if "turbo" in descriptor and "anime" in descriptor:
            return "krea"
        return "turbo" if "anime" not in descriptor else None
    if krea_status == "invalid":
        return None
    moss_status = _moss_base_status(base_folded)
    if moss_status in {"base", "turbo"}:
        if re.search(r"(?i)(?<![a-z])base(?![a-z])", " ".join((base_model, version_name, file_name))):
            return "layout"
        turbo = (
            moss_status == "turbo"
            or _TURBO_WORD_PATTERN.search(version_name) is not None
            or _TURBO_WORD_PATTERN.search(file_name) is not None
        )
        return "moss_turbo" if turbo else "moss"
    if moss_status == "generic":
        image_evidence = _MOSS_IMAGE_PATTERN.search(
            version_name
        ) or _MOSS_IMAGE_PATTERN.search(file_name)
        if not image_evidence:
            return None
        turbo = (
            _TURBO_WORD_PATTERN.search(version_name) is not None
            or _TURBO_WORD_PATTERN.search(file_name) is not None
        )
        return "moss_turbo" if turbo else "moss"
    if moss_status == "invalid":
        return None
    if _NOVA_BASE_PATTERN.fullmatch(base_folded):
        return "nova_xl"
    if _ANIMAGINE_BASE_PATTERN.fullmatch(base_folded):
        return "animagine_xl"
    return None


def _has_style_marker(text: object) -> bool:
    return _STYLE_PATTERN.search(_clean_display_text(text).casefold()) is not None


def _has_real_marker(text: object) -> bool:
    return _REAL_PATTERN.search(_clean_display_text(text).casefold()) is not None


def _has_collection_marker(text: object) -> bool:
    return (
        _COLLECTION_PATTERN.search(_clean_display_text(text).casefold()) is not None
    )


def _has_nsfw_marker(text: object) -> bool:
    normalized = _clean_display_text(text).casefold()
    if _NSFW_PATTERN.search(normalized) is not None:
        return True
    return _normalize_identity(normalized) in {
        "nsfw",
        "explicit",
        "mature",
        "r18",
        "adult",
    }


def _contains_unsafe_text(text: object) -> bool:
    if not isinstance(text, str):
        return True
    for character in text:
        if unicodedata.category(character).startswith("C"):
            return True
    if _URL_PATTERN.search(text) is not None:
        return True
    for pattern in _DANGER_PATTERNS:
        if pattern.search(text) is not None:
            return True
    return False


def _valid_character_name(name: str) -> bool:
    if not isinstance(name, str) or not name or len(name) > 80:
        return False
    if not name.isascii() or _NAME_PATTERN.fullmatch(name) is None:
        return False
    if not any(character.isalpha() for character in name):
        return False
    normalized = _normalize_identity(name)
    if not normalized or normalized in _GENERIC_LABELS:
        return False
    if _COLLECTION_SEPARATOR_PATTERN.search(name) is not None:
        return False
    if (
        _has_style_marker(name)
        or _has_real_marker(name)
        or _has_collection_marker(name)
    ):
        return False
    return True


def _valid_series_name(series: str) -> bool:
    if not isinstance(series, str) or len(series) < 2 or len(series) > 100:
        return False
    if not series.isascii() or _SERIES_PATTERN.fullmatch(series) is None:
        return False
    if not any(character.isalpha() for character in series):
        return False
    normalized = _normalize_identity(series)
    if not normalized or normalized in _GENERIC_LABELS:
        return False
    if (
        _has_style_marker(series)
        or _has_real_marker(series)
        or _has_collection_marker(series)
    ):
        return False
    return True


def _valid_identity_pair(name: str, series: str) -> bool:
    if not _valid_character_name(name) or not _valid_series_name(series):
        return False
    return _normalize_identity(name) != _normalize_identity(series)


def _title_analysis(
    title: object,
) -> tuple[tuple[str, str] | None, bool, list[str], list[str]]:
    cleaned_title = _clean_display_text(title)
    if not cleaned_title:
        return None, False, [], []
    pieces = _TITLE_SPLIT_PATTERN.split(cleaned_title)
    prepared = []
    for piece in pieces:
        cleaned_piece = _strip_trailing_noise_groups(piece)
        if cleaned_piece:
            prepared.append(cleaned_piece)
    filtered = []
    noise = []
    for piece in prepared:
        if _is_noise_segment(piece):
            noise.append(piece)
        else:
            filtered.append(piece)
    if len(filtered) > 2:
        return None, True, filtered, noise
    if len(filtered) == 2:
        first_qualified = _parse_qualified_piece(filtered[0])
        second_qualified = _parse_qualified_piece(filtered[1])
        if first_qualified is not None or second_qualified is not None:
            return None, True, filtered, noise
        return (
            (_clean_tag_label(filtered[0]), _clean_tag_label(filtered[1])),
            False,
            filtered,
            noise,
        )
    if len(filtered) == 1:
        parsed = _parse_qualified_piece(filtered[0])
        if parsed is not None:
            return parsed, False, filtered, noise
        return None, False, filtered, noise
    return None, False, filtered, noise


def _version_name_pair(version_name: str) -> tuple[str, str] | None:
    analysis = _title_analysis(version_name)
    if analysis[1]:
        return None
    return analysis[0]


def _tag_evidence(tags: list[str]) -> tuple[list[tuple[str, str]], list[str]]:
    pairs = []
    plain = []
    for tag in tags:
        for piece in _split_commas(tag):
            parsed = _parse_qualified_piece(piece)
            if parsed is not None:
                pairs.append(parsed)
            else:
                cleaned_piece = _strip_trailing_noise_groups(piece)
                if cleaned_piece:
                    plain.append(cleaned_piece)
    return pairs, plain


def _extract_model_identity(
    title: str, tags: list[str], versions: list[object]
) -> dict | None:
    title_pair, title_ambiguous, title_plain_ignored, title_noise = _title_analysis(
        title
    )
    if title_ambiguous:
        return None
    tag_pairs, tag_plain = _tag_evidence(tags)
    collected: list[tuple[str, tuple[str, str]]] = []
    if title_pair is not None:
        collected.append(("title", title_pair))
    for pair in tag_pairs:
        collected.append(("tags", pair))
    for version in versions:
        if not isinstance(version, dict):
            continue
        version_name = version.get("name")
        if isinstance(version_name, str):
            version_pair = _version_name_pair(version_name)
            if version_pair is not None:
                collected.append(("version", version_pair))
        trained_words = version.get("trainedWords")
        if isinstance(trained_words, list):
            for word in trained_words:
                if not isinstance(word, str):
                    continue
                for piece in _split_commas(word):
                    parsed = _parse_qualified_piece(piece)
                    if parsed is not None:
                        collected.append(("trained", parsed))
    if not collected:
        return None
    for source, pair in collected:
        if not _valid_identity_pair(pair[0], pair[1]):
            return None
    keys = {_identity_key(pair[0], pair[1]) for source, pair in collected}
    if len(keys) != 1:
        return None
    canonical_pair = None
    for preferred_source in ("trained", "version", "tags", "title"):
        for source, pair in collected:
            if source == preferred_source:
                canonical_pair = pair
                break
        if canonical_pair is not None:
            break
    if canonical_pair is None:
        return None
    name, series = canonical_pair
    return {
        "name": name,
        "series": series,
        "key": next(iter(keys)),
        "name_norm": _normalize_identity(name),
        "series_norm": _normalize_identity(series),
        "title_pair": title_pair,
        "title_noise": title_noise,
        "tag_pairs": tag_pairs,
        "tag_plain": tag_plain,
    }


def _pair_list_has_key(pairs: list[tuple[str, str]], key: tuple[str, str]) -> bool:
    return any(_identity_key(pair[0], pair[1]) == key for pair in pairs)


def _plain_has_both(
    segments: list[str], name_normalized: str, series_normalized: str
) -> bool:
    has_name = False
    has_series = False
    for segment in segments:
        normalized = _normalize_identity(segment)
        if normalized == name_normalized:
            has_name = True
        if normalized == series_normalized:
            has_series = True
    return has_name and has_series


def _version_evidence(
    version_name: str, trained_words: list[str]
) -> dict:
    version_pair, version_ambiguous, version_plain_ignored, version_noise_ignored = (
        _title_analysis(version_name)
    )
    if version_ambiguous:
        version_pair = None
    trained_pairs = []
    trained_plain = []
    for word in trained_words:
        for piece in _split_commas(word):
            parsed = _parse_qualified_piece(piece)
            if parsed is not None:
                trained_pairs.append(parsed)
            else:
                cleaned_piece = _strip_trailing_noise_groups(piece)
                if cleaned_piece:
                    trained_plain.append(cleaned_piece)
    return {
        "version_pair": version_pair,
        "trained_pairs": trained_pairs,
        "trained_plain": trained_plain,
    }


def _identity_verified(
    context: dict, version_name: str, trained_words: list[str]
) -> bool:
    key = context["key"]
    name_normalized = context["name_norm"]
    series_normalized = context["series_norm"]
    evidence = _version_evidence(version_name, trained_words)
    title_pair = context["title_pair"]
    title_has_pair = title_pair is not None and _identity_key(
        title_pair[0], title_pair[1]
    ) == key
    version_pair = evidence["version_pair"]
    version_has_pair = version_pair is not None and _identity_key(
        version_pair[0], version_pair[1]
    ) == key
    tag_has_pair = _pair_list_has_key(context["tag_pairs"], key)
    trained_has_pair = _pair_list_has_key(evidence["trained_pairs"], key)
    if not (title_has_pair or version_has_pair or tag_has_pair or trained_has_pair):
        return False
    verification_pairs = list(context["tag_pairs"]) + list(evidence["trained_pairs"])
    if _pair_list_has_key(verification_pairs, key):
        return True
    verification_plain = list(context["tag_plain"]) + list(evidence["trained_plain"])
    return _plain_has_both(verification_plain, name_normalized, series_normalized)


def _trigger_matches_identity(
    trigger: str, name: str, key: tuple[str, str]
) -> bool:
    parsed = _parse_qualified_piece(trigger)
    if parsed is not None and _identity_key(parsed[0], parsed[1]) == key:
        return True
    return _normalize_identity(trigger) == _normalize_identity(name)


def _trigger_connects_identity(
    trigger: str, name: str, series: str, key: tuple[str, str]
) -> bool:
    parsed = _parse_qualified_piece(trigger)
    if parsed is not None and _identity_key(parsed[0], parsed[1]) == key:
        return True
    name_normalized = _normalize_identity(name)
    series_normalized = _normalize_identity(series)
    if not name_normalized or not series_normalized:
        return False
    compact = "".join(
        character for character in trigger.casefold() if character.isalnum()
    )
    return compact in (
        name_normalized + series_normalized,
        series_normalized + name_normalized,
    )


def _safe_trigger(trigger: object) -> bool:
    if not isinstance(trigger, str):
        return False
    if not trigger or len(trigger) > 200 or not trigger.isascii():
        return False
    if _TRIGGER_PATTERN.fullmatch(trigger) is None:
        return False
    if _contains_unsafe_text(trigger):
        return False
    if "//" in trigger:
        return False
    for index, character in enumerate(trigger):
        if character == "/":
            if index == 0 or index == len(trigger) - 1:
                return False
            if not trigger[index - 1].isalnum() or not trigger[index + 1].isalnum():
                return False
    depth = 0
    for character in trigger:
        if character == "(":
            depth += 1
            if depth > 1:
                return False
        elif character == ")":
            depth -= 1
            if depth < 0:
                return False
    if depth != 0:
        return False
    if "()" in trigger.replace(" ", ""):
        return False
    return True


def _select_trigger(
    trained_words: list[str],
    tags: list[str],
    name: str,
    series: str,
    key: tuple[str, str],
) -> str | None:
    for word in trained_words:
        for piece in _split_commas(word):
            trigger = _clean_trigger_text(piece)
            if _safe_trigger(trigger) and _trigger_connects_identity(
                trigger, name, series, key
            ):
                return trigger
    for word in trained_words:
        for piece in _split_commas(word):
            trigger = _clean_trigger_text(piece)
            if _safe_trigger(trigger) and _trigger_matches_identity(
                trigger, name, key
            ):
                return trigger
    for tag in tags:
        for piece in _split_commas(tag):
            parsed = _parse_qualified_piece(piece)
            if parsed is None or _identity_key(parsed[0], parsed[1]) != key:
                continue
            trigger = _clean_trigger_text(piece)
            if _safe_trigger(trigger):
                return trigger
    canonical = f"{name} ({series})"
    if _safe_trigger(canonical):
        return canonical
    if _safe_trigger(name):
        return name
    return None


def _item_metadata_rejected(title: str, tags: list[str]) -> bool:
    if _contains_unsafe_text(title):
        return True
    if (
        _has_nsfw_marker(title)
        or _has_real_marker(title)
        or _has_collection_marker(title)
        or _has_style_marker(title)
    ):
        return True
    for tag in tags:
        if _contains_unsafe_text(tag):
            return True
        if (
            _has_nsfw_marker(tag)
            or _has_real_marker(tag)
            or _has_collection_marker(tag)
            or _has_style_marker(tag)
        ):
            return True
    return False


def _version_metadata_rejected(
    version_name: str, base_model: str, trained_words: list[str]
) -> bool:
    if _contains_unsafe_text(version_name) or _contains_unsafe_text(base_model):
        return True
    for text in (version_name, base_model):
        if (
            _has_nsfw_marker(text)
            or _has_real_marker(text)
            or _has_collection_marker(text)
            or _has_style_marker(text)
        ):
            return True
    for word in trained_words:
        if len(word) > 1000 or _contains_unsafe_text(word):
            return True
        if (
            _has_nsfw_marker(word)
            or _has_real_marker(word)
            or _has_collection_marker(word)
        ):
            return True
    return False


def _positive_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _valid_file_name(name: object) -> bool:
    if not isinstance(name, str) or not name or len(name) > 255:
        return False
    if ".." in name:
        return False
    if _FILE_NAME_PATTERN.fullmatch(name) is None:
        return False
    stem = name[: -len(".safetensors")]
    return bool(stem.strip())


def _validated_file(file_entry: object) -> dict | None:
    if not isinstance(file_entry, dict):
        return None
    file_id = file_entry.get("id")
    if not _positive_int(file_id):
        return None
    file_type = file_entry.get("type")
    if not isinstance(file_type, str) or file_type.casefold() != "model":
        return None
    if file_entry.get("primary") is not True:
        return None
    metadata = file_entry.get("metadata")
    if not isinstance(metadata, dict):
        return None
    file_format = metadata.get("format")
    if not isinstance(file_format, str) or file_format.casefold() not in {
        "safetensor",
        "safetensors",
    }:
        return None
    hashes = file_entry.get("hashes")
    if not isinstance(hashes, dict):
        return None
    sha256 = hashes.get("SHA256")
    if not isinstance(sha256, str) or re.fullmatch(r"[0-9a-fA-F]{64}", sha256) is None:
        return None
    virus_scan = file_entry.get("virusScanResult")
    pickle_scan = file_entry.get("pickleScanResult")
    if not isinstance(virus_scan, str) or virus_scan.casefold() != "success":
        return None
    if not isinstance(pickle_scan, str) or pickle_scan.casefold() != "success":
        return None
    size_kilobytes = file_entry.get("sizeKB")
    if isinstance(size_kilobytes, bool) or not isinstance(
        size_kilobytes, (int, float)
    ):
        return None
    if not math.isfinite(float(size_kilobytes)) or float(size_kilobytes) <= 0:
        return None
    size_bytes = int(round(float(size_kilobytes) * 1024))
    if size_bytes <= 0:
        return None
    file_name = file_entry.get("name")
    if not _valid_file_name(file_name):
        return None
    return {
        "file_id": file_id,
        "sha256": sha256.lower(),
        "size_bytes": size_bytes,
        "file_name": file_name,
    }


def _validated_version(version: object) -> dict | None:
    if not isinstance(version, dict):
        return None
    version_id = version.get("id")
    if not _positive_int(version_id):
        return None
    version_name = version.get("name")
    base_model = version.get("baseModel")
    trained_words = version.get("trainedWords")
    availability = version.get("availability")
    files = version.get("files")
    if not isinstance(version_name, str):
        return None
    if not isinstance(base_model, str) or not base_model.strip():
        return None
    if not isinstance(trained_words, list) or not all(
        isinstance(word, str) for word in trained_words
    ):
        return None
    if not isinstance(availability, str) or availability.strip().casefold() != "public":
        return None
    if not isinstance(files, list) or not files:
        return None
    return {
        "version_id": version_id,
        "name": version_name,
        "base_model": base_model,
        "trained_words": trained_words,
        "files": files,
    }


def _candidates_for_item(item: dict, target: str) -> list[dict]:
    model_id = item.get("id")
    if not _positive_int(model_id):
        return []
    item_type = item.get("type")
    if not isinstance(item_type, str) or item_type.casefold() != "lora":
        return []
    if item.get("nsfw") is not False:
        return []
    title = item.get("name")
    if not isinstance(title, str) or not title.strip():
        return []
    tags = item.get("tags")
    if not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags):
        return []
    versions = item.get("modelVersions")
    if not isinstance(versions, list) or not versions:
        return []
    if _item_metadata_rejected(title, tags):
        return []
    context = _extract_model_identity(title, tags, versions)
    if context is None:
        return []
    records = []
    for version in versions:
        metadata = _validated_version(version)
        if metadata is None:
            continue
        version_name = metadata["name"]
        base_model = metadata["base_model"]
        trained_words = metadata["trained_words"]
        if _version_metadata_rejected(version_name, base_model, trained_words):
            continue
        if not _identity_verified(context, version_name, trained_words):
            continue
        trigger = _select_trigger(
            trained_words,
            tags,
            context["name"],
            context["series"],
            context["key"],
        )
        if trigger is None:
            continue
        for file_entry in metadata["files"]:
            parsed_file = _validated_file(file_entry)
            if parsed_file is None:
                continue
            resolved_target = _resolve_target(
                base_model, version_name, parsed_file["file_name"]
            )
            if resolved_target != target:
                continue
            if _version_architecture_conflict(
                version_name, parsed_file["file_name"], resolved_target
            ):
                continue
            if not _title_noise_compatible(context["title_noise"], resolved_target):
                continue
            records.append(
                {
                    "name": context["name"],
                    "series": context["series"],
                    "file_id": parsed_file["file_id"],
                    "version_id": metadata["version_id"],
                    "model_id": model_id,
                    "sha256": parsed_file["sha256"],
                    "trigger": trigger,
                    "target": resolved_target,
                    "size_bytes": parsed_file["size_bytes"],
                }
            )
    return records


def candidates(items: object, target: str) -> list[dict]:
    if not isinstance(target, str) or target not in _TARGETS:
        return []
    if not isinstance(items, (list, tuple)):
        return []
    output = []
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        for record in _candidates_for_item(item, target):
            record_key = (
                _identity_key(record["name"], record["series"]),
                record["sha256"],
            )
            if record_key in seen:
                continue
            seen.add(record_key)
            output.append(record)
    return output


def unique_count(records: object) -> int:
    if not isinstance(records, (list, tuple)):
        return 0
    identities = set()
    digests = set()
    count = 0
    for record in records:
        if not isinstance(record, dict):
            continue
        name, series, digest = (record.get(key) for key in ("name", "series", "sha256"))
        if not all(isinstance(field, str) and field.strip() for field in (name, series, digest)):
            continue
        identity = _identity_key(name, series)
        digest = digest.lower()
        if identity[0] and identity[1] and identity not in identities and digest not in digests:
            count += 1
        identities.add(identity)
        digests.add(digest)
    return count
