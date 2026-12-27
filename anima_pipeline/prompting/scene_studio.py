"""SceneStudio: validated selection, per-model writing and legacy draft replay."""
import re

from anima_pipeline.prompting import scene_identity

from . import route_profiles as routes
from . import scene_formats as formats
from ..rendering import scene_graphs, sdxl_graphs
from .scene_assets import catalogs, select, STYLE_PRESETS, is_auto_style

ROUTES = tuple(routes.ROUTES)
STAGES = {key: profile.stages for key, profile in routes.ROUTES.items()}
STYLES = ("none", *STYLE_PRESETS)


class SceneStudioError(ValueError):
    """Invalid route, draft, prompt, style, or graph argument."""


def _fail(message):
    raise SceneStudioError(message)


_LORA_RE = re.compile(r"(?:<\s*lora|\[\s*lora|\blora\s*[:：])", re.I)
_EN_NUM = {word: count for count, word in enumerate("one two three four five six seven eight nine ten".split(), 1)} | {"single": 1, "both": 2}
_CN_NUM = {char: count for count, char in enumerate("一二三四五六七八九十", 1)} | {"两": 2, "双": 2}
_EN_PEOPLE = re.compile(r'(?<![A-Za-z])(\d+|one|two|three|four|five|six|seven|eight|nine|ten|single|both)\s+(?:(?:adult|young|little|tall|short|beautiful|cute|asian|elderly|old|teen|teenage|small|big|blonde|brunette)\s+){0,3}(women|woman|girls|girl|ladies|lady|females?|men|man|boys|boy|males?|people|persons?|children|child|kids?|characters?|figures?|humans?|individuals?)(?![A-Za-z])', re.I)
_TAG_PEOPLE = re.compile(r'(?<![A-Za-z0-9])(\d+)(women|woman|girls|girl|ladies|lady|females?|men|man|boys|boy|males?|people|persons?|children|child|kids?|characters?|figures?|humans?|individuals?)(?![A-Za-z])', re.I)
_CN_PEOPLE = re.compile(r'([一二两双三四五六七八九十\d]+)\s*(?:名|位|个)?\s*(?:成年|年轻|小|可爱|高个)?\s*(女性|女人|女孩|女生|女士|姑娘|少女|女|男性|男人|男孩|男生|男士|少年|男|人物|人类|人|孩子|小孩|角色)')
_HAIR = re.compile(r'\b(?:blonde?|brunette|brown|black|red|ginger|auburn|pink|blue|green|purple|white|gr[ae]y|silver|orange|golden|yellow|teal|cyan|violet|magenta|colou?red|multicolou?red|ash|platinum|chestnut|burgundy|turquoise|lavender|maroon|navy|olive|beige|cream|ivory|amber|rose|scarlet|crimson|emerald|sapphire)\s+hair\b', re.I)
_MULTI = re.compile(r'\b(?:multiple|several|group\s+of|couple(?:\s+of)?)\s+(?:girls?|boys?|women|men|people|persons?|characters?)\b', re.I)


def _no_lora(value):
    if isinstance(value, str):
        if _LORA_RE.search(value):
            _fail("LoRA injection syntax is not allowed")
    elif isinstance(value, dict):
        for item in value.values():
            _no_lora(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _no_lora(item)


def _num(value):
    value = value.lower()
    if value.isdigit(): return int(value)
    if value in _EN_NUM: return _EN_NUM[value]
    if value in _CN_NUM: return _CN_NUM[value]
    if "十" in value:
        tens, ones = value.split("十", 1)
        return (_CN_NUM.get(tens, 1) if tens else 1) * 10 + (_CN_NUM.get(ones, 0) if ones else 0)
    return None


def _person_key(noun):
    word = noun.lower()
    return {"women": "woman", "men": "man", "people": "person", "children": "child",
            "ladies": "lady", "females": "female", "males": "male"}.get(word, word[:-1] if word.endswith("s") and word != "ss" else word)


def _check_people(label, text, people):
    if people > 1 and re.search(r"\bsolo\b|单人画面|独自一人", text, re.I): _fail(f"{label}: solo 与人数冲突")
    if people == 1 and (_MULTI.search(text) or "双人" in text): _fail(f"{label}: 多人描述与单人冲突")
    seen = {}
    for match in _TAG_PEOPLE.finditer(text):
        key, count = _person_key(match[2]), int(match[1])
        if key in seen and seen[key] != count: _fail(f"{label}: 人数描述相互矛盾")
        seen[key] = count
    if seen and sum(seen.values()) != people: _fail(f"{label}: 人数与目标 {people} 不匹配")
    placed = 0
    side = r"\s*(?:is\s+)?(?:(?:sitting|standing|seated|positioned|placed|located|sits?|stands?)\s+)?(?:(?:on|at)\s+(?:the\s+)?)?(?:far\s+)?(?:left|right)\b|\s*(?:在|位于|站|坐)?\s*(?:画面)?(?:左侧|右侧|左边|右边)"
    for pattern in (_EN_PEOPLE, _CN_PEOPLE):
        for match in pattern.finditer(text):
            count = _num(match[1])
            if not count:
                continue
            if re.match(side, text[match.end():], re.I) or re.search(
                    r"(?:左侧|右侧|左边|右边|(?:on|at)\s+(?:the\s+)?(?:left|right))\s*[,，:：]*$", text[:match.start()], re.I):
                placed += count
                if placed > people: _fail(f"{label}: 人数与场景冲突")
                continue
            if count > people or (count != people and re.search(r"(?:exactly|a total of|总共|恰好|共计)\s*$", text[:match.start()], re.I)):
                _fail(f"{label}: 人数与场景冲突")


def _check_hair(tags, people):
    if people > 1 and any(_HAIR.search(tag.replace("_", " ").replace("-", " ")) for tag in tags):
        _fail("多人发色应按主体写入各自的关系描述，不能写进共用标签")


def _tokens(phrases):
    if isinstance(phrases, (list, tuple, set)): phrases = ",".join(str(item) for item in phrases)
    if phrases is None: return []
    out = []
    for token in re.split(r'[,，;；、\n]+', str(phrases)):
        token = re.sub(r'^\s*(?:negative|positive)(?:\s*prompt)?\s*[:：]\s*', '', token.strip(), flags=re.I)
        token = re.sub(r'^[\(\[\{]\s*|\s*[\)\]\}]$', '', token)
        token = re.sub(r':\s*[\d.]+\s*$', '', token).strip()
        token = re.sub(r'\s+', ' ', token).lower()
        if token: out.append(token)
    return out


def _check_contradiction(positives, negative, people):
    pos, neg = _tokens(positives), _tokens(negative)
    overlap = set(pos) & set(neg)
    if overlap: _fail("正负向存在完全相同的词项：" + ", ".join(sorted(overlap)))
    for term in neg:
        if (people == 1 and term in {"solo", "single person", "one person"}) or (
                people > 1 and term in {"multiple people", "group of people"} or (term == "multiple girls" and any(re.search(r"\b[2-9]girls\b", tag) for tag in pos))):
            _fail("负向提示词会排除所需人数")
    phrases = [term for term in neg if len(term.split()) > 1]
    for token in pos:
        for term in phrases:
            match = re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", token)
            if match and not re.search(r"(?:\bno|\bnot|\bwithout|\bfree\s+of|\bavoid(?:ing)?)\s+(?:\w+\s+){0,2}$", token[:match.start()]):
                _fail(f"正向包含负向排除的属性：{term}")


def _read_text(value, key):
    if not isinstance(value, str): _fail("%s must be a string" % key)
    value = value.strip()
    if not value: _fail("%s must not be empty" % key)
    return value


def _read_tags(value):
    if not isinstance(value, list): _fail("gem_tags must be a list")
    if not value: _fail("gem_tags must not be empty")
    tags = []
    for item in value:
        if not isinstance(item, str): _fail("gem_tags must contain strings")
        tag = item.strip()
        if not tag: _fail("gem_tags must not contain empty strings")
        if "#" in tag: _fail("gem_tags must not contain '#'")
        if "\n" in tag or "\r" in tag: _fail("gem_tags must be single-line")
        if "," in tag or "，" in tag:
            _fail("gem_tags 每项只写一个标签")
        if tag not in tags:
            tags.append(tag)
    return tags



def _gradient_bound(text, *, roots, color):
    part = r"(?:roots?|crown|top of (?:her |the )?head)" if roots else r"(?:tips?|ends?)"
    point = r"(?:头顶|发顶|发根)" if roots else r"(?:发梢|发尾|发尖)"
    tone = r"(?:red|crimson|scarlet|vermilion)" if color == "red" else r"(?:white|ivory)"
    shade = "红" if color == "red" else "白"
    pattern = (
        rf"\b{tone}\s+(?:(?:hair|at|the|her|on|from)\s+){{0,4}}{part}\b|"
        rf"\b{part}\s+(?:(?:are|is|in|of|a|deep|pure|bright|vivid)\s+){{0,4}}{tone}\b|"
        rf"{shade}色?(?:的)?{point}|{point}[呈为是的从由处带亮鲜正深纯雪银火赤朱橙酒猩绯艳浅粉色]*{shade}"
    )
    return bool(re.search(pattern, text.replace("-", " ").replace("_", " "), re.I))


def _review(draft, stages, compiled, brief):
    people = draft["people"]
    scene_identity.validate_identity(brief, stages, compiled, people)
    bind_gradient = scene_identity.is_changli(brief)
    for stage in stages:
        entry = compiled[stage]
        text = entry["positive"]
        _no_lora(entry)
        _check_people(stage, text, people)
        tags = draft[stage].get("tags")
        if tags:
            _check_hair(tags.split(","), people)
        if entry["negative"]:
            _check_contradiction([text], entry["negative"], people)
        if people == 1 and (bind_gradient or (not brief and scene_identity.is_changli(text))):
            if (_gradient_bound(text, roots=True, color="white") or
                    _gradient_bound(text, roots=False, color="red")):
                _fail("长离形象要求红色发根逐渐过渡到白色发梢")
            if not (_gradient_bound(text, roots=True, color="red") and
                    _gradient_bound(text, roots=False, color="white")):
                _fail("缺少长离的发色绑定，请明确写红色发根渐变到白色发梢，或 red roots fading to white tips")


def _legacy(draft, route):
    profile = routes.get_profile(route)
    if profile.id not in {"gem","krea","moss","krea-gem","moss-gem","moss-krea"}:
        return None
    if not all(isinstance(draft.get("gem_tags" if stage == "gem" else stage),
                          list if stage == "gem" else str) for stage in profile.stages):
        return None
    return _compile_legacy(draft, profile.stages)


def _compile_legacy(draft, stages):
    if not isinstance(draft, dict): _fail("draft must be a dict")
    _no_lora(draft)
    if "error" in draft:
        _fail("场景简报存在冲突，请检查人数、服装、取景或光照约束")
    if "people" not in draft: _fail("missing field: people")
    people = draft["people"]
    if isinstance(people, bool) or not isinstance(people, int) or people < 1: _fail("people must be a positive integer")
    fields = tuple(key for stage in stages for key in (("gem_tags", "gem_scene") if stage == "gem" else (stage,)))
    if stages != ("krea",):
        fields += ("negative",)
    for key in fields:
        if key not in draft: _fail("missing field for route %s: %s" % (stages, key))
    tags, values = None, {}
    if set(draft) - set(fields) - {"people"}:
        _fail("草稿含本路线以外的字段，请按所选路线提供草稿")
    if "gem_tags" in fields: tags = _read_tags(draft["gem_tags"])
    for key in ("gem_scene", "krea", "moss", "negative"):
        if key in fields: values[key] = _read_text(draft[key], key)
    checks = ([("gem_tags", ", ".join(tags))] if tags is not None else []) + [(k, values[k]) for k in ("gem_scene", "krea", "moss") if k in values]
    for label, text in checks: _check_people(label, text, people)
    if tags is not None: _check_hair(tags, people)
    out = {}
    for stage in stages:
        if stage == "gem": out["gem"] = "%s\nDescription: %s" % (", ".join(tags), values["gem_scene"])
        elif stage == "krea": out["krea"] = values["krea"]
        else: out["moss"] = values["moss"]
    if "negative" in fields:
        out["negative"] = values["negative"]
        _check_contradiction([out[stage] for stage in stages], out["negative"], people)
    return out



def _verified_selection(route, selection=None, *, style=None, seed=0):
    profile = routes.get_profile(route)
    chosen = selection or routes.validate_selection(profile, style=style, seed=seed)
    if not isinstance(chosen, dict):
        _fail("已选择的路线参数无效")
    if chosen.get("route_id") != profile.id:
        _fail("路线和已选择的模型不一致")
    look = chosen.get("style_lora")
    if profile.style_only and not look:
        _fail("画风专线必须选择兼容的画风（内置项可自动准入，其余仅手选）")
    if look is not None and chosen.get("manual_style") is not True:
        if not is_auto_style(profile, look):
            _fail("画风及画风专线仅允许用户显式手选，或自动选用获准的内置画风")
    return profile, chosen


def writing_request(brief, route, *, width=768, height=1024, mode="auto", selection=None, seed=0):
    profile, selected = _verified_selection(route, selection, seed=seed)
    _no_lora(brief)
    return formats.writing_request(brief, selected["stages"], width, height,
                                   mode=profile.mode if mode == "auto" else mode,
                                   style=selected["style_lora"], character=selected.get("actors") or selected["character_lora"])


def compile_prompts(draft, route, *, width=768, height=1024, selection=None, brief="", replay=True, seed=0):
    profile, chosen = _verified_selection(route, selection, seed=seed)
    if not isinstance(draft, dict):
        _fail("草稿必须是 JSON 对象")
    if "error" in draft:
        _fail("模型报告场景冲突，请修正简报")
    _no_lora(draft)
    stages = tuple(chosen["stages"])
    style = chosen["style_lora"]
    if replay and not chosen.get("actors"):
        previous = _legacy(draft, profile.id)
        if previous is not None:
            return previous
    result = formats.compile_prompts(draft, stages, width, height,
                                     character=chosen.get("actors") or chosen["character_lora"], style=style)
    _review(draft, stages, result, brief)
    return result


def build_graph(prompts, route, seed, width=768, height=1024, denoise=None, style=None,
                prefix="SceneStudio", *, selection=None, camera=None):
    profile, chosen = _verified_selection(route, selection, style=style, seed=seed)
    stages = chosen["stages"]
    look = chosen["style_lora"]
    if profile.requires_character_lora:
        person = chosen["character_lora"]
        fields = prompts[profile.id]
        return sdxl_graphs.build_sdxl_graph(
            profile.id, fields["positive"], fields["negative"], seed, width=width, height=height,
            character_lora=person["file"], character_weight=person["weight"],
            character_clip=person["clip_weight"], style_lora=look["file"] if look else None,
            style_weight=look["weight"] if look else 0.6, style_clip=look["clip_weight"] if look else 0,
            triggers_compiled=True, prefix=prefix+"/final")
    if any(isinstance(value, str) for value in prompts.values()):
        if profile.id not in {"gem", "moss", "krea", "krea-gem", "moss-gem", "moss-krea"}:
            _fail("旧格式只能回放原六条路线")
        converted = {}
        for stage in stages:
            key = "krea" if stage == "turbo" else stage
            body = _read_text(prompts.get(key), key)
            if look and stage == look["stage"]:
                trigger = look["trigger"]
                if look["position"] == "prefix" and not body.startswith(trigger):
                    body = trigger + " " + body
                elif look["position"] == "suffix" and not body.endswith(trigger):
                    body = body + ", " + trigger
            converted[stage] = dict(positive=body, negative=prompts.get("negative", ""))
        prompts = converted
    _no_lora(prompts)
    return scene_graphs.build_graph(stages, prompts, seed, width, height,
                                    profile.denoise if denoise is None else denoise,
                                    prefix, style=look, camera=camera, characters=chosen.get("actors"))


def probe_graph(route, selection, **options):
    compiled = {stage: dict(positive="preview", negative="preview") for stage in selection["stages"]}
    if "layout" in compiled:
        compiled["layout"].update(boxes=[dict(x=0, y=0, width=16, height=16, metadata={"desc":"preview"})],
                                  character_boxes="1")
    return build_graph(compiled, route, selection=selection, **options)
