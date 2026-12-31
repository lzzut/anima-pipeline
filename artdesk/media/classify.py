LORA_DOWN_MARKERS = ("lora_down.weight", "lora_a.weight", "lora_a.default.weight", "lora_embedding_a")
LORA_UP_MARKERS = ("lora_up.weight", "lora_b.weight", "lora_b.default.weight", "lora_embedding_b")
CONTROLNET_MARKERS = (
    "controlnet.", "controlnet_", "control_model", "input_hint_block",
    "zero_convs", "control_adapter", "t2i_adapter", "adapter.body.",
)
MODEL_PATCH_MARKERS = ("model_patch", "patch_weight", "patch_model", "patch_net")
VISION_MARKERS = (
    "vision_model.", "vision_tower.", "vision_encoder.", "visual.",
    "visual_projection", "class_embedding", "clip_vision.",
)
TEXT_PREFIX_MARKERS = (
    "cond_stage_model.", "conditioner.embedders.", "text_encoder.", "text_encoder_2.",
    "text_encoder_3.", "text_encoders.", "text_model.", "clip_l.", "clip_g.",
    "t5xxl.", "umt5_xxl.",
)
T5_MARKERS = ("shared.weight", "relative_attention_bias", "final_layer_norm", "densereludense", "selfattention")
TEXT_EMBEDDING_MARKERS = ("token_embedding.", "word_embeddings.", "embed_tokens.weight", "wte.weight", "embed_in.weight")
TIMESTEP_MARKERS = (
    "time_emb", "time_in.", "time_text_embed", "time_mlp", "time_proj", "time_cond",
    "time_token", "timestep", "t_embedder", "t_embedding", "t_emb.", "temb", "adaln",
    "sigma_embed", "sigma_emb", "noise_embed",
)
IMAGE_MARKERS = (
    "x_embedder", "x_embed", "patch_embed", "patch_proj", "patchify", "img_in",
    "img_embed", "image_embed", "latent_in", "latent_embed", "latent_proj",
    "image_proj", "img_proj",
)
TRANSFORMER_BLOCK_MARKERS = ("blocks.", "block.", "layers.")
ATTENTION_MARKERS = (
    "self_attn", "selfattention", "cross_attn", "attn1.", "attn2.", "attn.", "attention.",
    "attention.self", "qkv", "to_q.", "to_k.", "to_v.", "q_proj.", "k_proj.", "v_proj.",
    "in_proj_weight", "c_attn", "query_key_value", "transformer.resblocks.",
)
OUTPUT_MARKERS = (
    "final_layer", "final_out", "final_norm", "final_linear", "norm_out", "proj_out",
    "unpatchify", "head.head", "head.modulation", "output_layer",
)
CHARACTER_WORDS = {"character", "characters", "chara", "oc", "ocs"}
STYLE_WORDS = {"style", "styles", "artstyle", "artstyles", "artist", "artists", "painting", "painter"}
CHARACTER_CJK = ("人物", "角色", "人设")
STYLE_CJK = ("画风", "风格", "画师")
PURPOSE_KEY_WORDS = {"purpose", "usage", "use", "category", "subtype", "role", "target", "subject", "type", "kind"}
CONTEXT_KEY_WORDS = {"title", "description", "name", "trigger"}
CHINESE_METADATA_MARKERS = ("用途", "类别", "类型", "分类", "主题", "种类", "标签", "标题", "描述", "名称", "触发")


def contains_marker(lowered_keys, markers):
    return any(marker in key for key in lowered_keys for marker in markers)


def split_words(text):
    return "".join(character if character.isalnum() else " " for character in text.lower()).split()


def text_category_hints(text):
    lowered = text.lower()
    words = set(split_words(lowered))
    has_character = bool(words & CHARACTER_WORDS) or any(marker in lowered for marker in CHARACTER_CJK)
    has_style = bool(words & STYLE_WORDS) or any(marker in lowered for marker in STYLE_CJK)
    return (has_character, has_style)


def metadata_category_hints(metadata):
    has_character = False
    has_style = False
    if not isinstance(metadata, dict):
        return (False, False)
    for key, value in metadata.items():
        if not isinstance(key, str):
            continue
        lowered_key = key.lower()
        key_words = set(split_words(lowered_key))
        is_relevant = bool(key_words & PURPOSE_KEY_WORDS) or bool(key_words & CONTEXT_KEY_WORDS)
        is_relevant = is_relevant or lowered_key.endswith(("tag", "tags"))
        is_relevant = is_relevant or any(marker in lowered_key for marker in CHINESE_METADATA_MARKERS)
        if not is_relevant:
            continue
        if isinstance(value, (list, tuple, set)):
            value = " ".join(item for item in value if isinstance(item, str))
        if not isinstance(value, str):
            continue
        found_character, found_style = text_category_hints(value)
        has_character = has_character or found_character
        has_style = has_style or found_style
    return (has_character, has_style)


def lora_structure_reason(lora_style):
    if lora_style == "lycoris":
        return "检测到LyCORIS低秩适配结构"
    if lora_style == "locon":
        return "检测到LoCon低秩适配结构"
    return "检测到LoRA低秩适配结构"


def classify_lora(metadata, lora_style):
    has_character, has_style = metadata_category_hints(metadata)
    structure = lora_structure_reason(lora_style)
    if has_character and has_style:
        return ("lora", "检测到低秩适配结构，元数据中人物与画风线索并存")
    if not has_character and not has_style:
        return ("lora", structure + "，用途不明确")
    if has_character:
        return ("character", structure + "且元数据明确指向人物用途")
    return ("style", structure + "且元数据明确指向画风用途")


def detect_lora(lowered_keys):
    has_standard = contains_marker(lowered_keys, LORA_DOWN_MARKERS) and contains_marker(lowered_keys, LORA_UP_MARKERS)
    has_hada = contains_marker(lowered_keys, ("hada_w1_a", "hada_w2_a")) and contains_marker(lowered_keys, ("hada_w1_b", "hada_w2_b"))
    has_lokr = contains_marker(lowered_keys, ("lokr_w1",)) and contains_marker(lowered_keys, ("lokr_w2",))
    if has_hada or has_lokr:
        return "lycoris"
    if not has_standard:
        return ""
    if contains_marker(lowered_keys, ("lora_mid",)):
        return "locon"
    return "lora"


def detect_controlnet(lowered_keys):
    return contains_marker(lowered_keys, CONTROLNET_MARKERS)


def detect_model_patch(lowered_keys):
    if contains_marker(lowered_keys, MODEL_PATCH_MARKERS):
        return True
    return any(key.startswith(("patch.", "patches.")) for key in lowered_keys)


def is_vision_key(key):
    return any(marker in key for marker in VISION_MARKERS)


def detect_vision(lowered_keys):
    return any(is_vision_key(key) for key in lowered_keys)


def detect_text_encoder(lowered_keys):
    if contains_marker(lowered_keys, TEXT_PREFIX_MARKERS):
        return True
    if contains_marker(lowered_keys, ("encoder.block.",)) and contains_marker(lowered_keys, T5_MARKERS):
        return True
    has_token_embedding = contains_marker(lowered_keys, TEXT_EMBEDDING_MARKERS)
    return has_token_embedding and contains_marker(lowered_keys, ATTENTION_MARKERS)


def detect_vae(lowered_keys):
    if contains_marker(lowered_keys, ("first_stage_model.", "vae.")):
        return True
    has_encoder = False
    has_decoder = False
    has_conv = False
    for key in lowered_keys:
        parts = key.split(".")
        if "encoder" in parts:
            has_encoder = True
        if "decoder" in parts:
            has_decoder = True
        if any(marker in key for marker in ("conv", "resnet", "upsample", "downsample", "quant")):
            has_conv = True
    return has_encoder and has_decoder and has_conv


def detect_diffusion_backbone(lowered_keys):
    diffusion_keys = [key for key in lowered_keys if not is_vision_key(key)]
    if any(key.startswith(("model.diffusion_model.", "unet.")) or "diffusion_model." in key for key in diffusion_keys):
        return True
    has_input_blocks = contains_marker(diffusion_keys, ("input_blocks.",))
    has_output_blocks = contains_marker(diffusion_keys, ("output_blocks.",))
    has_middle_block = contains_marker(diffusion_keys, ("middle_block.",))
    has_classic_time = contains_marker(diffusion_keys, ("time_embed.",))
    if has_input_blocks and (has_output_blocks or has_middle_block or has_classic_time):
        return True
    if has_output_blocks and (has_middle_block or has_classic_time):
        return True
    has_plain_down = any("down_blocks." in key and "encoder.down_blocks." not in key for key in diffusion_keys)
    has_plain_up = any("up_blocks." in key and "decoder.up_blocks." not in key for key in diffusion_keys)
    has_unet_markers = contains_marker(diffusion_keys, ("time_embedding.", "add_embedding.", "label_emb.", "conv_in.", "conv_out."))
    if has_plain_down and has_plain_up and has_unet_markers:
        return True
    has_time = contains_marker(diffusion_keys, TIMESTEP_MARKERS)
    has_image = contains_marker(diffusion_keys, IMAGE_MARKERS)
    has_blocks = contains_marker(diffusion_keys, TRANSFORMER_BLOCK_MARKERS)
    has_attention = contains_marker(diffusion_keys, ATTENTION_MARKERS)
    has_output = contains_marker(diffusion_keys, OUTPUT_MARKERS)
    if has_time and (has_image or has_blocks or has_attention):
        return True
    if has_image and (has_blocks or has_output):
        return True
    return False


def classify(filename, header):
    if not isinstance(header, dict):
        return ("unknown", "头部格式无效，无法识别")
    metadata = header.get("__metadata__")
    if not isinstance(metadata, dict):
        metadata = {}
    lowered_keys = [
        key.lower()
        for key in header
        if isinstance(key, str) and key != "__metadata__"
    ]
    if not lowered_keys:
        return ("unknown", "未发现张量键，无法识别")
    if contains_marker(lowered_keys, ("lllite_conditioning","lllite_dit_blocks_")):
        return ("model_patches","Anima LLLite 补丁；旧版 Remap 节点请改选 ControlNet")
    if contains_marker(lowered_keys, ("control_blocks.", "control_embedder.")):
        return ("controlnet","包含独立控制分支")
    if any(key.endswith(".lora_a") for key in lowered_keys) and any(key.endswith(".lora_b") for key in lowered_keys):
        return classify_lora(metadata, "lora")
    if contains_marker(lowered_keys, ("txtfusion.refiner_blocks.",)) and contains_marker(lowered_keys, ("tproj.", "tmlp.")):
        return ("diffusion_models","检测到扩散层和时间投影")
    if contains_marker(lowered_keys,("txt_dec.blocks.", "shape_dec.blocks.", "struct_dec.blocks.")):
        return ("vae","检测到形状或纹理解码器")
    if "embeddings.cls_token" in lowered_keys and contains_marker(lowered_keys,("layer.",)):
        return ("clip_vision","检测到视觉模型的 CLS 向量")
    if "layer_mix_logits" in lowered_keys and contains_marker(lowered_keys, ("semantic_attentions.",)):
        return ("text_encoders","检测到 Anima 文本适配器")
    if (contains_marker(lowered_keys,("language_model.model.layers.","model.language_model.layers.")) or
            contains_marker(lowered_keys, ("model.layers.",)) and contains_marker(lowered_keys,(".self_attn.",))):
        return ("text_encoders","检测到语言模型编码层，分片需按模型说明放在一起")
    lora_style = detect_lora(lowered_keys)
    if lora_style:
        return classify_lora(metadata, lora_style)
    if detect_controlnet(lowered_keys):
        return ("controlnet", "检测到控制网络条件编码结构")
    has_vision = detect_vision(lowered_keys)
    has_text = detect_text_encoder(lowered_keys)
    has_vae = detect_vae(lowered_keys)
    has_time_signal = contains_marker(lowered_keys, TIMESTEP_MARKERS)
    has_unet_signal = contains_marker(lowered_keys, ("diffusion_model.", "input_blocks.", "output_blocks.", "unet."))
    if has_vision and not has_text and not has_vae and not has_time_signal and not has_unet_signal:
        return ("clip_vision", "检测到独立视觉编码塔结构")
    has_backbone = detect_diffusion_backbone(lowered_keys)
    if has_backbone:
        if has_vae or has_text:
            return ("checkpoints", "检测到扩散主干及配套组件，属于整合权重")
        return ("diffusion_models", "检测到独立扩散模型主干结构")
    if has_vae and has_text:
        return ("checkpoints", "检测到多个模型组件，属于整合权重")
    if has_vae and not has_vision:
        return ("vae", "检测到变分自编码器编码与解码结构")
    if has_text and not has_vision:
        return ("text_encoders", "检测到独立文本编码器结构")
    if has_vision and not has_text and not has_vae:
        return ("clip_vision", "检测到独立视觉编码塔结构")
    if detect_model_patch(lowered_keys):
        return ("model_patches", "检测到模型补丁类权重结构")
    if has_vae or has_text or has_vision:
        return ("unknown", "检测到多类组件组合，无法确认模型类型")
    return ("unknown", "张量结构不足以确认模型类型")
