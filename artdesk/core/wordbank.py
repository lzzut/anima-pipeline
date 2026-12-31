"""Compose offline word cards into stage-specific, ready-to-render prompts."""

import math
import re

from . import gender, offline, palette
from .lexicon import INDOORS, WORDS, INTERACTIONS
from ..pose import ensemble, skeleton

_INDOOR_LIGHT_MAP = {
    "moon": ("窗边月光", "窗外清冷月光透入室内", "cool moonlight streaming through the windows", "window moonlight, indoor night"),
    "dusk": ("窗边暮光", "低角度黄昏暖光斜照进室内", "warm low dusk light slanting through the windows", "window sunset light, warm"),
    "morning": ("窗边晨光", "清晨柔和日光透过窗户洒入室内", "soft morning sunlight filtering through the windows", "window morning light, soft"),
    "noon": ("窗边日光", "明亮午间日光透过高窗照亮室内", "bright midday daylight entering through tall windows", "window daylight, bright"),
}
_LIGHTING_MOODS = frozenset({
    "moonlit", "snowy", "warm_night", "station_glow", "sunset", "twilight", "snow_dusk",
    "warm_window", "sunrise", "window_light", "dappled", "curtain_light", "shoji_light",
    "amber", "rainy", "wet_overcast", "epic", "tense", "stark", "lonely", "romantic",
    "cozy", "mysterious",
})


def _has_explicit_light(form):
    mix = form.get("mix") if isinstance(form.get("mix"), dict) else {}
    return bool(form.get("light") or mix.get("illumination") or mix.get("mood") in _LIGHTING_MOODS)


def choose_interaction(form):
    selected = form.get("interaction")
    if selected:
        if not isinstance(selected, str) or selected not in INTERACTIONS:
            raise ValueError("请重新点选双人互动")
        return selected
    place = form["place"]
    if place in {"bookstore", "library", "classroom"}:
        return "read"
    if place in {"cafe", "teahouse", "bakery", "hotel_suite"}:
        return "tea"
    if form["weather"] == "rain" and place not in INDOORS:
        return "umbrella"
    if place in {"garden", "meadow", "wisteria", "rose_garden", "flower_garden", "greenhouse"}:
        return "flower"
    if place in {"bridge","ginkgo","street","park","bamboo","gates","arcade","station"}:
        return "follow"
    if place in {"observatory","terrace","clocktower","seaside","pier","fireworks","shore"}:
        return "point"
    return "listen"


def coordinate(form):
    edits = []
    def adjust(key, value, reason):
        if form[key] != value:
            form[key] = value
            edits.append(reason)
    if form["people"] == 2:
        form["interaction"] = "" if form.get("skeleton") else choose_interaction(form)
        form["pose"] = ""
        if form["interaction"] in {"race", "follow","flower"}:
            adjust("framing", "full", "为双人动作留出全身空间")
        elif form["framing"] == "portrait":
            adjust("framing", "waist", "双人互动需要容纳双方和共同焦点")
        if form["interaction"] == "umbrella" and form["weather"] == "clear":
            adjust("weather", "rain", "一起避雨使用雨景")
    action, framing = form["pose"], form["framing"]
    if not isinstance(form["mix"], dict):
        raise ValueError("词条选择无效，请重新点选")
    mood = form["mix"].get("mood")
    space = form["mix"].get("space")
    if form["mix"].get("motion") == "still" and action in ("running", "walking"):
        form["mix"] = {key: term for key, term in form["mix"].items() if key != "motion"}
        edits.append("行走或奔跑时取消衣发静止")
    if form["angle"] == "high" and space == "low_view":
        form["mix"] = {key: term for key, term in form["mix"].items() if key != "space"}
        edits.append("俯视机位取消低视角空间词条")
    elif framing == "portrait" and space in ("horizon", "low_view"):
        form["mix"] = {key: term for key, term in form["mix"].items() if key != "space"}
        edits.append("肖像特写取消广域空间词条")
    if action in ("tiptoeing", "balancing", "curtsying", "knee", "kneeling", "stepping", "running",
                  "crossed", "hugknees", "sitting", "crouching", "lying", "reclining", "stretching"):
        if framing not in ("", "full"):
            adjust("framing", "full", "为完整展示动作改用全身构图")
    elif framing == "portrait" and action in ("cup", "waving", "fan", "umbrella", "hips", "behind", "spreading"):
        adjust("framing", "waist", "为手势保留空间")
    if mood in ("moonlit", "snowy", "warm_night", "station_glow") and form["light"] in ("dusk","noon","morning"):
        adjust("light", "", "沿用夜景氛围的光线")
    if form["theme"] == "kimono" and form["place"] == "market":
        adjust("place", "temple", "和服改用寺院庭园")
    if mood in ("sunset", "twilight", "snow_dusk", "warm_window") and form["light"] in ("moon","morning","noon"):
        adjust("light", "", "沿用暮色氛围的光线")
    if mood in ("sunrise", "window_light", "dappled", "curtain_light", "shoji_light", "amber") and form["light"] in ("moon", "dusk"):
        adjust("light", "", "沿用白昼氛围的光线")
    if mood in ("rainy","wet_overcast","station_glow") and form["weather"] == "clear":
        adjust("weather", "rain", "雨景改用细雨")
    if mood in ("snowy","snow_dusk") and form["weather"] in ("rain","clear"):
        adjust("weather", "", "沿用雪景天气")
    return edits


def selected_words(form):
    words = {key: WORDS[key][form[key]] for key in offline.OPTIONS if form[key]}
    if "theme" in words:
        words["theme"] = gender.theme_entry(form, offline._people(form), form["theme"], words["theme"])
    card = form.get("identity_card")
    if card and card.get("outfit") and form["theme"] in ("", "original"):
        words["theme"] = ("原装", card["outfit"], "wearing " + card["outfit_en"], "original outfit")
    if "weather" in words and form["place"] in INDOORS:
        label, zh, en, tags = words["weather"]
        words["weather"] = (label, "窗外" + zh, en + " outside the windows", tags)
    if "light" in words and form["place"] in INDOORS and form["light"] in _INDOOR_LIGHT_MAP:
        words["light"] = _INDOOR_LIGHT_MAP[form["light"]]
    control=form.get("skeleton")
    view=skeleton.direction(control)
    if view:
        words["angle"]=view
        if abs(control["yaw"])>=125:
            words.pop("expression",None)
        if control["preset"]=="turn" and (abs(control["yaw"])<65 or abs(control["yaw"])>=155):
            words["pose"]=("转身","身体自然舒展","with a relaxed stance","relaxed posture")
        if control.get("rig"):
            baseline=skeleton.preset(control["preset"])
            if any(math.dist(point,[baseline[index][0]*.75,baseline[index][1],0])>.05
                   for index,point in enumerate(control["rig"])):
                words["pose"]=("自定姿势","四肢与参考骨架保持一致","posing naturally as in the guide","natural pose")
    return words


def brief(form):
    people = form["people"]
    title = ""
    if people == 1 and form["name"] and form["series"]:
        title = f"指定角色：{form['name']}；{form['series']}\n"
    labels = [row[0] + "：" + row[1] for row in selected_words(form).values()]
    if form.get("interaction"):
        labels.append("互动：" + INTERACTIONS[form["interaction"]][0])
    return title + "，".join(filter(None, [offline._zh_cast(form, people, False), *labels, form["notes"]])) + "。"


def _unique(parts):
    return ", ".join(dict.fromkeys(tag.strip() for fragment in parts for tag in fragment.split(",") if tag.strip()))


def _chinese(form, words, people, stage):
    actor = offline._zh_cast(form, people, False)
    clauses = [actor, *(words[key][1] for key in ("theme", "expression", "pose", "framing", "angle", "place", "weather", "light")
                       if key in words)]
    if form.get("native_variant") == "robin_summeretto":
        clauses.append("知更鸟的原生脸部与晴歌变装造型保持一致，保留脸型、眼睛、光环和星形脸部标记")
    if not skeleton.direction(form.get("skeleton")) and form.get("identity_card", {}).get("view_zh") and form["angle"] not in ("side", "high", "low"):
        clauses.append(form["identity_card"]["view_zh"])
    if stage == "layout":
        clauses.append("人物与所在区域对应，面部不被前景遮挡")
    if form["framing"] == "waist" and form["pose"] in ("standing","turn") and not form["notes"]:
        clauses.append("上臂顺着身侧放松，衣袖从下缘出画")
    rear=abs((form.get("skeleton") or {}).get("yaw",0))>=125
    if rear:
        clauses.append("环境光勾勒后发、肩背和衣料轮廓")
    elif not _has_explicit_light(form):
        clauses.append("环境光落在发丝和肩头，面部暗处保留柔和反光")
    clauses.append(form["notes"])
    return "日系动画画面中，" + "。".join(part.rstrip("。，") for part in clauses if part) + "。"


def _english(form, words, people, trigger):
    actor = offline._cast_en(form, people, False)
    if trigger and trigger.casefold() == form["name_en"].casefold():
        actor = "the character"
        if form["series_en"]:
            actor += " from " + form["series_en"]
        if form["traits_en"]:
            actor += " with " + form["traits_en"]
    parts = [actor, *(words[key][2] for key in ("theme","pose","expression") if key in words)]
    if form.get("native_variant") == "robin_summeretto":
        parts.insert(1, "in the Summeretto variant with the original Robin face and halo")
    if skeleton.direction(form.get("skeleton")):
        parts.insert(1, words["angle"][2])
    lead = "The scene shows " + ", ".join(parts) + "."
    setting = [words[key][2] for key in ("place", "weather", "light") if key in words]
    if setting:
        lead += " " + "; ".join(setting) + "."
    if form["framing"] == "waist" and form["pose"] in ("standing","turn") and people == 1 and not form["notes_en"]:
        possessive = gender.possessive(form, people)
        lead += " " + possessive.capitalize() + " arms rest at " + possessive + " sides with sleeves extending through the lower edge."
    return lead


def _duo(form, words, stage, section):
    figures=(form.get("skeleton") or {}).get("figures")
    if figures:
        (left_action,left_move),(right_action,right_move)=[ensemble.action(figure,figures) for figure in figures]
        left_action=left_action.removeprefix("人物")
        right_action=right_action.removeprefix("人物")
        zh_prop,en_prop=skeleton.proportion_note(figures)
        scene="双人自然互动，同一空间中按姿态与视线联系。"+zh_prop
        spatial="Both share the same environment and lighting. "+en_prop
        left_move="is "+left_move
        right_move="is "+right_move
    else:
        _, left_action, right_action, scene, left_move, right_move, spatial = INTERACTIONS[form["interaction"]]
    first_place,second_place=[skeleton.position(actor,figures) for actor in figures] if figures else (("左侧","left"),("右侧","right"))
    left = offline._zh_person(form, "name", "series", "traits", False)
    right = offline._zh_person(form, "name2", "series2", "traits2", False)
    if stage in ("layout", "moss"):
        if stage == "layout":
            for box, person, move in zip(section["boxes"], (left, right), (left_action, right_action)):
                box["metadata"]["desc"] = person + "，" + move
        subjects = ["日系动画双人同框，同一个连续场景中的自然抓拍", scene,
                    "画面"+first_place[0]+"是" + left + "。" + (form["name"] or "左侧人物") + left_action,
                    "画面"+second_place[0]+"是" + right + "。" + (form["name2"] or "右侧人物") + right_action]
        subjects.extend(words[key][1] for key in ("theme","expression","framing","angle","place","weather","light") if key in words)
        subjects.extend(["环境光勾勒两人轮廓，避免肢体重叠" if figures else "两人肩线高低不同，脸部都清晰可见，环境光照亮脸颊", form["notes"]])
        section["prompt"] = "。".join(term.rstrip("。，") for term in subjects if term) + "。"
        return
    left_en = offline._en_person(form, "name_en", "series_en", "traits_en", False)
    right_en = offline._en_person(form, "name2_en", "series2_en", "traits2_en", False)
    subjects = [f"On the {first_place[1]} is {left_en}. {form['name_en'] or 'The left figure'} {left_move}.",
                f"On the {second_place[1]} is {right_en}. {form['name2_en'] or 'The right figure'} {right_move}.",
                spatial + "."]
    shared = [words[key][2] for key in ("theme","expression","place","light","weather") if key in words]
    field = "relations" if stage == "anima29" else "scene"
    budget = 150 if field == "relations" else 175
    text = " ".join(subjects)
    for clause in shared:
        candidate = text + " " + clause[0].upper() + clause[1:] + "."
        if len(re.findall(r"[a-zA-Z0-9]+", candidate + " " + form["notes_en"])) <= budget:
            text = candidate
    section["tags"] = _unique([*gender.cast_tags(form, 2), "anime illustration", "interacting", *[words[key][3] for key in
        ("theme","expression","place","framing","angle","light","weather") if key in words]])
    section[field] = offline._with_notes(text, form, "notes_en")


def draft(form, stages, width, height, bound, items):
    result = offline.draft(form, stages, width, height, bound=bound)
    words = selected_words(form)
    people = form["people"]
    camera = _unique(words[key][3] for key in ("framing","angle") if key in words)
    tags = [words[key][3] for key in ("theme","pose","expression","place","weather","light") if key in words]
    for stage in stages:
        section = result[stage]
        if people == 2:
            _duo(form, words, stage, section)
            continue
        linked = stage in bound
        if stage in ("moss", "layout"):
            section["prompt"] = _chinese(form, words, people, stage)
            continue
        if stage in ("nova_xl", "animagine_xl"):
            main = [phrase.split(",")[0] for phrase in tags]
            section["tags"] = _unique([*gender.cast_tags(form, 1), *main, form["notes_en"]])
            section["composition" if stage == "nova_xl" else "framing"] = camera or "balanced composition"
            continue
        narrative = _english(form, words, people, form.get("stage_triggers", {}).get(stage))
        explicit_light = _has_explicit_light(form)
        if stage in ("krea", "turbo"):
            frame = " " + camera + "." if camera else ""
            medium = "Anime illustration. " if stage == "krea" else "Anime scene. "
            tail = "" if explicit_light else " Light separates the subject from the background."
            section["prompt"] = offline._with_notes(medium + narrative + frame + tail, form, "notes_en")
            continue
        identity = offline._identity_tags(form) if not linked and people == 1 else []
        if identity and form.get("native_variant"):
            identity[0] = form["identity_card"]["native_base_name_en"]
        if identity and form.get("series_en") and len(re.findall(r"[a-zA-Z0-9]+", form["series_en"])) <= 8:
            identity.insert(1, form["series_en"])
        section["tags"] = _unique([*gender.cast_tags(form, people), "anime illustration", *identity, *tags, camera if stage != "flow" else ""])
        if stage == "flow":
            section["camera"] = camera or "eye-level view"
        field, ending = {
            "anima29": ("relations", "Soft reflected light separates the subject from the background."),
            "flow": ("relations", "Light follows the contours and softly fills the shadows."),
            "base": ("caption", "Soft light reveals the foreground against the setting."),
            "anima38": ("scene", "The foreground frames the scene while reflected light reveals facial features."),
            "gem": ("description", "The background recedes in layers behind crisp contours and delicate fabric folds."),
        }[stage]
        if stage == "base" and form.get("gender") == "male":
            ending = "Soft reflected light."
        body = narrative if (explicit_light and len(re.findall(r"[A-Za-z0-9]+", narrative)) >= 12) else (narrative + " " + ending)
        section[field] = offline._with_notes(body, form, "notes_en")
    return palette.compose(result, items)
