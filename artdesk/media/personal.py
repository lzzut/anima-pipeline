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

from . import catalog, graph_convert, runtime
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


def size_targets(graph):
    found=[]
    for key in sorted(graph,key=lambda item:(0,int(item),item) if item.isdigit() else (1,0,item)):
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
    return found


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


def compile_flow(document,info,data):
    graph=graph_convert.convert(document,info)
    final=validate_graph(graph,info)
    blocks=fields(graph)
    slots=image_slots(graph)
    targets=size_targets(graph)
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
    pose_control=None
    pose_slot=data.get("pose_slot") or ""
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
    issues=catalog.check_graph(graph,info)
    if pose_control:
        expected=f"节点未识别：LoadImage.image · {pose_control['image']}"
        issues=[message for message in issues if message!=expected]
    if issues and data.get("submit"):
        raise ValueError("；".join(issues[:3]))
    models=[value for node in graph.values() for key,value in node["inputs"].items()
            if key in MODEL_FIELDS and isinstance(value,str)]
    return {"graph":graph,"blocks":blocks,"final":final,"issues":issues,
            "seeds":[{"id":f"{nid}.{field}","value":graph[nid]["inputs"][field]} for nid,field,_ in seeds],
            "seed":chosen_seed,"models":list(dict.fromkeys(models)),"nodes":len(graph),
            "image_slots":slots,"canvas_size":size,"canvas_reason":reason,"pose_control":pose_control}


def request(action,data,url,root):
    if action=="import_flow":
        return store_flow(root,data.get("name"),data.get("content"))
    with httpx.Client(base_url=runtime.local_url(url),trust_env=False,timeout=20) as client:
        if action=="list_flows":
            choices,problem=listing(client,root)
            return {"choices":[{"id":key,"label":label} for key,label in sorted(
                choices.items(),key=lambda entry:entry[1].casefold())],"problem":problem,"templates":TEMPLATES}
        raw=raw_content(client,root,data.get("id"))
        fingerprint_now=fingerprint(raw)
        if action!="inspect_flow" and fingerprint_now!=data.get("revision"):
            raise ValueError("源工作流已更新，请重新加载以免错改节点。")
        reply=client.get("/object_info")
        reply.raise_for_status()
        item=compile_flow(decode(raw),reply.json(),dict(data,submit=action=="run_flow"))
    graph=item.pop("graph")
    if action=="inspect_flow":
        item.pop("pose_control",None)
        return {**item,"revision":fingerprint_now}
    if action=="export_flow":
        if item.get("pose_control"):
            bundle=skeleton.package({"graph":graph,"recipe":{"skeleton":item["pose_control"],"size":item["pose_control"]["size"]}})
            return {"graph":graph,"pose_bundle":bundle}
        return {"graph":graph}
    recipe={"writer":"manual","route":"user-workflow","revision":fingerprint_now,
            "custom_template":bool(data.get("template")),"output_id":item["final"]}
    if item["seed"] is not None:
        recipe["seed"]=item["seed"]
    if item.get("pose_control"):
        recipe["skeleton"]=item["pose_control"]
        recipe["size"]=item["pose_control"]["size"]
    if item.get("canvas_size") and "size" not in recipe:
        recipe["size"]=item["canvas_size"]
    return {"graph":graph,"draft":{},"prompts":{block["id"]:block["value"] for block in item["blocks"]},
            "recipe":recipe}
