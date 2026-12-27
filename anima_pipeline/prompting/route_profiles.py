"""One route table for the scene selector, writing and rendering."""

from dataclasses import dataclass

from .scene_formats import STAGE_SPECS, writing_request
from .scene_assets import select, catalogs, auto_style_keys, is_auto_style


@dataclass(frozen=True)
class RouteProfile:
    id: str
    stages: tuple[str, ...]
    title: str
    aliases: tuple[str, ...] = ()
    denoise: float = 0.38
    style_only: bool = False
    mode: str = "auto"

    @property
    def requires_character_lora(self):
        return self.id in ("nova_xl", "animagine_xl")


def _route(key, stages, title, *aliases, **options):
    return RouteProfile(key, tuple(stages.split()), title, aliases, **options)


REGISTRY = (
    _route("api", "anima29", "Anima 2.9B · 原生 KSampler", "anima29"),
    _route("anima_flow", "flow", "Anima 2.9B · Flow", "flow"),
    _route("anima_base", "base", "Anima Base 1.0", "base"),
    _route("anima38", "anima38", "Anima 3.8B v1.1", "anima_38"),
    _route("gem", "gem", "Anima-Gem 3.8B", "anima38_gem", "A"),
    _route("krea", "krea", "Krea 2 Anime Turbo", "krea_anime_turbo"),
    _route("krea_turbo", "turbo", "Krea 2 Turbo"),
    _route("krea_raw", "raw", "Krea 2 Anime Raw"),
    _route("moss", "moss", "MOSS SFT", "moss_sft"),
    _route("moss_base", "layout", "MOSS Base · 布局", "moss_base_layout", mode="complex"),
    _route("moss_anime_turbo", "moss_turbo", "MOSS Anime Turbo"),
    _route("nova_xl", "nova_xl", "Nova Anime XL · 人物 LoRA"),
    _route("animagine_xl", "animagine_xl", "Animagine XL 4.0 Opt · 人物 LoRA"),
    _route("moss-krea", "moss krea", "MOSS SFT → Krea 2 Anime Turbo", "moss_krea"),
    _route("moss-gem", "moss gem", "MOSS SFT → Gem", "moss_gem", "C"),
    _route("krea-gem", "krea gem", "Krea 2 Anime Turbo → Gem", "krea_gem", "D"),
    _route("krea_anima29", "krea anima29", "Krea 2 Anime Turbo → Anima 2.9B", "krea-anima29"),
    _route("anima29_krea", "anima29 krea", "Anima 2.9B → Krea 2 Anime Turbo", "anima29-krea", denoise=0.35),
    _route("krea_moss", "krea moss", "Krea 2 Anime Turbo → MOSS SFT", "krea-moss", denoise=0.32),
    _route("moss_anima29", "moss anima29", "MOSS SFT → Anima 2.9B", "moss-anima29"),
    _route("moss_anima38", "moss anima38", "MOSS SFT → Anima 3.8B v1.1", "moss-anima38"),
    _route("moss_anima_base", "moss base", "MOSS SFT → Anima Base", "moss-anima-base"),
    _route("moss_base_layout_gem", "layout gem", "MOSS Base Layout → Gem", "F", mode="complex"),
    _route("krea_style_lora", "turbo", "Krea 2 Turbo · 专用画风", "B", style_only=True),
    _route("moss_style_lora", "moss", "MOSS SFT · 专用画风", "E", style_only=True),
    _route("anima_camera", "base", "Anima Base · RS 相机", "G", mode="camera"),
)
ROUTES = {profile.id: profile for profile in REGISTRY}
NAMES = {name.lower(): profile for profile in REGISTRY for name in (profile.id, *profile.aliases)}


def get_profile(name):
    if isinstance(name, RouteProfile):
        name = name.id
    if not isinstance(name, str) or name.lower() not in NAMES:
        raise ValueError(f"未登记的绘图路线：{name}")
    return NAMES[name.lower()]


def available_routes(*, manual_style=False):
    styles = catalogs()[1]
    return [profile.id for profile in REGISTRY
            if manual_style is True or not profile.style_only or auto_style_keys(profile, styles)]

def validate_selection(route, style_branch=None, style_lora=None, character_lora=None,
                       *, character=None, assets=None, style=None, manual_style=False, seed=0):
    profile = get_profile(route)

    if assets is None:
        assets = catalogs()
    stages, person, look = select(profile, *assets, character=character,
                                  character_lora=character_lora, style=style,
                                  style_lora=style_lora, style_branch=style_branch, seed=seed)
    explicit_style = (bool(style) and style != "none") or bool(style_lora)
    if look is not None and manual_style is not True and not is_auto_style(profile, look, assets[1]):
        raise ValueError("水粉、青年漫画及自定义画风仅手选，请显式点名画风")
    actors = {}
    if person and not profile.requires_character_lora:
        for stage in stages:
            actual = "anima29" if stage == "flow" else stage
            if actual in person["models"]:
                actors[stage] = person
        person = None
    return {"route_id": profile.id, "stages": stages, "character_lora": person, "actors": actors,
            "style_lora": look, "style_branch": "style_lora" if look else "none",
            "manual_style": bool(manual_style and look and explicit_style)}


def prompt_contract(route, style_branch=None, style_lora=None, character_lora=None, **kwargs):
    chosen = validate_selection(route, style_branch, style_lora, character_lora, **kwargs)
    specs = [dict(STAGE_SPECS[name], model=name) for name in chosen["stages"]]
    return {**chosen, "stages": specs, "stage_count": len(specs), "prompt_slicing_allowed": False,
            "stage_formats": [item["model"] for item in specs], "graph_route": chosen["route_id"],
            "rules": [item["writing"] for item in specs]}


def prompt_instruction(route, brief, style_branch=None, character_lora=None, style_lora=None,
                       *, width=768, height=1024, mode="auto", **kwargs):
    chosen = validate_selection(route, style_branch, style_lora, character_lora, **kwargs)
    return writing_request(brief, chosen["stages"], width, height,
                           style=chosen["style_lora"], character=chosen.get("actors") or chosen["character_lora"],
                           mode=get_profile(route).mode if mode == "auto" else mode)
