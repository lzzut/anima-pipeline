"""Local adapter for ComfyUI-Anima-Remap."""
import math

NODE = "AnimaLoRARemapTagLoader"
TARGETS = {"base": 28, "anima29": 40, "flow": 40, "anima38": 52, "gem": 52}
_TRANSITIONS = {(28, 40), (28, 52), (40, 52)}

def remappable(source_blocks, stage):
    return (source_blocks, TARGETS.get(stage)) in _TRANSITIONS

def patch_graph(graph, filename, stage, source_blocks=28, save=False):
    target_blocks = TARGETS.get(stage)
    if not remappable(source_blocks, stage):
        raise ValueError("仅支持 Anima 28→40、28→52、40→52 的迁移")
    relative = str(filename).replace("\\", "/")
    if (not relative.endswith(".safetensors") or relative.startswith("/") or ".." in relative or any(part in ("", ".") for part in relative.split("/")) or any(char in relative for char in "<>:\r\n")):
        raise ValueError("LoRA 必须是 loras 下的相对 SafeTensors 文件")
    matches = [(key, node) for key, node in graph.items() if node.get("class_type") == "LoraLoaderModelOnly"]
    if len(matches) != 1:
        raise ValueError("转换路线要求唯一的人物 LoRA 节点")
    key, old = matches[0]
    inputs = old.get("inputs", {})
    if str(inputs.get("lora_name", "")).replace("\\", "/") != relative:
        raise ValueError("转换节点与所选人物 LoRA 不一致")
    strength = inputs.get("strength_model")
    if isinstance(strength, bool) or not isinstance(strength, (int, float)) or not math.isfinite(strength) or not 0 <= strength <= 2:
        raise ValueError("人物 LoRA 权重必须是 0 到 2")
    graph[key] = {"class_type": NODE, "inputs": {
        "model": inputs["model"], "text": f"<lora:{relative}:{strength:.5f}:0>",
        "default_weight": 1.0, "weight_multiplier": 1.0, "auto_remap": True,
        "save_remapped": bool(save), "extend_to_new_layers": False,
        "extend_strength": 0.5, "manifest": "Auto (Recommended)"
    }}
    used = {str(item) for item in graph}
    number = 1
    while str(number) in used or number in graph:
        number += 1
    report = number if all(isinstance(item, int) for item in graph) else str(number)
    graph[report] = {"class_type": "PreviewAny", "inputs": {"source": [key, 3]}}
    return {"node": key, "report_node": report, "file": relative,
            "source_blocks": source_blocks, "target_blocks": target_blocks, "save": bool(save)}
