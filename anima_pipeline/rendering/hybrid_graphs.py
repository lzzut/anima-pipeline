"""Compatibility adapter for callers supplying already-written MOSS and Anima prompts."""
from anima_pipeline.prompting import route_profiles
from anima_pipeline.rendering import scene_graphs


ROUTES = {name: route_profiles.get_profile(name).stages
          for name in ("moss_anima29", "moss_anima_base", "moss_anima38", "moss-gem")}


class HybridGraphError(ValueError):
    pass


def _text(value, key):
    if not isinstance(value, str) or not value.strip():
        raise HybridGraphError(f"{key} must be non-empty")
    return value.strip()


def build_moss_anima_graph(route, moss_prompt, anima_prompt, negative=None, seed=None,
                           width=768, height=1024, denoise=0.38, prefix="MOSS_Anima",
                           *, moss_negative=None, anima_negative=None):
    try:
        stages = ROUTES[route_profiles.get_profile(route).id]
        compiled = {
            "moss": dict(positive=_text(moss_prompt, "moss_prompt"),
                         negative=_text(negative if moss_negative is None else moss_negative, "moss_negative")),
            stages[1]: dict(positive=_text(anima_prompt, "anima_prompt"),
                            negative=_text(negative if anima_negative is None else anima_negative, "anima_negative")),
        }
        return scene_graphs.build_graph(stages, compiled, seed, width, height, denoise, prefix)
    except (KeyError, ValueError) as error:
        raise HybridGraphError(str(error)) from error


def build_moss_anima_from_draft(route, draft, seed, **kwargs):
    if not isinstance(draft, dict):
        raise HybridGraphError("draft must be an object")
    stage = draft.get("stages") if isinstance(draft.get("stages"), dict) else draft
    moss_prompt = stage.get("moss") or stage.get("moss_prompt")
    anima_prompt = stage.get("anima") or stage.get("gem") or stage.get("anima_prompt")
    for key in ("moss_negative", "anima_negative"):
        kwargs.setdefault(key, stage.get(key, draft.get(key)))
    return build_moss_anima_graph(route, moss_prompt, anima_prompt,
                                  stage.get("negative") or draft.get("negative"), seed, **kwargs)
