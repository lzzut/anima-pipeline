from __future__ import annotations

import re


ROUTE_MODELS = {
    "animagine_xl": "animagine-xl-4.0-opt.safetensors",
    "nova_xl": "novaAnimeXL_ilV190.safetensors",
}


class SDXLRouteError(ValueError):
    pass


def _safe_model_name(value, field):
    if not isinstance(value, str) or not value.strip():
        raise SDXLRouteError(f"{field} is required")
    value = value.strip()
    if value.startswith(("/", "\\")) or ".." in re.split(r"[\\/]", value) or not re.fullmatch(r"[\w .()\\/-]+", value):
        raise SDXLRouteError(f"{field} must be a relative model name")
    return value


def _text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise SDXLRouteError(f"{field} must be non-empty")
    return value.strip()


def _node(graph, kind, **inputs):
    node_id = str(len(graph) + 1)
    graph[node_id] = {"class_type": kind, "inputs": inputs}
    return node_id


def build_sdxl_graph(route, positive, negative, seed, width=896, height=1152,
                     character_lora=None, style_lora=None, style_trigger=None,
                     character_weight=0.8, style_weight=0.6,
                     prefix="SDXL_Route", character_clip=None, style_clip=0.0, triggers_compiled=False):
    if route not in ROUTE_MODELS:
        raise SDXLRouteError(f"unsupported SDXL route: {route}")
    if type(seed) is not int or seed < 0 or seed >= 2**64:
        raise SDXLRouteError("seed must be an unsigned 64-bit integer")
    if type(width) is not int or type(height) is not int or width < 64 or height < 64 or width % 8 or height % 8:
        raise SDXLRouteError("width and height must be multiples of 8")
    if not character_lora:
        raise SDXLRouteError(f"{route} requires a character LoRA")
    positive = _text(positive, "positive")
    negative = _text(negative, "negative")
    character_lora = _safe_model_name(character_lora, "character_lora")
    for value in (character_weight, style_weight):
        if type(value) not in (float, int) or not 0 < value <= 2:
            raise SDXLRouteError("无效 LoRA 强度")
    for value in (character_clip, style_clip):
        if value is not None and (type(value) not in (float, int) or not 0 <= value <= 2):
            raise SDXLRouteError("无效 CLIP 强度")
    if not isinstance(prefix, str) or not re.fullmatch(r"[\w-]+(?:/[\w-]+)*", prefix):
        raise SDXLRouteError("无效输出前缀")
    if style_lora:
        style_lora = _safe_model_name(style_lora, "style_lora")
        if style_lora.replace("\\","/").casefold() == character_lora.replace("\\","/").casefold():
            raise SDXLRouteError("画风不能与角色共用同一权重")
        if not triggers_compiled:
            positive = f"{positive}, {_text(style_trigger, 'style_trigger')}"
    graph = {}
    checkpoint = _node(graph, "CheckpointLoaderSimple", ckpt_name=ROUTE_MODELS[route])
    model = [checkpoint, 0]
    clip = [checkpoint, 1]
    if character_lora:
        character = _node(graph, "LoraLoader", model=model, clip=clip,
                          lora_name=character_lora, strength_model=float(character_weight),
                          strength_clip=float(character_weight if character_clip is None else character_clip))
        model, clip = [character, 0], [character, 1]
    if style_lora:
        style = _node(graph, "LoraLoader", model=model, clip=clip,
                      lora_name=style_lora, strength_model=float(style_weight),
                      strength_clip=style_clip)
        model, clip = [style, 0], [style, 1]
    clip = [_node(graph, "CLIPSetLastLayer", clip=clip, stop_at_clip_layer=-2), 0]
    positive_node = _node(graph, "CLIPTextEncode", clip=clip, text=positive)
    negative_node = _node(graph, "CLIPTextEncode", clip=clip, text=negative)
    latent = _node(graph, "EmptyLatentImage", width=width, height=height, batch_size=1)
    sample = _node(graph, "KSampler", model=model, positive=[positive_node, 0],
                   negative=[negative_node, 0], latent_image=[latent, 0], seed=seed,
                   steps=28, cfg=5.0, sampler_name="euler_ancestral",
                   scheduler="normal", denoise=1.0)
    decoded = _node(graph, "VAEDecode", samples=[sample, 0], vae=[checkpoint, 2])
    _node(graph, "SaveImage", images=[decoded, 0], filename_prefix=prefix)
    return graph


def build_sdxl_from_draft(route, draft, seed, **kwargs):
    if not isinstance(draft, dict):
        raise SDXLRouteError("draft must be an object")
    positive = draft.get("positive")
    if not positive and isinstance(draft.get("positive_tags"), list):
        positive = ", ".join(str(item).strip() for item in draft["positive_tags"] if str(item).strip())
    framing_key = "framing" if route == "animagine_xl" else "composition"
    framing = draft.get(framing_key)
    if not isinstance(framing, str) or not framing.strip():
        raise SDXLRouteError(f"{route} requires a separate {framing_key} field")
    if draft.get("style_lora") or draft.get("style_trigger"):
        raise SDXLRouteError("draft cannot select a style LoRA; style must be chosen explicitly by the user")
    positive = f"{_text(positive, 'positive')}, {framing.strip()}"
    negative = draft.get("negative")
    return build_sdxl_graph(
        route,
        positive,
        negative,
        seed,
        character_lora=draft.get("character_lora"),
        **kwargs,
    )
