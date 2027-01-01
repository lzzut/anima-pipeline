"""Route selection and graph construction use the project's actual compiler."""
import json
import re
from uuid import uuid4

from . import group_detail, offline, palette, wordbank, roster, authoring, required_actors
from ..pose import ensemble, skeleton
from ..media import catalog, img2img, remap
from ..bridge import studio, policy, CATALOG, cli, identity_key

SIZES = ("768x1024", "896x1152", "1024x1024", "1152x896", "1024x1536", "1344x768")
COPY_FIELDS = ("name", "name_en", "series", "series_en", "traits", "traits_en", "name2", "name2_en",
               "traits2", "traits2_en", "series2", "series2_en", "notes", "notes_en", "character", "style")
DUO_ROUTES = ("moss_anima29", "moss_anima38")
REMAP_ROUTES = {"moss_anima29": "anima29", "moss_anima38": "anima38"}
TIER_NAMES = ("优先推荐", "常规可选", "专项 / 需条件", "补充尝试")
ORDER = ("moss_anima29", "moss-krea", "moss_anima38", "moss-gem", "api", "anima_flow",
         "anima29_krea", "moss_base_layout_gem", "nova_xl", "animagine_xl",
         "moss_anima_base", "krea_anima29", "krea-gem", "krea_moss")


def tier(key):
    position = ORDER.index(key)
    return TIER_NAMES[0 if position < 3 else 1 if position < 7 else 2 if position < 10 else 3]


DEFAULTS = dict(theme="travel", place="terrace", light="dusk", pose="standing",
                angle="eye", expression="smile", framing="waist", weather="clear")


def clean(raw):
    form = dict(DEFAULTS)
    genders = {field:raw.get(field, "female") for field in ("gender","gender2")}
    if any(value not in ("female","male") for value in genders.values()):
        raise ValueError("请重新选择人物性别")
    detail_request = raw.get("group_detail", "auto")
    pose_control = raw.get("skeleton")
    img2img_raw = raw.get("img2img")
    if raw.get("remap_lora") and raw.get("writing") in ("web","api") and "idea" in raw:
        raise ValueError("手动 LoRA 迁移请使用点选词库")
    form["creative"] = raw.get("writing") in ("web", "api") and "idea" in raw
    if form["creative"]:
        allowed = {"writing","idea","people","complex","route","size","seed","compact","writer_label","style","character","look","cast_names","pose_weight","img2img"}
        raw = {key: value for key, value in raw.items() if key in allowed}
        form = {**form, **dict.fromkeys(offline.OPTIONS, ""), "creative": True, "idea": raw["idea"]}
    if not form["creative"]:
        form.update(genders)
    form["word_selection"] = raw.get("writing") == "lexicon" or raw.get("word_selection") is True
    for key, allowed in offline.OPTIONS.items():
        if key in raw:
            if form["word_selection"] and raw[key] == "":
                form[key] = ""
                continue
            if raw[key] not in allowed:
                raise ValueError("选项已失效，请刷新页面")
            form[key] = raw[key]
    for key in COPY_FIELDS:
        value = raw.get(key, "")
        if not isinstance(value, str) or len(value) > (1500 if key.startswith("notes") else 180):
            raise ValueError("输入过长，请简化人物或场景描述")
        if re.search(r"(?:\bsk-|\bhf_)[A-Za-z0-9_-]{10,}|[A-Za-z]:[\\/]|https?://",value,re.I):
            raise ValueError("画面字段不能包含密钥、下载链接或本机路径")
        if value and key not in ("character", "style"):
            authoring.check_text(value)
        form[key] = value.strip()
    keys = raw.get("cast_keys", {})
    if not isinstance(keys, dict) or any(key not in ("name", "name2") or not isinstance(value, str)
                                         for key, value in keys.items()):
        raise ValueError("请重新选择词库人物")
    form["cast_keys"] = keys
    form["remap_lora"] = raw.get("remap_lora") if isinstance(raw.get("remap_lora"), str) else ""
    form["remap_source_blocks"] = int(raw.get("remap_source_blocks", 28))
    form["remap_save"] = raw.get("remap_save") is True
    if form["remap_source_blocks"] not in (28, 40): raise ValueError("LoRA 原始层数只能是 28 或 40")
    form["look"] = raw.get("look") or "off"
    form["writing"] = raw.get("writing", "offline")
    form["compact"] = (form["writing"] == "web" and raw.get("compact", True) is True)
    label = str(raw.get("writer_label") or "").strip() if form["writing"] == "web" else ""
    if label and (not re.fullmatch(r"[\w .+:()/·（），-]{1,68}", label) or re.search(r"(?i)sk-|hf_|://|[a-z]:/|token|cookie",label)):
        raise ValueError("请只填写网页端显示的模型名称，不填网址、路径或密钥")
    form["writer_label"] = label
    form["bundle"] = raw.get("bundle")
    form["mix"] = raw.get("mix", {})
    form["people"] = int(raw.get("people", 1))
    form["complex"] = raw.get("complex") is True
    form["size"] = raw.get("size", SIZES[0])
    authoring.dimensions(form["size"])
    form["seed"] = int(str(raw.get("seed", 42)))
    if form["people"]>2 and (not form["creative"] or form["people"]>skeleton.MAX_ACTORS):
        raise ValueError("点选词库最多两人；网页和 API 群像支持 3–6 人")
    if form["creative"] and form["people"]>=2:
        form["cast_names"]=ensemble.names(raw,form["people"])
    if not 1<=form["people"]<=skeleton.MAX_ACTORS or not 0 <= form["seed"] <= 2147483646:
        raise ValueError("请检查人数、画幅和种子（0 至 2147483646）")
    form["interaction"] = raw.get("interaction", "") if form["people"] == 2 and form["writing"] == "lexicon" else ""
    form["detail_request"] = detail_request
    form["group_detail"] = group_detail.scale_for(form["people"], form["size"], detail_request)
    pose_weight = raw.get("pose_weight") or ""
    if not isinstance(pose_weight, str):
        raise ValueError("姿态权重名称无效")
    pose_weight = pose_weight.strip()
    if pose_weight:
        pw_norm = pose_weight.replace("\\", "/")
        if len(pose_weight) > 180 or pw_norm.startswith("/") or ":" in pw_norm or ".." in pw_norm.split("/"):
            raise ValueError("姿态权重需使用 ComfyUI 中的相对文件名")
    form["pose_weight"] = pose_weight
    form["skeleton"] = skeleton.validate(form, pose_control)
    form["img2img"] = img2img.clean(img2img_raw)
    form["adjustments"] = wordbank.coordinate(form) if form["writing"] == "lexicon" else []
    if form["theme"] == "kimono" and form["place"] == "market":
        raise ValueError("和服不搭配摊位背景，请改选庭园、街道或露台")
    if form["framing"] == "portrait" and form["pose"] in {"running", "crouching", "stepping", "stretching"}:
        raise ValueError("肖像特写看不到动作，请改成全身或更换动作")
    return form


def template(profile, width=768, height=1024):
    """Only structural tokens and a neutral starter. Never exports a machine selection."""
    character = None
    if profile.requires_character_lora:
        character = dict(name="Subject", trigger="CHARACTER_TRIGGER", file="CHARACTER_LORA.safetensors",
                         weight=0.65, clip_weight=0.5, models=[profile.id])
    selected = dict(route_id=profile.id, stages=profile.stages, style_lora=None,
                    character_lora=character, actors={}, manual_style=False)
    draft = offline.draft(DEFAULTS, profile.stages, width, height, bound=profile.stages if character else ())
    prompts = studio.compile_prompts(draft, profile, width=width, height=height, selection=selected, replay=False)
    return studio.build_graph(prompts, profile, 42, width, height, prefix="ArtDesk/example", selection=selected)


def _adapter(profile, form, inventory):
    key = form["character"]
    actor = inventory[0].get(key)
    requested = form["remap_lora"]
    if requested and (not actor or catalog.logical(actor["file"]) != catalog.logical(requested)):
        raise ValueError("转换文件必须与点选的人物 LoRA 相同")
    if not actor:
        return inventory, None
    layers = actor.get("source_layers")
    if form.get("skeleton"):
        adapter_id, _ = skeleton.adapter_for(profile.id)
        if adapter_id == "controlnet_openpose":
            if layers == 28 or profile.id not in actor["models"]:
                raise ValueError("骨架只支持对应 XL 底模的人物 LoRA")
        elif adapter_id == "anima_lllite_pose":
            if layers == 28 or "anima29" not in actor["models"]:
                raise ValueError("骨架只支持无需迁移的 Anima 2.9B 人物 LoRA")
        elif adapter_id == "moss_pose_lora":
            if layers == 28 or "moss" in actor["models"] or not set(actor["models"]).intersection(profile.stages[1:]):
                raise ValueError("骨架只支持无需迁移的二段人物 LoRA")
    if not requested and layers != 28:
        return inventory, None
    if form["style"]:
        raise ValueError("人物 LoRA 转换不叠加画风 LoRA")
    if layers == 28:
        if profile.id != "moss_anima29":
            raise ValueError("此预制卡需要 MOSS → Anima 2.9B 的 28→40 转换")
        source = 28
    else:
        if layers or any(required_actors.matches(card, actor) for card in required_actors.CARDS):
            raise ValueError("预制卡已适配 2.9B，请关闭额外转换")
        source = form["remap_source_blocks"]
        if {28:"base", 40:"anima29"}[source] not in actor["models"]:
            raise ValueError("原始层数与登记底模不符，请检查人物 LoRA")
    stage = REMAP_ROUTES.get(profile.id)
    if not remap.remappable(source, stage):
        raise ValueError("转换仅支持 MOSS 双采的 28→40、28→52、40→52")
    adapted = dict(actor, models=[stage])
    assets = ({**inventory[0], key:adapted}, inventory[1])
    return assets, dict(filename=actor["file"], stage=stage, source_blocks=source,
                        save=bool(requested and form["remap_save"]))


def spec(profile, form, inventory):
    if form.get("skeleton"):
        adapter_id, adapter_spec = skeleton.adapter_for(profile.id)
        if adapter_id is None:
            raise ValueError("当前路线不支持内置骨架，请切换 MOSS / SDXL / Anima 路线，或在「我的工作流」绑定 LoadImage 槽位")
        if form["people"] > 1 and profile.id != "moss_anima29":
            raise ValueError("多人骨架（含区域身份锁定）仅支持 MOSS SFT → Anima 2.9B 双采")
        if form["people"] == 1 and form["size"] not in adapter_spec["sizes"]:
            raise ValueError("当前路线的单人骨架仅支持 " + " / ".join(adapter_spec["sizes"]) + " 画幅")
    inventory, conversion = _adapter(profile, form, inventory)
    if form["people"]>2 and profile.id!="moss_anima29":
        raise ValueError("群像仅支持 MOSS SFT → Anima 2.9B")
    if form["people"] == 2 and profile.id not in DUO_ROUTES:
        raise ValueError("双人暂仅支持通过同框实测的 MOSS SFT → Anima 2.9B / 3.8B")
    if form["people"] > 1 and (profile.requires_character_lora or form["character"]):
        raise ValueError("双人请用布局或普通路线，移除单人物 LoRA")
    if profile.requires_character_lora and not form["character"]:
        raise ValueError("先选匹配角色的 XL 人物 LoRA")
    if profile.requires_character_lora and form["complex"]:
        raise ValueError("XL 短标签路线不适合复杂场景，建议使用双采")
    if profile.requires_character_lora:
        width, height = authoring.dimensions(form["size"])
        if min(width,height)<640 or max(width,height)>1536 or width*height>1_572_864:
            raise ValueError("XL 画幅请用 640–1536 的边长且总像素不超过 157 万，建议 896×1152")
    actor = inventory[0].get(form["character"])
    if actor and form["series"] and actor.get("series"):
        known = identity_key("",actor["series"])[0]
        supplied = {identity_key("",form[key])[0] for key in ("series", "series_en") if form[key]}
        if known not in supplied:
            raise ValueError("人物 LoRA 所属作品不符，请核对作品的英文标签")
    name = actor["name"] if actor and form["creative"] else form["name"]
    options = dict(character=name, character_lora=form["character"] or None,
                   style_lora=form["style"] or None, manual_style=bool(form["style"]), seed=form["seed"])
    selected = studio.routes.validate_selection(profile, assets=inventory, **options)
    selected = studio.stage_looks.attach(selected, form["look"], seed=form["seed"], series=form["series_en"] or form["series"])
    chosen = policy.tune_manual(selected, CATALOG, form["series_en"] or form["series"],
                                character=form["name_en"] or name)
    return dict(chosen, conversion=conversion)


def _detail_for(form, profile):
    return group_detail.scale_for(
        form["people"], form["size"],
        form.get("detail_request", form["group_detail"]),
        stages=len(profile.stages),
    )


def prepare(form, profile, inventory):
    selected = spec(profile, form, inventory)
    width, height = map(int, form["size"].split("x"))
    return selected, width, height


def describe(raw, inventory, info, files):
    form = clean(raw)
    choices = []
    disk = {(row["kind"], row["file"].split("/")[-1]) for row in files}
    if form["people"] >= 2:
        order = DUO_ROUTES
    elif form["complex"]:
        order = ["moss_anima29", "moss-gem", "moss-krea", "moss_base_layout_gem", "moss_anima38"]
    else:
        order = ORDER
    for profile in map(studio.routes.get_profile, ORDER):
        if form["people"]>2 and profile.id!="moss_anima29":
            continue
        if form["people"] == 2 and profile.id not in DUO_ROUTES:
            continue
        restriction = ""
        try:
            selected, width, height = prepare(form, profile, inventory)
            graph = studio.probe_graph(profile, selected, seed=form["seed"], width=width, height=height)
            detail = _detail_for(form, profile)
            if detail != 1:
                detail_denoise = group_detail.denoise_for(profile.id, form["people"], detail, profile.denoise)
                group_detail.patch(graph, width, height, detail, denoise=detail_denoise)
            stages = selected["stages"]
            if selected["conversion"]:
                remap.patch_graph(graph, **selected["conversion"])
        except (KeyError, ValueError) as error:
            restriction = str(error)
            graph, stages = template(profile), profile.stages
        needs = sorted(catalog.dependencies(graph))
        issues = catalog.check_graph(graph, info) if info else ["未连接 ComfyUI，点右上角设置连接；仍可预览、导出 JSON"]
        if form.get("skeleton"):
            problem = skeleton.availability(info, profile.id, weight=form.get("pose_weight") or None)
            if problem:
                issues.insert(0, problem)
        if form.get("img2img"):
            problem = img2img.availability(info)
            if problem:
                issues.insert(0, problem)
        if not info and disk:
            issues.extend("本机缺少：" + name for kind, name in needs if (kind, name.split("/")[-1]) not in disk)
        if restriction:
            issues = [message for message in issues if "CHARACTER_LORA.safetensors" not in message]
            issues.insert(0, restriction)
        missing_items = catalog.structured_missing(graph, info, files)
        if restriction:
            missing_items = [m for m in missing_items if m.get("exact_name") != "CHARACTER_LORA.safetensors"]
        choices.append(dict(id=profile.id, title=profile.title, tier=tier(profile.id), stages=stages, issues=issues, blocked=restriction,
                            needs=[name for kind, name in needs], missing_items=missing_items, ready=not issues, xl=profile.requires_character_lora))
    ranked = sorted(choices, key=lambda row: (bool(row["blocked"]), not row["ready"],
                    order.index(row["id"]) if row["id"] in order else 100))
    chosen = next((row for row in ranked if not row["blocked"]), None)
    return choices, chosen["id"] if chosen else None


def parse_reply(value):
    if isinstance(value, str):
        value = re.sub(r"^"+chr(96)*3+r"(?:json)?\s*|\s*"+chr(96)*3+"$", "", value.strip(), flags=re.I)
        try:
            value = json.loads(value)
        except json.JSONDecodeError as error:
            raise ValueError(f"请粘贴完整 JSON，第 {error.lineno} 行第 {error.colno} 列无法读取") from None
    if not isinstance(value, dict):
        raise ValueError("需要 JSON 对象，不能粘贴整段对话或任意 ComfyUI 图")
    pending = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, dict):
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)
        elif isinstance(item, str):
            authoring.check_text(item)
    return value


def make(raw, inventory, directory="", *, instruction=False, draft=None, info=None, jobs_dir=None):
    form = clean(raw)
    profile = studio.routes.get_profile(raw["route"])
    roster.validate(form, profile)
    actor = inventory[0].get(form["character"])
    if actor and "gender" in actor:
        form["gender"] = actor["gender"]
    required_actors.bind(form, profile, inventory[0])
    chosen, width, height = prepare(form, profile, inventory)
    if chosen.get("preserve_outfit"):
        form["theme"] = "original"
    chosen = required_actors.apply_binding(form, chosen)
    items = palette.additions(form)
    picking = form["writing"] == "lexicon"
    if form["creative"]:
        brief = authoring.creative_brief(form)
        if actor:
            identity = actor["name"] + "（" + actor.get("series", "") + "）"
            authoring.check_text(identity)
            brief += "\n已选人物：" + identity
    else:
        brief = wordbank.brief(form) if form["word_selection"] else offline.brief(form)
    if items:
        brief += "\n画面方向：" + "；".join(item[0] for item in items) + "。"
    mode = "complex" if form["complex"] or form["people"] > 1 else "auto"
    framework = None
    if form["skeleton"]:
        if picking and (instruction or draft is not None):
            raise ValueError("点选骨架请直接拼接，外部草稿请选择网页写稿或 API 写稿")
        brief += "\n"+skeleton.writing_hint(form["skeleton"])
    group=form["people"]>2 or bool(form["skeleton"] and any(form.get("cast_names",[])))
    if group:
        framework=ensemble.instruction(form,brief)
    elif instruction or form["writing"] in ("web","api"):
        relaxed = (form["framing"] == "waist" and form["pose"] in ("turn", "standing", "seated")
                   and form["people"] == 1 and not form["complex"])
        framework = studio.writing_request(brief, profile, width=width, height=height, selection=chosen,
                                           mode=mode, compact=form["compact"], relaxed_arms=relaxed)
        if form["creative"]:
            framework += "\n" + authoring.creative_rules(form["people"])
        if form["skeleton"]:
            framework += "\n画面构图以已应用骨架为准，原始想法中的人物、场景和光影尽量保留。两段都需写明各自的站位、姿态、朝向，不互换身份，不添加未指定人物或与姿态冲突的互动。不要把骨架、人偶、模型或关节线画进画面。"
    if form.get("img2img") and framework:
        framework += f"\n本次为图生图模式（首段重绘幅度 {form['img2img']['denoise']:.2f}）：请直接描写目标成图的完整画面、人物特征与光影细节，不要写“把原图改成……”等修图指令语句。"
    if instruction:
        return framework
    supplied = draft is not None
    original_reply=None
    subjects=None
    if draft is None:
        if form["writing"] in ("api", "web"):
            raise ValueError("请先写稿并粘贴分段 JSON，或切换到本地预设")
        if form["complex"]:
            raise ValueError("复杂场景请用网页或 API 写稿，也可粘贴自己的分段 JSON")
        english = any(stage not in ("moss", "layout") for stage in chosen["stages"])
        if english:
            for key in ("name","name2","traits","traits2","series","series2","notes"):
                if "2" in key and form["people"] == 1:
                    continue
                value = form[key]
                if not value:
                    continue
                if key in ("name","series","traits") and chosen.get("character_lora"):
                    continue
                counterpart = key + "_en"
                if not form[counterpart]:
                    if value.isascii():
                        form[counterpart] = value
                    else:
                        raise ValueError("离线英文阶段需要对应的英文名称或描述。请补上英文、清空自定义文字，或切换到网页写稿。")
        if set(chosen["stages"]) & {"moss","layout"}:
            for key in ("name","name2","series","series2","traits","traits2","notes"):
                if "2" not in key or form["people"] == 2:
                    form[key] = form[key] or form[key + "_en"]
        bound = chosen["stages"] if chosen["character_lora"] else tuple(chosen.get("actors", {}))
        if picking:
            form["stage_triggers"] = {stage: entry.get("trigger", "") for stage, entry in chosen.get("actors", {}).items()}
            draft = wordbank.draft(form, chosen["stages"], width, height, bound, items)
        else:
            draft = palette.compose(offline.draft(form, chosen["stages"], width, height, bound=bound), items)
    else:
        draft = parse_reply(draft)
        if group:
            original_reply=draft
            draft,subjects=ensemble.compile_group(form,draft)
    if draft.get("people") != form["people"]:
        raise ValueError("草稿与选择的人数不一致，请重新生成草稿")
    prompts = studio.compile_prompts(draft, profile, width=width, height=height,
                                     selection=chosen, brief=brief, replay=False)
    if profile.requires_character_lora and directory:
        tokenizer = cli._clip_tokenizer(catalog.model_root(directory).parent / "comfy" / "sd1_tokenizer")
        if tokenizer:
            for value in prompts[profile.id].values():
                if len(tokenizer.encode(value, add_special_tokens=False, truncation=False)) > 75:
                    raise ValueError("XL 超过 75 个内容词元，请精简描述或换普通路线")
    graph = studio.build_graph(prompts, profile, form["seed"], width, height,
                               prefix="ArtDesk/" + uuid4().hex, selection=chosen)
    remap_info = remap.patch_graph(graph, **chosen["conversion"]) if chosen["conversion"] else None
    final_size = (width, height)
    detail = _detail_for(form, profile)
    detail_denoise = None
    if detail != 1:
        detail_denoise = group_detail.denoise_for(profile.id, form["people"], detail, profile.denoise)
        final_size = group_detail.patch(graph, width, height, detail, denoise=detail_denoise)
    recipe = {
        "version": 1, "route": profile.id, "stages": list(chosen["stages"]),
        "writer": form["writing"], "model": form["writer_label"] or None,
        "template": ("web-short-v1" if form["compact"] else "full-v1") if framework else (
            "wordbank-q4-v2" if picking else "offline-v1"),
        "size": [width, height], "seed": form["seed"], "brief": brief, "framework": framework,
        "look": chosen.get("look"), "remap": remap_info, "native_variant": form.get("native_variant"), "options": {key: form[key] for key in offline.OPTIONS},
        "bundle": form["bundle"] if form["writing"] == "bundle" else None,
        "mix": form["mix"] if form["writing"] in ("web", "api", "panel", "lexicon") else {},
        "resources": [{"kind": kind, "file": re.split(r"[\\/]", name)[-1]}
                      for kind, name in sorted(catalog.dependencies(graph))],
        "loras": [{"file": re.split(r"[\\/]", node["inputs"]["lora_name"])[-1],
                   "strength_model": node["inputs"].get("strength_model"),
                   "strength_clip": node["inputs"].get("strength_clip")}
                  for node in graph.values() if "lora_name" in node["inputs"]],
        "sampling": [{"node": node["class_type"], **{key: value for key, value in node["inputs"].items()
                      if isinstance(value, (int, float, str))}}
                     for node in graph.values() if node["class_type"] in ("KSampler","AnimaFlowCorrectiveSampler")],
    }
    if form["skeleton"]:
        adapter_id, adapter_spec = skeleton.adapter_for(profile.id)
        strength = skeleton.STRENGTH[form["skeleton"]["preset"]]
        chosen_weight = form.get("pose_weight") or skeleton.pick_weight(info, adapter_id)
        name, _ = skeleton.patch(graph, form["skeleton"]["points"], width, height, strength,
                                 adapter=adapter_id, weight=chosen_weight)
        recipe["skeleton"] = dict(form["skeleton"], image=name, weight=chosen_weight,
                                   strength=strength, stage=adapter_spec["stage"], adapter=adapter_id)
        if profile.id == "moss_anima29":
            if subjects:
                ensemble.attach(graph,recipe["skeleton"],subjects,width,height)
            elif form["people"]==2 and picking and form["name_en"] and form["name2_en"]:
                selected=wordbank.selected_words(form)
                theme_en=selected["theme"][2] if "theme" in selected else ""
                persons=[]
                for suffix in ("","2"):
                    gender_tag="1boy" if form.get("gender"+suffix)=="male" else "1girl"
                    caption=", ".join(filter(None,[gender_tag,form["name"+suffix+"_en"],form["series"+suffix+"_en"],form["traits"+suffix+"_en"],theme_en]))
                    persons.append(dict(name=form["name"+suffix],en=caption))
                ensemble.attach(graph,recipe["skeleton"],persons,width,height)
        recipe["resources"].append({"kind":adapter_spec["resource_kind"],"file":chosen_weight})
        if adapter_id == "moss_pose_lora":
            recipe["loras"].append({"file":chosen_weight, "strength_model":strength, "role":"pose"})
    extra_files = {}
    if form.get("img2img"):
        init_name, init_bytes, init_size = img2img.prepare_image(form["img2img"], jobs_dir)
        img2img.patch(graph, init_name, width, height, denoise=form["img2img"]["denoise"], crop=form["img2img"]["crop"])
        recipe["img2img"] = {
            "image": init_name,
            "denoise": form["img2img"]["denoise"],
            "crop": form["img2img"]["crop"],
            "input_size": list(init_size),
            "target_size": [width, height],
        }
        recipe["sampling"] = [
            {"node": node["class_type"], **{key: value for key, value in node["inputs"].items()
             if isinstance(value, (int, float, str))}}
            for node in graph.values() if node["class_type"] in ("KSampler", "AnimaFlowCorrectiveSampler")
        ]
        extra_files[init_name] = init_bytes
    if detail != 1:
        recipe.update(base_size=[width,height], size=list(final_size), group_detail=detail)
        if detail_denoise is not None:
            recipe["detail_denoise"] = detail_denoise
    if not form["creative"]:
        recipe["genders"] = [form["gender"],form["gender2"]][:form["people"]]
    if form["creative"]:
        recipe["template"] = "free-short-v1" if form["compact"] else "free-full-v1"
        recipe["options"] = {}
        if group:
            recipe.update(template=ensemble.TEMPLATE,cast=subjects)
    if picking:
        recipe["preset_model"] = "qwen4-max"
        recipe["preset_version"] = 4 if form["skeleton"] else 3 if form["interaction"] or form.get("identity_card") else 2
        if form["interaction"]:
            recipe["interaction"] = form["interaction"]
        recipe["adjustments"] = form["adjustments"]
    if form["word_selection"]:
        recipe["cast_keys"] = form["cast_keys"]
        recipe["cast"] = {key: form[key] for key in COPY_FIELDS if key.startswith(("name", "series", "traits"))
                          and form[key] and (form["people"] == 2 or "2" not in key)}
    if supplied and form["writing"] not in ("web", "api"):
        recipe.update(writer="manual-or-edited", template=None)
    packet = {"draft": original_reply or draft, "prompts": prompts, "graph": graph, "brief": brief,
              "look": chosen.get("look"), "recipe": recipe}
    if extra_files:
        packet["_files"] = extra_files
    return packet


def resources():
    rows = {}
    for route in studio.routes.REGISTRY:
        for kind, name in catalog.dependencies(template(route)):
            if kind == "loras":
                continue
            item = rows.setdefault(name, dict(kind=kind, file=name, routes=[], **catalog.reference(name)))
            item["routes"].append(route.id)
    for name in ("krea2_turbo_fp8_scaled.safetensors", "krea2_retroanime.safetensors"):
        rows[name] = dict(kind="loras" if "retro" in name else "diffusion_models", file=name,
                          routes=["krea-gem","krea_anima29","moss-krea","krea_moss","anima29_krea"],
                          optional=True, **catalog.reference(name))
    return sorted(rows.values(), key=lambda row: row["kind"])
