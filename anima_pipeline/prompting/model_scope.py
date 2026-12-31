from __future__ import annotations

import random
import re
import unicodedata
from collections.abc import Mapping, Sequence
from typing import Any

_BRACKET_PAIRS = (
    ("(", ")"),
    ("[", "]"),
    ("{", "}"),
    ("【", "】"),
    ("「", "」"),
    ("『", "』"),
    ("〈", "〉"),
    ("《", "》"),
    ("〔", "〕"),
)
_CLOSING_TO_OPENING = {closing: opening for opening, closing in _BRACKET_PAIRS}
_TRAILING_SEPARATORS = " \t\r\n_-/\\|,，。."
_XL_STAGES = frozenset({"nova_xl", "animagine_xl"})
_FALLBACK_POOL_MINIMUM = 20

IdentityKey = tuple[str, str]


class ScopeRejected(ValueError):
    pass


def _strip_trailing_groups(text: str) -> str:
    working = text.strip(_TRAILING_SEPARATORS)
    while working:
        closer = working[-1]
        opener = _CLOSING_TO_OPENING.get(closer)
        if opener is None:
            break
        depth = 0
        match_index = -1
        for index in range(len(working) - 1, -1, -1):
            character = working[index]
            if character == closer:
                depth += 1
            elif character == opener:
                depth -= 1
                if depth == 0:
                    match_index = index
                    break
        if match_index < 0:
            break
        prefix = working[:match_index].rstrip(_TRAILING_SEPARATORS)
        if not prefix:
            break
        working = prefix
    return working


def normalize(text: object) -> str:
    if text is None:
        return ""
    unescaped = unicodedata.normalize("NFKC", str(text)).replace("\\", "")
    stripped = _strip_trailing_groups(unescaped)
    return "".join(character for character in stripped.casefold() if character.isalnum())


def identity_key(name: object, series: object) -> IdentityKey:
    clean = unicodedata.normalize("NFKC", str(name or "")).replace("\\", "")
    qualified = re.fullmatch(r"(.+?)[ _]*\(([^()]+)\)", clean)
    if qualified and normalize(qualified[2]) != normalize(series):
        return (normalize(series), normalize(clean) + ":" + normalize(qualified[2]))
    return (normalize(series), normalize(name))


def _as_stage_set(values: Any) -> set[Any]:
    if values is None:
        return set()
    if isinstance(values, str):
        return {values}
    return set(values)


def _as_alias_tuple(values: Any) -> tuple[Any, ...]:
    if values is None:
        return ()
    if isinstance(values, str):
        return (values,)
    return tuple(values)


def _valid_stages(entry: Mapping[str, Any]) -> set[Any]:
    return _as_stage_set(entry.get("models")) & _as_stage_set(entry.get("verified_models"))


def _find_root(parent: dict[IdentityKey, IdentityKey], key: IdentityKey) -> IdentityKey:
    while parent[key] != key:
        parent[key] = parent[parent[key]]
        key = parent[key]
    return key


def _union_keys(parent: dict[IdentityKey, IdentityKey], left: IdentityKey, right: IdentityKey) -> None:
    left_root = _find_root(parent, left)
    right_root = _find_root(parent, right)
    if left_root != right_root:
        parent[right_root] = left_root


def _entry_identity_keys(entry: Mapping[str, Any], series: Any) -> tuple[IdentityKey, ...]:
    primary_key = identity_key(entry.get("name", ""), series)
    keys = [primary_key]
    for alias in _as_alias_tuple(entry.get("aliases")):
        alias_key = identity_key(alias, series)
        if alias_key[1] and alias_key not in keys:
            keys.append(alias_key)
    return tuple(keys)


def _count_character_components(root_files: Mapping[IdentityKey, set[Any]]) -> int:
    parent = {root: root for root in root_files}
    file_owner: dict[Any, IdentityKey] = {}
    for root, files in root_files.items():
        for file_name in files:
            owner = file_owner.get(file_name)
            if owner is None:
                file_owner[file_name] = root
                continue
            root_component = _find_root(parent, root)
            owner_component = _find_root(parent, owner)
            if root_component != owner_component:
                parent[root_component] = owner_component
    return len({_find_root(parent, root) for root in root_files})


def _counts_from_records(records: list[dict[str, Any]]) -> dict[Any, int]:
    stage_root_files: dict[Any, dict[IdentityKey, set[Any]]] = {}
    for record in records:
        for stage in record["valid_stages"]:
            root_files = stage_root_files.setdefault(stage, {})
            root_files.setdefault(record["root"], set()).add(record["file"])
    return {
        stage: _count_character_components(root_files)
        for stage, root_files in stage_root_files.items()
    }


def _build_scope_context(
    entries: Mapping[Any, Mapping[str, Any]] | None,
) -> tuple[dict[IdentityKey, IdentityKey], list[dict[str, Any]]]:
    parent: dict[IdentityKey, IdentityKey] = {}
    records: list[dict[str, Any]] = []
    entry_values = entries.values() if entries is not None else ()
    for entry in entry_values:
        series = entry.get("series", "")
        if not _valid_stages(entry) or not normalize(series) or not normalize(entry.get("name")) or not entry.get("file"):
            continue
        identity_keys = _entry_identity_keys(entry, series)
        primary_key = identity_keys[0]
        for key in identity_keys:
            parent.setdefault(key, key)
        for key in identity_keys[1:]:
            _union_keys(parent, primary_key, key)
        records.append(
            {
                "entry": entry,
                "identity": primary_key,
                "file": (entry.get("sha256") or str(entry["file"]).replace("\\", "/")).casefold(),
                "valid_stages": _valid_stages(entry),
            }
        )
    for record in records:
        record["root"] = _find_root(parent, record["identity"])
    return parent, records


def verified_counts(entries: Mapping[Any, Mapping[str, Any]]) -> dict[Any, int]:
    _, records = _build_scope_context(entries)
    return _counts_from_records(records)


def _is_xl_stage(stage: Any) -> bool:
    if not isinstance(stage, str):
        return False
    normalized = stage.strip().casefold()
    return normalized in _XL_STAGES


def _rejection_message(stage: Any, existing_count: int, reason: str) -> str:
    return f"{stage}: {reason}; 社区核实到 {existing_count} 名角色"


def choose_identity(
    *,
    stages: Sequence[Any],
    name: Any,
    series: Any,
    direct: Mapping[Any, Any],
    entries: Mapping[Any, Mapping[str, Any]],
    seed: Any,
    community_counts: Mapping[str, int] | None = None,
    weak_stages: Any = (),
) -> dict[Any, Mapping[str, Any]]:
    if isinstance(stages, str):
        ordered_stages = (stages,)
    else:
        ordered_stages = tuple(stages)
    weak_stage_set = _as_stage_set(weak_stages)
    parent, records = _build_scope_context(entries)
    counts = community_counts if community_counts is not None else {}
    target_key = identity_key(name, series)
    target_root = _find_root(parent, target_key) if target_key in parent else None
    matching_by_stage: dict[Any, Mapping[str, Any]] = {}
    if target_root is not None:
        for record in records:
            if record["root"] != target_root:
                continue
            for stage in record["valid_stages"]:
                matching_by_stage.setdefault(stage, record["entry"])
    random_source = random.Random(seed)
    direct_map = direct if direct is not None else {}
    selected: dict[Any, Mapping[str, Any]] = {}
    errors: list[str] = []
    missing_reason = (
        "模型原生不认识该人物，当前角色在该阶段没有通过校验的 LoRA"
        f"（必挂门槛 {_FALLBACK_POOL_MINIMUM} 名）"
    )
    weak_missing_reason = (
        "底模对该人物印象模糊（弱识别，原生范围内但认不稳），"
        "本阶段必须挂载通过现有匹配和校验的人物 LoRA，当前角色在该阶段没有有效适配"
    )
    for stage in ordered_stages:
        native = direct_map.get(stage) is True
        weak = native and stage in weak_stage_set
        xl_stage = _is_xl_stage(stage)
        match = matching_by_stage.get(stage)
        existing_count = counts.get(stage, 0)
        if match is None:
            if xl_stage and native:
                reason = "XL 底模必须匹配通过校验的人物 LoRA，当前角色在该阶段没有有效适配"
            elif weak:
                reason = weak_missing_reason
            elif xl_stage:
                reason = f"XL 底模必须匹配已验收的人物 LoRA；{missing_reason}"
            elif not native:
                reason = missing_reason
            else:
                continue
            errors.append(_rejection_message(stage, existing_count, reason))
            continue
        if native:
            if xl_stage or random_source.random() < 0.5 or weak:
                selected[stage] = match
        elif existing_count >= _FALLBACK_POOL_MINIMUM:
            selected[stage] = match
        else:
            reason = (
                "模型原生不认识该人物，本阶段社区核实到的不同角色不足"
                f" {_FALLBACK_POOL_MINIMUM} 名，禁止必挂"
            )
            errors.append(_rejection_message(stage, existing_count, reason))
    if errors:
        raise ScopeRejected("; ".join(errors))
    return selected
