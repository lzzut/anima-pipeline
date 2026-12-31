"""工作台 AI 可审计的 ComfyUI 图编辑模块（纯标准库）。

公开接口：
    describe(graph) -> list[dict]
    apply_edits(packet, edits) -> dict

说明：
    * describe 只暴露白名单节点上可修改、且可安全展示的参数值；连线只给上游
      节点 ID，不返回路径、文件名、提示文本、密钥或其他非白名单输入。
    * apply_edits 先用 deepcopy 复制 packet，失败时抛出中文 ValueError，不修改
      输入 packet 或 edits。每次调用把上次 recipe.ai_edits 记录的 AI 效果层
      移除后再应用本次 edits；显式 edits=[] 即恢复原图。标量节点编辑没有额外
      保存基线，恢复原图时应向本函数传入原始 packet。
    * 节点参数白名单与上下界：
        KSampler / AnimaFlowCorrectiveSampler:
            steps 1..200 整数，denoise 0..1，cfg 0..30，
            sampler_name / scheduler 使用模块内稳定枚举
        ModelSamplingAuraFlow: shift 0..20
        ConditioningSetMask: strength 0..2
        seed 不开放修改。
    * 效果仅允许 Comfy 核心 ImageSharpen / ImageBlur，接在最后一个 SaveImage
      的 images 链路之前，按 edits 中的出现顺序串联，每种最多一次。
        ImageSharpen: sharpen_radius 1..31（整数）、sigma 0.1..10、alpha 0..5
        ImageBlur:    blur_radius 1..31（整数）、sigma 0.1..10
    * recipe["ai_edits"] 保存本次 edits 的深拷贝；recipe["sampling"] 同步为
      [{"node": ..., **该节点全部基本类型输入}]，仅包含
      KSampler 与 AnimaFlowCorrectiveSampler。其余字段原样保留。
"""

from __future__ import annotations

import copy
import math
import re
from typing import Any

__all__ = [
    "describe",
    "apply_edits",
    "MAX_EDITS",
    "SAMPLER_NAMES",
    "SCHEDULER_NAMES",
]

MAX_EDITS = 24

SAMPLING_NODE_TYPES = ("KSampler", "AnimaFlowCorrectiveSampler")

# 固定的 Comfy 核心稳定枚举，不接受外部自由文本。
SAMPLER_NAMES = (
    "euler",
    "euler_ancestral",
    "euler_cfg_pp",
    "euler_ancestral_cfg_pp",
    "heun",
    "heunpp2",
    "dpm_2",
    "dpm_2_ancestral",
    "lms",
    "dpm_fast",
    "dpm_adaptive",
    "dpmpp_2s_ancestral",
    "dpmpp_2s_ancestral_cfg_pp",
    "dpmpp_sde",
    "dpmpp_sde_gpu",
    "dpmpp_sde_cfg_pp",
    "dpmpp_2m",
    "dpmpp_2m_cfg_pp",
    "dpmpp_2m_sde",
    "dpmpp_2m_sde_gpu",
    "dpmpp_2m_sde_cfg_pp",
    "dpmpp_2m_sde_gpu_cfg_pp",
    "dpmpp_3m_sde",
    "dpmpp_3m_sde_gpu",
    "dpmpp_3m_sde_cfg_pp",
    "dpmpp_3m_sde_gpu_cfg_pp",
    "ddpm",
    "lcm",
    "lcm_cfg_pp",
    "ipndm",
    "ipndm_v",
    "ipndm_cfg_pp",
    "ipndm_v_cfg_pp",
    "deis",
    "deis_cfg_pp",
    "ddim",
    "ddim_cfg_pp",
    "uni_pc",
    "uni_pc_bh2",
    "uni_pc_cfg_pp",
    "uni_pc_bh2_cfg_pp",
    "res_multistep",
    "res_multistep_cfg_pp",
    "er_sde",
)

SCHEDULER_NAMES = (
    "normal",
    "karras",
    "exponential",
    "sgm_uniform",
    "simple",
    "ddim_uniform",
    "beta",
    "linear_quadratic",
    "kl_optimal",
)

_SAMPLER_EDIT_SPECS = {
    "steps": ("int", 1, 200),
    "denoise": ("float", 0.0, 1.0),
    "cfg": ("float", 0.0, 30.0),
    "sampler_name": ("enum", SAMPLER_NAMES),
    "scheduler": ("enum", SCHEDULER_NAMES),
}

_NODE_EDIT_SPECS = {
    "KSampler": _SAMPLER_EDIT_SPECS,
    "AnimaFlowCorrectiveSampler": _SAMPLER_EDIT_SPECS,
    "LoraLoader": {
        "strength_model": ("float", 0.1, 1.35),
        "strength_clip": ("float", 0.0, 1.35),
    },
    "LoraLoaderModelOnly": {
        "strength_model": ("float", 0.1, 1.35),
    },
    "ModelSamplingAuraFlow": {
        "shift": ("float", 0.0, 20.0),
    },
    "ConditioningSetMask": {
        "strength": ("float", 0.0, 2.0),
    },
}

_EFFECT_SPECS = {
    "ImageSharpen": {
        "sharpen_radius": ("int", 1, 31),
        "sigma": ("float", 0.1, 10.0),
        "alpha": ("float", 0.0, 5.0),
    },
    "ImageBlur": {
        "blur_radius": ("int", 1, 31),
        "sigma": ("float", 0.1, 10.0),
    },
}

_NODE_ID_RE = re.compile(r"(?:0|[1-9][0-9]*)")
_JSON_MAX_DEPTH = 100


def _parse_node_id(value: Any, message: str = "节点 ID 必须是规范的数字字符串") -> int:
    if type(value) is not str or _NODE_ID_RE.fullmatch(value) is None:
        raise ValueError(message)
    try:
        return int(value)
    except (ValueError, OverflowError):
        raise ValueError("节点 ID 过长") from None


def _is_link(value: Any) -> bool:
    return (
        type(value) is list
        and len(value) == 2
        and type(value[0]) is str
        and _NODE_ID_RE.fullmatch(value[0]) is not None
        and type(value[1]) is int
        and value[1] >= 0
    )


def _validate_json_tree(
    value: Any,
    label: str,
    depth: int = 0,
    seen: set[int] | None = None,
) -> None:
    if depth > _JSON_MAX_DEPTH:
        raise ValueError(f"{label} 的 JSON 嵌套层级过深")
    value_type = type(value)
    if value is None or value_type is bool or value_type is str or value_type is int:
        return
    if value_type is float:
        if not math.isfinite(value):
            raise ValueError(f"{label} 包含非有限数")
        return
    if value_type is list:
        if seen is None:
            seen = set()
        object_id = id(value)
        if object_id in seen:
            raise ValueError(f"{label} 包含循环引用")
        seen.add(object_id)
        try:
            for item in value:
                _validate_json_tree(item, label, depth + 1, seen)
        finally:
            seen.remove(object_id)
        return
    if value_type is dict:
        if seen is None:
            seen = set()
        object_id = id(value)
        if object_id in seen:
            raise ValueError(f"{label} 包含循环引用")
        seen.add(object_id)
        try:
            for key, item in value.items():
                if type(key) is not str:
                    raise ValueError(f"{label} 的对象键必须是字符串")
                _validate_json_tree(item, label, depth + 1, seen)
        finally:
            seen.remove(object_id)
        return
    raise ValueError(f"{label} 不是合法 JSON 结构")


def _validate_graph(graph: Any) -> None:
    if type(graph) is not dict:
        raise ValueError("graph 必须是 JSON 对象")

    for node_id, node in graph.items():
        _parse_node_id(node_id)
        if type(node) is not dict:
            raise ValueError("每个节点必须是 JSON 对象")
        class_type = node.get("class_type")
        if type(class_type) is not str or not class_type.strip():
            raise ValueError("节点 class_type 必须是非空字符串")
        if type(node.get("inputs")) is not dict:
            raise ValueError("节点 inputs 必须是 JSON 对象")

    all_ids = set(graph.keys())
    for node in graph.values():
        for input_name, value in node["inputs"].items():
            if type(input_name) is not str:
                raise ValueError("节点输入名必须是字符串")
            if type(value) is list:
                if not _is_link(value):
                    raise ValueError("节点输入连线必须是 [上游节点ID, 非负整数索引]")
                if value[0] not in all_ids:
                    raise ValueError("节点输入连线引用了不存在的上游节点")
            elif (node["class_type"] == "CreateBoundingBoxes" and input_name == "editor_state"
                  and type(value) is dict and set(value) == {"__value__"}):
                continue
            elif value is None or type(value) in (bool, int, float, str):
                if type(value) is float and not math.isfinite(value):
                    raise ValueError("节点输入包含非有限数")
            else:
                raise ValueError("节点 inputs 只能包含基本类型或合法连线")


def _check_field_value(field: str, value: Any, spec: tuple[Any, ...], context: str) -> None:
    kind = spec[0]
    if kind == "int":
        low, high = spec[1], spec[2]
        if type(value) is not int or value < low or value > high:
            raise ValueError(f"{context} 的 {field} 必须是 {low} 到 {high} 之间的整数")
        return
    if kind == "float":
        low, high = spec[1], spec[2]
        if (
            type(value) not in (int, float)
            or (type(value) is float and not math.isfinite(value))
            or value < low
            or value > high
        ):
            raise ValueError(f"{context} 的 {field} 必须是 {low} 到 {high} 之间的有限数值")
        return
    if kind == "enum":
        allowed = spec[1]
        if type(value) is not str or value not in allowed:
            raise ValueError(f"{context} 的 {field} 必须是稳定枚举值")
        return
    raise ValueError("内部参数规则不合法")


def _is_describable_value(value: Any, spec: tuple[Any, ...]) -> bool:
    kind = spec[0]
    if kind == "int":
        return type(value) is int
    if kind == "float":
        return type(value) in (int, float) and (
            type(value) is not float or math.isfinite(value)
        )
    if kind == "enum":
        return type(value) is str and value in spec[1]
    return False


def _previous_effect_types(previous_ai_edits: Any) -> list[str]:
    if type(previous_ai_edits) is not list:
        return []
    effect_types: list[str] = []
    for item in previous_ai_edits:
        if (
            type(item) is dict
            and set(item.keys()) == {"effect", "set"}
            and type(item.get("effect")) is str
            and item["effect"] in _EFFECT_SPECS
            and type(item.get("set")) is dict
        ):
            effect_types.append(item["effect"])
    return effect_types


def _last_save_image_id(graph: dict[str, Any]) -> str | None:
    save_ids = [
        node_id for node_id, node in graph.items() if node["class_type"] == "SaveImage"
    ]
    if not save_ids:
        return None
    return max(save_ids, key=int)


def _remove_previous_ai_effects(graph: dict[str, Any], previous_ai_edits: Any) -> None:
    effect_types = _previous_effect_types(previous_ai_edits)
    if not effect_types:
        return
    save_id = _last_save_image_id(graph)
    if save_id is None:
        return
    save_inputs = graph[save_id]["inputs"]
    current_link = save_inputs.get("images")
    if not _is_link(current_link):
        return

    matched_ids: list[str] = []
    seen: set[str] = set()
    for expected_type in reversed(effect_types):
        upstream_id = current_link[0]
        if upstream_id in seen:
            return
        node = graph.get(upstream_id)
        if node is None or node["class_type"] != expected_type:
            return
        image_input = node["inputs"].get("image")
        if not _is_link(image_input):
            return
        matched_ids.append(upstream_id)
        seen.add(upstream_id)
        current_link = image_input

    for node_id in matched_ids:
        del graph[node_id]
    save_inputs["images"] = copy.deepcopy(current_link)


def _build_sampling(graph):
    return [{"node": node["class_type"], **{field: value for field, value in node["inputs"].items()
             if type(value) in (int, float, str)}}
            for node in graph.values() if node["class_type"] in SAMPLING_NODE_TYPES]


def describe(graph: Any) -> list[dict[str, Any]]:
    """返回图内全部节点的可审计描述，不泄露非白名单输入值。"""
    if type(graph) is not dict:
        raise ValueError("graph 必须是 JSON 对象")
    _validate_json_tree(graph, "graph")
    _validate_graph(graph)

    described: list[dict[str, Any]] = []
    for node_id in sorted(graph.keys(), key=int):
        node = graph[node_id]
        class_type = node["class_type"]
        allowed = _NODE_EDIT_SPECS.get(class_type)
        exposed_inputs: dict[str, Any] = {}
        if allowed is not None:
            node_inputs = node["inputs"]
            for field, spec in allowed.items():
                if field in node_inputs and _is_describable_value(node_inputs[field], spec):
                    exposed_inputs[field] = copy.deepcopy(node_inputs[field])

        exposed_links: dict[str, str] = {}
        for input_name, value in node["inputs"].items():
            if _is_link(value):
                exposed_links[input_name] = value[0]

        described.append(
            {
                "id": node_id,
                "type": class_type,
                "inputs": exposed_inputs,
                "links": exposed_links,
            }
        )
    return described


def apply_edits(packet: Any, edits: Any) -> dict[str, Any]:
    """在深拷贝后的 packet 上原子应用 edits，并同步 recipe 审计字段。"""
    if type(packet) is not dict:
        raise ValueError("packet 必须是 JSON 对象")
    _validate_json_tree(packet.get("graph"), "graph")
    if "graph" not in packet:
        raise ValueError("packet 缺少 graph 字段")
    if "recipe" not in packet:
        raise ValueError("packet 缺少 recipe 字段")
    _validate_graph(packet["graph"])
    if type(packet["recipe"]) is not dict:
        raise ValueError("packet.recipe 必须是 JSON 对象")

    if type(edits) is not list:
        raise ValueError("edits 必须是列表")
    if len(edits) > MAX_EDITS:
        raise ValueError("edits 最多允许 24 项")
    _validate_json_tree(edits, "edits")

    result = copy.deepcopy(packet)
    graph = result["graph"]
    _remove_previous_ai_effects(graph, result["recipe"].get("ai_edits"))

    node_edits: list[tuple[str, dict[str, Any]]] = []
    effect_edits: list[tuple[str, dict[str, Any]]] = []
    seen_effects: set[str] = set()

    for index, item in enumerate(edits):
        prefix = f"第 {index + 1} 项编辑"
        if type(item) is not dict:
            raise ValueError(f"{prefix}必须是 JSON 对象")
        keys = set(item.keys())
        if "effect" in keys:
            if keys != {"effect", "set"}:
                raise ValueError(f"{prefix}的字段不合法，效果操作只允许 effect 和 set")
            effect_name = item["effect"]
            if type(effect_name) is not str or effect_name not in _EFFECT_SPECS:
                raise ValueError(f"{prefix}只允许新增 ImageSharpen 或 ImageBlur 效果")
            if effect_name in seen_effects:
                raise ValueError(
                    f"{prefix}重复新增效果 {effect_name}，每种效果最多一次"
                )
            seen_effects.add(effect_name)
            params = item["set"]
            if type(params) is not dict or not params:
                raise ValueError(f"{prefix}的 set 必须是非空 JSON 对象")
            specs = _EFFECT_SPECS[effect_name]
            if set(params.keys()) != set(specs.keys()):
                raise ValueError(
                    f"{prefix}必须完整提供 {effect_name} 的参数，且不能包含多余字段"
                )
            for field, spec in specs.items():
                _check_field_value(field, params[field], spec, f"{prefix}效果 {effect_name}")
            effect_edits.append((effect_name, params))
        elif "node" in keys:
            if keys != {"node", "set"}:
                raise ValueError(f"{prefix}的字段不合法，节点操作只允许 node 和 set")
            node_ref = item["node"]
            _parse_node_id(node_ref, f"{prefix}的 node 必须是数字字符串节点 ID")
            if node_ref not in graph:
                raise ValueError(f"{prefix}指定的节点不存在")
            target_node = graph[node_ref]
            class_type = target_node["class_type"]
            allowed = _NODE_EDIT_SPECS.get(class_type)
            if allowed is None:
                raise ValueError(f"{prefix}指定的节点类型不允许编辑")
            params = item["set"]
            if type(params) is not dict or not params:
                raise ValueError(f"{prefix}的 set 必须是非空 JSON 对象")
            for field, value in params.items():
                if field == "seed":
                    raise ValueError(f"{prefix}不允许修改 seed")
                if field not in allowed:
                    raise ValueError(f"{prefix}不允许修改输入项 {field}")
                if field not in target_node["inputs"]:
                    raise ValueError(f"{prefix}只能修改已存在的原始输入项 {field}")
                if type(target_node["inputs"][field]) is list:
                    raise ValueError(f"{prefix}不能修改连线输入项 {field}")
                _check_field_value(field, value, allowed[field], f"{prefix}节点 {node_ref}")
            node_edits.append((node_ref, params))
        else:
            raise ValueError(f"{prefix}必须是 node 或 effect 操作")

    save_id: str | None = None
    if effect_edits:
        save_id = _last_save_image_id(graph)
        if save_id is None:
            raise ValueError("图中不存在 SaveImage 节点，无法新增效果")
        if not _is_link(graph[save_id]["inputs"].get("images")):
            raise ValueError("最后一个 SaveImage 的 images 不是合法连线，无法新增效果")

    for node_ref, params in node_edits:
        target_inputs = graph[node_ref]["inputs"]
        for field, value in params.items():
            target_inputs[field] = copy.deepcopy(value)

    if effect_edits:
        save_inputs = graph[save_id]["inputs"]
        upstream_link = copy.deepcopy(save_inputs["images"])
        next_id = max(int(node_id) for node_id in graph) + 1
        for effect_name, params in effect_edits:
            new_id = str(next_id)
            next_id += 1
            effect_inputs: dict[str, Any] = {
                "image": copy.deepcopy(upstream_link),
            }
            for field in _EFFECT_SPECS[effect_name]:
                effect_inputs[field] = copy.deepcopy(params[field])
            graph[new_id] = {
                "class_type": effect_name,
                "inputs": effect_inputs,
            }
            upstream_link = [new_id, 0]
        save_inputs["images"] = copy.deepcopy(upstream_link)

    recipe = result["recipe"]
    recipe["ai_edits"] = copy.deepcopy(edits)
    recipe["sampling"] = _build_sampling(graph)
    control = recipe.get("skeleton") or {}
    by_mask = {region["mask"]: region for region in control.get("regions", [])}
    for node_id, params in node_edits:
        node = graph[node_id]
        inputs = node["inputs"]
        if node["class_type"] == "ConditioningSetMask" and by_mask:
            filename = graph[inputs["mask"][0]]["inputs"]["image"]
            if filename in by_mask:
                by_mask[filename]["strength"] = inputs["strength"]
        if node["class_type"] in ("LoraLoader", "LoraLoaderModelOnly"):
            weight = inputs["lora_name"].replace(chr(92), "/")
            for entry in recipe.get("loras", []):
                if entry["file"] in (weight, weight.rsplit("/", 1)[-1]):
                    entry.update(params)
                    if entry.get("role") == "pose":
                        control["strength"] = inputs["strength_model"]
    return result
