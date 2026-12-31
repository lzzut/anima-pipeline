from hashlib import sha256
from io import BytesIO
from math import dist, isfinite

from PIL import Image, ImageChops, ImageDraw, ImageFilter

RESAMPLING = getattr(Image, "Resampling", Image).LANCZOS

HEAD = 0
NECK = 1
RIGHT_SHOULDER = 2
RIGHT_ELBOW = 3
RIGHT_WRIST = 4
LEFT_SHOULDER = 5
LEFT_ELBOW = 6
LEFT_WRIST = 7
RIGHT_HIP = 8
RIGHT_KNEE = 9
RIGHT_ANKLE = 10
LEFT_HIP = 11
LEFT_KNEE = 12
LEFT_ANKLE = 13
FACE_START = 14
FACE_END = 18
JOINT_COUNT = 18
REQUIRED_JOINTS = (HEAD, NECK, RIGHT_SHOULDER, LEFT_SHOULDER, RIGHT_HIP, LEFT_HIP)

WEIGHT_PALETTE = {
    "core": 255,
    "hair_halo": 148,
    "upper_arm": 185,
    "forearm": 165,
    "hand": 195,
    "thigh": 195,
    "shin": 170,
}
COVERAGE_PALETTE = {
    "core": 255,
    "hair_halo": 0,
    "upper_arm": 255,
    "forearm": 255,
    "hand": 255,
    "thigh": 255,
    "shin": 255,
}
CLIP_SOURCE_SLOTS = {
    "CLIPLoader": 0,
    "CLIPLoaderGGUF": 0,
    "DualCLIPLoader": 0,
    "DualCLIPLoaderGGUF": 0,
    "TripleCLIPLoader": 0,
    "QuadrupleCLIPLoader": 0,
    "CLIPSetLastLayer": 0,
    "CheckpointLoaderSimple": 1,
    "CheckpointLoader": 1,
    "unCLIPCheckpointLoader": 1,
}


def _is_number(value):
    return type(value) in (int, float) and isfinite(value)


def _projected_point(point, width, height):
    if point is None:
        return None
    if not isinstance(point, (list, tuple)) or len(point) != 2:
        raise ValueError("角色关节坐标格式无效")
    left, top = point
    if not _is_number(left) or not _is_number(top):
        raise ValueError("角色关节坐标格式无效")
    return (left * width / 100.0, top * height / 100.0)


def _midpoint(first, second):
    return ((first[0] + second[0]) * 0.5, (first[1] + second[1]) * 0.5)


def _figure_geometry(pixels, width, height):
    for joint in REQUIRED_JOINTS:
        if pixels[joint] is None:
            raise ValueError("角色骨架缺少必要关节")
    head = pixels[HEAD]
    neck = pixels[NECK]
    right_shoulder = pixels[RIGHT_SHOULDER]
    right_elbow = pixels[RIGHT_ELBOW]
    right_wrist = pixels[RIGHT_WRIST]
    left_shoulder = pixels[LEFT_SHOULDER]
    left_elbow = pixels[LEFT_ELBOW]
    left_wrist = pixels[LEFT_WRIST]
    right_hip = pixels[RIGHT_HIP]
    right_knee = pixels[RIGHT_KNEE]
    right_ankle = pixels[RIGHT_ANKLE]
    left_hip = pixels[LEFT_HIP]
    left_knee = pixels[LEFT_KNEE]
    left_ankle = pixels[LEFT_ANKLE]
    minimum_span = max(1.0, min(width, height) * 0.03)
    shoulder_span = dist(right_shoulder, left_shoulder)
    hip_span = dist(right_hip, left_hip)
    shoulder_center = _midpoint(right_shoulder, left_shoulder)
    hip_center = _midpoint(right_hip, left_hip)
    torso_length = dist(shoulder_center, hip_center)
    span_scale = max(shoulder_span, hip_span, torso_length * 0.42, minimum_span)
    neck_length = dist(head, neck)
    face_points = [pixel for pixel in pixels[FACE_START:FACE_END] if pixel is not None]
    face_diameter = 0.0
    for first_index in range(len(face_points)):
        for second_index in range(first_index + 1, len(face_points)):
            face_diameter = max(face_diameter, dist(face_points[first_index], face_points[second_index]))
    head_radius = max(
        span_scale * 0.42,
        neck_length * 0.62,
        face_diameter * 0.95,
        minimum_span * 0.8,
    )
    head_center = (head[0], max(0.0, head[1] - head_radius * 0.18))
    torso_pad = max(3.0, span_scale * 0.16)
    shoulder_half = max(shoulder_span * 0.56, span_scale * 0.34) + torso_pad
    hip_half = max(hip_span * 0.58, span_scale * 0.32) + torso_pad
    if torso_length > 1e-6:
        across = (
            -(hip_center[1] - shoulder_center[1]) / torso_length,
            (hip_center[0] - shoulder_center[0]) / torso_length,
        )
    else:
        across = (1.0, 0.0)
    torso_polygon = (right_shoulder, left_shoulder, left_hip, right_hip)
    torso_trapezoid = (
        (shoulder_center[0] - across[0] * shoulder_half, shoulder_center[1] - across[1] * shoulder_half),
        (shoulder_center[0] + across[0] * shoulder_half, shoulder_center[1] + across[1] * shoulder_half),
        (hip_center[0] + across[0] * hip_half, hip_center[1] + across[1] * hip_half),
        (hip_center[0] - across[0] * hip_half, hip_center[1] - across[1] * hip_half),
    )
    upper_arm_radius = max(3.0, span_scale * 0.13)
    forearm_radius = max(2.4, upper_arm_radius * 0.85)
    thigh_radius = max(4.0, span_scale * 0.18)
    arms = (
        (right_shoulder, right_elbow, right_wrist),
        (left_shoulder, left_elbow, left_wrist),
    )
    hand_zones = []
    for shoulder, elbow, wrist in arms:
        if wrist is None:
            continue
        anchor = elbow if elbow is not None else shoulder
        if anchor is None:
            continue
        seg = dist(anchor, wrist)
        if seg > 1e-6:
            ext = forearm_radius * 0.9
            hx = min(float(width), max(0.0, wrist[0] + (wrist[0] - anchor[0]) / seg * ext))
            hy = min(float(height), max(0.0, wrist[1] + (wrist[1] - anchor[1]) / seg * ext))
        else:
            hx, hy = wrist
        hand_zones.append(((hx, hy), forearm_radius * 1.18))
    return {
        "head": head,
        "head_radius": head_radius,
        "head_center": head_center,
        "head_radii": (head_radius * 1.15, head_radius * 1.32),
        "hair_crown_center": (head[0], max(0.0, head[1] - head_radius * 0.26)),
        "hair_crown_radii": (head_radius * 1.42, head_radius * 1.62),
        "neck": neck,
        "neck_radius": max(2.0, head_radius * 0.42),
        "torso_polygon": torso_polygon,
        "torso_trapezoid": torso_trapezoid,
        "torso_pad": torso_pad,
        "upper_arm_radius": upper_arm_radius,
        "forearm_radius": forearm_radius,
        "hand_zones": tuple(hand_zones),
        "thigh_radius": thigh_radius,
        "shin_radius": max(3.0, thigh_radius * 0.82),
        "arms": arms,
        "legs": (
            (right_hip, right_knee, right_ankle),
            (left_hip, left_knee, left_ankle),
        ),
    }


def _scaled_point(point, supersample):
    return (round(point[0] * supersample), round(point[1] * supersample))


def _paint_disc(draw, center, radius, fill, supersample):
    if center is None:
        return
    scaled_radius = radius * supersample
    center_x = center[0] * supersample
    center_y = center[1] * supersample
    bounds = (
        round(center_x - scaled_radius),
        round(center_y - scaled_radius),
        round(center_x + scaled_radius),
        round(center_y + scaled_radius),
    )
    draw.ellipse(bounds, fill=fill)


def _paint_ellipse(draw, center, radius_horizontal, radius_vertical, fill, supersample):
    if center is None:
        return
    center_x = center[0] * supersample
    center_y = center[1] * supersample
    horizontal = radius_horizontal * supersample
    vertical = radius_vertical * supersample
    bounds = (
        round(center_x - horizontal),
        round(center_y - vertical),
        round(center_x + horizontal),
        round(center_y + vertical),
    )
    draw.ellipse(bounds, fill=fill)


def _paint_capsule(draw, start, end, radius, fill, supersample):
    if start is None or end is None:
        return
    scaled_start = _scaled_point(start, supersample)
    scaled_end = _scaled_point(end, supersample)
    draw.line([scaled_start, scaled_end], fill=fill, width=max(1, round(radius * 2 * supersample)))
    _paint_disc(draw, start, radius, fill, supersample)
    _paint_disc(draw, end, radius, fill, supersample)


def _paint_polygon(draw, points, fill, supersample):
    draw.polygon([_scaled_point(point, supersample) for point in points], fill=fill)


def _paint_torso(draw, geometry, fill, supersample):
    polygon = geometry["torso_polygon"]
    _paint_polygon(draw, polygon, fill, supersample)
    _paint_polygon(draw, geometry["torso_trapezoid"], fill, supersample)
    for index in range(len(polygon)):
        start = polygon[index]
        end = polygon[(index + 1) % len(polygon)]
        _paint_capsule(draw, start, end, geometry["torso_pad"], fill, supersample)


def _paint_limbs(draw, geometry, palette, supersample):
    for shoulder, elbow, wrist in geometry["arms"]:
        if elbow is not None and wrist is not None:
            _paint_capsule(draw, elbow, wrist, geometry["forearm_radius"], palette["forearm"], supersample)
        elif shoulder is not None and wrist is not None:
            _paint_capsule(draw, shoulder, wrist, geometry["forearm_radius"], palette["forearm"], supersample)
        if shoulder is not None and elbow is not None:
            _paint_capsule(draw, shoulder, elbow, geometry["upper_arm_radius"], palette["upper_arm"], supersample)
    if palette.get("hand", 0) > 0:
        for hand_center, hand_radius in geometry.get("hand_zones", ()):
            _paint_disc(draw, hand_center, hand_radius, palette["hand"], supersample)
    for hip, knee, ankle in geometry["legs"]:
        if knee is not None and ankle is not None:
            _paint_capsule(draw, knee, ankle, geometry["shin_radius"], palette["shin"], supersample)
        elif hip is not None and ankle is not None:
            _paint_capsule(draw, hip, ankle, geometry["shin_radius"], palette["shin"], supersample)
        if hip is not None and knee is not None:
            _paint_capsule(draw, hip, knee, geometry["thigh_radius"], palette["thigh"], supersample)


def _paint_figure(draw, geometry, palette, supersample):
    if palette.get("hair_halo", 0) > 0 and "hair_crown_radii" in geometry:
        halo_rx, halo_ry = geometry["hair_crown_radii"]
        _paint_ellipse(
            draw,
            geometry["hair_crown_center"],
            halo_rx,
            halo_ry,
            palette["hair_halo"],
            supersample,
        )
    _paint_limbs(draw, geometry, palette, supersample)
    _paint_torso(draw, geometry, palette["core"], supersample)
    _paint_capsule(draw, geometry["neck"], geometry["head"], geometry["neck_radius"], palette["core"], supersample)
    radius_horizontal, radius_vertical = geometry["head_radii"]
    _paint_ellipse(
        draw,
        geometry.get("head_center", geometry["head"]),
        radius_horizontal,
        radius_vertical,
        palette["core"],
        supersample,
    )


def _paint_canvas(geometry, width, height, supersample, palette):
    image = Image.new("L", (width * supersample, height * supersample), 0)
    draw = ImageDraw.Draw(image)
    _paint_figure(draw, geometry, palette, supersample)
    return image


def _render_figure(geometry, width, height, supersample):
    canvas_softness = max(1.2, min(width, height) * 0.011)
    head_radius = geometry.get("head_radius")
    softness = max(1.2, min(canvas_softness, head_radius * 0.34)) if head_radius else canvas_softness
    target_size = (width, height)
    weight = _paint_canvas(geometry, width, height, supersample, WEIGHT_PALETTE).resize(target_size, RESAMPLING)
    coverage = _paint_canvas(geometry, width, height, supersample, COVERAGE_PALETTE).resize(target_size, RESAMPLING)
    weight = weight.filter(ImageFilter.GaussianBlur(softness))
    coverage = coverage.filter(ImageFilter.GaussianBlur(softness))
    return weight, coverage


def masks(figures, width, height):
    if type(width) is not int or type(height) is not int or width <= 0 or height <= 0:
        raise ValueError("区域蒙版画幅尺寸无效")
    if not isinstance(figures, (list, tuple)) or not 2 <= len(figures) <= 6:
        raise ValueError("区域蒙版需要2至6个角色")
    layers = []
    pixels_list = []
    for figure in figures:
        if not isinstance(figure, dict):
            raise ValueError("角色数据格式无效")
        figure_id = figure.get("id")
        if not isinstance(figure_id, str) or not figure_id.strip():
            raise ValueError("角色编号无效")
        layer = figure.get("layer")
        if type(layer) is not int:
            raise ValueError("角色层级无效")
        points = figure.get("points")
        if not isinstance(points, (list, tuple)) or len(points) != JOINT_COUNT:
            raise ValueError("角色骨架关键点数量错误")
        layers.append(layer)
        pixels_list.append([_projected_point(point, width, height) for point in points])
    supersample = 2 if width * height <= 2_500_000 else 1
    weights = []
    coverages = []
    for pixels in pixels_list:
        geometry = _figure_geometry(pixels, width, height)
        weight, coverage = _render_figure(geometry, width, height, supersample)
        weights.append(weight)
        coverages.append(coverage)
    order = sorted(range(len(figures)), key=lambda position: (layers[position], position))
    rendered = [None] * len(figures)
    for rank, position in enumerate(order):
        weight = weights[position]
        for front_rank in range(rank + 1, len(order)):
            front = coverages[order[front_rank]]
            weight = ImageChops.multiply(weight, ImageChops.invert(front))
        rendered[position] = weight
    result = {}
    for position in range(len(figures)):
        image = rendered[position].convert("RGB")
        buffer = BytesIO()
        image.save(buffer, format="PNG")
        content = buffer.getvalue()
        filename = "artdesk_region_" + sha256(content).hexdigest()[:24] + ".png"
        result[filename] = content
    return result


def _numeric_node_id(node_id):
    if not isinstance(node_id, str) or not node_id or any(character not in "0123456789" for character in node_id):
        raise ValueError("工作流节点编号无效")
    return int(node_id)


def _linked_node(graph, link, output_slot=None):
    if not isinstance(link, (list, tuple)) or len(link) != 2:
        raise ValueError("工作流节点连线无效")
    node_id, slot = link
    _numeric_node_id(node_id)
    if node_id not in graph:
        raise ValueError("工作流节点连线指向未知节点")
    if type(slot) is not int or slot < 0:
        raise ValueError("工作流节点连线输出端口无效")
    if output_slot is not None and slot != output_slot:
        raise ValueError("工作流节点连线输出端口不符合预期")
    return graph[node_id]


def _second_stage_sampler(graph):
    candidates = []
    for node_id, node in graph.items():
        if node["class_type"] != "KSampler":
            continue
        latent_node = _linked_node(graph, node["inputs"].get("latent_image"), 0)
        if latent_node["class_type"] == "VAEEncode":
            candidates.append(node_id)
    if len(candidates) != 1:
        raise ValueError("无法唯一确认 Anima 第二段 KSampler")
    return candidates[0]


def _clip_source(graph, positive_node):
    if positive_node["class_type"] != "CLIPTextEncode":
        raise ValueError("Anima 第二段正向条件必须直接来自 CLIPTextEncode")
    clip_link = positive_node["inputs"].get("clip")
    clip_node = _linked_node(graph, clip_link)
    clip_node_id, clip_slot = clip_link
    expected_slot = CLIP_SOURCE_SLOTS.get(clip_node["class_type"])
    if expected_slot is None or clip_slot != expected_slot:
        raise ValueError("无法确认 Anima 全局正向条件的 CLIP 链接")
    return clip_node_id, clip_slot


def attach(graph, files, captions, strength=0.65):
    if not isinstance(graph, dict) or not graph:
        raise ValueError("工作流结构无效")
    for node_id, node in graph.items():
        _numeric_node_id(node_id)
        if (
            not isinstance(node, dict)
            or not isinstance(node.get("class_type"), str)
            or not isinstance(node.get("inputs"), dict)
        ):
            raise ValueError("工作流节点结构无效")
    if not isinstance(files, (list, tuple)) or not isinstance(captions, (list, tuple)):
        raise ValueError("区域蒙版与角色提示词需为列表")
    if not files or len(files) != len(captions):
        raise ValueError("区域蒙版与角色提示词数量不一致")
    for filename in files:
        if not isinstance(filename, str) or not filename.strip():
            raise ValueError("区域蒙版文件名无效")
    for caption in captions:
        if not isinstance(caption, str) or not caption.strip():
            raise ValueError("角色提示词无效")
    if not _is_number(strength) or strength < 0.0:
        raise ValueError("区域条件强度无效")
    sampler_id = _second_stage_sampler(graph)
    sampler_inputs = graph[sampler_id]["inputs"]
    positive_link = sampler_inputs.get("positive")
    positive_node = _linked_node(graph, positive_link, 0)
    clip_node_id, clip_slot = _clip_source(graph, positive_node)
    positive_node_id = positive_link[0]
    next_id = max(int(node_id) for node_id in graph) + 1
    additions = {}
    combined_link = [positive_node_id, 0]
    for filename, caption in zip(files, captions):
        mask_id = str(next_id)
        next_id += 1
        encode_id = str(next_id)
        next_id += 1
        masked_id = str(next_id)
        next_id += 1
        combine_id = str(next_id)
        next_id += 1
        additions[mask_id] = {
            "class_type": "LoadImageMask",
            "inputs": {"image": filename, "channel": "red"},
        }
        additions[encode_id] = {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": caption, "clip": [clip_node_id, clip_slot]},
        }
        additions[masked_id] = {
            "class_type": "ConditioningSetMask",
            "inputs": {
                "conditioning": [encode_id, 0],
                "mask": [mask_id, 0],
                "strength": float(strength),
                "set_cond_area": "default",
            },
        }
        additions[combine_id] = {
            "class_type": "ConditioningCombine",
            "inputs": {
                "conditioning_1": combined_link,
                "conditioning_2": [masked_id, 0],
            },
        }
        combined_link = [combine_id, 0]
    graph.update(additions)
    sampler_inputs["positive"] = combined_link
    return graph
