"""Use the local ComfyUI tiled upscaler without a diffusion pass."""
import base64
import io
import re
from uuid import uuid4

import httpx
from PIL import Image, ImageOps

from . import catalog, runtime
from ..pose import skeleton


def native_scale(name):
    if re.search(r"(?i)(?:2x|x2)",name) and not re.search(r"(?i)(?:4x|x4)",name):
        return 2
    return 4


def models(url):
    with httpx.Client(base_url=runtime.local_url(url),trust_env=False,timeout=10) as client:
        reply=client.get("/object_info/UpscaleModelLoader")
        reply.raise_for_status()
        required=reply.json().get("UpscaleModelLoader",{}).get("input",{}).get("required",{})
    choices=catalog.options(required.get("model_name")) or []
    supported=[name for name in choices if re.search(r"(?i)(?:2x|x2|4x|x4)",name)]
    return sorted(supported,key=lambda name:(
        not any(k in name.lower() for k in ("anime_6b","animesharp","anime","illust","janai")),
        not any(k in name.lower() for k in ("ultrasharp","remacri","nomos")),
        "realesrgan" not in name.lower(),
        name.lower(),
    ))


def plan(model,source,ratio):
    base=native_scale(model)
    if base==2 and ratio==4:
        raise ValueError("所选 2 倍模型仅支持 2 倍输出；4 倍输出请选择 4x 模型")
    graph={
        "1":{"class_type":"LoadImage","inputs":{"image":source}},
        "2":{"class_type":"UpscaleModelLoader","inputs":{"model_name":model}},
        "3":{"class_type":"ImageUpscaleWithModel","inputs":{"upscale_model":["2",0],"image":["1",0]}}
    }
    if base==4 and ratio==2:
        graph["4"]={"class_type":"ImageScaleBy","inputs":{"image":["3",0],"upscale_method":"area","scale_by":.5}}
    graph["5"]={"class_type":"SaveImage","inputs":{"images":["4" if base==4 and ratio==2 else "3",0],
                "filename_prefix":"ArtDesk/Upscale/"+uuid4().hex+"/final"}}
    return graph


def render(job,update,data,url,folder):
    model,ratio=data.get("model"),data.get("ratio")
    if type(ratio)!=int or ratio not in (2,4) or model not in models(url):
        raise ValueError("请从本机的 2 倍或 4 倍超分模型中选择，输出倍率仅支持 2 或 4。")
    if native_scale(model)==2 and ratio==4:
        raise ValueError("所选 2 倍模型仅支持 2 倍输出；4 倍输出请选择 4x 模型")
    source=data.get("source","")
    if source:
        matched=re.fullmatch(r"/images/([0-9a-f]{32})/final\.png",source)
        if not matched:
            raise ValueError("请重新选择本机成图")
        raw=(folder/matched.group(1)/"images"/"final.png").read_bytes()
    else:
        value=data.get("image")
        if not isinstance(value,str) or len(value)>28_000_000:
            raise ValueError("输入文件请控制在 20 MB 内")
        raw=base64.b64decode(value,validate=True)
    try:
        with Image.open(io.BytesIO(raw)) as image:
            if image.format not in ("PNG","JPEG","WEBP") or image.width*image.height>3_145_728 or max(image.size)>4096:
                raise ValueError("仅支持 PNG、JPEG、WebP，输入不超过 3,145,728 像素、单边不超过 4096。")
            pixels=ImageOps.exif_transpose(image).convert("RGB")
            pixels.info.clear()
            buffer=io.BytesIO()
            pixels.save(buffer,format="PNG")
    except (OSError, Image.DecompressionBombError):
        raise ValueError("仅支持有效的 PNG、JPEG、WebP，输入不超过 3,145,728 像素、单边不超过 4096。") from None
    name="artdesk_scale_"+job+".png"
    packet={"graph":plan(model,name,ratio),"draft":{},"prompts":{},
            "recipe":{"route":"image-upscale","writer":"manual","scale":ratio,
                      "size":[pixels.width*ratio,pixels.height*ratio],"model":model}}
    with httpx.Client(trust_env=False,timeout=35) as client:
        update("检查队列、准备超分输入图")
        runtime.cli._ensure_idle(client,url)
        skeleton.upload(client,url,name,buffer.getvalue())
    return runtime.render(job,update,packet,url,folder)
