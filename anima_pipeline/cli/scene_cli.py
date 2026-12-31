"""AnimaV2 SceneStudio independent CLI (Python 3.10)."""
import argparse
import functools
import json
import os
import sys
import time
import urllib.parse
from uuid import uuid4
from pathlib import Path
import httpx

from anima_pipeline.prompting.scene_assets import characters_for, installed_assets, auto_style_id
from anima_pipeline import config as cfg
from anima_pipeline.prompting import anima_prompt_pipeline as evidence

LABEL = "AnimaV2:SceneStudio"


def _parser(studio):
    parser = argparse.ArgumentParser(prog="python -m anima_pipeline studio", description="AnimaV2 SceneStudio: 文字生成、回放、编译与出图")
    g = parser.add_mutually_exclusive_group()
    g.add_argument("--brief", help="场景简述（实时生成）")
    g.add_argument("--brief-file", type=Path, help="从 UTF-8 文件读取场景简述")
    g.add_argument("--draft", type=Path, help="回放已写好的模型 JSON")
    parser.add_argument("--dry-run", action="store_true", help="不调用文本 API 与 ComfyUI；有 draft 时可编译图")
    parser.add_argument("--text-only", action="store_true", help="只请求文本并编译，不提交出图")
    parser.add_argument("--route", default="moss-gem", help="路线 ID 或别名（单采开放 api、anima_flow、nova_xl、animagine_xl，其余为双采）")
    parser.add_argument("--choose", action="store_true", help="先选路线，再选可用画风（watercolor/woodblock/retro 自动准入；水粉、青年漫画与自定义仅手选）")
    parser.add_argument("--list-routes", action="store_true", help="查看当前角色可选路线并标明画风准入区别")
    parser.add_argument("--list-loras", action="store_true", help="查看人物与画风 LoRA（watercolor/woodblock/retro 自动准入；水粉、青年漫画与自定义仅手选）")
    parser.add_argument("--mode", choices=("portrait","complex","auto"), default="auto")
    parser.add_argument("--character", help="角色名称或人物目录中的别名")
    parser.add_argument("--series")
    parser.add_argument("--style", help="画风 ID（显式点名即手选；watercolor/woodblock/retro 可由程序自动准入；或 none）")
    parser.add_argument("--look", default="off", help="画风组：off、random、auto 或从 1 开始的编号；只作用于 Anima 阶段")
    parser.add_argument("--style-weight", type=float, help="仅对本次点名画风调整模型权重，范围 (0, 2]，例如 0.45")
    parser.add_argument("--style-branch", choices=("none","style_lora"), help="画风分支（“style_lora”让兼容 Krea 的双采路线按 seed 自动选用获准内置画风；“none”禁用）")
    parser.add_argument("--style-lora", help="已登记画风 ID 或相对文件名（显式点名即手选）")
    parser.add_argument("--outfit-policy", choices=("auto", "original", "brief"), default="auto",
                        help="人物 LoRA 服装：自动遵守锁定表、保留原装、手选按简报自然搭配")
    parser.add_argument("--character-lora", help="手选已登记的兼容人物权重 ID 或相对文件名")
    parser.add_argument("--lora-catalog", type=Path, default=Path(os.getenv("SCENE_LORAS", Path(__file__).resolve().parents[2] / "scene_loras")))
    parser.add_argument("--lora-root", type=Path, action="append", help="本机 LoRA 权重根目录，可重复指定")
    parser.add_argument("--score", action="store_true", help="对成图调用项目已有的本机美学评分器")
    parser.add_argument("--repairs", type=int, choices=range(4), default=0, help="官方写作格式修订上限")
    facts = parser.add_mutually_exclusive_group()
    facts.add_argument("--fact-card", type=Path, help="复用已批准的角色资料 JSON")
    facts.add_argument("--research", action="store_true", help="显式联网准备事实卡，会使用官方 API")
    parser.add_argument("--seed", type=int, default=0, help="随机种子；同时用于自动画风的确定性选择")
    parser.add_argument("--width", type=int)
    parser.add_argument("--height", type=int)
    parser.add_argument("--denoise", type=float)
    parser.add_argument("--model", default=None)
    parser.add_argument("--url", default=None)
    parser.add_argument("--out", type=Path, default=None)
    return parser


def _err(msg, code=2):
    print(f"错误：{msg}", file=sys.stderr)
    return code


def _emit(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def _ensure_idle(client, url):
    reply = client.get(url + "/queue")
    reply.raise_for_status()
    queue = reply.json()
    if queue["queue_running"] or queue["queue_pending"]:
        raise RuntimeError("ComfyUI 队列已有任务，未提交")


def _preflight(client, url, probe):
    parsed = urllib.parse.urlsplit(url)
    if (parsed.scheme not in ("http", "https") or parsed.hostname not in ("localhost", "127.0.0.1")
            or parsed.username is not None or parsed.path or parsed.query or parsed.fragment):
        raise RuntimeError("仅接受本机 ComfyUI 地址，如 http://127.0.0.1:8188")
    _ensure_idle(client, url)
    reply = client.get(url + "/object_info")
    reply.raise_for_status()
    info = reply.json()
    _adapt_paths(probe, info)
    for node in probe.values():
        cls = node.get("class_type")
        if cls not in info:
            raise RuntimeError(f"缺少 ComfyUI 节点：{cls}")
        missing = set(info[cls].get("input", {}).get("required", {})) - set(node["inputs"])
        if missing:
            raise RuntimeError(f"节点 {cls} 缺少必填参数：{', '.join(sorted(missing))}")
        spec = (info[cls].get("input", {}).get("required", {}) |
                info[cls].get("input", {}).get("optional", {}))
        for key, val in (node.get("inputs") or {}).items():
            if not isinstance(val, str): continue
            manifest = spec.get(key)
            opts = None
            if isinstance(manifest, (list, tuple)) and manifest:
                if isinstance(manifest[0], list): opts = manifest[0]
                elif manifest[0] == "COMBO" and len(manifest) > 1 and isinstance(manifest[1], dict): opts = manifest[1].get("options")
            if opts is not None and val not in opts:
                raise RuntimeError(f"模型/选项缺失：{cls}.{key}={val}")
    return info


def _post(client, url, path, payload):
    try:
        response = client.post(f"{url}{path}", json=payload)
        response.raise_for_status(); return response.json()
    except httpx.HTTPStatusError as error:
        raise RuntimeError(f"ComfyUI {path} HTTP {error.response.status_code}") from None
    except httpx.TimeoutException:
        raise RuntimeError(f"ComfyUI {path} 超时") from None


def _wait_history(client, url, prompt_id, timeout=900.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            response = client.get(f"{url}/history/{urllib.parse.quote(prompt_id)}"); response.raise_for_status(); history = response.json()
        except Exception:
            raise RuntimeError("查询 /history 失败")
        if prompt_id in history and history[prompt_id].get("outputs") is not None:
            if history[prompt_id].get("status", {}).get("status_str") != "success":
                raise RuntimeError(f"ComfyUI 生成失败，请核对历史任务 {prompt_id}")
            return history[prompt_id]
        time.sleep(1.0)
    raise RuntimeError("等待 ComfyUI 结果超时（不会自动重提）")


def _save_images(client, url, history, outdir, graph):
    outdir.mkdir(parents=True, exist_ok=True)
    saved = []
    for node_id, node in graph.items():
        if node["class_type"] != "SaveImage":
            continue
        images = history["outputs"].get(node_id, {}).get("images", [])
        if len(images) != 1:
            raise RuntimeError("缺少某阶段的输出图片")
        for img in images:
            if not str(img.get("filename", "")).lower().endswith(".png"):
                raise RuntimeError("非预期的图片格式")
            query = urllib.parse.urlencode({"filename": img["filename"],
                                        "subfolder": img.get("subfolder", ""),
                                        "type": img.get("type", "output")})
            response = client.get(f"{url}/view?{query}"); response.raise_for_status()
            if response.content[:8] != b"\x89PNG\r\n\x1a\n": raise RuntimeError("ComfyUI /view 返回非 PNG")
            target = outdir / ("base.png" if node["inputs"]["filename_prefix"].endswith("/base") else "final.png")
            target.write_bytes(response.content); saved.append(str(target))
    if not saved: raise RuntimeError("/history 未返回可保存的 PNG")
    return saved


def _write(folder, name, data):
    (folder / name).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _official(pipeline, model, instruction):
    try:
        answer, _, _ = pipeline()._run_agent_loop(instruction, 8192, None, LABEL,
                                                  reasoning_effort="high", model=model)
        return answer
    except Exception as exc:
        raise RuntimeError(f"DeepSeek 写作失败：{type(exc).__name__}") from None


def _writer(args, pipeline, instruction):
    model = args.model or os.getenv("SCENE_DEEPSEEK_MODEL") or pipeline().DEEPSEEK_MODEL
    return _official(pipeline, model, instruction), "deepseek-official", None, model


def _adapt_paths(graph, info):
    for node in graph.values():
        if node["class_type"] not in ("LoraLoader", "LoraLoaderModelOnly"):
            continue
        options = info.get(node["class_type"], {}).get("input", {}).get("required", {}).get("lora_name", [])
        if not options:
            continue
        choices = options[0] if isinstance(options[0], list) else options[1].get("options", [])
        requested = node["inputs"]["lora_name"].replace("\\", "/")
        match = next((file for file in choices if file.replace("\\", "/") == requested), None)
        if not match:
            raise RuntimeError("当前 ComfyUI 缺少所选 LoRA：" + requested)
        node["inputs"]["lora_name"] = match


def _show_choices(args, studio, assets):
    identities, styles = assets
    if args.list_loras:
        print("人物 LoRA（按底模分别登记，实图验收后才计入自动池）")
        for key, value in identities.items():
            verified = ", ".join(value.get("verified_models", ())) or "无"
            print(f"  {key}: {value['name']} ({', '.join(value['models'])}) · 已验收: {verified}")
        if args.style_branch == "none":
            print("画风 LoRA（已按 --style-branch none 禁用）")
        else:
            print("画风 LoRA（内置白名单可自动准入；水粉、青年漫画与自定义仅手选）")
            for key, value in styles.items():
                status = "自动准入（显式点名仍为手选）" if auto_style_id(value) else "仅手选"
                print(f"  {key}: {value['stage']} · {value['direction']} · {status}")
        return
    for profile in studio.routes.REGISTRY:
        if profile.requires_character_lora and not characters_for(profile, args.character, identities):
            continue
        aliases = " / ".join(profile.aliases)
        looks = [] if args.style_branch == "none" else [
            key for key, spec in styles.items() if spec["stage"] in profile.stages
            or (spec["stage"] == "turbo" and "krea" in profile.stages)]
        if (profile.style_only or args.style_branch == "style_lora") and not looks:
            continue
        if args.style_branch == "none" and profile.style_only:
            continue
        if looks:
            labels = []
            for key in looks:
                status = "自动准入" if auto_style_id(styles[key]) else "仅手选"
                labels.append(f"{key}（{status}）")
            style_text = "、".join(labels)
            if profile.style_only:
                style_text += ("；未点名时按 seed 自动选择"
                               if any(auto_style_id(styles[key]) for key in looks) else "；仅手选")
        elif args.style_branch == "none":
            style_text = "无（--style-branch none）"
        else:
            style_text = "无"
        print(f"{profile.id}\t{profile.title}\t{aliases}\t画风: {style_text}")
    if not args.character:
        print("只列出无需人物 LoRA 的路线。用 --character 角色名 查看可匹配的 XL 路线。")


def _select_input(args, studio, assets):
    _show_choices(args, studio, assets)
    args.route = input("输入路线或别名 [moss-gem]：").strip() or "moss-gem"
    profile = studio.routes.get_profile(args.route)
    if profile.requires_character_lora and not args.character_lora:
        people = characters_for(profile, args.character, assets[0])
        if len(people) > 1:
            args.character_lora = input("人物 LoRA：" + " / ".join(item["id"] for item in people) + "：").strip()
    if args.style is None and args.style_lora is None and args.style_branch != "none":
        answer = input("输入上表匹配的画风 ID（watercolor/woodblock/retro 可自动准入；水粉、青年漫画与自定义仅手选；直接回车不点名画风）：").strip()
        args.style = answer or None
    if args.brief is None and not args.draft and not args.brief_file:
        args.brief = input("场景、服装、动作与光线：").strip()


def _outfit_selection(args, selection):
    if not selection.get("actors") and not selection.get("character_lora"):
        if args.outfit_policy != "auto":
            raise ValueError("--outfit-policy 仅用于已选择人物 LoRA 的路线")
        if not args.character or not args.series:
            return selection
    from anima_pipeline.prompting import scope_policy
    selected = scope_policy.tune_manual(selection, args.lora_catalog, args.series, character=args.character)
    if not selected.get("actors") and not selected.get("character_lora"):
        return selected
    if args.outfit_policy != "auto":
        selected["preserve_outfit"] = args.outfit_policy == "original"
    if args.draft and selected["preserve_outfit"]:
        params = args.draft.with_name("params.json")
        previous = json.loads(params.read_text(encoding="utf-8-sig")).get("selection", {}) if params.is_file() else {}
        if not previous.get("preserve_outfit") or previous.get("route_id") != selected["route_id"]:
            raise ValueError("当前保留原装，旧稿可能含换装；请重新写作或手选 --outfit-policy brief 回放原稿")
    return selected


def _fact_context(args, pipeline, *, preserve_outfit=False):
    if not args.fact_card and not args.research:
        return ""
    if args.research:
        if not args.character or not args.series:
            raise ValueError("联网核实要求 --character 和 --series")
        session = pipeline()._prepare_character_facts(dict(
            name=args.character, name_en=args.character, series=args.series, series_en=args.series))
        card = session.audit["fact_card"]
    else:
        card = json.loads(args.fact_card.read_text(encoding="utf-8-sig"))
        if isinstance(card, dict):
            card = card.get("fact_card", card)
    if not isinstance(card, dict) or not evidence.card_is_approved(card):
        raise ValueError("只能使用原流程已批准的人物卡")
    key = card.get("character_key", {})
    if args.character and key.get("name", "").casefold() != args.character.casefold():
        raise ValueError("人物卡与角色名不一致，请用人物卡内的角色标签")
    if args.series and key.get("series", "").casefold() != args.series.casefold():
        raise ValueError("人物卡所属作品与本次要求不一致")
    traits = [evidence.identity_phrase(fact) for fact in card["facts"]
              if not evidence.hidden_fact(fact) and (preserve_outfit or not evidence.costume_fact(fact))]
    label = "核实的身份及原装特征：" if preserve_outfit else "核实的身份特征（换装按简报）："
    return "\n" + label + json.dumps(traits, ensure_ascii=False)


@functools.lru_cache(maxsize=1)
def _clip_tokenizer(directory):
    if directory and (directory / "vocab.json").is_file() and (directory / "merges.txt").is_file():
        try:
            from transformers import CLIPTokenizer
        except ImportError:
            return None
        return CLIPTokenizer.from_pretrained(str(directory), local_files_only=True)
    return None


def _xl_budget(fields):
    directory = Path(cfg.COMFY_DIR) / "comfy" / "sd1_tokenizer" if cfg.COMFY_DIR else None
    tokenizer = _clip_tokenizer(directory)
    if tokenizer is None:
        return None
    counts = {}
    for side, value in fields.items():
        content = value.replace(r"\(", "(").replace(r"\)", ")")
        size = len(tokenizer.encode(content, add_special_tokens=False, truncation=False))
        if size > 75:
            raise ValueError(f"XL {side} 含触发词共 {size} 个 CLIP 内容 token，超过 75，请按短稿重写")
        counts[side] = size
    return counts


def _run(args, *, studio, pipeline, default_url, output_dir, scorer):
    roots = list(args.lora_root or ())
    if not roots:
        configured = args.lora_catalog / "roots.json"
        if configured.is_file():
            paths = json.loads(configured.read_text(encoding="utf-8-sig"))
            if not isinstance(paths, list) or any(not isinstance(path, str) or not path.strip() for path in paths):
                raise ValueError("roots.json 必须是 LoRA 目录路径列表")
            roots.extend(Path(path) for path in paths)
        if cfg.COMFY_DIR:
            roots.append(Path(cfg.COMFY_DIR) / "models" / "loras")
    assets = installed_assets(studio.catalogs(args.lora_catalog), roots)
    if not roots and (args.choose or args.list_routes or args.list_loras):
        print("未指定权重目录，隐藏 XL；画风仅列出预设。可用 --lora-root 指定本机 LoRA 目录。")
    if args.list_routes or args.list_loras:
        _show_choices(args, studio, assets)
        return 0
    if args.choose:
        _select_input(args, studio, assets)
    if args.brief is None and not args.brief_file and not args.draft:
        return _err("必须提供 --brief、--brief-file 或 --draft 之一")
    if args.draft and (args.fact_card or args.research):
        return _err("回放不追加事实卡，不调用资料服务")
    if args.research and args.dry_run:
        return _err("离线预览不能联网核实，请改用 --fact-card")
    profile = studio.routes.get_profile(args.route)
    manual_style = (bool(args.style) and args.style != "none") or bool(args.style_lora)
    selection = studio.routes.validate_selection(
        profile, assets=assets, character=args.character, character_lora=args.character_lora,
        style=args.style, style_branch=args.style_branch, style_lora=args.style_lora,
        manual_style=manual_style, seed=args.seed)
    selection = _outfit_selection(args, selection)
    selection = studio.stage_looks.attach(selection, args.look, seed=args.seed, series=args.series)
    if args.style_weight is not None:
        if not selection["style_lora"] or not 0 < args.style_weight <= 2:
            raise ValueError("--style-weight 需要明确选择画风且强度在 (0, 2] 内")
        selection["style_lora"] = {**selection["style_lora"], "weight": args.style_weight}
    width = args.width or (896 if profile.requires_character_lora else 768)
    height = args.height or (1152 if profile.requires_character_lora else 1024)
    if args.denoise is not None and len(selection["stages"]) == 1:
        raise ValueError("--denoise 只适用于双采的第二阶段")
    if args.width == 0 or args.height == 0:
        raise ValueError("画幅不能为 0")
    if not (64 <= width <= 16384 and 64 <= height <= 16384 and width % 16 == height % 16 == 0):
        raise ValueError("宽高须在 64–16384 之间且是 16 的倍数")
    url = (args.url or default_url).rstrip("/")
    render = not (args.text_only or args.dry_run)
    run_id = uuid4().hex
    options = dict(route=profile.id, seed=args.seed, width=width, height=height,
                   denoise=profile.denoise if args.denoise is None else args.denoise,
                   prefix="SceneStudio/" + run_id, selection=selection)
    probe = studio.probe_graph(**options)
    brief = ""
    source, reason, model = "replay", None, None
    with httpx.Client(trust_env=False, timeout=httpx.Timeout(30, connect=5)) as client:
        info = _preflight(client, url, probe) if render else None
        if args.draft:
            draft = json.loads(args.draft.read_text(encoding="utf-8-sig"))
        else:
            brief = args.brief_file.read_text(encoding="utf-8-sig") if args.brief_file else args.brief
            if not brief.strip():
                raise ValueError("请输入具体画面")
            preserve_outfit = selection.get("preserve_outfit", False)
            if args.character:
                brief = "指定角色：" + args.character + "；" + (args.series or "") + "\n" + brief
            brief += _fact_context(args, pipeline, preserve_outfit=preserve_outfit)
            instruction = studio.writing_request(brief, profile, width=width, height=height,
                                                 selection=selection, mode=args.mode)
            if args.dry_run:
                print(instruction)
                return 0
            draft, source, reason, model = _writer(args, pipeline, instruction)
        attempts = 0
        while True:
            try:
                prompts = studio.compile_prompts(draft, profile, width=width, height=height,
                                                 selection=selection, brief=brief, replay=bool(args.draft))
                clip_counts = _xl_budget(prompts[profile.id]) if profile.requires_character_lora else None
                graph = studio.build_graph(prompts, **options)
                break
            except ValueError as failure:
                if source != "deepseek-official" or attempts >= args.repairs or "error" in draft:
                    raise
                attempts += 1
                correction = "\n上次本路线草稿校验失败，重新按本模型写全，保留无关字段。原因：" + str(failure)
                draft = _official(pipeline, model, instruction + correction + "\n前稿：" + json.dumps(draft, ensure_ascii=False))
        if args.dry_run:
            _emit({"route": profile.id, "prompts": prompts, "graph": graph})
            return 0
        run_dir = (args.out or Path(output_dir)) / run_id
        run_dir.mkdir(parents=True)
        print("输出目录:", run_dir, flush=True)
        if render:
            _adapt_paths(graph, info)
        _write(run_dir, "draft.json", draft)
        _write(run_dir, "graph.json", graph)
        _write(run_dir, "prompts.json", prompts)
        metadata = getattr(draft, "api_metadata", {})
        params = {**options, "mode": profile.mode if args.mode == "auto" else args.mode,
                  "writer": model, "returned_model": metadata.get("model"), "repairs": attempts,
                  "writer_source": source, "fallback_reason": reason,
                  "time": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "replay": bool(args.draft),
                  "tokens": {key: metadata.get(key) for key in ("input_tokens", "output_tokens")}}
        if profile.requires_character_lora:
            params["clip_tokens"] = clip_counts
        _write(run_dir, "params.json", params)
        if render:
            _ensure_idle(client, url)
            pid = _post(client, url, "/prompt", {"prompt": graph, "client_id": run_id})["prompt_id"]
            params["prompt_id"] = pid
            _write(run_dir, "params.json", params)
            print("任务:", pid, flush=True)
            history = _wait_history(client, url, pid)
            saved = _save_images(client, url, history, run_dir / "images", graph)
            print("已生成:", *saved)
            if args.score:
                score = scorer(str(run_dir / "images" / "final.png"))
                if not score or score < 1:
                    raise RuntimeError("图片已保存，美学评分不可用")
                params["score"] = score
                _write(run_dir, "params.json", params)
                print("美学评分:", score)
    return 0


def main(argv, *, studio, pipeline, default_url, output_dir, scorer=None):
    parser = _parser(studio)
    if not argv:
        parser.print_help()
        return 0
    args = parser.parse_args(argv)
    if args.score and not scorer:
        return _err("未配置美学评分接口")
    try:
        return _run(args, studio=studio, pipeline=pipeline, default_url=default_url, output_dir=output_dir, scorer=scorer)
    except (ValueError, RuntimeError) as exc:
        return _err(str(exc), 1)
    except (OSError, KeyError, TypeError, httpx.HTTPError) as exc:
        return _err(f"文件或本地服务异常：{type(exc).__name__}，请检查输入和 ComfyUI 历史", 1)
