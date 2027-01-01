"""Personal workflows are independent of the curated route compiler."""
import hashlib
import json
import math
import re
import secrets
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

import httpx

from . import catalog, graph_convert, img2img, runtime
from ..pose import skeleton

MAX_BYTES=5_000_000
BASIC=set("""
KSampler KSamplerAdvanced CLIPTextEncode CLIPTextEncodeSDXL CLIPTextEncodeSDXLRefiner
CLIPTextEncodeLumina2 CLIPTextEncodeFlux TextEncodeQwenImageEdit TextEncodeMOSSImageEdit
CLIPLoader DualCLIPLoader TripleCLIPLoader UNETLoader VAELoader VAEDecode VAEDecodeTiled VAEEncode
VAEEncodeTiled CheckpointLoaderSimple CheckpointLoader CLIPSetLastLayer LoraLoader LoraLoaderModelOnly
ConditioningZeroOut ConditioningCombine ConditioningConcat ConditioningSetMask ConditioningSetArea
ControlNetLoader ControlNetApply ControlNetApplyAdvanced ControlNetApplySD3 DiffControlNetLoader
SetUnionControlNetType InpaintModelConditioning ACN_AdvancedControlNetApply ControlNetInpaintingAliMamaApply
EmptyLatentImage EmptySD3LatentImage EmptyFlux2LatentImage ModelSamplingAuraFlow ModelSamplingFlux
ModelSamplingDiscrete ModelSamplingContinuousEDM ModelSamplingSD3 ModelSamplingStableCascade
SaveImage PreviewImage ImageScale ImageScaleBy ImageUpscaleWithModel UpscaleModelLoader ImageSharpen
ImageBlur LoadImage LoadImageMask GetImageSize ImageCompositeMasked ImageCrop ImageInvert ImageBlend
CreateBoundingBoxes MOSSImageLayoutPrompt PrimitiveStringMultiline PrimitiveString PrimitiveInt
PrimitiveFloat PrimitiveBoolean StringReplace TextToLowercase LatentUpscale LatentUpscaleBy
KSamplerSelect RandomNoise BasicScheduler BasicGuider CFGGuider FluxGuidance SamplerCustomAdvanced
SamplerCustom SplitSigmas DisableNoise SkipLayerGuidanceDiTSimple ModelPatchLoader AnimaLLLiteApply
Anima38BV2Prompt Anima38BV2Loader AnimaQwen35Loader AnimaFlowCorrectiveSampler Krea2AnimeCapgen
AnimaRoleRefKVApply RSUnifiedCameraControl RSMultiCharacterSampler RSMultiCharacterPrompts
UnetLoaderGGUF CLIPVisionLoader CLIPVisionEncode CLIPTextEncodeHunyuanDiT
""".split())
PROMPT_FIELDS={"text","text_g","text_l","prompt","user_prompt","clip_l","t5xxl","tags","scene_text","string"}
MODEL_FIELDS={"unet_name","ckpt_name","model_name","clip_name","qwen35_model"}
NEGATIVE={"negative","negative_prompt","negative_conditioning","negative_cond"}
TEMPLATES={"illustration":"{{prompt}}, cohesive colors, natural light and shadow, detailed illustration",
           "cinema":"{{prompt}}, cinematic framing, soft directional light, layered foreground and background"}


def fingerprint(raw):
    return hashlib.sha256(raw).hexdigest()


def decode(raw):
    if not 0<len(raw)<=MAX_BYTES:
        raise ValueError("工作流文件须在 5 MB 以内")
    try:
        data=json.loads(raw.decode("utf-8-sig"),parse_constant=reject_constant)
    except (ValueError,UnicodeError,RecursionError):
        raise ValueError("请提供有效的 ComfyUI JSON 文件") from None
    if not isinstance(data,dict) or not data:
        raise ValueError("工作流不是 JSON 对象")
    return data


def reject_constant(value):
    raise ValueError("数值无效")


def listing(client,root):
    choices={}
    problem=""
    try:
        reply=client.get("/userdata",params={"dir":"workflows","recurse":"true","full_info":"true"})
        if reply.status_code!=404:
            reply.raise_for_status()
            for entry in reply.json():
                name=entry.get("path") if isinstance(entry,dict) else entry
                if not isinstance(name,str):
                    continue
                name=name.replace("\\","/")
                if (not name.lower().endswith(".json") or ":" in name
                    or any(not part or part.startswith(".") for part in name.split("/"))):
                    continue
                choices["comfy-"+fingerprint(name.encode())]=name
    except (httpx.HTTPError,ValueError,TypeError):
        problem="未能读取 ComfyUI 已保存的工作流，请检查连接或直接导入 JSON。"
    for path in root.glob("*.json"):
        if path.is_file() and not path.is_symlink():
            choices["user-"+fingerprint(path.name.encode())]=path.name
    return choices,problem


def raw_content(client,root,key):
    choices,_=listing(client,root)
    if not isinstance(key,str) or key not in choices:
        raise ValueError("找不到工作流，请刷新列表。")
    name=choices[key]
    if key.startswith("user-"):
        return (root/name).read_bytes()
    reply=client.get("/userdata/"+quote("workflows/"+name,safe=""))
    reply.raise_for_status()
    return reply.content


def store_flow(root,name,content):
    if not isinstance(name,str) or not re.fullmatch(r'[^<>:"/\\|?*\x00-\x1f]{1,118}\.json',name,re.I):
        raise ValueError("请选择文件名简短的 JSON 工作流")
    if not isinstance(content,str):
        raise ValueError("需要 JSON 文本")
    raw=content.encode("utf-8")
    document=decode(raw)
    graph=document.get("prompt",document)
    if not (isinstance(document.get("nodes"),list) or isinstance(graph,dict) and graph and
            all(isinstance(node,dict) and isinstance(node.get("class_type"),str) for node in graph.values())):
        raise ValueError("未识别到 ComfyUI 画布或 API 工作流")
    root.mkdir(parents=True,exist_ok=True)
    filename=Path(name).stem.strip(". ")[:92]+"-"+fingerprint(raw)[:10]+".json"
    path=root/filename
    if not path.exists():
        path.write_bytes(raw)
    return {"id":"user-"+fingerprint(filename.encode())}


def validate_graph(graph,info):
    outputs=[]
    for key,node in graph.items():
        kind=node["class_type"]
        spec=info.get(kind,{})
        if not spec:
            raise ValueError("当前 ComfyUI 缺少节点："+kind)
        if kind not in BASIC or spec.get("api_node") or (spec.get("output_node") and kind not in ("SaveImage","PreviewImage","CreateBoundingBoxes","Krea2AnimeCapgen","RSMultiCharacterSampler")):
            raise ValueError("此节点尚不支持在画笺直接运行："+kind+"。请用原 ComfyUI 打开。")
        inputs=node["inputs"]
        if kind in ("SaveImage","PreviewImage"):
            outputs.append(key)
        for field,value in inputs.items():
            if isinstance(value,float) and not math.isfinite(value):
                raise ValueError("存在无效数值")
            if isinstance(value,str) and (len(value)>40000 or re.search(r"(?i)(?:sk-|hf_)[a-z0-9_-]{14,}",value)):
                raise ValueError("请移除工作流中的凭据或过长文本。")
            if field in MODEL_FIELDS|{"lora_name","vae_name","image","clip_name1","clip_name2","clip_name3","clip_name4","control_net_name"} and isinstance(value,str):
                path=value.replace("\\","/")
                if path.startswith("/") or ":" in path or ".." in path.split("/"):
                    raise ValueError("模型和图片需使用 ComfyUI 中的相对名称。")
        if kind.startswith("Empty"):
            if inputs.get("batch_size",1)!=1:
                raise ValueError("工作台一次只显示一张，请把工作流 batch_size 设为 1。")
            width,height=inputs.get("width"),inputs.get("height")
            if type(width) is int and type(height) is int and (width<=0 or height<=0 or width*height>8388608):
                raise ValueError("工作流初始画幅无效或过大，请在 ComfyUI 调整后再保存。")
    if not outputs:
        raise ValueError("需要 SaveImage 或 PreviewImage 输出节点")
    saves=[key for key in outputs if graph[key]["class_type"]=="SaveImage"]
    final=(saves or outputs)[-1]
    run="ArtDesk/Local/"+uuid4().hex
    for index,key in enumerate(outputs):
        node=graph[key]
        if node["class_type"]=="PreviewImage" and key!=final:
            continue
        node["class_type"]="SaveImage"
        node["inputs"]["filename_prefix"]=run+("/final" if key==final else "/stage"+str(index))
    return final


def fields(graph):
    roles={}
    for node in graph.values():
        for name,value in node["inputs"].items():
            if name in NEGATIVE|{"positive","positive_prompt"} and isinstance(value,list) and value:
                roles.setdefault(str(value[0]),set()).add("negative" if name in NEGATIVE else "positive")
    for iteration in range(len(graph)):
        changed=False
        for key,node in graph.items():
            if not roles.get(key) or node["class_type"] in ("ConditioningZeroOut","KSampler","KSamplerAdvanced"):
                continue
            for name,value in node["inputs"].items():
                if isinstance(value,list) and value and name not in {"clip","model","vae","images"}:
                    upstream=roles.setdefault(str(value[0]),set())
                    if not roles[key].issubset(upstream):
                        upstream.update(roles[key])
                        changed=True
        if not changed:
            break
    blocks=[]
    for key,node in graph.items():
        for name,value in node["inputs"].items():
            if not isinstance(value,str) or (name not in PROMPT_FIELDS and not re.fullmatch(r"character\d+(_text|_uc)?",name)):
                continue
            negative=name.endswith("_uc") or roles.get(key)=={"negative"}
            blocks.append({"id":key+"."+name,"type":node["class_type"],"value":value,
                           "role":"反向" if negative else "正向" if roles.get(key)=={"positive"} else "文本"})
    return sorted(blocks,key=lambda row:row["role"]=="反向")


SEED_NODES={"KSampler","KSamplerAdvanced","AnimaFlowCorrectiveSampler","RandomNoise"}


def seed_nodes(graph):
    found=[]
    for key in sorted(graph,key=lambda item:(0,int(item),item) if item.isdigit() else (1,0,item)):
        node=graph[key]
        if node.get("class_type") not in SEED_NODES:
            continue
        for field in ("seed","noise_seed"):
            val=node["inputs"].get(field)
            if type(val) is int:
                found.append((key,field,val))
    return found


def image_slots(graph):
    def sort_key(item):
        return (0, int(item), item) if item.isdigit() else (1, 0, item)
    downstream={}
    for node in graph.values():
        kind=node.get("class_type","")
        for value in (node.get("inputs") or {}).values():
            if isinstance(value,list) and len(value)>=2 and value[1]==0:
                source=str(value[0])
                items=downstream.setdefault(source,[])
                if kind and kind not in items:
                    items.append(kind)
    slots=[]
    for key in sorted(graph,key=sort_key):
        node=graph[key]
        if node.get("class_type")!="LoadImage":
            continue
        current=node.get("inputs",{}).get("image")
        current_text=current if isinstance(current,str) else ""
        targets=downstream.get(key,[])
        label=f"#{key} → {' / '.join(targets[:2])}" if targets else f"#{key} LoadImage"
        if current_text:
            label+=f"（{current_text}）"
        slots.append({"id":key,"current":current_text,"targets":targets,"label":label})
    return slots


SIZE_NODES=("RSMultiCharacterSampler",)


def _sort_key(item):
    return (0, int(item), item) if item.isdigit() else (1, 0, item)


def size_targets(graph):
    found=[]
    for key in sorted(graph,key=_sort_key):
        node=graph[key]
        kind=node.get("class_type","")
        is_empty=kind.startswith("Empty") and kind.endswith("LatentImage")
        if not is_empty and kind not in SIZE_NODES:
            continue
        inputs=node.get("inputs") or {}
        width,height=inputs.get("width"),inputs.get("height")
        if type(width) is int and type(height) is int and 64<=width<=4096 and 64<=height<=4096:
            found.append({"kind":"direct","node":key,"w_field":"width","h_field":"height","size":[width,height]})
            continue
        if is_empty and isinstance(width,list) and isinstance(height,list) and width and height:
            w_id,h_id=str(width[0]),str(height[0])
            if w_id!=h_id and w_id in graph and h_id in graph:
                wn,hn=graph[w_id],graph[h_id]
                if wn.get("class_type")=="PrimitiveInt" and hn.get("class_type")=="PrimitiveInt":
                    wv,hv=wn.get("inputs",{}).get("value"),hn.get("inputs",{}).get("value")
                    if type(wv) is int and type(hv) is int and 64<=wv<=4096 and 64<=hv<=4096:
                        found.append({"kind":"primitive","node":key,"w_node":w_id,"h_node":h_id,"size":[wv,hv]})
    if found:
        return found
    encode_sources=set()
    for node in graph.values():
        if node.get("class_type") in ("VAEEncode","VAEEncodeTiled"):
            px=(node.get("inputs") or {}).get("pixels")
            if isinstance(px,list) and px:
                encode_sources.add(str(px[0]))
    for key in sorted(encode_sources,key=_sort_key):
        node=graph.get(key)
        if not node or node.get("class_type")!="ImageScale":
            continue
        inputs=node.get("inputs") or {}
        width,height=inputs.get("width"),inputs.get("height")
        if type(width) is int and type(height) is int and 64<=width<=4096 and 64<=height<=4096:
            found.append({"kind":"direct","node":key,"w_field":"width","h_field":"height","size":[width,height]})
            continue
        if isinstance(width,list) and isinstance(height,list) and width and height:
            w_id,h_id=str(width[0]),str(height[0])
            if w_id!=h_id and w_id in graph and h_id in graph:
                wn,hn=graph[w_id],graph[h_id]
                if wn.get("class_type")=="PrimitiveInt" and hn.get("class_type")=="PrimitiveInt":
                    wv,hv=wn.get("inputs",{}).get("value"),hn.get("inputs",{}).get("value")
                    if type(wv) is int and type(hv) is int and 64<=wv<=4096 and 64<=hv<=4096:
                        found.append({"kind":"primitive","node":key,"w_node":w_id,"h_node":h_id,"size":[wv,hv]})
    return found


def denoise_targets(graph):
    found=[]
    for key in sorted(graph,key=_sort_key):
        node=graph[key]
        kind=node.get("class_type","")
        if kind not in ("KSampler","AnimaFlowCorrectiveSampler"):
            continue
        inputs=node.get("inputs") or {}
        value=inputs.get("denoise")
        if isinstance(value,bool) or type(value) not in (int,float) or not math.isfinite(float(value)):
            continue
        is_img2img=False
        latent_ref=inputs.get("latent_image")
        if isinstance(latent_ref,list) and latent_ref:
            upstream=graph.get(str(latent_ref[0]))
            if upstream and upstream.get("class_type") in ("VAEEncode","VAEEncodeTiled"):
                is_img2img=True
        found.append({"id":f"{key}.denoise","node":key,"type":kind,"value":round(float(value),2),"img2img":is_img2img})
    return sorted(found,key=lambda row:(not row["img2img"],_sort_key(row["node"])))


def default_img_slot(graph,slots):
    encode_inputs=set()
    for node in graph.values():
        if node.get("class_type") in ("VAEEncode","VAEEncodeTiled"):
            px=(node.get("inputs") or {}).get("pixels")
            if isinstance(px,list) and px:
                encode_inputs.add(str(px[0]))
    direct_load=set()
    for source_id in encode_inputs:
        node=graph.get(source_id)
        if not node:
            continue
        if node.get("class_type")=="LoadImage":
            direct_load.add(source_id)
        elif node.get("class_type")=="ImageScale":
            img_ref=(node.get("inputs") or {}).get("image")
            if isinstance(img_ref,list) and img_ref:
                src=str(img_ref[0])
                if graph.get(src,{}).get("class_type")=="LoadImage":
                    direct_load.add(src)
    for slot in slots:
        if slot["id"] in direct_load:
            return slot["id"]
    return ""


def canvas_reason(graph,targets):
    if targets:
        return ""
    for node in graph.values():
        kind=node.get("class_type","")
        if not (kind.startswith("Empty") and kind.endswith("LatentImage")):
            continue
        inputs=node.get("inputs") or {}
        for field in ("width","height"):
            link=inputs.get(field)
            if isinstance(link,list) and link and str(link[0]) in graph:
                if graph[str(link[0])].get("class_type")=="GetImageSize":
                    return "本工作流画幅随输入图片尺寸自动决定（GetImageSize），无需单独调整"
    return "当前工作流不含可调画幅节点（将沿用原工作流参数）"


def canvas_size(graph):
    targets=size_targets(graph)
    return targets[0]["size"][:] if targets else None


def compile_flow(document,info,data,*,jobs_dir=None):
    graph=graph_convert.convert(document,info)
    final=validate_graph(graph,info)
    blocks=fields(graph)
    slots=image_slots(graph)
    targets=size_targets(graph)
    d_targets=denoise_targets(graph)
    default_img=default_img_slot(graph,slots)
    size=targets[0]["size"][:] if targets else None
    reason=canvas_reason(graph,targets)
    if data.get("canvas_size") is not None:
        req=data["canvas_size"]
        if (not isinstance(req,(list,tuple)) or len(req)!=2
                or any(type(v) is not int or not 384<=v<=2048 or v%16!=0 for v in req)
                or req[0]*req[1]>3_145_728):
            raise ValueError("画幅需为 384–2048 之间 16 的倍数，且总像素不超过 3,145,728")
        if not targets:
            raise ValueError(reason or "当前工作流没有可调画幅的空潜空间节点")
        for target in targets:
            if target["kind"]=="direct":
                graph[target["node"]]["inputs"][target["w_field"]]=req[0]
                graph[target["node"]]["inputs"][target["h_field"]]=req[1]
            else:
                graph[target["w_node"]]["inputs"]["value"]=req[0]
                graph[target["h_node"]]["inputs"]["value"]=req[1]
        size=[req[0],req[1]]
    seeds=seed_nodes(graph)
    seed_mode=data.get("seed_mode","keep")
    if seed_mode not in ("keep","random","fixed"):
        raise ValueError("无效的种子策略")
    chosen_seed=None
    if seeds and seed_mode!="keep":
        if seed_mode=="random":
            chosen_seed=secrets.randbelow(2147483646)
        else:
            raw_seed=data.get("seed")
            if type(raw_seed) is not int or not 0<=raw_seed<=2147483646:
                raise ValueError("种子需为 0 至 2147483646 之间的整数")
            chosen_seed=raw_seed
        for index,(node_id,field,_) in enumerate(seeds):
            graph[node_id]["inputs"][field]=chosen_seed+index
    values=data.get("values",{})
    if not isinstance(values,dict) or not set(values).issubset(block["id"] for block in blocks):
        raise ValueError("提示词字段已更改，请重新选择工作流")
    custom=data.get("template","")
    target=data.get("target","")
    if custom:
        if not isinstance(custom,str) or len(custom)>6000 or "{{prompt}}" not in custom:
            raise ValueError("模板中要包含 {{prompt}}，用它标记手填提示词的位置。")
        if target not in {row["id"] for row in blocks}:
            raise ValueError("请选择套用模板的文本框")
    for row in blocks:
        value=values.get(row["id"],row["value"])
        if not isinstance(value,str) or len(value)>24000:
            raise ValueError("请检查手填提示词长度")
        if custom and row["id"]==target:
            value=custom.replace("{{prompt}}",value)
        key,field=row["id"].split(".",1)
        graph[key]["inputs"][field]=value
        row["value"]=value
    denoise_override=None
    if data.get("denoise") is not None:
        val=data["denoise"]
        if isinstance(val,bool):
            raise ValueError("重绘幅度需在 0.05 至 1.00 之间")
        try:
            num=float(val)
        except (TypeError,ValueError):
            raise ValueError("重绘幅度需在 0.05 至 1.00 之间") from None
        if not math.isfinite(num) or not 0.05<=num<=1.0:
            raise ValueError("重绘幅度需在 0.05 至 1.00 之间")
        if not d_targets:
            raise ValueError("当前工作流没有可调节重绘幅度的采样器节点")
        denoise_override=round(num,2)
        target_id=d_targets[0]["node"]
        graph[target_id]["inputs"]["denoise"]=denoise_override
        d_targets[0]["value"]=denoise_override
    pose_control=None
    pose_slot=data.get("pose_slot") or ""
    img_slot=data.get("img_slot") or ""
    if pose_slot and img_slot and pose_slot==img_slot:
        raise ValueError("图生图底图与 3D 骨架不能绑定同一个 LoadImage 节点")
    if pose_slot:
        if not isinstance(pose_slot,str) or pose_slot not in {slot["id"] for slot in slots}:
            raise ValueError("所选图片节点不存在或不是 LoadImage，请重新选择工作流")
        raw_pose=data.get("pose")
        if not isinstance(raw_pose,dict):
            raise ValueError("请先在 3D 骨架面板设置有效姿势")
        projected=skeleton.project_pose(raw_pose)
        requested_size=data.get("pose_size")
        if (isinstance(requested_size,(list,tuple)) and len(requested_size)==2
                and all(type(v) is int and 256<=v<=2048 for v in requested_size)):
            width,height=int(requested_size[0]),int(requested_size[1])
        elif size and all(256<=v<=2048 for v in size):
            width,height=int(size[0]),int(size[1])
        else:
            width,height=(1152,896) if projected["people"]>1 else (768,1024)
        content=skeleton.png(projected["points"],width,height)
        name="artdesk_pose_"+hashlib.sha256(content).hexdigest()[:24]+".png"
        graph[pose_slot]["inputs"]["image"]=name
        pose_control={"image":name,"points":projected["points"],"preset":projected["preset"],
                      "slot":pose_slot,"adapter":"personal_slot","size":[width,height]}
    img2img_control=None
    extra_files={}
    if img_slot:
        if not isinstance(img_slot,str) or img_slot not in {slot["id"] for slot in slots}:
            raise ValueError("所选底图节点不存在或不是 LoadImage，请重新选择工作流")
        init_name,init_bytes,init_size=img2img.prepare_image(data.get("img2img"),jobs_dir)
        graph[img_slot]["inputs"]["image"]=init_name
        img2img_control={"image":init_name,"slot":img_slot,"input_size":list(init_size)}
        if denoise_override is not None:
            img2img_control["denoise"]=denoise_override
        extra_files[init_name]=init_bytes
    issues=catalog.check_graph(graph,info)
    if pose_control:
        expected=f"节点未识别：LoadImage.image · {pose_control['image']}"
        issues=[message for message in issues if message!=expected]
    if img2img_control:
        expected=f"节点未识别：LoadImage.image · {img2img_control['image']}"
        issues=[message for message in issues if message!=expected]
    if issues and data.get("submit"):
        raise ValueError("；".join(issues[:3]))
    models=[value for node in graph.values() for key,value in node["inputs"].items()
            if key in MODEL_FIELDS and isinstance(value,str)]
    return {"graph":graph,"blocks":blocks,"final":final,"issues":issues,
            "seeds":[{"id":f"{nid}.{field}","value":graph[nid]["inputs"][field]} for nid,field,_ in seeds],
            "seed":chosen_seed,"models":list(dict.fromkeys(models)),"nodes":len(graph),
            "image_slots":slots,"canvas_size":size,"canvas_reason":reason,"pose_control":pose_control,
            "denoise_targets":d_targets,"default_img_slot":default_img,
            "img2img_control":img2img_control,"_files":extra_files}


def _guess_asset_kind(node_type, filename):
    mapped=catalog.NODE_TO_KIND.get(node_type)
    if mapped:
        return mapped
    low=filename.lower()
    if "vae" in low:
        return "vae"
    if any(tok in low for tok in ("qwen","t5xxl","umt5","clip_l","clip_g","text_encoder")):
        return "text_encoders"
    if "controlnet" in low or "openpose" in low:
        return "controlnet"
    if "lllite" in low or "model_patch" in low:
        return "model_patches"
    if any(tok in low for tok in ("esrgan","animesharp","upscale","ultrasharp")):
        return "upscale_models"
    if "lora" in low:
        return "loras"
    if "clip_vision" in low or "sigclip" in low:
        return "clip_vision"
    return "diffusion_models"


def diagnose_document(document, info=None, disk_files=None):
    """Non-aborting static scan for BOTH ComfyUI UI canvas JSON and API prompt JSON."""
    info_dict=info if isinstance(info,dict) else None
    disk_pairs=set()
    disk_lora_names=set()
    if disk_files:
        for row in disk_files:
            k=row.get("kind","")
            fn=catalog.logical(row.get("file","")).split("/")[-1].lower()
            if k and fn:
                disk_pairs.add((k,fn))
                if k=="loras":
                    disk_lora_names.add(fn)
    missing=[]
    seen=set()
    models=[]
    blocks=[]
    node_count=0
    if isinstance(document,dict) and isinstance(document.get("nodes"),list):
        skip_types={"Reroute","PrimitiveNode","Note","MarkdownNote"}
        for raw_node in document["nodes"]:
            if not isinstance(raw_node,dict):
                continue
            mode=raw_node.get("mode",0)
            if mode not in (0,None):
                continue
            node_type=raw_node.get("type","")
            if not isinstance(node_type,str) or not node_type or node_type in skip_types:
                continue
            node_count+=1
            node_id=str(raw_node.get("id",""))
            if node_type.startswith("workflow>") or "subgraph" in node_type.lower():
                continue
            node_missing=False
            if info_dict is not None and node_type not in info_dict:
                node_missing=True
                key_id=("node","custom_nodes",node_type.lower())
                if key_id not in seen:
                    seen.add(key_id)
                    missing.append({
                        "item_type":"node","search_kind":"custom_nodes",
                        "node_type":node_type,"field":"","exact_name":node_type,
                        "query":node_type,"repo":catalog.KNOWN_NODE_REPOS.get(node_type,""),
                        "label":f"缺少节点：{node_type}",
                    })
            widgets=raw_node.get("widgets_values")
            if isinstance(widgets,list):
                if node_type in ("CLIPTextEncode","CLIPTextEncodeSDXL","CLIPTextEncodeFlux","PrimitiveStringMultiline") and widgets and isinstance(widgets[0],str):
                    blocks.append({"id":f"{node_id}.text","type":node_type,"value":widgets[0],"role":"文本"})
                for val in widgets:
                    if not isinstance(val,str):
                        continue
                    norm_val=catalog.logical(val)
                    basename=norm_val.split("/")[-1]
                    if not re.search(r"\.(?:safetensors|gguf|ckpt|pt|pth|bin)$",basename,re.I):
                        continue
                    if basename=="CHARACTER_LORA.safetensors":
                        continue
                    if basename not in models:
                        models.append(basename)
                    asset_kind=_guess_asset_kind(node_type,basename)
                    is_miss=False
                    if info_dict is not None and not node_missing:
                        spec=(info_dict.get(node_type) or {}).get("input",{})
                        all_fields={**(spec.get("required") or {}),**(spec.get("optional") or {})}
                        matched_opt=False
                        any_combo=False
                        for fspec in all_fields.values():
                            choices=catalog.options(fspec)
                            if choices is None:
                                continue
                            any_combo=True
                            if val in choices or any(catalog.logical(c).split("/")[-1].lower()==basename.lower() for c in choices):
                                matched_opt=True
                                break
                        if any_combo and not matched_opt:
                            is_miss=True
                        elif not any_combo and disk_files is not None:
                            is_miss=(asset_kind,basename.lower()) not in disk_pairs and not (asset_kind=="loras" and basename.lower() in disk_lora_names)
                    elif disk_files is not None:
                        is_miss=(asset_kind,basename.lower()) not in disk_pairs and not (asset_kind=="loras" and basename.lower() in disk_lora_names)
                    if is_miss:
                        key_id=("model",asset_kind,basename.lower())
                        if key_id not in seen:
                            seen.add(key_id)
                            ref=catalog.reference(basename)
                            missing.append({
                                "item_type":"model","search_kind":asset_kind,
                                "node_type":node_type,"field":"",
                                "exact_name":basename,"query":basename,
                                "repo":ref.get("path",""),"site":ref.get("site",""),
                                "label":f"缺少权重：{basename}（{asset_kind}）",
                            })
    else:
        raw_graph=document.get("prompt",document) if isinstance(document,dict) else {}
        if isinstance(raw_graph,dict):
            api_graph={str(k):v for k,v in raw_graph.items() if isinstance(v,dict) and isinstance(v.get("class_type"),str)}
            node_count=len(api_graph)
            missing=catalog.structured_missing(api_graph,info_dict,disk_files)
            models=list(dict.fromkeys(
                val for node in api_graph.values() for k,val in (node.get("inputs") or {}).items()
                if k in MODEL_FIELDS and isinstance(val,str)
            ))
            try:
                blocks=fields(api_graph)
            except (KeyError,TypeError,AttributeError):
                blocks=[]
    issues=[item["label"] for item in missing]
    return {
        "blocks":blocks,"final":"","issues":issues,"missing_items":missing,
        "seeds":[],"seed":None,"models":models,"nodes":node_count,
        "image_slots":[],"canvas_size":None,
        "canvas_reason":"请先连接 ComfyUI 并补齐缺失节点后，再调整完整画幅与槽位",
        "denoise_targets":[],"default_img_slot":"",
    }


_BUILTIN_FLOW_SOURCES={
    "artdesk_anima29b_img2img":{"repo":"circlestone-labs/Anima","page_url":"https://huggingface.co/circlestone-labs/Anima","mirror_page_url":"https://hf-mirror.com/circlestone-labs/Anima"},
    "anima29_img2img":{"repo":"circlestone-labs/Anima","page_url":"https://huggingface.co/circlestone-labs/Anima","mirror_page_url":"https://hf-mirror.com/circlestone-labs/Anima"},
    "artdesk_animaflow_img2img":{"repo":"KeithZ117/Comfyui-anima-sampler","page_url":"https://github.com/KeithZ117/Comfyui-anima-sampler","mirror_page_url":""},
    "anima_flow_img2img":{"repo":"KeithZ117/Comfyui-anima-sampler","page_url":"https://github.com/KeithZ117/Comfyui-anima-sampler","mirror_page_url":""},
    "artdesk_animaginexl_img2img":{"repo":"cagliostrolab/animagine-xl-4.0","page_url":"https://huggingface.co/cagliostrolab/animagine-xl-4.0","mirror_page_url":"https://hf-mirror.com/cagliostrolab/animagine-xl-4.0"},
    "animagine_xl_img2img":{"repo":"cagliostrolab/animagine-xl-4.0","page_url":"https://huggingface.co/cagliostrolab/animagine-xl-4.0","mirror_page_url":"https://hf-mirror.com/cagliostrolab/animagine-xl-4.0"},
}


def lookup_source(flow_id, flow_label="", sources_meta_path=None):
    if sources_meta_path:
        meta_file=Path(sources_meta_path)
        if meta_file.is_file():
            try:
                loaded=json.loads(meta_file.read_text(encoding="utf-8"))
                if isinstance(loaded,dict) and isinstance(loaded.get(flow_id),dict):
                    entry=loaded[flow_id]
                    if entry.get("page_url"):
                        return {"repo":str(entry.get("repo") or ""),"page_url":str(entry["page_url"]),"mirror_page_url":str(entry.get("mirror_page_url") or "")}
            except (OSError,ValueError):
                pass
    stem=Path(str(flow_label or "")).stem.lower()
    stem=re.sub(r"-[0-9a-f]{10}$","",stem)
    if stem in _BUILTIN_FLOW_SOURCES:
        return dict(_BUILTIN_FLOW_SOURCES[stem])
    return None


def request(action,data,url,root,jobs_dir=None,directory="",sources_meta=None):
    if action=="import_flow":
        return store_flow(root,data.get("name"),data.get("content"))
    disk_files=None
    if action=="inspect_flow" and directory:
        try:
            _,disk_files,_=catalog.scan(directory)
        except (OSError,ValueError):
            disk_files=None
    timeout=6 if action=="inspect_flow" else 20
    with httpx.Client(base_url=runtime.local_url(url),trust_env=False,timeout=timeout) as client:
        if action=="list_flows":
            choices,problem=listing(client,root)
            return {"choices":[{"id":key,"label":label} for key,label in sorted(
                choices.items(),key=lambda entry:entry[1].casefold())],"problem":problem,"templates":TEMPLATES}
        choices_now,_=listing(client,root)
        flow_label=choices_now.get(data.get("id"),"")
        source_credit=lookup_source(data.get("id"),flow_label,sources_meta) if action=="inspect_flow" else None
        raw=raw_content(client,root,data.get("id"))
        fingerprint_now=fingerprint(raw)
        if action!="inspect_flow" and fingerprint_now!=data.get("revision"):
            raise ValueError("源工作流已更新，请重新加载以免错改节点。")
        doc=decode(raw)
        try:
            reply=client.get("/object_info")
            reply.raise_for_status()
            live_info=reply.json()
        except (httpx.HTTPError,ValueError):
            if action=="inspect_flow":
                diag=diagnose_document(doc,None,disk_files)
                if not diag["issues"]:
                    diag["issues"]=["未连接 ComfyUI，暂无法核验节点完整性；仍可查看部分文本与本地权重。"]
                return {**diag,"partial":True,"comfy_offline":True,"source_credit":source_credit,"revision":fingerprint_now}
            raise
        try:
            item=compile_flow(doc,live_info,dict(data,submit=action=="run_flow"),jobs_dir=jobs_dir)
        except ValueError as err:
            if action=="inspect_flow" and ("缺少节点" in str(err) or "规格信息" in str(err)):
                diag=diagnose_document(doc,live_info,disk_files)
                if not diag["issues"]:
                    diag["issues"]=[str(err)]
                return {**diag,"partial":True,"comfy_offline":False,"source_credit":source_credit,"revision":fingerprint_now}
            raise
    graph=item.pop("graph")
    extra_files=item.pop("_files",None) or {}
    if action=="inspect_flow":
        item.pop("pose_control",None)
        item.pop("img2img_control",None)
        missing_items=catalog.structured_missing(graph,live_info,disk_files)
        return {**item,"missing_items":missing_items,"partial":False,"comfy_offline":False,"source_credit":source_credit,"revision":fingerprint_now}
    if action=="export_flow":
        bundle_files=dict(extra_files)
        if item.get("pose_control"):
            bundle_files.update(skeleton.controls(item["pose_control"],*item["pose_control"]["size"]))
        if bundle_files:
            bundle=img2img.package_bundle(graph,bundle_files)
            return {"graph":graph,"pose_bundle":bundle}
        return {"graph":graph}
    recipe={"writer":"manual","route":"user-workflow","revision":fingerprint_now,
            "custom_template":bool(data.get("template")),"output_id":item["final"]}
    if item["seed"] is not None:
        recipe["seed"]=item["seed"]
    if item.get("pose_control"):
        recipe["skeleton"]=item["pose_control"]
        recipe["size"]=item["pose_control"]["size"]
    if item.get("img2img_control"):
        recipe["img2img"]=item["img2img_control"]
    elif item["denoise_targets"] and data.get("denoise") is not None:
        recipe["denoise"]=item["denoise_targets"][0]["value"]
    if item.get("canvas_size") and "size" not in recipe:
        recipe["size"]=item["canvas_size"]
    packet={"graph":graph,"draft":{},"prompts":{block["id"]:block["value"] for block in item["blocks"]},
            "recipe":recipe}
    if extra_files:
        packet["_files"]=extra_files
    return packet
