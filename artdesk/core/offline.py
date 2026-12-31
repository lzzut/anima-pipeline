"""离线绘图提示词：按阶段独立生成合规草稿与中文简报，纯标准库实现。"""
import re

from . import gender, lexicon

OPTIONS = {
    key: {code: (entry[0], entry[3].split(",")[0] if key in ("framing", "angle", "theme") else entry[2]) for code, entry in lexicon.WORDS[key].items()}
    for key in ("theme","place","pose","framing","angle","light","weather","expression")
}
_INDOORS = lexicon.INDOORS
_LIGHT_TAG = {"moon": "moonlight", "dusk": "dusk light", "morning": "morning light", "noon": "daylight", "backlight": "backlight", "shade": "soft shade", "soft": "soft light"}


def _opt(form, key):
    table = OPTIONS[key]; fid = form.get(key)
    if fid not in table: fid = next(iter(table))
    label, prose = table[fid]
    if key == "theme":
        adapted = gender.theme_entry(form, _people(form), fid, lexicon.WORDS["theme"][fid])
        label, prose = adapted[0], adapted[3].split(",")[0]
    if key == "weather" and form.get("place") in _INDOORS:
        label, prose = "窗外" + label, prose + " outdoors beyond the windows"
    return fid, label, prose


def _txt(form, key):
    value = form.get(key, "")
    return value.strip() if isinstance(value, str) else ""


def _people(form): return 2 if form.get("people") == 2 else 1


def _tag_ok(piece):
    return bool(piece) and not re.search(r"[\u4e00-\u9fff.!?。！？;；\r\n]", piece) and 1 <= len(re.findall(r"[A-Za-z0-9]+", piece)) <= 8


def _identity_tags(form):
    parts = re.split(r"[,，;；、]+", _txt(form, "name_en") + "," + _txt(form, "traits_en"))
    return [piece.strip() for piece in parts if _tag_ok(piece.strip())]


def _tags(o, form, people, bound, frame=True):
    tags = ["anime illustration", *gender.cast_tags(form, people)]
    if people == 1 and not bound: tags.extend(_identity_tags(form))
    tags.extend([o["theme"][0], *o["theme"][2].split(" and ")])
    tags.extend([o["pose"][0], o["expression"][0], o["place"][0], _LIGHT_TAG[o["light"][0]], o["weather"][0]])
    if frame: tags.extend([o["framing"][2], o["angle"][2]])
    return ", ".join(tags)


def _xl_tags(o, form):
    tags = [*gender.cast_tags(form, 1), o["theme"][0], *o["theme"][2].split(" and "), o["pose"][0], o["expression"][0], o["place"][0], _LIGHT_TAG[o["light"][0]], o["weather"][0], "looking at viewer"]
    notes = _txt(form, "notes_en")
    if _txt(form,"traits_en"): tags.append(_txt(form,"traits_en"))
    if notes: tags.append(notes)
    return ", ".join(tags)


def _en_person(form, name_key, series_key, traits_key, bound):
    if bound: return ""
    name, traits = _txt(form, name_key), _txt(form, traits_key)
    if name:
        series = _txt(form, series_key) if series_key else ""
        desc = name + (f" from {series}" if series else "")
    else:
        slot = 2 if name_key.startswith("name2") else 1
        desc = "an adult man" if gender.person_gender(form, slot) == gender.MALE else "an adult woman"
    if name and gender.person_gender(form, 2 if name_key.startswith("name2") else 1) == gender.MALE:
        desc += ", an adult man"
    return desc + (f" with {traits}" if traits else "")


def _cast_en(form, people, bound):
    if people == 2:
        left = _en_person(form, "name_en", "series_en", "traits_en", False)
        right = _en_person(form, "name2_en", "series2_en", "traits2_en", False)
        left_gender, right_gender = gender.pair_genders(form, 2)
        if left_gender == gender.MALE and right_gender == gender.MALE:
            leaders = "two adult men"
        elif left_gender == gender.MALE:
            leaders = "an adult man and an adult woman"
        elif right_gender == gender.MALE:
            leaders = "an adult woman and an adult man"
        else:
            leaders = "two adult women"
        return f"{leaders}—{left} on the left and {right} on the right—"
    male = gender.person_gender(form, 1) == gender.MALE
    if bound:
        if _txt(form, "name_en"):
            return "a young man" if male else "a young woman"
        return "an adult man" if male else "an adult woman"
    return _en_person(form, "name_en", "series_en", "traits_en", False)


def _zh_person(form, name_key, series_key, traits_key, bound):
    if bound: return ""
    name, traits = _txt(form, name_key), _txt(form, traits_key)
    slot = 2 if name_key.startswith("name2") else 1
    male = gender.person_gender(form, slot) == gender.MALE
    if name:
        series = _txt(form, series_key) if series_key else ""
        desc = f"{name}（《{series}》）" if series else name
        if male: desc += "，成年男性"
    else: desc = "普通成年男性" if male else "普通成年女性"
    return desc + ("，特点是" + traits if traits else "")


def _zh_cast(form, people, bound):
    if people == 2:
        left = _zh_person(form, "name", "series", "traits", False)
        right = _zh_person(form, "name2", "series2", "traits2", False)
        return f"{gender.duo_zh_label(form)}，左侧是{left}，右侧是{right}"
    male = gender.person_gender(form, 1) == gender.MALE
    if bound:
        if _txt(form, "name"):
            return "成年男性" if male else "年轻女性"
        return "普通成年男性" if male else "普通成年女性"
    return _zh_person(form, "name", "series", "traits", False)


def _light_sentence(o, people, form=None):
    reference = form or {}
    return f"The lighting brings {o['light'][2]}, and clear highlights and shadows fall across {gender.face_phrase(reference, people)} and the {o['place'][0]}."


def _with_notes(text, form, key):
    notes = _txt(form, key)
    return text + (" " + notes if notes else "")


def brief(form):
    people, o = _people(form), {key: _opt(form, key) for key in OPTIONS}
    setting = (f"画面设定：{o['theme'][1]}主题完整着装，地点{o['place'][1]}，姿态{o['pose'][1]}，"
               f"景别{o['framing'][1]}，视角{o['angle'][1]}，光线{o['light'][1]}，天气{o['weather'][1]}，神态{o['expression'][1]}。")
    if people == 2:
        left = _zh_person(form, "name", "series", "traits", False); right = _zh_person(form, "name2", "series2", "traits2", False)
        lines = [f"画面中共有{gender.duo_zh_label(form)}，左侧是{left}，右侧是{right}。", setting]
    else:
        name, series = _txt(form, "name"), _txt(form, "series"); person = _zh_person(form, "name", "series", "traits", False)
        lines = ([f"指定角色：{name}；{series}", f"画面中是{person}。"] if name and series else [f"画面中是{person}。"])
        lines.append(setting)
    notes = _txt(form, "notes")
    if notes: lines.append("补充说明：" + notes)
    for key, label in (("name_en","人物英文"),("series_en","作品英文"),("traits_en","外观英文"),("notes_en","补充英文"),("name2_en","右侧英文"),("traits2_en","右侧特征")):
        if people == 1 and "2" in key:
            continue
        if _txt(form, key):
            lines.append(label + "：" + _txt(form, key))
    return "\n".join(lines)


def _layout_boxes(people, width, height):
    mx, my, bh = width // 16, height // 12, max(1, height - 2 * (height // 12))
    if people == 1:
        return [{"x": mx, "y": my, "width": max(1, width - 2 * mx), "height": bh, "metadata": {"desc": "人物主区域"}}]
    gap = max(1, width // 24); usable = width - 2 * mx - gap
    if usable >= 2: bw, left_x, right_x = usable // 2, mx, width - mx - usable // 2
    else: bw, left_x, right_x, my, bh = 1, 0, max(0, width - 1), 0, max(1, height)
    return [{"x": left_x, "y": my, "width": bw, "height": bh, "metadata": {"desc": "左侧人物区域"}},
            {"x": right_x, "y": my, "width": bw, "height": bh, "metadata": {"desc": "右侧人物区域"}}]


_QUOTED_TEXT_CUE = re.compile(
    r'(?:(?:招牌|标牌|牌匾|文字|字样|写着|印着|\b(?:sign|signboard|placard|banner|lettering|reads|written)\b)[^。！？\n]{0,24}[「『“"][^」』”"\n]{1,40}[」』”"]'
    r'|[「『“"][^」』”"\n]{1,40}[」』”"][^。！？\n]{0,16}(?:招牌|标牌|牌匾|文字|字样|\b(?:sign|signboard|placard|banner|lettering)\b))',
    re.I,
)


def _has_quoted_text(form):
    notes = _txt(form, "notes") + " " + _txt(form, "notes_en")
    return bool(notes.strip() and _QUOTED_TEXT_CUE.search(notes))


def _stage_negative(stage, people, *, keep_text=False):
    if stage == "moss":
        count = "多余人物，重复人物" if people == 1 else "多余第三人，人物融合，发色串位"
        tail = "水印" if keep_text else "水印与文字"
        return f"低清，画面模糊，画质粗糙，写实摄影，照片质感，比例失调，人物畸形，手部畸形，手指错误，多余肢体，五官崩坏，{count}，{tail}"
    if stage == "layout":
        count = "多余人物，重复人物" if people == 1 else "多余第三人，人物融合"
        tail = "水印" if keep_text else "水印文字"
        return f"低清，写实摄影，照片质感，构图错位，人物框重叠，多余肢体，错误手指，{count}，{tail}"
    if stage == "anima29":
        count = "extra people, duplicate person" if people == 1 else "merged bodies, overlapping faces, swapped hair color"
        parts = ["lowres", "worst quality", "low quality", "bad anatomy", "bad proportions", "malformed hands",
                 "fused fingers", "extra digits", "extra limbs", "smudged eye", "asymmetrical eyes", "blurry",
                 count, "signature", "watermark"]
        if not keep_text:
            parts.append("text")
        parts.append("artist name")
        return ", ".join(parts)
    if stage == "flow":
        count = "extra people, duplicate person" if people == 1 else "merged bodies, overlapping faces, swapped hair color"
        return ", ".join(["lowres", "worst quality", "low quality", "bad anatomy", "bad proportions", "malformed hands",
                          "fused fingers", "extra fingers", "extra limbs", "smudged eye", "asymmetrical eyes", "blurry",
                          count, "watermark", "jpeg artifacts", "artist name"])
    if stage == "base":
        count = "extra people, duplicate person" if people == 1 else "merged bodies, overlapping faces, swapped features"
        return ", ".join(["lowres", "worst quality", "bad anatomy", "bad proportions", "malformed hands", "fused fingers",
                          "extra digits", "smudged eye", "blurry", count, "watermark"])
    if stage == "anima38":
        count = "extra people, duplicate person" if people == 1 else "merged bodies, overlapping faces, swapped hair color"
        parts = ["lowres", "worst quality", "low quality", "bad anatomy", "bad proportions", "malformed hands",
                 "fused fingers", "extra fingers", "extra limbs", "smudged eye", "asymmetrical eyes", "blurry",
                 count, "watermark", "cropped"]
        if not keep_text:
            parts.append("text")
        parts.append("artist name")
        return ", ".join(parts)
    if stage == "gem":
        count = "extra people, duplicate person" if people == 1 else "merged bodies, swapped features"
        parts = ["lowres", "worst quality", "bad anatomy", "bad hands", "fused fingers", "extra digits",
                 "smudged eye", "blurry", count, "watermark"]
        if not keep_text:
            parts.append("text")
        return ", ".join(parts)
    if stage == "nova_xl":
        return "lowres, worst quality, bad anatomy, extra fingers, extra limbs, blurry, cropped, watermark"
    if stage == "animagine_xl":
        parts = ["lowres", "worst quality", "bad hands", "extra digits", "extra limbs", "blurry", "watermark"]
        if not keep_text:
            parts.append("text")
        return ", ".join(parts)
    return "lowres, blurry, bad anatomy, watermark"


def _b_anima29(form, o, people, bound, w, h):
    cast, outfit, place = _cast_en(form, people, bound), o["theme"][2], o["place"][2]
    who = f"{cast}, wearing {outfit}, is" if people == 1 else f"{cast} wear {outfit} and are"
    text = (f"In this {o['theme'][0]}-themed scene, {who} {o['pose'][2]} at the {place} while {o['weather'][2]} and a {o['expression'][2]} settles over {gender.object_pronoun(form, people)}. "
            f"The picture is framed as {o['framing'][2]} from {o['angle'][2]}, with a clear depth layer behind the subject. {_light_sentence(o, people, form)}")
    return {"tags": _tags(o, form, people, bound), "relations": _with_notes(text, form, "notes_en"),
            "negative": _stage_negative("anima29", people, keep_text=_has_quoted_text(form))}


def _b_flow(form, o, people, bound, w, h):
    cast, outfit, place = _cast_en(form, people, bound), o["theme"][2], o["place"][2]
    who = f"{cast}, wearing {outfit}, is" if people == 1 else f"{cast} wear {outfit} and are"
    first = f"In this {o['theme'][0]}-themed scene, {who} {o['pose'][2]} at the {place} while {o['weather'][2]}."
    second = f"The fabric folds follow the pose, and a {o['expression'][2]} stays readable on {gender.face_phrase(form, people)}."
    return {"tags": _tags(o, form, people, bound, frame=False), "camera": f"{o['framing'][2]}, {o['angle'][2]}",
            "relations": _with_notes(f"{first} {second} {_light_sentence(o, people, form)}", form, "notes_en"),
            "negative": _stage_negative("flow", people, keep_text=_has_quoted_text(form))}


def _b_base(form, o, people, bound, w, h):
    cast, outfit, place_id = _cast_en(form, people, bound), o["theme"][2], o["place"][0]
    who = f"{cast}, wearing {outfit}, is" if people == 1 else f"{cast} wear {outfit} and are"
    text = (f"In this {o['theme'][0]}-themed scene, {who} {o['pose'][2]} at the {o['place'][2]} while {o['weather'][2]} and a {o['expression'][2]} brightens {gender.face_phrase(form, people)}. "
            f"Framed as {o['framing'][2]} from {o['angle'][2]}, the {'figure' if people == 1 else 'figures'} balances against the {place_id} with soft fabric and clear contact shadows. {_light_sentence(o, people, form)}")
    return {"tags": _tags(o, form, people, bound), "caption": _with_notes(text, form, "notes_en"),
            "negative": _stage_negative("base", people, keep_text=_has_quoted_text(form))}


def _b_anima38(form, o, people, bound, w, h):
    cast, outfit, place_id = _cast_en(form, people, bound), o["theme"][2], o["place"][0]
    who = f"{cast}, wearing {outfit}, is" if people == 1 else f"{cast} wear {outfit} and are"
    text = (f"In this {o['theme'][0]}-themed scene, {who} {o['pose'][2]} at the {o['place'][2]} while {o['weather'][2]} and a {o['expression'][2]} softens {gender.face_phrase(form, people)}. "
            f"The {place_id} recedes behind {gender.object_pronoun(form, people)} in clear layers, keeping foreground edges soft and never hiding {gender.hidden_face_phrase(form, people)}. "
            f"Framed as {o['framing'][2]} from {o['angle'][2]}, the scene preserves {'outfit structure' if people == 1 else 'outfit structures'}, delicate hair strands, and crisp highlights. {_light_sentence(o, people, form)}")
    return {"tags": _tags(o, form, people, bound), "scene": _with_notes(text, form, "notes_en"),
            "negative": _stage_negative("anima38", people, keep_text=_has_quoted_text(form))}


def _b_gem(form, o, people, bound, w, h):
    cast, outfit, place = _cast_en(form, people, bound), o["theme"][2], o["place"][2]
    who = f"{cast}, wearing {outfit}, is" if people == 1 else f"{cast} wear {outfit} and are"
    text = (f"In this {o['theme'][0]}-themed scene, {who} {o['pose'][2]} at the {place} while {o['weather'][2]} and a {o['expression'][2]} softens {gender.face_phrase(form, people)}. "
            f"Seen as {o['framing'][2]} from {o['angle'][2]}, the {'figure is' if people == 1 else 'figures are'} set against a layered {o['place'][0]} with clean edges and soft shading. {_light_sentence(o, people, form)}")
    return {"tags": _tags(o, form, people, bound), "description": _with_notes(text, form, "notes_en"),
            "negative": _stage_negative("gem", people, keep_text=_has_quoted_text(form))}


def _b_krea(form, o, people, bound, w, h):
    cast, outfit, place_id = _cast_en(form, people, bound), o["theme"][2], o["place"][0]
    who = f"{cast}, wearing {outfit}, is" if people == 1 else f"{cast} wear {outfit} and are"
    text = (f"In a {o['theme'][0]}-themed illustration, {who} {o['pose'][2]} at the {o['place'][2]} while {o['weather'][2]} and a {o['expression'][2]} softens {gender.face_phrase(form, people)}. "
            f"The moment is framed as {o['framing'][2]} from {o['angle'][2]}, with the {place_id} softly layered behind the {'figure' if people == 1 else 'figures'} and a clear readable silhouette. {_light_sentence(o, people, form)} Soft folds, clean linework, and gentle colors unite figure and surroundings.")
    return {"prompt": _with_notes(text, form, "notes_en")}


def _b_turbo(form, o, people, bound, w, h):
    cast, outfit, place = _cast_en(form, people, bound), o["theme"][2], o["place"][2]
    who = f"{cast}, wearing {outfit}," if people == 1 else f"{cast} wearing {outfit}, both"
    text = (f"{o['theme'][0]} theme, {who} {o['pose'][2]}, with a {o['expression'][2]}, "
            f"at the {place} while {o['weather'][2]}, framed as {o['framing'][2]} from {o['angle'][2]}, in {o['light'][2]}.")
    return {"prompt": _with_notes(text, form, "notes_en")}


def _b_moss(form, o, people, bound, w, h):
    cast = _zh_cast(form, people, bound)
    first = (f"日系动画画面中，{cast}，{o['theme'][1]}主题的完整装扮配上{o['place'][1]}场景，"
             f"{o['pose'][1]}姿态与{o['framing'][1]}景别、{o['angle'][1]}视角相互协调，天气为{o['weather'][1]}，{o['light'][1]}形成清晰的光线与阴影，落在人物和环境中，神态为{o['expression'][1]}。")
    second = ("左侧人物与右侧人物在画面中保持清晰的前后关系，人物受光面明亮，暗部以柔和补光过渡，发丝与衣物纹理分别受光。" if people == 2
              else "人物位于画面中部，重心稳定，受光面明亮，暗部以柔和补光保留层次，发丝与衣物纹理清晰。")
    return {"prompt": _with_notes(first + second, form, "notes"),
            "negative": _stage_negative("moss", people, keep_text=_has_quoted_text(form))}


def _b_layout(form, o, people, bound, w, h):
    cast, both = _zh_cast(form, people, bound), ("均" if people == 2 else "")
    relation = ("两位人物分别位于左右安全框内，间隔清楚，彼此不遮挡面部" if people == 2 else "人物位于画面中部的安全框内，面部与肩线周围留出空间")
    prompt = (f"日系动画插画中，画布{w}×{h}像素，{cast}，{both}以{o['theme'][1]}主题的完整装扮在{o['place'][1]}以{o['pose'][1]}姿态出现，天气为{o['weather'][1]}，"
              f"{o['light'][1]}形成清晰的光线与阴影，采用{o['framing'][1]}景别与{o['angle'][1]}视角，人物带着{o['expression'][1]}。{relation}，暗部面部补光柔和，受光面与背景层次分明，环境细节退在人物之后。")
    return {"prompt": _with_notes(prompt, form, "notes"), "boxes": _layout_boxes(people, w, h), "character_boxes": "1" if people == 1 else "1,2",
            "negative": _stage_negative("layout", people, keep_text=_has_quoted_text(form))}


def _b_nova_xl(form, o, people, bound, w, h):
    return {"tags": _xl_tags(o, form), "composition": f"{o['framing'][2]}, {o['angle'][2]}, centered subject, layered foreground and background",
            "negative": _stage_negative("nova_xl", people, keep_text=_has_quoted_text(form))}


def _b_animagine_xl(form, o, people, bound, w, h):
    return {"tags": _xl_tags(o, form), "framing": f"{o['framing'][2]}, {o['angle'][2]}",
            "negative": _stage_negative("animagine_xl", people, keep_text=_has_quoted_text(form))}


_BUILDERS = {
    "anima29": _b_anima29, "flow": _b_flow, "base": _b_base, "anima38": _b_anima38, "gem": _b_gem,
    "krea": _b_krea, "turbo": _b_turbo, "moss": _b_moss, "layout": _b_layout,
    "nova_xl": _b_nova_xl, "animagine_xl": _b_animagine_xl,
}


def draft(form, stages, width, height, *, bound=()):
    if not isinstance(stages, (tuple, list)) or not stages: raise ValueError("stages 必须是非空阶段序列")
    stages = tuple(stages)
    if len(set(stages)) != len(stages) or any(stage not in _BUILDERS for stage in stages):
        raise ValueError("stages 含未知或重复阶段")
    for name, size in (("width", width), ("height", height)):
        if not isinstance(size, int) or isinstance(size, bool) or size <= 0: raise ValueError(name + " 必须是正整数")
    if isinstance(bound, str): bound = (bound,)
    bound = set(bound or ())
    xl = [stage for stage in stages if stage.endswith("_xl")]
    if xl and (_people(form) != 1 or not all(stage in bound for stage in xl)): raise ValueError("XL 阶段必须绑定人物 LoRA，且仅支持单人")
    people = _people(form)
    if bound and people != 1: raise ValueError("绑定人物 LoRA 的阶段仅支持单人")
    o = {key: _opt(form, key) for key in OPTIONS}
    result = {"people": people}
    for stage in stages: result[stage] = _BUILDERS[stage](form, o, people, stage in bound, width, height)
    return result
