import re

KNOWN_STAGES = ("layout", "moss", "moss_turbo", "krea", "turbo", "raw", "gem", "anima38", "anima29", "flow", "base")
UNET_FILES = {
    "layout": "moss_image_base_int8_convrot.safetensors",
    "moss": "moss_image_sft_int8_convrot.safetensors",
    "krea": "krea2_anime_tuned_turbo_fp8_scaled.safetensors",
    "turbo": "krea2_turbo_fp8_scaled.safetensors",
    "raw": "krea2_anime_tuned_raw_fp8_scaled.safetensors",
    "anima29": "Anima-2.9B-preview-v1_int8_convrot.safetensors",
    "flow": "Anima-2.9B-preview-v1_int8_convrot.safetensors",
    "base": "anima-base-v1.0.safetensors",
}
MAX_SEED = 0xFFFFFFFFFFFFFFFF


def _validate_request(stages, compiled, seed, width, height, denoise, prefix, style, camera):
    if not isinstance(stages, (tuple, list)) or isinstance(stages, str):
        raise ValueError("stages must be a tuple of model IDs")
    stage_names = tuple(stages)
    if len(stage_names) not in (1, 2):
        raise ValueError("stages must contain one or two model IDs")
    if any(stage_name not in KNOWN_STAGES for stage_name in stage_names):
        raise ValueError("unknown stage in stages")
    if "flow" in stage_names and len(stage_names) != 1:
        raise ValueError("flow only supports single-stage execution")
    if not isinstance(compiled, dict):
        raise ValueError("compiled must be a mapping")
    for stage_name in stage_names:
        stage_entry = compiled.get(stage_name)
        if (not isinstance(stage_entry, dict) or not isinstance(stage_entry.get("positive"), str)
                or not stage_entry["positive"].strip() or not isinstance(stage_entry.get("negative"), str)):
            raise ValueError("compiled stage must provide positive and negative strings")
    if "layout" in stage_names:
        layout_entry = compiled.get("layout")
        if not isinstance(layout_entry, dict) or "boxes" not in layout_entry or "character_boxes" not in layout_entry:
            raise ValueError("compiled layout must provide boxes and character_boxes")
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0 or seed + len(stage_names) - 1 > MAX_SEED:
        raise ValueError("seed and seed + 1 must be valid 64-bit integers")
    for dimension_name, dimension_value in (("width", width), ("height", height)):
        if isinstance(dimension_value, bool) or not isinstance(dimension_value, int) or not 64 <= dimension_value <= 16384 or dimension_value % 16 != 0:
            raise ValueError(dimension_name + " must be a multiple of 16 in [64, 16384]")
    if isinstance(denoise, bool) or not isinstance(denoise, (int, float)) or not (0 < denoise <= 1):
        raise ValueError("denoise must be in (0, 1]")
    if not isinstance(prefix, str) or not re.fullmatch(r"[\w-]+(?:/[\w-]+)*", prefix):
        raise ValueError("prefix must be a non-empty string")
    style_config = None
    if style is not None:
        if not isinstance(style, dict):
            raise ValueError("style must be a dict")
        if style:
            style_config = style
            if style_config.get("stage") not in ("moss", "turbo") or style_config.get("stage") not in stages:
                raise ValueError("style only supports moss or turbo")
    camera_config = None
    if camera:
        if not isinstance(camera, dict) or "azimuth" not in camera or "elevation" not in camera:
            raise ValueError("camera must provide azimuth and elevation")
        camera_config = camera
    if style_config is not None and camera_config is not None:
        raise ValueError("camera and style cannot be combined")
    if camera_config is not None and "base" not in stage_names:
        raise ValueError("camera is only supported with base")
    return stage_names, style_config, camera_config


def build_graph(stages, compiled, seed, width, height, denoise, prefix, *, style=None, camera=None, characters=None):
    stage_names, style_config, camera_config = _validate_request(stages, compiled, seed, width, height, denoise, prefix, style, camera)
    nodes = {}

    def add_node(class_type, inputs):
        node_id = str(len(nodes) + 1)
        nodes[node_id] = {"class_type": class_type, "inputs": inputs}
        return node_id

    def add_unet(file_name):
        return add_node("UNETLoader", {"unet_name": file_name, "weight_dtype": "default"})

    def add_clip(file_name, clip_type):
        return add_node("CLIPLoader", {"clip_name": file_name, "type": clip_type, "device": "default"})

    def add_vae(file_name):
        return add_node("VAELoader", {"vae_name": file_name})

    def add_encode(clip_link, text_input):
        return [add_node("CLIPTextEncode", {"text": text_input, "clip": clip_link}), 0]

    def add_zero(conditioning_link):
        return [add_node("ConditioningZeroOut", {"conditioning": conditioning_link}), 0]

    def add_sampler(model_link, positive_link, negative_link, latent_link, stage_seed, steps, cfg, sampler_name, scheduler, denoise_value):
        return add_node("KSampler", {"model": model_link, "positive": positive_link, "negative": negative_link, "latent_image": latent_link, "seed": stage_seed, "steps": steps, "cfg": cfg, "sampler_name": sampler_name, "scheduler": scheduler, "denoise": denoise_value})

    def add_decode_save(latent_link, vae_link, target_prefix):
        decode_id = add_node("VAEDecode", {"samples": latent_link, "vae": vae_link})
        image_link = [decode_id, 0]
        add_node("SaveImage", {"images": image_link, "filename_prefix": target_prefix})
        return image_link

    def add_latent(empty_class_type, vae_link, stage_position, previous_image_link):
        if stage_position == 0:
            empty_id = add_node(empty_class_type, {"width": width, "height": height, "batch_size": 1})
            return [empty_id, 0]
        return [add_node("VAEEncode", {"pixels": previous_image_link, "vae": vae_link}), 0]

    def attach_character(model_link, stage_name):
        entry = (characters or {}).get(stage_name)
        if entry is None:
            return model_link
        if ("anima29" if stage_name == "flow" else stage_name) not in entry["models"] or entry.get("clip_weight", 0) != 0:
            raise ValueError("人物权重与底模不符，非 XL 阶段仅支持模型权重")
        loader = add_node("LoraLoaderModelOnly", {"model": model_link, "lora_name": entry["file"],
                                                "strength_model": entry["weight"]})
        return [loader, 0]

    def attach_style(model_link, stage_name):
        if style_config is not None and style_config.get("stage") == stage_name:
            lora_id = add_node("LoraLoaderModelOnly", {"model": model_link, "lora_name": style_config["file"], "strength_model": style_config["weight"]})
            return [lora_id, 0]
        return model_link

    previous_image_link = None
    for stage_position, stage_name in enumerate(stage_names):
        stage_entry = compiled[stage_name]
        positive_text = stage_entry["positive"]
        negative_text = stage_entry["negative"]
        stage_seed = seed if stage_position == 0 else seed + 1
        stage_denoise = 1.0 if stage_position == 0 else denoise
        target_prefix = prefix + ("/final" if stage_position == len(stage_names) - 1 else "/base")

        if stage_name in ("layout", "moss"):
            model_link = attach_character([add_unet(UNET_FILES[stage_name]), 0], stage_name)
            model_link = attach_style(model_link, stage_name)
            clip_id = add_clip("qwen3.5_9b_w4a8_gptq.safetensors", "moss_image")
            vae_link = [add_vae("flux2-vae_small.safetensors"), 0]
            if stage_name == "layout":
                boxes_id = add_node("CreateBoundingBoxes", {"width": width, "height": height, "editor_state": {"__value__": [{**box, "metadata": {"type":"obj", "palette":[], "text":"", **box["metadata"]}}
                                    for box in stage_entry["boxes"]]}})
                layout_id = add_node("MOSSImageLayoutPrompt", {"element": [boxes_id, 2], "prompt": positive_text, "width": width, "height": height, "character_boxes": stage_entry["character_boxes"]})
                positive_link = add_encode([clip_id, 0], [layout_id, 0])
            else:
                positive_link = add_encode([clip_id, 0], positive_text)
            negative_link = add_encode([clip_id, 0], negative_text)
            latent_link = add_latent("EmptyFlux2LatentImage", vae_link, stage_position, previous_image_link)
            is_gouache = style_config is not None and style_config.get("stage") == stage_name and style_config.get("name") == "gouache"
            steps = 30 if is_gouache else 32
            cfg = 3.0 if is_gouache else 2.8
            sampler_id = add_sampler(model_link, positive_link, negative_link, latent_link, stage_seed, steps, cfg, "euler", "simple", stage_denoise)
            previous_image_link = add_decode_save([sampler_id, 0], vae_link, target_prefix)

        elif stage_name == "moss_turbo":
            checkpoint_id = add_node("CheckpointLoaderSimple", {"ckpt_name": "moss_image_anime_turbo.safetensors"})
            model_link = attach_character([checkpoint_id, 0], stage_name)
            clip_link = [checkpoint_id, 1]
            vae_link = [checkpoint_id, 2]
            positive_link = add_encode(clip_link, positive_text)
            negative_link = add_zero(positive_link)
            latent_link = add_latent("EmptyFlux2LatentImage", vae_link, stage_position, previous_image_link)
            sampler_id = add_sampler(model_link, positive_link, negative_link, latent_link, stage_seed, 4, 1.0, "res_multistep", "simple", stage_denoise)
            previous_image_link = add_decode_save([sampler_id, 0], vae_link, target_prefix)

        elif stage_name in ("krea", "turbo", "raw"):
            model_link = attach_character([add_unet(UNET_FILES[stage_name]), 0], stage_name)
            clip_link = [add_clip("qwen3vl_4b_int8_convrot.safetensors", "krea2"), 0]
            vae_link = [add_vae("qwen_image_vae.safetensors"), 0]
            if stage_name == "raw":
                sampling_id = add_node("ModelSamplingFlux", {"max_shift": 0.90625, "base_shift": 0.5, "width": width, "height": height, "model": model_link})
                model_link = [sampling_id, 0]
                steps = 28
                cfg = 5.5
                zero_negative = False
            else:
                model_link = attach_style(model_link, stage_name)
                steps = 8
                cfg = 1.0
                zero_negative = True
            positive_link = add_encode(clip_link, positive_text)
            negative_link = add_zero(positive_link) if zero_negative else add_encode(clip_link, negative_text)
            latent_link = add_latent("EmptyLatentImage", vae_link, stage_position, previous_image_link)
            sampler_id = add_sampler(model_link, positive_link, negative_link, latent_link, stage_seed, steps, cfg, "euler", "simple", stage_denoise)
            previous_image_link = add_decode_save([sampler_id, 0], vae_link, target_prefix)

        elif stage_name in ("gem", "anima38"):
            model_name = "Anima-Gem-3.8B-v1.safetensors" if stage_name == "gem" else "Anima-3.8B-v1.1.safetensors"
            model_link = attach_character([add_node("Anima38BV2Loader", {"model_name": model_name}), 0], stage_name)
            native_clip_link = [add_clip("qwen_3_06b_base.safetensors", "stable_diffusion"), 0]
            qwen35_clip_link = [add_node("AnimaQwen35Loader", {"qwen35_model": "qwen35_4b.safetensors"}), 0]
            vae_link = [add_vae("qwen_image_vae.safetensors"), 0]
            positive_id = add_node("Anima38BV2Prompt", {"model": model_link, "native_clip": native_clip_link, "qwen35_clip": qwen35_clip_link, "prompt": positive_text})
            positive_link = [positive_id, 0]
            if stage_name == "anima38":
                negative_id = add_node("Anima38BV2Prompt", {"model": model_link, "native_clip": native_clip_link, "qwen35_clip": qwen35_clip_link, "prompt": negative_text})
                negative_link = [negative_id, 0]
            else:
                negative_link = add_encode(native_clip_link, negative_text)
            steps = 30 if stage_name == "gem" else 40
            cfg = 5.0 if stage_name == "gem" else 5.5
            latent_link = add_latent("EmptySD3LatentImage", vae_link, stage_position, previous_image_link)
            sampler_id = add_sampler(model_link, positive_link, negative_link, latent_link, stage_seed, steps, cfg, "res_multistep", "beta", stage_denoise)
            previous_image_link = add_decode_save([sampler_id, 0], vae_link, target_prefix)

        else:
            model_link = attach_character([add_unet(UNET_FILES[stage_name]), 0], stage_name)
            clip_kind = "lumina2" if stage_name == "anima29" and len(stage_names) == 1 else "stable_diffusion"
            clip_link = [add_clip("qwen_3_06b_base.safetensors", clip_kind), 0]
            vae_link = [add_vae("qwen_image_vae.safetensors"), 0]
            if stage_name == "anima29" and len(stage_names) == 1:
                model_link = [add_node("ModelSamplingAuraFlow", {"model": model_link, "shift": 3.0}), 0]
            if stage_name == "base" and camera_config is not None:
                camera_id = add_node("RSUnifiedCameraControl", {
                    "model": model_link, "base_prompt": positive_text, "camera_mode": "camera_and_lora",
                    "azimuth": camera_config["azimuth"], "elevation": camera_config["elevation"],
                    "distance": 0.5, "roll": 0.0, "strength": 1.2, "weighting": "weighted",
                    "prompt_syntax": "ComfyUI", "enabled": True, "scope": "scene_only",
                    "random_mode": "off", "random_seed": 0, "layout_sync": "fixed",
                    "canvas_aspect": width / height, "lora_strength": 1.0,
                    "visible_details": True, "anima_lora": "camera_v3",
                })
                model_link = [camera_id, 3]
                positive_link = add_encode(clip_link, [camera_id, 1])
            else:
                positive_link = add_encode(clip_link, positive_text)
            negative_link = add_encode(clip_link, negative_text)
            latent_link = add_latent("EmptyLatentImage", vae_link, stage_position, previous_image_link)
            if stage_name == "flow":
                flow_id = add_node("AnimaFlowCorrectiveSampler", {
                    "model": model_link, "positive": positive_link, "negative": negative_link,
                    "latent_image": latent_link, "vae": vae_link, "seed": stage_seed,
                    "steps": 50, "cfg": 5.0, "cfg_mode": "const", "flow_solver": "flow_euler",
                    "flow_schedule": "flow_diffusers_linear_shift", "flow_shift": 3.0,
                    "denoise": 1.0, "add_noise": True,
                })
                add_node("SaveImage", {"images": [flow_id, 1], "filename_prefix": target_prefix})
                previous_image_link = [flow_id, 1]
                continue
            if stage_name == "anima29":
                if stage_position == 1 and stage_names[0] == "moss":
                    steps = 42
                    cfg = 3.85
                else:
                    steps = 50
                    cfg = 3.7
                sampler_name = "euler"
                scheduler = "sgm_uniform"
            else:
                steps = 40
                cfg = 4.0
                sampler_name = "euler"
                scheduler = "simple"
            sampler_id = add_sampler(model_link, positive_link, negative_link, latent_link, stage_seed, steps, cfg, sampler_name, scheduler, stage_denoise)
            previous_image_link = add_decode_save([sampler_id, 0], vae_link, target_prefix)

    return nodes
