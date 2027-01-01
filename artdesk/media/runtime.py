"""ComfyUI reads, single submission, progress and sanitised feedback."""
import re
import time
from urllib.parse import urlsplit
import httpx

from ..core import authoring, engine
from ..pose import skeleton
from . import catalog
from ..bridge import cli

def local_url(url):
    parsed = urlsplit(url.strip().rstrip("/"))
    if (parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost")
            or parsed.path or parsed.query or parsed.fragment or parsed.username is not None
            or parsed.password is not None or not parsed.port):
        raise ValueError("请填写本机 ComfyUI 服务地址，例如 http://127.0.0.1:8188")
    return "http://127.0.0.1:" + str(parsed.port)


_MODEL_ABS_PATH_RE = re.compile(
    r"(?:[A-Za-z]:[\\/]|/(?:home|Users|root|opt|var|mnt|media|srv|workspace|data)/)"
    r"[^\r\n\"'<>|*?]*?[\\/]([^\\/\r\n\"'<>|*?]+\.(?:safetensors|gguf|ckpt|pt|pth|bin))\b",
    re.I,
)


def redacted(message):
    message = str(message)
    if authoring._contains_credential(message) or re.search(r"(?i)\b(?:cookie|authorization|api[_ -]?key|password|secret|token)\b\s*[:=]",str(message)):
        return "敏感字段已隐藏，请检查对应服务的授权状态"
    message = _MODEL_ABS_PATH_RE.sub(lambda m: "[本机目录] · " + m.group(1), message)
    if authoring._contains_local_path(message):
        return "本机路径已隐藏，请在 ComfyUI 本机查看详细信息"
    line = re.sub(r"(?i)https?://\S+", "[位置已隐藏]", message)
    line = re.sub(r"(?i)(?:\b(?:sk-|hf_)[\w.-]{6,}|\b(?:bearer|token|api[_ -]?key|cookie|authorization)\s*[:= ]\s*.+)", "[凭据已隐藏]", line)
    return re.sub(r"[\x00-\x09\x0b-\x1f]", " ", line)[:420]


def error_detail(info):
    messages = []
    if not isinstance(info, dict):
        return "ComfyUI 返回了无法读取的错误，请检查控制台日志"
    for node_id, node in (info.get("node_errors") or {}).items():
        for problem in node.get("errors", ()):
            part = problem.get("details") or problem.get("message") or "节点校验不通过"
            messages.append(f"{node.get('class_type','节点')} #{node_id}：{part}")
    error = info.get("error")
    if isinstance(error, dict) and not messages:
        messages.append(error.get("message") or error.get("type") or "提交失败")
    for event, body in (info.get("status", {}).get("messages") or ()):
        if event in ("execution_error", "execution_interrupted"):
            messages.append(f"{body.get('node_type','节点')} #{body.get('node_id','?')}："
                            f"{body.get('exception_type','')} {body.get('exception_message','任务被中止')}")
    reason = "；".join(redacted(message) for message in messages[:3]) or "任务未完成，查看 ComfyUI 运行窗口"
    if re.search(r"out of memory|cuda.*memory|显存不足|OOMError", reason, re.I):
        reason += "。显存不足：请先选 768×1024、关闭其他占用显存的程序。"
    return reason


def queue(client, url):
    response = client.get(url + "/queue", timeout=4)
    response.raise_for_status()
    data = response.json()
    return dict(running=len(data["queue_running"]), pending=len(data["queue_pending"]))


def dashboard(client, url, refresh=True):
    state = dict(online=False, running=0, pending=0, errors=[], gpu="", error="")
    nodes = None
    try:
        state.update(queue(client, url))
        if refresh:
            response = client.get(url + "/object_info", timeout=12)
            response.raise_for_status()
            nodes = response.json()
            if not isinstance(nodes, dict) or "SaveImage" not in nodes:
                raise ValueError("该端口未返回有效的 ComfyUI 节点")
        state["online"] = True
    except (ValueError, KeyError, TypeError, httpx.HTTPError):
        state["error"] = "无法连接 ComfyUI。请启动服务，在「连接设置」核对地址和端口后刷新。"
        return state, None
    try:
        stats = client.get(url + "/system_stats", timeout=3).json()["devices"][0]
        state["gpu"] = str(stats["name"]).split(" : ")[0][:86]
        state["vram"] = round(stats.get("vram_free", 0) / 2**30, 1)
        state["total"] = round(stats.get("vram_total", 0) / 2**30, 1)
    except (ValueError, KeyError, TypeError, IndexError, httpx.HTTPError):
        pass
    try:
        history = client.get(url + "/history?max_items=12", timeout=4).json()
        for prompt_id, item in reversed(list(history.items())):
            if item.get("status", {}).get("status_str") in ("error", "interrupted", "failed"):
                state["errors"].append(dict(id=prompt_id[:8], message=error_detail(item)))
    except (ValueError, AttributeError, TypeError, httpx.HTTPError):
        pass
    return state, nodes


def read_logs(directory):
    if not directory:
        return []
    folder = catalog.model_root(directory).parent / "user"
    if not folder.is_dir():
        return []
    files = sorted((entry for entry in folder.glob("comfyui*.log") if entry.is_file()
                    and entry.resolve().parent == folder.resolve()), key=lambda entry: entry.stat().st_mtime, reverse=True)
    if not files:
        return []
    with files[0].open("rb") as stream:
        stream.seek(max(0, files[0].stat().st_size - 65536))
        lines = stream.read(65536).decode("utf8", "replace").splitlines()
    return [redacted(line) for line in lines if re.search(r"\bERROR\b|IMPORT FAILED|Error:|Exception:", line, re.I)
            and not re.search("prompt|token|cookie|bearer|secret|api.?key|password|authorization|https?://",line,re.I)][-6:]


def write_api(instruction, secret, model):
    if not secret or not secret.isascii() or any(ch.isspace() for ch in secret):
        raise ValueError("请在连接设置填写自己的 DeepSeek API Key，或选择网页写稿")
    if secret.startswith(("sk-sp-", "sk-ws-", "hf_")):
        raise ValueError("此处仅支持 DeepSeek 官方 API；个人套餐请使用网页写稿")
    if not re.fullmatch(r"[a-zA-Z0-9._-]{2,82}", model) or model.lower().startswith(("sk-", "hf_")):
        raise ValueError("请检查 DeepSeek 模型 ID")
    with httpx.Client(trust_env=True, timeout=180, follow_redirects=False) as client:
        response = client.post("https://api.deepseek.com/chat/completions",
            headers={"Authorization": "Bearer " + secret},
            json={"model": model, "messages": [{"role": "user", "content": instruction}],
                  "max_tokens": 8192, "response_format":{"type":"json_object"}})
        if response.status_code != 200:
            hint = {401:"密钥不正确或已过期", 402:"余额不足", 429:"限流，请稍后再试"}.get(response.status_code, "请核对模型 ID 和 API 状态")
            raise ValueError(f"DeepSeek HTTP {response.status_code}：{hint}")
        return engine.parse_reply(response.json()["choices"][0]["message"]["content"])


def render(job, update, data, url, output):
    folder = output / job
    graph = data["graph"]
    with httpx.Client(trust_env=False,timeout=35,follow_redirects=False) as client:
        update("核验 ComfyUI、节点与模型")
        info = client.get(url + "/object_info").json()
        control = data.get("recipe",{}).get("skeleton")
        extra_files = dict(data.pop("_files", None) or {})
        files = {}
        mask_names = set()
        if control:
            problem = skeleton.availability(
                info,
                data.get("recipe", {}).get("route", "moss_anima29"),
                adapter=control.get("adapter"),
                weight=control.get("weight"),
            )
            if problem:
                raise ValueError(problem)
            pose_files = skeleton.controls(control,*data["recipe"].get("base_size",data["recipe"]["size"]))
            for name,content in pose_files.items():
                files[name] = content
                if name != control["image"]:
                    mask_names.add(name)
        for name, content in extra_files.items():
            files[name] = content
        if files:
            reload_nodes=set()
            for name,content in files.items():
                loader="LoadImageMask" if name in mask_names else "LoadImage"
                if loader not in info:
                    raise ValueError("缺少节点："+loader)
                known=info[loader]["input"]["required"]["image"]
                if name not in (catalog.options(known) or []):
                    skeleton.upload(client,url,name,content)
                    reload_nodes.add(loader)
            for loader in reload_nodes:
                info.update(client.get(url+"/object_info/"+loader).json())
        missing = catalog.check_graph(graph, info)
        if missing:
            raise ValueError("；".join(missing[:4]))
        cli._ensure_idle(client, url)
        folder.mkdir(parents=True)
        if files:
            for name,content in files.items():
                (folder/name).write_bytes(content)
        if data.get("recipe"):
            cli._write(folder, "recipe.json", data["recipe"])
        for key in ("draft","graph","prompts"):
            cli._write(folder, key+".json", data[key])
        update("提交到本机 ComfyUI")
        try:
            response = client.post(url + "/prompt", json={"prompt": graph, "client_id":job})
        except httpx.HTTPError:
            raise ValueError("提交结果未知，请先核对 ComfyUI 队列和历史；不会自动重提") from None
        if not response.is_success:
            try:
                detail = error_detail(response.json())
            except ValueError:
                detail = "请检查服务地址和节点版本"
            raise ValueError(f"ComfyUI HTTP {response.status_code}：{detail}")
        prompt_id = response.json().get("prompt_id", "")
        if not re.fullmatch(r"[\w-]{1,100}", prompt_id):
            raise ValueError("未取得任务编号，请核对 ComfyUI 历史，不会自动重提")
        cli._write(folder, "task.json", {"prompt_id":prompt_id})
        deadline = time.monotonic()+1500
        while time.monotonic() < deadline:
            update("本机采样中 · "+prompt_id[:8])
            try:
                reply = client.get(url + "/history/" + prompt_id)
                reply.raise_for_status()
                record = reply.json().get(prompt_id)
            except (httpx.HTTPError,ValueError):
                raise ValueError("已提交，历史查询中断，请到 ComfyUI 核对编号 "+prompt_id) from None
            if record:
                status = record.get("status",{}).get("status_str")
                if status in ("error","interrupted","failed"):
                    raise ValueError(error_detail(record))
                if status == "success":
                    update("保存成图")
                    final=data.get("recipe",{}).get("output_id")
                    targets={final:graph[final]} if final else graph
                    cli._save_images(client,url,record,folder/"images",targets)
                    return {"image":f"/images/{job}/final.png", "folder":str(folder)}
            time.sleep(1.4)
    raise ValueError("等待超时，请核对 ComfyUI 历史："+prompt_id)
