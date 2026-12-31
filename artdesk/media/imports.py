"""Stream a local browser drop to an explicitly selected ComfyUI model folder."""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import tempfile
import threading

from . import catalog
from .classify import classify
from ..core import required_actors
from ..pose import skeleton

FOLDERS = {
    "character":"loras/characters", "style":"loras/styles", "lora":"loras",
    "pose":"loras/ArtDeskPose", "diffusion_models":"diffusion_models", "vae":"vae",
    "text_encoders":"text_encoders", "checkpoints":"checkpoints", "controlnet":"controlnet",
    "model_patches":"model_patches", "clip_vision":"clip_vision"
}
POSE_HASH = "2063c9bff0563d256cadf4bd02c185a2622aa2746ca60e1fc2daa40457d9c732"
MAX_SIZE = 64 * 1024**3
MAX_HEADER = 32 * 1024**2
_IO = threading.Lock()
_SIZE = {"BOOL":1,"I8":1,"U8":1,"F8_E4M3":1,"F8_E5M2":1,"F8_E8M0":1,
         "BF16":2,"F16":2,"I16":2,"U16":2,"F32":4,"I32":4,"U32":4,"F64":8,"I64":8,"U64":8}


def validate_name(name):
    if (not isinstance(name,str) or len(name)>210 or not name or name[0] in ". "
            or re.search(r'[\\/:*?"<>|\x00-\x1f]',name) or name.endswith((" ","."))
            or re.fullmatch(r"(?i)CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]",name.split(".")[0].strip())):
        raise ValueError("请使用常规文件名，不要包含路径")
    if not name.lower().endswith((".safetensors",".gguf")):
        raise ValueError("仅支持 SafeTensors 和 GGUF 文件")
    return name


def read_header(stream, name, size):
    if not 16 <= size <= MAX_SIZE:
        raise ValueError("模型不完整或超过 64 GiB")
    start=stream.read(8)
    if len(start)!=8:
        raise ValueError("文件头不完整")
    if name.lower().endswith(".gguf"):
        if start[:4]!=b"GGUF" or int.from_bytes(start[4:],"little") not in (2,3):
            raise ValueError("不是有效的 GGUF v2/v3 文件")
        return start,None
    length=int.from_bytes(start,"little")
    if not 2<=length<=min(MAX_HEADER,size-9):
        raise ValueError("SafeTensors 文件头无效")
    block=stream.read(length)
    if len(block)!=length:
        raise ValueError("模型头部未传输完整")
    try:
        header=json.loads(block)
    except (ValueError,UnicodeError,RecursionError):
        raise ValueError("无法解析 SafeTensors 文件头") from None
    if not isinstance(header,dict) or not isinstance(header.get("__metadata__",{}),dict):
        raise ValueError("模型头结构不正确")
    spans=[]
    for key,info in header.items():
        if key=="__metadata__":
            continue
        if not isinstance(info,dict):
            raise ValueError("张量信息不完整")
        offsets,shape=info.get("data_offsets"),info.get("shape")
        unit=_SIZE.get(str(info.get("dtype")))
        if (not unit or not isinstance(shape,list) or len(shape)>12
                or not isinstance(offsets,list) or len(offsets)!=2
                or any(type(value)!=int or not 0<=value<=MAX_SIZE for value in offsets+shape)
                or offsets[1]-offsets[0]!=unit*math.prod(shape)):
            raise ValueError("不支持的权重格式或张量长度不符")
        spans.append(tuple(offsets))
    end=0
    for first,last in sorted(spans):
        if first!=end:
            raise ValueError("张量数据不连续")
        end=last
    if not spans or end!=size-8-length:
        raise ValueError("模型大小与文件头不符，请检查是否下载完成")
    return start+block,header


def suggest(name,header):
    if header is None:
        return "unknown","GGUF 只核对格式标记，请按模型卡选用途，并确认已安装加载节点"
    if name==Path(skeleton.WEIGHT).name:
        return "pose","MOSS 姿态控制，写入时核对指定版本指纹"
    if name in {card["file"] for card in required_actors.ALL}:
        return "character","匹配人物卡文件名，写入时核对版本"
    if name in {entry[1] for entry in catalog.assets.STYLE_PRESETS.values()}:
        return "style","匹配已知画风权重文件名"
    return classify(name,header)


def process(directory, name, size, requested, stream, preview=False):
    name=validate_name(name)
    root=catalog.model_root(directory)
    if not root:
        raise ValueError("请先填写本机 ComfyUI 安装目录")
    prefix,header=read_header(stream,name,size)
    kind,reason=suggest(name,header)
    if preview:
        return dict(kind=kind,reason=reason,directory=FOLDERS.get(kind,""))
    if requested not in FOLDERS:
        raise ValueError("请选择导入类别")
    if name.lower().endswith(".gguf") and requested not in ("diffusion_models","text_encoders"):
        raise ValueError("GGUF 请选择扩散模型或文本编码器")
    if kind=="pose" and requested!="pose":
        raise ValueError("姿态权重只能放在指定目录")
    folder=(root/FOLDERS[requested]).resolve()
    if not folder.is_relative_to(root):
        raise ValueError("目标需要位于配置的模型目录内")
    if not _IO.acquire(blocking=False):
        raise ValueError("正在导入其他文件，请稍后再试")
    temp=None
    try:
        if shutil.disk_usage(root).free<size+64*1024**2:
            raise ValueError("模型盘空间不足")
        folder.mkdir(parents=True,exist_ok=True)
        target=folder/name
        if target.exists():
            raise ValueError("同名文件已存在，未覆盖")
        digest=hashlib.sha256()
        with tempfile.NamedTemporaryFile(dir=folder,delete=False,suffix=".part") as handle:
            temp=Path(handle.name)
            handle.write(prefix)
            digest.update(prefix)
            remaining=size-len(prefix)
            while remaining:
                block=stream.read(min(2**20,remaining))
                if not block:
                    raise ValueError("导入中断，未安装残缺文件")
                handle.write(block)
                digest.update(block)
                remaining-=len(block)
        checksum=digest.hexdigest()
        if requested=="pose" and (checksum!=POSE_HASH or name!=Path(skeleton.WEIGHT).name):
            raise ValueError("姿态权重版本与工作台不符")
        match=next((card for card in required_actors.ALL if checksum==card["sha256"]),None)
        if match:
            if requested!="character":
                raise ValueError("已核实为人物权重，请选择人物 LoRA")
            for candidate in (root/"loras").rglob("*.safetensors"):
                if candidate.is_file() and candidate.stat().st_size==size and catalog.assets.matches_file(candidate,match):
                    raise ValueError("这份人物权重已经安装，未重复导入")
        if target.exists():
            raise ValueError("同名文件已存在，未覆盖")
        if os.name=="nt":
            temp.rename(target)
        else:
            os.link(temp,target)
        return dict(file=target.relative_to(root).as_posix(),kind=requested,known=bool(match))
    finally:
        try:
            if temp:
                temp.unlink(missing_ok=True)
        finally:
            _IO.release()
