"""Image-to-image (图生图) input sanitisation, graph patching, and ZIP bundling."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import re
import zipfile
from pathlib import Path

from PIL import Image, ImageOps

MIN_DENOISE = 0.10
MAX_DENOISE = 0.98
DEFAULT_DENOISE = 0.58
CROPS = ("center", "disabled")
PIXEL_LIMIT = 3_145_728
MAX_INPUT_PIXELS = 12_582_912
MAX_SIDE = 4096
MAX_BYTES = 20 * 1024 * 1024
MAX_B64 = 28_000_000
EMPTY_LATENTS = ("EmptyLatentImage", "EmptySD3LatentImage", "EmptyFlux2LatentImage")
SAMPLERS = ("KSampler", "AnimaFlowCorrectiveSampler")
SOURCE_RE = re.compile(r"^/images/([0-9a-f]{32})/(base|final)\.png$")
DATA_URL_RE = re.compile(r"^data:image/(?:png|jpeg|webp);base64,", re.I)


def _clean_denoise(value, *, minimum=MIN_DENOISE, maximum=MAX_DENOISE, default=DEFAULT_DENOISE):
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        raise ValueError(f"重绘幅度需在 {minimum:.2f} 至 {maximum:.2f} 之间")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"重绘幅度需在 {minimum:.2f} 至 {maximum:.2f} 之间") from None
    if not math.isfinite(number) or not minimum <= number <= maximum:
        raise ValueError(f"重绘幅度需在 {minimum:.2f} 至 {maximum:.2f} 之间")
    return round(number, 2)


def _strip_data_url(value):
    return DATA_URL_RE.sub("", value.strip(), count=1)


def clean(raw):
    """Validate and normalize an optional img2img request dictionary."""
    if not raw:
        return None
    if not isinstance(raw, dict):
        raise ValueError("图生图参数无效，请重新选择底图")
    if raw.get("enabled") is False:
        return None
    denoise = _clean_denoise(raw.get("denoise"))
    crop = raw.get("crop") or "center"
    if crop not in CROPS:
        raise ValueError("比例适配方式无效，请选择居中裁切或拉伸适配")
    source = raw.get("source") or ""
    if not isinstance(source, str):
        raise ValueError("当前成图引用无效，请重新选择")
    source = source.strip()
    if source and not SOURCE_RE.fullmatch(source):
        raise ValueError("当前成图引用无效，请重新选择本机成图")
    image = raw.get("image") or ""
    if not isinstance(image, str):
        raise ValueError("底图数据格式无效，请重新上传图片")
    image = _strip_data_url(image) if image.strip() else ""
    if image:
        if len(image) > MAX_B64 or not image.isascii():
            raise ValueError("底图文件请控制在 20 MB 以内")
    cleaned = {
        "enabled": True,
        "denoise": denoise,
        "crop": crop,
        "source": source,
        "image": image,
    }
    input_size = raw.get("input_size")
    if (
        isinstance(input_size, (list, tuple))
        and len(input_size) == 2
        and all(type(v) is int and 1 <= v <= MAX_SIDE for v in input_size)
    ):
        cleaned["input_size"] = [input_size[0], input_size[1]]
    return cleaned


def availability(info):
    """Return an error message if ComfyUI lacks core img2img nodes."""
    if not info:
        return ""
    missing = [node for node in ("LoadImage", "ImageScale", "VAEEncode") if node not in info]
    if missing:
        return "当前 ComfyUI 缺少图生图基础节点：" + "、".join(missing)
    return ""


def prepare_image(spec, jobs_dir=None):
    """Decode, sanitize, EXIF-transpose, strip metadata, and bound a base image."""
    if not isinstance(spec, dict):
        raise ValueError("请先在图生图面板选择当前成图或上传本机图片")
    source = (spec.get("source") or "").strip()
    raw_b64 = spec.get("image") or ""
    if source:
        matched = SOURCE_RE.fullmatch(source)
        if not matched:
            raise ValueError("所选当前成图引用无效，请重新选择")
        if jobs_dir is None:
            raise ValueError("当前环境无法读取本机成图目录")
        root = Path(jobs_dir).resolve()
        candidate = (root / matched.group(1) / "images" / (matched.group(2) + ".png"))
        if not candidate.is_file() or not candidate.resolve().is_relative_to(root):
            raise ValueError("所选当前成图不存在或已过期，请重新选择")
        raw = candidate.read_bytes()
    elif isinstance(raw_b64, str) and raw_b64.strip():
        payload = _strip_data_url(raw_b64)
        if len(payload) > MAX_B64 or not payload.isascii():
            raise ValueError("底图文件请控制在 20 MB 以内")
        try:
            raw = base64.b64decode(payload, validate=True)
        except (ValueError, TypeError):
            raise ValueError("底图编码无效，请重新选择 PNG、JPEG 或 WebP 图片") from None
        if not 0 < len(raw) <= MAX_BYTES:
            raise ValueError("底图文件请控制在 20 MB 以内")
    else:
        raise ValueError("请先在图生图面板选择当前成图或上传本机图片")
    try:
        with Image.open(io.BytesIO(raw)) as image:
            if (
                image.format not in ("PNG", "JPEG", "WEBP")
                or image.width <= 0
                or image.height <= 0
                or max(image.size) > MAX_SIDE
                or image.width * image.height > MAX_INPUT_PIXELS
            ):
                raise ValueError("底图仅支持 PNG、JPEG、WebP（20 MB 内，单边不超过 4096 像素）")
            pixels = ImageOps.exif_transpose(image).convert("RGB")
            orig_size = (pixels.width, pixels.height)
            if pixels.width * pixels.height > PIXEL_LIMIT:
                ratio = (PIXEL_LIMIT / (pixels.width * pixels.height)) ** 0.5
                new_w = max(64, int(pixels.width * ratio))
                new_h = max(64, int(pixels.height * ratio))
                pixels = pixels.resize((new_w, new_h), Image.Resampling.LANCZOS)
            pixels.info.clear()
            buffer = io.BytesIO()
            pixels.save(buffer, format="PNG")
    except (OSError, ValueError, Image.DecompressionBombError) as error:
        if isinstance(error, ValueError) and str(error).startswith("底图"):
            raise
        raise ValueError("底图仅支持有效的 PNG、JPEG、WebP（20 MB 内，单边不超过 4096 像素）") from None
    content = buffer.getvalue()
    name = "artdesk_init_" + hashlib.sha256(content).hexdigest()[:24] + ".png"
    return name, content, orig_size


def _is_link(value, target_id=None, slot=0):
    if not (isinstance(value, (list, tuple)) and len(value) == 2 and isinstance(value[0], str) and type(value[1]) is int):
        return False
    if target_id is not None and value[0] != target_id:
        return False
    if slot is not None and value[1] != slot:
        return False
    return True


def patch(graph, image_name, width, height, *, denoise=DEFAULT_DENOISE, crop="center"):
    """Replace stage-0 Empty*LatentImage with LoadImage -> ImageScale -> VAEEncode."""
    denoise_val = _clean_denoise(denoise)
    if crop not in CROPS:
        raise ValueError("比例适配方式无效，请选择居中裁切或拉伸适配")
    if type(width) is not int or type(height) is not int or width <= 0 or height <= 0:
        raise ValueError("目标画幅尺寸无效")
    empties = [
        node_id
        for node_id, node in graph.items()
        if isinstance(node, dict) and node.get("class_type") in EMPTY_LATENTS
    ]
    if len(empties) != 1:
        raise ValueError("当前路线不支持内置图生图，请尝试标准单采或双采路线")
    empty_id = empties[0]
    samplers = [
        node_id
        for node_id, node in graph.items()
        if isinstance(node, dict)
        and node.get("class_type") in SAMPLERS
        and _is_link(node.get("inputs", {}).get("latent_image"), empty_id, 0)
    ]
    if len(samplers) != 1:
        raise ValueError("当前路线无法唯一定位首段采样器，暂不支持内置图生图")
    sampler_id = samplers[0]
    sampler_node = graph[sampler_id]
    sampler_inputs = sampler_node["inputs"]

    vae_link = None
    if sampler_node.get("class_type") == "AnimaFlowCorrectiveSampler" and _is_link(sampler_inputs.get("vae"), None, None):
        vae_link = list(sampler_inputs["vae"])
    else:
        decodes = [
            node.get("inputs", {}).get("vae")
            for node in graph.values()
            if isinstance(node, dict)
            and node.get("class_type") == "VAEDecode"
            and _is_link(node.get("inputs", {}).get("samples"), sampler_id, 0)
            and _is_link(node.get("inputs", {}).get("vae"), None, None)
        ]
        if len(decodes) == 1:
            vae_link = list(decodes[0])
    if vae_link is None:
        raise ValueError("当前路线无法定位首段 VAE，暂不支持内置图生图")

    base = max(int(key) for key in graph) + 1
    load_id, scale_id, encode_id = str(base), str(base + 1), str(base + 2)
    graph[load_id] = {"class_type": "LoadImage", "inputs": {"image": image_name}}
    graph[scale_id] = {
        "class_type": "ImageScale",
        "inputs": {
            "image": [load_id, 0],
            "upscale_method": "lanczos",
            "width": width,
            "height": height,
            "crop": crop,
        },
    }
    graph[encode_id] = {
        "class_type": "VAEEncode",
        "inputs": {"pixels": [scale_id, 0], "vae": vae_link},
    }
    sampler_inputs["latent_image"] = [encode_id, 0]
    sampler_inputs["denoise"] = denoise_val
    del graph[empty_id]

    for other_id, other_node in graph.items():
        if other_id == sampler_id or not isinstance(other_node, dict) or other_node.get("class_type") != "KSampler":
            continue
        other_inputs = other_node.get("inputs", {})
        current = other_inputs.get("denoise")
        if type(current) not in (int, float) or isinstance(current, bool):
            continue
        upscaled = False
        latent_ref = other_inputs.get("latent_image")
        if _is_link(latent_ref, None, 0):
            enc_node = graph.get(latent_ref[0])
            if isinstance(enc_node, dict) and enc_node.get("class_type") == "VAEEncode":
                px_ref = enc_node.get("inputs", {}).get("pixels")
                if _is_link(px_ref, None, 0):
                    px_node = graph.get(px_ref[0])
                    if isinstance(px_node, dict) and px_node.get("class_type") == "ImageScale":
                        upscaled = True
        cap = max(0.20, round(denoise_val, 2)) if upscaled else max(0.20, round(denoise_val * 0.85, 2))
        if float(current) > cap:
            other_inputs["denoise"] = cap

    return {
        "load_id": load_id,
        "scale_id": scale_id,
        "encode_id": encode_id,
        "sampler_id": sampler_id,
    }


def package_bundle(graph, files_map):
    """Bundle workflow.json and all input/*.png assets into a base64-encoded ZIP."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("workflow.json", json.dumps(graph, ensure_ascii=False, indent=2))
        for filename, content in (files_map or {}).items():
            archive.writestr("input/" + filename, content)
    return base64.b64encode(buf.getvalue()).decode("ascii")
