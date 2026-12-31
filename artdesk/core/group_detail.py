SCALES = {1: (1, 1), 1.25: (5, 4), 1.5: (3, 2)}
PIXEL_LIMIT = 3145728

# Calibrated Stage-2 denoise schedule for 1.25x / 1.5x detail refinement.
# Maps route_id -> {factor: (solo_denoise, multi_denoise)}.
DENOISE_SCHEDULE = {
    "moss_anima29": {1.5: (0.28, 0.26), 1.25: (0.32, 0.30)},
    "moss_anima38": {1.5: (0.26, 0.24), 1.25: (0.30, 0.28)},
    "moss-gem": {1.5: (0.26, 0.24), 1.25: (0.30, 0.28)},
    "krea-gem": {1.5: (0.26, 0.24), 1.25: (0.30, 0.28)},
    "moss_base_layout_gem": {1.5: (0.26, 0.24), 1.25: (0.30, 0.28)},
    "moss-krea": {1.5: (0.28, 0.25), 1.25: (0.32, 0.29)},
    "anima29_krea": {1.5: (0.28, 0.25), 1.25: (0.32, 0.29)},
    "krea_anima29": {1.5: (0.28, 0.26), 1.25: (0.32, 0.30)},
    "moss_anima_base": {1.5: (0.28, 0.26), 1.25: (0.32, 0.30)},
    "krea_moss": {1.5: (0.28, 0.26), 1.25: (0.32, 0.30)},
}


def denoise_for(route_id, people, factor, base_denoise=None):
    """Return calibrated Stage-2 denoise for upscaled detail pass, or None at 1x."""
    if isinstance(factor, bool) or not isinstance(factor, (int, float)) or factor not in SCALES:
        raise ValueError("factor 仅支持 1、1.25 或 1.5")
    if factor == 1:
        return None
    table = DENOISE_SCHEDULE.get(str(route_id or ""))
    if table is not None and factor in table:
        solo, multi = table[factor]
        return multi if people >= 2 else solo
    if base_denoise is None:
        return None
    drop = 0.08 if factor == 1.5 else 0.05
    return round(max(0.22, float(base_denoise) - drop), 2)


def _inputs(graph, node_id, expected_class):
    node = graph.get(node_id)
    if isinstance(node, dict) and node.get("class_type") == expected_class and isinstance(node.get("inputs"), dict):
        return node["inputs"]
    return None


def _source_id(inputs, name):
    link = inputs.get(name) if isinstance(inputs, dict) else None
    valid = isinstance(link, (list, tuple)) and len(link) == 2 and isinstance(link[0], str) and type(link[1]) is int and link[1] == 0
    return link[0] if valid else None


def _chain(graph, second_id, first_id):
    encode_id = _source_id(_inputs(graph, second_id, "KSampler"), "latent_image")
    decode_id = _source_id(_inputs(graph, encode_id, "VAEEncode"), "pixels")
    sampled_id = _source_id(_inputs(graph, decode_id, "VAEDecode"), "samples")
    return (encode_id, decode_id) if sampled_id == first_id else None


def scale_for(people, size, request, stages=2):
    if stages < 2:
        return 1
    if request == "auto":
        if people >= 2 and size == "1152x896":
            return 1.5
        if people == 1 and size == "768x1024":
            return 1.5
        return 1
    if type(request) not in (int, float) or request not in SCALES:
        raise ValueError("二段细化只支持原尺寸、1.25 倍或 1.5 倍")
    return request


def dimensions(width, height, factor):
    if isinstance(factor, bool) or not isinstance(factor, (int, float)) or factor not in SCALES:
        raise ValueError("factor 仅支持 1、1.25 或 1.5")
    if type(width) is not int or type(height) is not int or width <= 0 or height <= 0 or width % 16 or height % 16:
        raise ValueError("width 和 height 必须为正的 16 倍数整数")
    numerator, denominator = SCALES[factor]
    divisor = 16 * denominator
    target_width = (width * numerator + 8 * denominator) // divisor * 16
    target_height = (height * numerator + 8 * denominator) // divisor * 16
    if target_width * target_height > PIXEL_LIMIT:
        raise ValueError("放大后的像素数超过上限 3145728")
    return target_width, target_height


def patch(graph, width, height, factor, *, denoise=None):
    target_width, target_height = dimensions(width, height, factor)
    if factor == 1:
        return target_width, target_height
    valid_graph = isinstance(graph, dict) and all(
        isinstance(node_id, str) and node_id.isascii() and node_id.isdigit() and isinstance(node, dict)
        for node_id, node in graph.items()
    )
    if not valid_graph:
        raise ValueError("graph 必须为 ComfyUI 数字字符串键节点字典")
    samplers = [node_id for node_id, node in graph.items() if node.get("class_type") == "KSampler"]
    if len(samplers) != 2:
        raise ValueError("仅支持包含两次 KSampler 的双采图")
    chains = []
    for second_id in samplers:
        for first_id in samplers:
            if first_id == second_id:
                continue
            chain = _chain(graph, second_id, first_id)
            if chain is not None:
                chains.append((second_id, *chain))
    if len(chains) != 1:
        raise ValueError("双采图结构不唯一或不符合要求")
    second_id, encode_id, decode_id = chains[0]
    new_id = str(max(int(node_id) for node_id in graph) + 1)
    graph[new_id] = {
        "class_type": "ImageScale",
        "inputs": {
            "image": [decode_id, 0],
            "upscale_method": "lanczos",
            "width": target_width,
            "height": target_height,
            "crop": "disabled",
        },
    }
    graph[encode_id]["inputs"]["pixels"] = [new_id, 0]
    if denoise is not None:
        graph[second_id]["inputs"]["denoise"] = denoise
    return target_width, target_height
