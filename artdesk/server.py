"""Loopback ArtDesk service. Only the server builds graphs; no arbitrary POST proxy."""
import argparse
import io
from urllib.parse import unquote
import json
import os
import re
import secrets
import shutil
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4

import httpx

from . import bridge, harness
from .ai import assistant, conversation, voice
from .core import authoring, customizations, engine, export, lexicon, offline, palette, required_actors, roster
from .media import catalog, gallery, img2img, imports, net_search, node_edits, personal, runtime, sources, upscale
from .pose import pose_files, skeleton

STATIC = Path(__file__).parent / "web"
STATE = bridge.ROOT / "output" / "artdesk"
JOBS = STATE / "jobs"
SETTINGS = STATE / "settings.json"
SUPPORTED = {"hf", "civitai"}
LOCK = threading.RLock()
tasks = {}
network = {}
node_cache = {}
issued = secrets.token_urlsafe(32)
link = harness.Link()
client_chat = conversation.Conversation()
DEFAULT = {"directory":bridge.DEFAULT_DIR, "url":bridge.DEFAULT_URL,
           "model":os.environ.get("DEEPSEEK_MODEL") or "deepseek-flash"}


def settings():
    if SETTINGS.exists():
        try:
            data = json.loads(SETTINGS.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {key:data.get(key, val) for key,val in DEFAULT.items()}
        except (OSError, ValueError, TypeError):
            pass
    return dict(DEFAULT)


def safe_error(exc):
    if isinstance(exc, (httpx.HTTPError, ConnectionError)):
        return "连接失败或超时。请核对服务状态、端口和网络，检查队列后再提交。"
    if isinstance(exc, (ValueError, RuntimeError)) and not isinstance(exc, json.JSONDecodeError):
        return runtime.redacted(str(exc))
    if isinstance(exc, OSError):
        return "本机文件读取或写入失败，请核对路径、磁盘空间和权限。"
    return "输入不完整或服务返回格式异常，请核对参数后刷新。"


def start_task(kind, work):
    with LOCK:
        if any(item["state"] == "running" and item["kind"] == kind for item in tasks.values()):
            raise ValueError("同类任务正在运行，请等待完成")
        task_id = uuid4().hex
        task = tasks[task_id] = dict(id=task_id, kind=kind, state="running", status="准备中")
        for key in list(tasks)[:-24]:
            if tasks[key]["state"] != "running":
                del tasks[key]

    def update(message):
        with LOCK:
            task["status"] = message

    def execute():
        try:
            result = work(task_id, update)
            with LOCK:
                task.update(state="done", status="已完成", result=result)
        except Exception as exc:
            with LOCK:
                task.update(state="error", status=safe_error(exc))

    threading.Thread(target=execute, daemon=True).start()
    return {"task":task_id}


def snapshot(config, form, refresh):
    directory, url = config["directory"], runtime.local_url(config["url"])
    issue=""
    revision=catalog.lora_revision(directory,STATE)
    try:
        files, inventory = catalog.inventory(directory, STATE)
    except (OSError,ValueError) as error:
        issue=safe_error(error)
        files,inventory=[],({}, {})
    with LOCK:
        cached = node_cache.get(url)
    if refresh or not cached or cached[2] != revision:
        with httpx.Client(trust_env=False) as client:
            status, info = runtime.dashboard(client,url)
        with LOCK:
            node_cache[url] = (status,info,revision)
    else:
        status,info,_ = cached
    choices, recommended = engine.describe(form,inventory,info,files)
    if issue:
        for row in choices:
            row["ready"] = False
            row["issues"].insert(0,issue)
    return dict(state=status, files=files, choices=choices, recommended=recommended,
                required=required_actors.choices(inventory[0]),
                errors=[issue] if issue else (runtime.read_logs(directory) if directory else []),
                plugins=catalog.PLUGINS, lora_revision=revision,
                skeletonIssue=skeleton.availability(info),
                poseAdapters=skeleton.route_adapters(info))


def options():
    profiles = [bridge.studio.routes.get_profile(route) for route in engine.ORDER]
    cards, cast_routes = roster.available(profiles)
    return dict(modelFolders=imports.FOLDERS, skeleton=dict(edges=skeleton.EDGES, presets={name:skeleton.preset(name) for name in skeleton.PRESETS}),
                edition=bridge.EDITION, settings=settings(), configured=SETTINGS.exists(), apiKey=bool(os.environ.get("DEEPSEEK_API_KEY")),
                options=offline.OPTIONS, sizes=engine.SIZES, models=catalog.NAMES,
                groups=palette.GROUPS, bundles=palette.BUNDLES,
                people={}, moods=lexicon.MOODS, interactions=lexicon.INTERACTIONS, featured=cards, cast_routes=cast_routes,
                looks=bridge.studio.stage_looks.choices(), lookStages=sorted(bridge.studio.stage_looks.SUPPORTED),
                resources=engine.resources(), defaults=engine.DEFAULTS,
                customizations=customizations.public_summary(STATE),
                officialTemplatesUrl=net_search.OFFICIAL_TEMPLATES_URL,
                routes=[dict(id=profile.id,title=profile.title,stages=profile.stages,xl=profile.requires_character_lora,
                             sources=net_search.ROUTE_SOURCES.get(profile.id,[]))
                        for profile in profiles])


def save_settings(data):
    directory=data["directory"].strip().strip('"')
    if directory:
        catalog.model_root(directory)
    model=data["model"].strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]{2,82}",model) or model.lower().startswith(("sk-","hf_")):
        raise ValueError("请填写模型 ID，密钥填在单独的密码框")
    cfg=dict(directory=directory, url=runtime.local_url(data["url"]), model=model)
    STATE.mkdir(parents=True,exist_ok=True)
    with LOCK:
        pending=SETTINGS.with_suffix(".tmp")
        pending.write_text(json.dumps(cfg,ensure_ascii=False,indent=2),encoding="utf-8")
        pending.replace(SETTINGS)
        node_cache.clear()
        gallery.clear()
    return cfg


def remove_mapping(data):
    kind = {"character":"characters","style":"styles"}[data["role"]]
    key = data["key"]
    if not re.fullmatch(r"user_[a-f0-9]{22}",key):
        raise ValueError("只能解除由本控制台创建的登记")
    path = STATE/"catalog"/kind/(key+".json")
    path.unlink()
    return {"ok":True}


def tuned(packet,form,data):
    if "edits" not in data:
        return packet
    if data.get("edit_route")!=form.get("route"):
        raise ValueError("工作流已变化，请重新获取节点")
    return node_edits.apply_edits(packet,data["edits"])


def dispatch(action,data):
    config=settings()
    directory=config["directory"]
    form=data.get("form",{})
    if action=="read_pose":
        return pose_files.load(data.get("document"))
    if action=="pose_png":
        return skeleton.render_pose_png(data.get("pose"),data.get("width"),data.get("height"))
    if action in ("list_flows","import_flow","inspect_flow","export_flow","run_flow"):
        url=runtime.local_url(config["url"])
        packet=personal.request(action,data,url,STATE/"workflows",jobs_dir=JOBS,directory=directory,sources_meta=STATE/"workflow_sources.json")
        if action=="run_flow":
            return start_task("render",lambda job,update:runtime.render(job,update,packet,url,JOBS))
        return packet
    if action=="scale_models":
        return {"models":upscale.models(config["url"])}
    if action=="upscale":
        url=runtime.local_url(config["url"])
        return start_task("render",lambda job,update:upscale.render(job,update,data,url,JOBS))
    if action=="nodes":
        _,inventory=catalog.inventory(directory,STATE)
        complete=bool(data.get("draft")) or form.get("writing")=="lexicon"
        packet=None
        try:
            url_value=config.get("url","")
            with LOCK:
                cached=node_cache.get(runtime.local_url(url_value)) if url_value else None
            live_info=cached[1] if cached else None
        except ValueError:
            live_info=None
        if complete:
            try:
                packet=engine.make(form,inventory,directory,draft=data.get("draft"),info=live_info,jobs_dir=JOBS)
            except ValueError:
                if data.get("draft"):
                    raise
        if packet is None:
            profile=bridge.studio.routes.get_profile(form.get("route"))
            packet={"graph":engine.template(profile),"recipe":{}}
        packet.pop("_files",None)
        packet=tuned(packet,form,data)
        return {"nodes":node_edits.describe(packet["graph"]), "compiled":"prompts" in packet,
                "prompts":packet.get("prompts")}
    if action=="link":
        if data.get("op")=="open" and data.get("client")=="dsh":
            conversation.available()
        return link.handle(data)
    if action=="harness_chat":
        return client_chat.send(link,data)
    if action=="voice_status":
        return voice.status()
    if action=="voice_text":
        return voice.transcribe(data)
    if action=="chat":
        return assistant.send(data)
    if action=="customizations":
        op=data.get("op","list")
        with LOCK:
            if op=="list":
                return customizations.public_summary(STATE)
            if op=="detail":
                return customizations.module_detail(STATE,data.get("id"))
            if op=="apply":
                return customizations.apply_changes(STATE,data)
            if op=="rollback":
                target=data.get("rev")
                return customizations.rollback(STATE,None if target is None else target)
            if op in ("toggle","move","delete"):
                return customizations.manage_module(STATE,op,data)
        raise ValueError("不支持的拓展操作")
    if action=="ext_nodes":
        query=str(data.get("query") or "").strip().lower()
        url_value=config.get("url","")
        live_info=None
        if url_value:
            local=runtime.local_url(url_value)
            with LOCK:
                cached=node_cache.get(local)
            if cached and cached[1]:
                live_info=cached[1]
            else:
                with httpx.Client(trust_env=False,timeout=8) as client:
                    reply=client.get(local+"/object_info")
                    reply.raise_for_status()
                    live_info=reply.json()
        if not isinstance(live_info,dict):
            return {"nodes":[]}
        rows=[]
        for name,spec in live_info.items():
            if not isinstance(spec,dict):
                continue
            cat=str(spec.get("category") or "")
            if query and query not in name.lower() and query not in cat.lower():
                continue
            req=(spec.get("input") or {}).get("required") or {}
            opt=(spec.get("input") or {}).get("optional") or {}
            rows.append({"name":name,"category":cat,"inputs":list(req.keys())[:10],"optional":list(opt.keys())[:6]})
            if len(rows)>=40:
                break
        return {"nodes":rows}
    if action=="gallery":
        return gallery.index(directory,JOBS)
    if action=="gallery_delete":
        return gallery.delete(STATE, data.get("keys"))
    if action=="settings":
        return save_settings(data)
    if action=="inspect":
        return snapshot(config,form,data.get("refresh",False))
    if action=="lora_revision":
        return {"lora_revision":catalog.lora_revision(directory,STATE)}
    if action=="status":
        with httpx.Client(trust_env=False) as client:
            status,_=runtime.dashboard(client,runtime.local_url(config["url"]),False)
        return status
    if action=="register":
        with LOCK:
            catalog.register(data,directory,STATE)
        return {"ok":True}
    if action=="unregister":
        with LOCK:
            return remove_mapping(data)
    if action=="task":
        with LOCK:
            item = tasks.get(data.get("id"))
            if not item:
                raise ValueError("任务记录不存在或已过期，请刷新查看")
            return item.copy()
    if action=="network":
        site=data["site"]
        result=sources.probe_github() if site=="github" else sources.probe(site)
        with LOCK:
            network[site]=(time.monotonic(),result)
        return result
    if action=="net_probe":
        result=sources.probe_all()
        now=time.monotonic()
        with LOCK:
            for key_site,val in result.items():
                network[key_site]=(now,val)
        return result
    if action=="net_search":
        now=time.monotonic()
        with LOCK:
            cached_probes={k:v[1] for k,v in network.items() if now-v[0]<=600}
        return net_search.search_assets(data,directory=directory,state_dir=STATE,probes=cached_probes)
    if action=="import_remote_flow":
        return net_search.import_remote_workflow(data,STATE/"workflows",sources_meta_path=STATE/"workflow_sources.json")
    if action=="workflow_ai_helper":
        result=net_search.build_workflow_prompt(data,directory=directory)
        if data.get("op")=="import_json":
            stored=personal.store_flow(STATE/"workflows",result["name"],result["content"])
            return {"id":stored["id"],"name":result["name"],"disclaimer":result["disclaimer"]}
        return result
    if action=="download_asset":
        site=str(data.get("site") or "")
        if site not in SUPPORTED:
            raise ValueError("仅支持从 Hugging Face 或 Civitai 下载权重文件。")
        kind=str(data.get("kind") or "")
        if kind not in sources.ASSET_FOLDERS:
            raise ValueError("不支持的权重下载类型。")
        token=str(data.get("token") or "").strip()
        with LOCK:
            probe_entry=network.get(site)
        fresh=bool(probe_entry and time.monotonic()-probe_entry[0]<=600)
        report=probe_entry[1] if fresh else {}
        if token and (not fresh or not report.get("origin_ok")):
            raise ValueError("使用访问令牌前必须先检测对应原站并确认可达；令牌不会发给镜像。")
        root=catalog.model_root(directory)
        if not root:
            raise ValueError("下载前请先在右上角小齿轮填写 ComfyUI 安装目录。")
        prefer=str(data.get("prefer") or "auto")
        filename=str(data.get("filename") or "").strip()
        expected_sha=str(data.get("expected_sha256") or "").strip()
        def transfer_asset(job,update):
            update("正在连接下载源")
            def progress(size,total):
                update(f"已下载 {size/1048576:.1f} MiB"+(f" / {total/1048576:.1f} MiB" if total else ""))
            res=sources.download_asset(
                site,kind,data.get("target"),model_root=root,filename=filename,
                token=token,origin_ok=bool(report.get("origin_ok")),
                prefer=prefer,expected_sha256=expected_sha,progress=progress,
            )
            with LOCK:
                node_cache.clear()
            return res
        return start_task("download",transfer_asset)
    if action=="download":
        site=data["site"]
        with LOCK:
            probe_entry=network.get(site)
        if site not in SUPPORTED or not probe_entry or time.monotonic()-probe_entry[0]>600:
            raise ValueError("请先检测对应站点。更改代理后请重新检测。")
        report=probe_entry[1]
        token=data.get("token","").strip()
        if token and not report["origin_ok"]:
            raise ValueError("原站暂时无法连接。已停止，未将令牌传给镜像。")
        root=catalog.model_root(directory)
        if not root:
            raise ValueError("下载前请填写 ComfyUI 安装目录")
        role={"character":"characters","style":"styles"}[data["role"]]
        destination=(root/"loras"/role).resolve()
        if not destination.is_relative_to(root):
            raise ValueError("下载目录不在本机模型目录中")
        destination.mkdir(parents=True,exist_ok=True)
        def transfer(job,update):
            update("正在连接下载源")
            def progress(size,total):
                update(f"已下载 {size/1048576:.1f} MiB"+(f" / {total/1048576:.1f} MiB" if total else ""))
            result=sources.download(site,data["target"],token=token,origin_ok=report["origin_ok"],
                                    directory=destination,progress=progress)
            result["file"]=role+"/"+result["file"]
            return result
        return start_task("download",transfer)
    if action not in ("instruction","preview","render","write"):
        raise ValueError("不支持的操作")
    _,inventory=catalog.inventory(directory,STATE)
    try:
        url_value=config.get("url","")
        with LOCK:
            cached=node_cache.get(runtime.local_url(url_value)) if url_value else None
        live_info=cached[1] if cached else None
    except ValueError:
        live_info=None
    if action in ("instruction","write"):
        instruction=engine.make(form,inventory,directory,instruction=True,info=live_info)
        if action=="instruction":
            return {"instruction":instruction}
        if form.get("writing") != "api":
            raise ValueError("请选择 API 写稿后再调用")
        secret=data.get("secret","").strip() or os.environ.get("DEEPSEEK_API_KEY","")
        def write(job,update):
            update("等待 DeepSeek 返回分段草稿")
            reply=runtime.write_api(instruction,secret,config["model"])
            created = engine.make(form,inventory,directory,draft=reply,info=live_info,jobs_dir=JOBS)
            created.pop("_files", None)
            created["recipe"]["model"] = config["model"]
            return created
        return start_task("write",write)
    result=tuned(engine.make(form,inventory,directory,draft=data.get("draft"),info=live_info,jobs_dir=JOBS),form,data)
    if result["recipe"]["writer"] == "api":
        with LOCK:
            source = tasks.get(data.get("writer_job"), {})
            previous = source.get("result") if source.get("kind") == "write" and source.get("state") == "done" else None
            if (previous and previous.get("draft") == result["draft"]
                    and previous.get("recipe", {}).get("framework") == result["recipe"]["framework"]):
                result["recipe"]["model"] = previous["recipe"].get("model")
            else:
                result["recipe"]["writer"] = "manual-or-edited"
    if action=="preview":
        extra_files = result.pop("_files", None) or {}
        if data.get("export") and (result["recipe"].get("skeleton") or extra_files):
            bundle_files = dict(extra_files)
            if result["recipe"].get("skeleton"):
                bundle_files.update(skeleton.controls(result["recipe"]["skeleton"], *result["recipe"].get("base_size", result["recipe"]["size"])))
            result["pose_bundle"] = img2img.package_bundle(result["graph"], bundle_files)
        return result
    if action=="render":
        url=runtime.local_url(config["url"])
        return start_task("render",lambda job,update:runtime.render(job,update,result,url,JOBS))


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def valid_host(self):
        return self.headers.get("Host") in ("127.0.0.1:"+str(self.server.server_port),
                                             "localhost:"+str(self.server.server_port))

    def send_data(self, code, content, mime="application/json; charset=utf-8"):
        if not isinstance(content,bytes):
            content=json.dumps(content,ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type",mime)
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Length",str(len(content)))
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'self'; style-src 'self'; frame-ancestors 'none'; "
                         "object-src 'none'; img-src 'self' data:; base-uri 'none'; form-action 'none'")
        self.end_headers()
        try:
            self.wfile.write(content)
        except (BrokenPipeError,ConnectionError):
            pass

    def send_picture(self, path, mime, cache):
        with path.open("rb") as stream:
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length",str(os.fstat(stream.fileno()).st_size))
            self.send_header("Cache-Control","private, max-age=1800" if cache else "no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Cross-Origin-Resource-Policy","same-origin")
            self.send_header("Content-Security-Policy","default-src 'none'; sandbox")
            self.end_headers()
            try:
                shutil.copyfileobj(stream,self.wfile,256*1024)
            except (BrokenPipeError,ConnectionError):
                pass

    def do_GET(self):
        if not self.valid_host():
            return self.send_data(403,{"error":"仅接受控制台本机地址"})
        try:
            path=self.path.split("?")[0]
            if path in ("/pose-wave.png", "/pose-duo.png", "/pose-pat.png", "/pose-group.png"):
                return self.send_data(200,(STATIC/path[1:]).read_bytes(),"image/png")
            if path in ("/","/index.html","/style.css","/app.js","/wordbank.js","/skeleton.js","/album.js","/model_drop.js","/director.js","/dictation.js","/studio_tools.js","/extensions.js","/net_search.js"):
                file = path[1:] or "index.html"
                kind={"html":"text/html","css":"text/css","js":"application/javascript"}[file.split(".")[-1]]
                return self.send_data(200,(STATIC/file).read_bytes(),kind+"; charset=utf-8")
            if path=="/api/customizations.css":
                return self.send_data(200,customizations.compiled_css(STATE).encode("utf-8"),"text/css; charset=utf-8")
            ext_js=re.fullmatch(r"/api/ext/([a-z][a-z0-9_]{1,47})\.js",path)
            if ext_js:
                try:
                    return self.send_data(200,customizations.compiled_module_js(STATE,ext_js[1]).encode("utf-8"),"application/javascript; charset=utf-8")
                except ValueError:
                    return self.send_data(404,{"error":"拓展模块不存在或已暂停"})
            photo=re.fullmatch(r"/gallery/([a-f0-9]{32})/(thumb|preview|full)",path)
            if photo:
                try:
                    picture,mime=gallery.preview(STATE,*photo.groups())
                    return self.send_picture(picture,mime,photo[2]!="full")
                except (OSError,ValueError):
                    return self.send_data(404,{"error":"图片已变更或暂时无法预览"})
            if path=="/api/options":
                return self.send_data(200,{**options(),"nonce":issued})
            if path=="/api/history":
                paths=sorted(JOBS.glob("*/images/final.png"),key=lambda item:item.stat().st_mtime,reverse=True)
                return self.send_data(200,[{"image":"/images/"+path.parents[1].name+"/final.png",
                                            "folder":str(path.parents[1])} for path in paths[:24]])
            matched=re.fullmatch(r"/images/([a-f0-9]{32})/(base|final)\.png",path)
            if matched:
                file=JOBS/matched[1]/"images"/(matched[2]+".png")
                if file.is_file() and file.resolve().is_relative_to(JOBS.resolve()):
                    return self.send_data(200,file.read_bytes(),"image/png")
            self.send_data(404,{"error":"未找到资源"})
        except Exception as exc:
            self.send_data(400,{"error":safe_error(exc)})

    def receive_model(self):
        preview=self.path=="/api/classify"
        length=int(self.headers.get("Content-Length","0"))
        total=int(self.headers.get("X-Model-Size","0"))
        if not 16<=total<=imports.MAX_SIZE or not 8<=length<=total or (not preview and length!=total):
            raise ValueError("模型文件大小不符")
        if preview and length>imports.MAX_HEADER+8:
            raise ValueError("文件头过大")
        name=unquote(self.headers.get("X-Model-Name",""))
        kind=self.headers.get("X-Model-Kind","")
        body=io.BytesIO(self.rfile.read(length)) if preview else self.rfile
        result=imports.process(settings()["directory"],name,total,kind,body,preview)
        if not preview:
            with LOCK:
                node_cache.clear()
        self.send_data(200,result)

    def do_POST(self):
        model_upload=self.path in ("/api/classify","/api/import")
        if (not self.valid_host() or self.headers.get("Origin") not in (None,"http://"+self.headers["Host"])
                or not secrets.compare_digest(self.headers.get("X-ArtDesk","").encode(),issued.encode())
                or self.headers.get_content_type()!=("application/octet-stream" if model_upload else "application/json")):
            return self.send_data(403,{"error":"请刷新本机控制台后重试"})
        try:
            if model_upload:
                return self.receive_model()
            size=int(self.headers.get("Content-Length","0"))
            limit=3_500_000 if self.path in ("/api/chat","/api/harness_chat","/api/voice_text") else 1_000_000
            if self.path in ("/api/upscale","/api/preview","/api/render","/api/export_flow","/api/run_flow","/api/nodes"):
                limit=28_000_000
            if self.path in ("/api/import_flow","/api/workflow_ai_helper"):
                limit=10_000_000
            if not 1 <= size <= limit:
                raise ValueError("请求过大或为空")
            data=json.loads(self.rfile.read(size))
            if not isinstance(data,dict) or not self.path.startswith("/api/"):
                raise ValueError("需要 JSON 对象")
            value=dispatch(self.path[5:],data)
            self.send_data(200,value)
        except Exception as exc:
            self.send_data(400,{"error":safe_error(exc)})


class DeskServer(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"


def main(argv=None):
    parser=argparse.ArgumentParser(description="ArtDesk 本地出图控制台")
    parser.add_argument("--port",type=int,default=8766 if bridge.EDITION=="portable" else 8765)
    parser.add_argument("--no-open",action="store_true")
    parser.add_argument("--export",action="store_true",help="重新导出 assets/workflows/artdesk/ 下的 14 份匿名 API 工作流")
    args=parser.parse_args(argv)
    if args.export:
        export.main()
        return
    if not 1 <= args.port <= 65535:
        parser.error("端口应为 1 至 65535 之间的数字")
    address = f"http://127.0.0.1:{args.port}/"
    try:
        with httpx.Client(trust_env=False,timeout=2) as client:
            existing=client.get(address+"api/options").json()
        if existing.get("edition")==bridge.EDITION and existing.get("nonce") and "routes" in existing:
            print("ArtDesk 已运行：",address,flush=True)
            if not args.no_open:
                webbrowser.open(address)
            return
    except (httpx.HTTPError,ValueError,AttributeError):
        pass
    try:
        httpd = DeskServer(("127.0.0.1",args.port),Handler)
    except OSError:
        parser.error(f"端口 {args.port} 无法使用，请用 --port 指定其他端口")
    with httpd as server:
        url=f"http://127.0.0.1:{server.server_port}/"
        print("ArtDesk ·",url,flush=True)
        if not args.no_open:
            threading.Timer(.35,lambda:webbrowser.open(url)).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
