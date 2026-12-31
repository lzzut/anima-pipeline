"""Manual single-person adapters. Only offer a matched, locally verified file."""
import csv
import re
from pathlib import Path

CARDS = [
    {
        "key": "robin_summeretto",
        "size": 23046712,
        "name": "知更鸟·晴歌",
        "alias": "Robin Summeretto",
        "aliases": [
            "Robin Summeretto",
            "Summeretto",
            "晴歌",
            "知更鸟·晴歌",
            "知更鸟晴歌"
        ],
        "trigger": "robin (summeretto), honkai: star rail, heart facial mark under eye, star facial mark under eye, very long hair, blue hair, hair between eyes, head wings, white wings, halo, aqua eyes",
        "traits": "浅蓝紫长发，长刘海落至鼻梁，脸侧柔卷，白色星形发夹，碧蓝带粉眼，左右眼下心形与星形标记，耳后白羽，细椭圆金色光环，颈前珍珠链和星坠",
        "traits_en": "long blue-lavender hair, parted bangs, white star clip, aqua-pink eyes, heart and star under eyes, white head wings, gold halo",
        "file": "Robin_-_Summeretto__Anima__-_Lavender234.safetensors",
        "sha256": "38ac3cf836fede180a1f37923251f41ba30fe2bb49c1615c834e62ff177a1ceb",
        "ref": "https://huggingface.co/LarryAIDraw/Robin_-_Summeretto__Anima__-_Lavender234",
        "outfit": "白配浅蓝夏日上衣，胸前水蓝交叉细带，珍珠细链与小星坠，深蓝颈带",
        "outfit_en": "White and light-blue summer top, aqua crisscross thin chest straps, thin pearl chain with small star pendant, dark-blue neckband",
        "view": "Head, face, and white star hair accessory in clear view, complete halo",
        "view_zh": "完整光环上方留出天空，白色星形发夹及双眼清晰可见",
        "weight": 0.95,
        "native_base_name": "知更鸟",
        "native_base_name_en": "Robin",
        "native_base_tag": "robin_(honkai:_star_rail)",
        "native_stages": ["anima29", "flow"]
    },
    {
        "key": "yaoguang",
        "size": 45985064,
        "name": "爻光",
        "alias": "Yao Guang",
        "aliases": [
            "Yao Guang",
            "Yaoguang",
            "爻光"
        ],
        "trigger": "yaoguang (honkai: star rail), silver hair, very long hair, asymmetric hairstyle, multicolored eyes",
        "traits": "银白长发头顶蓬松，脸侧不对称外翘短发，长斜刘海掠一眼，蓝紫粉渐变细长眼，观者左侧头顶青色金边孔雀羽簪",
        "traits_en": "long silver hair, asymmetric flipped sidelocks, side bangs, violet-pink eyes, cyan peacock feather hairpin",
        "file": "yaoguang_anima_lora_clean.safetensors",
        "sha256": "e281ef52c4456fcd7e552897fff56fc3dd60263dda7378c2b5d5162f3aa12a4f",
        "ref": "https://huggingface.co/LarryAIDraw/yaoguang_anima_lora_clean",
        "outfit": "颈前蓝色菱形宝石银项圈，白色挂颈上衣银色云纹，青色腰封，单侧深蓝紫羽肩，一侧红穗",
        "outfit_en": "Blue rhombus gem, silver choker, white halter top, silver cloud patterns, cyan waist sash, one-sided dark blue-purple feather shoulder, one red tassel",
        "view": "Face in two-thirds view toward camera, both eyes visible",
        "view_zh": "脸微侧向观者，两眼和孔雀羽簪清晰可见",
        "weight": 0.95
    }
]


def _community():
    games = {
        "sr": ("崩坏：星穹铁道", "Honkai: Star Rail"),
        "ys": ("原神", "Genshin Impact"),
        "zzz": ("绝区零", "Zenless Zone Zero"),
        "wuwa": ("鸣潮", "Wuthering Waves"),
        "ap": ("蓝色星原：旅谣", "Azur Promilia"),
        "sp": ("白银之城", "Silver Palace"),
        "end": ("明日方舟：终末地", "Arknights: Endfield"),
    }
    with (Path(__file__).resolve().parents[1] / "data" / "community.psv").open(encoding="utf-8") as source:
        for row in csv.reader(source, delimiter="|"):
            if not row:
                continue
            game, name, alias, zh, en, trigger, model, version, filename, sha, target, other, size = row
            series, series_en = games[game]
            yield dict(key="cv_"+version, name=name, alias=alias, series=series, series_en=series_en,
                       aliases=[name, alias, *filter(None, other.split(";"))], traits=zh, traits_en=en,
                       trigger=trigger, file=filename, sha256=sha, size=int(size), weight=0.9, community=True,
                       direct29=target=="29", ref=f"https://civitai.com/models/{int(model)}?modelVersionId={int(version)}")


for preset in CARDS:
    preset.update(series="崩坏：星穹铁道", series_en="Honkai: Star Rail")
COMMUNITY = tuple(_community())
ALL = (*CARDS, *COMMUNITY)


def normal(value):
    return "".join(letter for letter in value.casefold() if letter.isalnum())


def matches(card, actor):
    return bool(actor and "anima29" in actor.get("models", ()) and actor.get("sha256") == card["sha256"])


def choices(inventory):
    installed = {}
    for key, item in inventory.items():
        if "anima29" in item.get("models", ()):
            installed[item.get("sha256")] = key
    result = []
    for card in ALL:
        key = installed.get(card["sha256"], "")
        result.append(dict(card, installed=key, layers=inventory.get(key, {}).get("source_layers")))
    return result


def _named(card, form):
    aliases = {normal(title) for title in card["aliases"]}
    for suffix in ("", "2")[:form["people"]]:
        names = [form.get("name"+suffix+ending, "") for ending in ("", "_en")]
        if not any(normal(name) in aliases for name in names if name):
            continue
        titles = {normal(form.get("series"+suffix+ending, "")) for ending in ("", "_en")} - {""}
        if not titles or titles.intersection({normal(card["series"]), normal(card["series_en"])}):
            return True
    if form.get("creative"):
        idea = form.get("idea", "").strip()
        for alias in card["aliases"]:
            if normal(idea) == normal(alias):
                return True
            if card.get("community"):
                if len(alias) < 2 or alias.isascii() and len(alias) < 5:
                    continue
                if re.search(r"(?:^|[，,：:、\s》])"+re.escape(alias)+r"(?=$|[，,。；、\s])", idea, re.I):
                    return True
            elif alias.casefold() in idea.casefold():
                return True
    return False


def bind(form, profile, inventory):
    selected = inventory.get(form["character"])
    for card in ALL:
        matched = matches(card, selected)
        if not matched and not _named(card, form):
            continue
        native = bool(card.get("native_base_name") and set(profile.stages).intersection(card["native_stages"]))
        if form["people"] != 1 or not (native or matched):
            raise ValueError(card["name"] + " 需要对应版本的人物 LoRA，并使用适配的单人工作流")
        if selected and not matched:
            raise ValueError("请选择与人物 LoRA 对应的角色")
        aliases = {normal(title) for title in card["aliases"]}
        if any(form.get(key) and normal(form[key]) not in aliases for key in ("name", "name_en")):
            raise ValueError("人物名称与所选 LoRA 不一致")
        allowed = {normal(card["series"]), normal(card["series_en"])}
        if any(form.get(key) and normal(form[key]) not in allowed for key in ("series", "series_en")):
            raise ValueError("人物 LoRA 所属作品不符")
        form["identity_card"] = card
        if native:
            form["native_variant"] = card["key"]
        if not form.get("creative"):
            form.update(gender=card.get("gender","female"), name=card["name"], name_en=card["alias"], series=card["series"],
                        series_en=card["series_en"], traits=card["traits"], traits_en=card["traits_en"])
        return

def apply_binding(form, chosen):
    card = form.get("identity_card")
    if not card:
        return chosen
    actors = dict(chosen["actors"])
    for stage, actor in actors.items():
        if matches(card, actor):
            trigger = card["trigger"]
            if card["key"] == "yaoguang" and form["theme"] in ("", "original") and not form.get("creative"):
                trigger += ", yaoguang original outfit"
            actors[stage] = dict(actor, trigger=trigger, weight=card["weight"])
    return dict(chosen, actors=actors)
