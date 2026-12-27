"""Serial checkpointed candidate rendering for SceneStudio batches."""
import hashlib
import json
import math
import shutil
from pathlib import Path

DATA_DIRECTORY = "数据"
CANDIDATE_DIRECTORY = "候选"
IMAGE_DIRECTORY = "图片"
SELECTED_DIRECTORY = "选中"
SELECTED_FILENAME = "final.png"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
ALLOWED_COUNTS = (1, 3, 5)
STATE_STATUSES = ("pending", "submitting", "submitted", "completed")


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _task_signature(profile, selection, prompts, seed, count, width, height):
    payload = {
        "route": profile.id,
        "denoise": getattr(profile, "denoise", None),
        "selection": selection,
        "prompts": prompts,
        "seed": seed,
        "count": count,
        "width": width,
        "height": height,
    }
    return hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()


def _load_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise RuntimeError(f"无法读取文件：{path.name}") from error


def _write_json(folder, name, data, cli):
    temporary = folder / (name + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(folder / name)


def _valid_score(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except (OverflowError, TypeError, ValueError):
        return None
    if not math.isfinite(number) or number < 1.0 or number > 5.0:
        return None
    return number


def _score_image(path, scorer):
    try:
        value = scorer(str(path))
    except Exception as error:
        return None, f"{type(error).__name__}: {error}"
    score = _valid_score(value)
    if score is None:
        return None, f"评分无效：{value!r}"
    return score, None


def _file_digest(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while True:
            block = stream.read(1024 * 1024)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def _png_valid(path):
    if not path.is_file() or path.is_symlink():
        return False
    try:
        with path.open("rb") as stream:
            return stream.read(8) == PNG_MAGIC
    except OSError:
        return False


def _verify_completed(state, final_path, expected_relative):
    if state.get("final") != expected_relative:
        raise RuntimeError("候选图片路径与状态记录不一致，拒绝替换")
    if not _png_valid(final_path):
        raise RuntimeError("候选图片缺失或不是有效 PNG，拒绝替换")
    recorded = state.get("sha256")
    if not isinstance(recorded, str) or recorded != _file_digest(final_path):
        raise RuntimeError("候选图片摘要与状态记录不一致，拒绝替换")


def _build_graph(*, studio, cli, prompts, profile, selection, candidate_seed, width, height, prefix, info):
    graph = studio.build_graph(
        prompts,
        profile.id,
        seed=candidate_seed,
        width=width,
        height=height,
        denoise=getattr(profile, "denoise", None),
        prefix=prefix,
        selection=selection,
    )
    cli._adapt_paths(graph, info)
    return graph


def _fetch_images(*, client, url, prompt_id, candidate_dir, final_path, graph, cli, stage_count):
    history = cli._wait_history(client, url, prompt_id)
    cli._save_images(client, url, history, candidate_dir, graph)
    if stage_count > 1 and not _png_valid(candidate_dir / "base.png"):
        raise RuntimeError("缺少双采底图 base.png")
    staged_final = candidate_dir / "final.png"
    if not _png_valid(staged_final):
        raise RuntimeError("缺少有效的最终 PNG")
    final_path.parent.mkdir(parents=True, exist_ok=True)
    staged_final.replace(final_path)
    if not _png_valid(final_path):
        raise RuntimeError("最终 PNG 落盘校验失败")
    return _file_digest(final_path)


def render_candidates(*, client, url, profile, selection, prompts, seed, count, width, height, folder, scorer, info, studio, cli) -> dict:
    if isinstance(count, bool) or not isinstance(count, int) or count not in ALLOWED_COUNTS:
        raise ValueError("count 仅支持 1、3、5")
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
        raise ValueError("seed 必须是非负整数")
    if not callable(scorer):
        raise ValueError("scorer 必须可调用")
    if not isinstance(selection, dict) or not isinstance(prompts, dict):
        raise ValueError("selection 与 prompts 必须是映射")
    if selection.get("route_id") != profile.id:
        raise ValueError("profile 与 selection 的路线不一致")
    stages = selection.get("stages")
    if not isinstance(stages, (tuple, list)) or len(stages) not in (1, 2):
        raise ValueError("selection 必须包含一个或两个阶段")
    stage_count = len(stages)
    try:
        task_hash = _task_signature(profile, selection, prompts, seed, count, width, height)
    except (TypeError, ValueError) as error:
        raise ValueError("selection、prompts 或参数无法序列化") from error
    task_root = Path(folder).resolve()
    if task_root.exists() and not task_root.is_dir():
        raise ValueError("folder 必须是目录")
    normalized_url = url.rstrip("/")

    try:
        data_dir = task_root / DATA_DIRECTORY
        candidates_root = data_dir / CANDIDATE_DIRECTORY
        images_dir = task_root / IMAGE_DIRECTORY
        selected_dir = task_root / SELECTED_DIRECTORY
        for directory in (task_root, data_dir, candidates_root, images_dir, selected_dir):
            directory.mkdir(parents=True, exist_ok=True)
        candidate_results = []
        scoring_failures = []
        for index in range(1, count + 1):
            candidate_seed = seed + (index - 1) * stage_count
            candidate_name = f"{index:02d}"
            candidate_dir = candidates_root / candidate_name
            final_path = images_dir / f"{candidate_name}.png"
            expected_relative = f"{IMAGE_DIRECTORY}/{candidate_name}.png"
            prefix = f"SceneBatch/{task_hash[:12]}/{candidate_name}"
            params = {
                "task": task_hash,
                "candidate": index,
                "route": profile.id,
                "denoise": getattr(profile, "denoise", None),
                "seed": candidate_seed,
                "base_seed": seed,
                "stage_count": stage_count,
                "count": count,
                "width": width,
                "height": height,
                "prefix": prefix,
                "selection": selection,
                "prompts": prompts,
            }
            if candidate_dir.exists() and not candidate_dir.is_dir():
                raise RuntimeError(f"候选目录不是目录：{candidate_name}")
            existing_entries = list(candidate_dir.iterdir()) if candidate_dir.is_dir() else []
            state_path = candidate_dir / "state.json"
            params_path = candidate_dir / "params.json"
            state = None
            if state_path.exists():
                if not params_path.is_file():
                    raise RuntimeError(f"候选 {candidate_name} 缺少参数文件，拒绝复用")
                stored_params = _load_json(params_path)
                if _canonical(stored_params) != _canonical(params):
                    raise RuntimeError(f"候选 {candidate_name} 的参数与本次任务不一致，拒绝复用或覆盖")
                state = _load_json(state_path)
                if (not isinstance(state, dict) or state.get("task") != task_hash
                        or state.get("candidate") != index
                        or state.get("status") not in STATE_STATUSES):
                    raise RuntimeError(f"候选 {candidate_name} 的状态不属于本次任务")
                if state.get("prompt_id") is not None and (
                        not isinstance(state.get("prompt_id"), str) or not state.get("prompt_id")):
                    raise RuntimeError(f"候选 {candidate_name} 的 prompt_id 无效")
            elif existing_entries:
                raise RuntimeError(f"候选 {candidate_name} 缺少状态文件但已有产物，无法确认是否提交")

            prompt_id = state.get("prompt_id") if state is not None else None
            final_present = final_path.exists() or final_path.is_symlink()
            need_retrieve = False
            if state is not None and state.get("status") == "completed":
                if final_present:
                    _verify_completed(state, final_path, expected_relative)
                    score = _valid_score(state.get("score"))
                    if score is None:
                        score, score_error = _score_image(final_path, scorer)
                        if score is None:
                            scoring_failures.append(f"{candidate_name}: {score_error}")
                        state["score"] = score
                        state["score_error"] = score_error
                        _write_json(candidate_dir, "state.json", state, cli)
                    candidate_results.append({
                        "path": str(final_path.resolve()),
                        "score": score,
                        "seed": candidate_seed,
                        "prompt_id": prompt_id,
                    })
                    continue
                if not prompt_id:
                    raise RuntimeError(f"候选 {candidate_name} 已完成但图片缺失且无 prompt_id，无法取回")
                need_retrieve = True
                state["score"] = None
                state["score_error"] = None
            elif prompt_id:
                need_retrieve = True
            elif state is not None and state.get("status") == "submitting":
                raise RuntimeError(f"候选 {candidate_name} 提交状态不明（缺少 prompt_id），请人工核查，不会自动重发")
            elif state is not None and state.get("status") == "submitted":
                raise RuntimeError(f"候选 {candidate_name} 已标记提交但缺少 prompt_id，请人工核查，不会自动重发")
            elif state is not None:
                if final_present or (candidate_dir / "base.png").exists() or (candidate_dir / "final.png").exists():
                    raise RuntimeError(f"候选 {candidate_name} 存在未登记图片，拒绝覆盖或复用")
            elif final_present:
                raise RuntimeError(f"候选 {candidate_name} 存在未登记图片，拒绝覆盖或复用")

            graph = _build_graph(
                studio=studio, cli=cli, prompts=prompts, profile=profile, selection=selection,
                candidate_seed=candidate_seed, width=width, height=height, prefix=prefix, info=info,
            )
            if need_retrieve:
                if _load_json(candidate_dir / "graph.json") != graph:
                    raise RuntimeError(f"候选 {candidate_name} 的工作流已变更，不能自动取回")
            else:
                candidate_dir.mkdir(parents=True, exist_ok=True)
                _write_json(candidate_dir, "graph.json", graph, cli)
                _write_json(candidate_dir, "params.json", params, cli)
                if state is None:
                    state = {
                        "task": task_hash,
                        "candidate": index,
                        "status": "pending",
                        "prompt_id": None,
                        "score": None,
                        "score_error": None,
                    }
                state["status"] = "pending"
                state["prompt_id"] = None
                state["score"] = None
                state["score_error"] = None
                _write_json(candidate_dir, "state.json", state, cli)
                cli._ensure_idle(client, normalized_url)
                state["status"] = "submitting"
                _write_json(candidate_dir, "state.json", state, cli)
                reply = cli._post(
                    client,
                    normalized_url,
                    "/prompt",
                    {"prompt": graph, "client_id": f"scene-batch-{task_hash[:16]}-{candidate_name}"},
                )
                prompt_id = reply.get("prompt_id") if isinstance(reply, dict) else None
                if not isinstance(prompt_id, str) or not prompt_id:
                    raise RuntimeError(f"候选 {candidate_name} 提交结果缺少 prompt_id，提交状态不明，请人工核查，不会自动重发")
                state["prompt_id"] = prompt_id
                state["status"] = "submitted"
                _write_json(candidate_dir, "state.json", state, cli)
            digest = _fetch_images(
                client=client, url=normalized_url, prompt_id=prompt_id, candidate_dir=candidate_dir,
                final_path=final_path, graph=graph, cli=cli, stage_count=stage_count,
            )
            state.update({
                "status": "completed",
                "prompt_id": prompt_id,
                "final": expected_relative,
                "sha256": digest,
                "score": None,
                "score_error": None,
            })
            _write_json(candidate_dir, "state.json", state, cli)
            score, score_error = _score_image(final_path, scorer)
            if score is None:
                scoring_failures.append(f"{candidate_name}: {score_error}")
            state["score"] = score
            state["score_error"] = score_error
            _write_json(candidate_dir, "state.json", state, cli)
            candidate_results.append({
                "path": str(final_path.resolve()),
                "score": score,
                "seed": candidate_seed,
                "prompt_id": prompt_id,
            })

        best_score = None
        best_candidate = None
        for item in candidate_results:
            item_score = item["score"]
            if item_score is not None and (best_score is None or item_score > best_score):
                best_score = item_score
                best_candidate = item
        selected_path = selected_dir / SELECTED_FILENAME
        if best_candidate is None:
            if selected_path.is_file() or selected_path.is_symlink():
                selected_path.unlink()
            details = "；".join(scoring_failures)
            message = "所有候选均无有效评分，未选择胜出图"
            if details:
                message = message + "：" + details
            raise RuntimeError(message)
        if selected_path.is_symlink():
            selected_path.unlink()
        shutil.copyfile(best_candidate["path"], selected_path)
        return {
            "winner": str(selected_path.resolve()),
            "score": best_score,
            "candidates": candidate_results,
        }
    except RuntimeError:
        raise
    except Exception as error:
        raise RuntimeError(f"候选出图失败：{type(error).__name__}: {error}") from error
