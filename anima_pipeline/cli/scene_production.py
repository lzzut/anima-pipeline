"""Route approved characters to available local scene workflows."""

import json
import os
import random
from pathlib import Path
from uuid import uuid4

import httpx
from anima_pipeline.prompting import auto_rotation as rotation

from anima_pipeline.prompting import scope_policy as policy

from anima_pipeline import config as cfg
from anima_pipeline.cli import scene_cli as cli
from anima_pipeline.prompting import scene_studio as studio
from anima_pipeline.prompting import scene_identity as identity
from anima_pipeline.rendering import scene_batch
from anima_pipeline.prompting import anima_prompt_pipeline as evidence


def route_order(seed, requested=None, *, history=()):
    pool = tuple(name for name in dict.fromkeys(cfg.SCENE_PRODUCTION_POOL) if name in studio.routes.ROUTES)
    if requested:
        profile = studio.routes.get_profile(requested)
        if profile.id not in pool:
            raise ValueError("未纳入自动出图池：" + profile.id)
        return [profile.id]
    chooser = random.Random(seed)
    share = cfg.SCENE_PRODUCTION_SHARE
    if history and 0 < share < 1:
        previous = history[-1].get("route")
        if previous in cfg.WORKFLOW_POOL:
            share = 1 if len(history) >= 2 and history[-2].get("route") in cfg.WORKFLOW_POOL else 1 - (1 - share) * 0.45
    if chooser.random() >= share:
        return []
    return rotation.rank_routes(pool, history, seed)


def _assets():
    catalog = policy.catalog_path()
    roots = []
    locations = catalog / "roots.json"
    if locations.is_file():
        values = json.loads(locations.read_text(encoding="utf-8-sig"))
        if not isinstance(values, list) or any(not isinstance(item, str) or not item.strip() for item in values):
            raise ValueError("roots.json 必须是 LoRA 目录路径列表")
        roots.extend(Path(item) for item in values)
    if cfg.COMFY_DIR:
        roots.append(Path(cfg.COMFY_DIR) / "models" / "loras")
    return cli.installed_assets(studio.catalogs(catalog), roots)


def _eligible_routes(routes, candidate, seed, entries):
    for name in routes:
        profile = studio.routes.get_profile(name)
        try:
            chosen, direct = policy.route_admission(profile, candidate, entries, seed)
        except policy.ScopeRejected:
            continue
        yield profile, chosen, direct


def roster_hint(routes, *, history=()):
    entries, _ = _assets()
    scopes = routes or ["api", "anima_flow"]
    cooling = policy.exclusions(scopes, entries)
    targets = set()
    path = policy.catalog_path() / "recognition.json"
    if routes and path.is_file():
        for row in json.loads(path.read_text(encoding="utf-8-sig")):
            if any(set(studio.routes.get_profile(route).stages) <= set(row.get("direct", [])) for route in routes):
                targets.add(row["name"])
    if routes:
        active_stages = {stage for route in routes for stage in studio.routes.get_profile(route).stages}
        for entry in entries.values():
            if active_stages.intersection(entry.get("verified_models", [])):
                targets.add(next((value for value in entry.get("aliases", []) if value.isascii()), entry["name"]))
    hint = ""
    used = {policy.identity_key(name, "")[1] for name in rotation.excluded_names(history)}
    targets = {name for name in targets if policy.identity_key(name, "")[1] not in used}
    if targets - cooling:
        hint += "\n优先从以下已核实人物中选，仍须核实作品和出道时间：" + "、".join(sorted(targets - cooling)[:40])
    if cooling:
        hint += "\n本线路暂缓选择：" + "、".join(sorted(cooling)[:50])
    return hint


def admit(routes, candidate, seed, legacy_ok, reason, *, legacy="api"):
    if not legacy_ok and not policy.matches_gate_exception(reason):
        return False, reason, []
    entries, _ = _assets()
    if not routes:
        routes = [legacy]
    for profile, actors, direct in _eligible_routes(routes, candidate, seed, entries):
        if not legacy_ok and (not actors or all(direct.values())):
            policy.reject(profile, candidate, reason, inventory=policy._inventory(entries, None))
            continue
        if profile.id in ("api", "anima_flow") and not actors:
            return legacy_ok, reason, []
        candidate["_must_attach"] = (bool(getattr(direct, "weak_stages", ())) or
                                     not all(direct.values()) or profile.requires_character_lora)
        candidate["_scope_choice"] = {stage: entry.get("sha256") for stage, entry in actors.items()}
        return True, f"{profile.id} 人物范围通过", [profile.id]
    return False, "本次底模识别不足或缺少通过校验的人物权重，请换人", []


def _selection(profile, candidate, seed, assets):
    actors, direct = policy.choose(candidate, profile.stages, assets[0], seed)
    planned = candidate.get("_scope_choice")
    if planned is not None and planned != {stage: entry.get("sha256") for stage, entry in actors.items()}:
        raise policy.ScopeRejected("选角后人物权重已变化，必须重新选角")
    person = actors.get(profile.id)
    options = {}
    if profile.requires_character_lora:
        options = dict(character=person["name"], character_lora=person["id"])
    selection = studio.routes.validate_selection(
        profile, assets=assets, seed=seed, **options)
    if not profile.requires_character_lora:
        selection["actors"] = actors
    selection = policy.tune_selection(selection, direct)
    return studio.stage_looks.attach(selection, "auto", seed=seed, series=candidate.get("series_en"),
                                    debut=candidate.get("debut_date") or candidate.get("debut_year"))


def prepare(client, *, url, routes, candidate, seed):
    assets = _assets()
    failures = []
    denied = []
    for name in routes:
        profile = studio.routes.get_profile(name)
        if profile.id not in (*cfg.SCENE_PRODUCTION_POOL, "api", "anima_flow"):
            continue
        try:
            selection = _selection(profile, candidate, seed, assets)
            width, height = (896, 1152) if profile.requires_character_lora else (768, 1024)
            probe = studio.probe_graph(profile, selection, seed=seed, width=width, height=height)
            info = cli._preflight(client, url, probe)
        except policy.ScopeRejected as exc:
            denied.append(str(exc))
            continue
        except (RuntimeError, ValueError) as exc:
            failures.append(f"{name}: {exc}")
            continue
        return profile, selection, width, height, info
    if denied and not failures:
        raise policy.ScopeRejected("；".join(denied))
    raise ValueError("无可执行的新路线：" + "；".join(failures))


def _original_outfit_scene(theme):
    result = {key: theme[key] for key in ("scene_hint", "scene_today", "signature_expression",
                                          "rain_wet_allowed", "wet_allowed") if key in theme}
    policy_data = theme.get("scene_policy") or {}
    seasonal = theme.get("seasonal_policy") or {}
    result["scene_policy"] = {key: policy_data[key] for key in ("scene_options", "forbid") if key in policy_data}
    result["seasonal_policy"] = {key: seasonal[key] for key in ("season", "scene_suggestion") if key in seasonal}
    result["outfit_mode"] = "preserve_official"
    return result


def character_brief(candidate, card, seed, *, preserve_outfit=False):
    if not evidence.card_is_approved(card):
        raise ValueError("人物卡未经批准")
    key = card["character_key"]
    if any(key[field].casefold() != candidate[english].strip().casefold()
           for field, english in (("name", "name_en"), ("series", "series_en"))):
        raise ValueError("角色或作品与预检卡不匹配")
    version = candidate.get("appearance_version") or candidate.get("version") or "default appearance"
    if key["version"] != version or key["cutoff"] != cfg.ANIMA_MATERIAL_CUTOFF:
        raise ValueError("人物卡版本或取材边界不匹配")
    theme = evidence.theme_brief(cfg, candidate["theme"], seed=seed, signature=evidence.signature_expression(card))
    if preserve_outfit:
        theme = _original_outfit_scene(theme)
    elif theme.get("outfit_mode") == "creative_theme":
        theme = {key: value for key, value in theme.items() if key != "outfit_identifier_instruction"}
    facts = evidence.writing_card(card, theme)["facts"]
    if not facts:
        raise ValueError("人物卡缺少可见身份信息")
    visible = identity.apply_trait_overrides(
        key["name"], key["series"], [fact["render_en"] for fact in facts])
    content = {
        "角色标签": candidate["name_en"], "作品标签": candidate["series_en"],
        "可见特征": visible, "主题设计": theme,
    }
    if theme.get("outfit_mode") == "creative_theme":
        content["服装参考"] = ("按画面可见范围自然体现主题，服装结构是参考。保留相容的原有配饰、纹样和叠穿。"
                           "若与人物或构图不相容，简化新衣装或沿用原装。")
    name = candidate.get("name") or candidate["name_en"]
    series = candidate.get("series") or candidate["series_en"]
    direction = ("保留人物原装和标志配件，按场景设计动作和环境。" if theme.get("outfit_mode") == "preserve_official"
                 else "先确定人物、姿势和构图，再搭配一套连贯的衣装。")
    return (f"指定角色：{name}；{series}\n仅一人。以已核实的人物特征为准，{direction}"
            "场景和时段如有备选，只用一种；机位与姿势一致。"
            "在画面中明确主光、人物受光和投影。英文标签和自然文按本阶段格式分别写。"
            "人物 LoRA 已绑定时不能复写触发词。\n" + json.dumps(content, ensure_ascii=False))


def _write_checked(writer, profile, selection, brief, width, height):
    options = dict(selection=selection, width=width, height=height)
    instruction = studio.writing_request(brief, profile, **options)
    limit = max(0, min(3, cfg.SCENE_PRODUCTION_REPAIRS))
    request = instruction
    for attempt in range(limit + 1):
        draft = writer(request)
        if not isinstance(draft, dict) or "error" in draft:
            raise ValueError("模型未能满足场景要求")
        try:
            if draft.get("people") != 1:
                raise ValueError("自动选角要求单人画面")
            prompts = studio.compile_prompts(draft, profile, brief=brief, replay=False, **options)
            if profile.requires_character_lora:
                cli._xl_budget(prompts[profile.id])
            return draft, prompts, attempt
        except ValueError as error:
            if attempt >= limit:
                raise
            request = (instruction + "\n上次校验失败，按当前路线返回完整 JSON，只修正报错项，保留已核实的身份与无关构图、动作和服装。错误："
                       + str(error) + "\n前稿：" + json.dumps(draft, ensure_ascii=False))

def _render(client, folder, plan, scorer, info):
    profile = studio.routes.get_profile(plan["route"])
    selection = plan["selection"]
    selection["stages"] = tuple(selection["stages"])
    result = scene_batch.render_candidates(
        client=client, url=plan["url"], profile=profile, selection=selection,
        prompts=plan["prompts"], seed=plan["seed"], count=plan["count"],
        width=plan["width"], height=plan["height"], folder=folder,
        scorer=scorer, info=info, studio=studio, cli=cli)
    last_stage = plan["prompts"][selection["stages"][-1]]
    summary = {**result, "route": profile.id, "folder": str(folder),
               "positive": last_stage["positive"], "negative": last_stage["negative"],
               "preserve_outfit": selection.get("preserve_outfit", False)}
    cli._write(folder / "数据", "result.json", summary)
    print(f"[自动出图] {profile.title}，得分 {result['score']:.3f}，选中：{result['winner']}")
    return summary


def run(candidate, card, *, routes, seed, count, output, writer, scorer, required=False):
    if not routes:
        return None
    if count not in (1, 3, 5) or type(seed) is not int or not 0 <= seed <= 2**63 - count * 2:
        raise ValueError("候选数或种子超出范围")
    required = required or candidate.get("_must_attach", False)
    url = cfg.SCENE_PRODUCTION_URL.rstrip("/")
    with httpx.Client(trust_env=False, timeout=httpx.Timeout(30, connect=3)) as client:
        try:
            profile, selection, width, height, info = prepare(
                client, url=url, routes=routes, candidate=candidate, seed=seed)
        except policy.ScopeRejected:
            raise
        except (ValueError, RuntimeError, OSError, httpx.HTTPError) as exc:
            if required:
                raise
            print(f"[新路线不可用] {type(exc).__name__}: {str(exc)[:160]}，沿用原路线")
            return None
        required = required or bool(selection.get("weak_stages"))
        brief = character_brief(candidate, card, seed, preserve_outfit=selection.get("preserve_outfit", False))
        folder = Path(output).resolve() / ("scene_" + uuid4().hex)
        data = folder / "数据"
        data.mkdir(parents=True)
        print(f"[自动出图] {profile.title}，任务目录：{folder}", flush=True)
        try:
            draft, prompts, repairs = _write_checked(writer, profile, selection, brief, width, height)
        except ValueError as exc:
            cli._write(data, "rejected.json", {"route": profile.id, "reason": str(exc)})
            if required:
                raise
            print(f"[新路线写作未通过] {str(exc)[:160]}，使用原路线重新写作")
            return None
        ticket = {field: candidate.get(field) for field in ("name", "name_en", "series", "series_en", "debut_date", "debut_year")}
        plan = dict(route=profile.id, selection=selection, identity=ticket, seed=seed, count=count, width=width,
                    height=height, url=url, prompts=prompts, repairs=repairs, brief=brief)
        cli._write(data, "draft.json", draft)
        cli._write(data, "plan.json", plan)
        return _render(client, folder, plan, scorer, info)


def resume(folder, scorer):
    """Recover only a local generation; do not select a new character or request text."""
    folder = Path(folder).resolve()
    plan = json.loads((folder / "数据" / "plan.json").read_text(encoding="utf-8"))
    if plan["url"] != cfg.SCENE_PRODUCTION_URL.rstrip("/"):
        raise ValueError("恢复必须使用原服务地址")
    profile = studio.routes.get_profile(plan["route"])
    if profile.id not in (*cfg.SCENE_PRODUCTION_POOL, "api", "anima_flow") or plan["selection"].get("manual_style"):
        raise ValueError("原任务的路线或画风不在自动池内")
    plan["selection"]["stages"] = tuple(plan["selection"]["stages"])
    if plan.get("identity"):
        current = _selection(profile, plan["identity"], plan["seed"], _assets())
        if current != plan["selection"]:
            raise ValueError("人物适配、底模范围或已验收权重已变化，请另开任务")
    elif any(plan["selection"].get(key) for key in ("actors", "character_lora")):
        raise ValueError("旧人物适配任务缺少身份信息，无法安全续跑")
    with httpx.Client(trust_env=False, timeout=httpx.Timeout(30, connect=3)) as client:
        probe = studio.probe_graph(profile, plan["selection"], seed=plan["seed"],
                                   width=plan["width"], height=plan["height"])
        info = cli._preflight(client, plan["url"], probe)
        return _render(client, folder, plan, scorer, info)


if __name__ == "__main__":
    import argparse
    from anima_pipeline.rendering import comfy_runner
    parser = argparse.ArgumentParser(description="恢复单个已保存的出图任务")
    parser.add_argument("--resume", type=Path, required=True)
    resume(parser.parse_args().resume, comfy_runner._score_image)
