"""角色身份锁定：写作指导与编译结果校验（仅依赖标准库）。"""
import re

CHINESE_STAGES = frozenset({"moss", "layout", "moss_turbo"})
SKIP_STAGES = frozenset({"nova_xl", "animagine_xl"})
_FEATURE_CATEGORIES = ("bangs", "side_braid", "ornament", "ponytail", "eye_color")
_FEATURE_LABELS = {
    "bangs": "刘海",
    "side_braid": "鬓辫",
    "ornament": "发饰",
    "ponytail": "马尾",
    "eye_color": "眼色",
}

_CHANGLI_GUIDE = (
    "【身份锁定】长离（鸣潮 / Changli, Wuthering Waves）。仅按单人身份核验，若为多人，将下述特征仅写入长离对应的关系句。首段不得只用一个匿名成年女性概括，"
    "必须写出角色名与作品，并写出角色辨识特征：刘海和脸侧白色细辫、金色花结发饰、金红眼、"
    "红色发根渐变白色发梢、黑色发带扎束的珊瑚红长马尾。\n"
    "中文核心建议：长离（鸣潮），黑色发带扎束的珊瑚红长马尾，刘海和脸侧白色细辫，金色花结发饰，金红眼，"
    "红色发根渐变白色发梢。\n"
    "英文核心建议：Changli (Wuthering Waves), a long coral-red ponytail tied with a black ribbon, bangs and a thin white braid by her cheek, "
    "a golden flower-knot hair ornament, golden-red eyes, red roots fading to white tips.\n"
    "阶段与校验：中文阶段（moss、layout、moss_turbo）保留中文角色名与作品；其他阶段使用英文角色名与作品。"
    "每个阶段都必须出现角色名、作品及至少两个头部特征类别（刘海、鬓辫、发饰、马尾、眼色），"
    "不能只在部分阶段出现，不得用负向或衣服上的装饰充数。"
    "单人写作硬约束：每个中文阶段的正向都要独立出现“红色发根渐变到白色发梢”；"
    "每个英文阶段的正向都要独立出现“red roots fading to white tips”，优先于可删减的材质装饰。"
    "仅写红马尾、白鬓辫或只在第一阶段写渐变都不够。"
    "尊重简报明确要求的换装及指定变更：只改点名要求的衣装或部位并写清，不删角色名、作品和未要求改动的身份特征；"
    "不得改写简报原文、新增字段或把负向当身份。"
)

_CJK = re.compile(r"[\u4e00-\u9fff]")
_ASCII_ALNUM = re.compile(r"[A-Za-z0-9]")
_EXPLICIT_LOCK = re.compile(
    r"指定角色\s*[:：]\s*([^\n；;，,。]+?)\s*[；;]\s*([^\n；;，,。]+)"
)
_WORK_CHANGE_NOTE = re.compile(
    r"\s*[（(][^）)]*(?:换装|服装|装束|变更|修改|皮肤|造型|outfit|costume|change|alter)[^）)]*[）)]\s*$",
    re.IGNORECASE,
)
_WRAPPER_PAIRS = (
    ("《", "》"), ("「", "」"), ("『", "』"), ("“", "”"),
    ('"', '"'), ("'", "'"), ("（", "）"), ("(", ")"), ("【", "】"),
)
_CLAUSE = re.compile(r"[^,，;；。.!！?？\r\n]+")

# 只用于判断“衣服上的图案/印花/装饰”，不把普通衣装描述当作角色缺失。
_CLOTHING = re.compile(
    r"(?i)裙|礼服|连衣裙|衣|服装|装束|外套|披风|斗篷|长袍|袍|和服|汉服|制服|校服|西装|衬衫|上衣|下装|裤|鞋|袜|手套|腰带|领口|领子|袖|披肩|围巾|项链|耳环|手链|胸针|腰"
    r"|\b(?:dress(?:ed|es)?|skirt|gown|outfit|clothes|clothing|costume|robe|coat|jacket|sleeves?|apron|gloves?|shoes?|boots?|cloak|cape|blouse|shirt|pants|trousers|uniform|kimono|sweater|hoodie|scarf|necklace|earrings?|bracelet|waist|belt|collar|cuffs?|trim)\b"
)
_CLOTHING_SURFACE = re.compile(
    r"(?i)(?:裙|礼服|连衣裙|衣|服装|装束|外套|披风|斗篷|长袍|袍|和服|汉服|制服|校服|西装|衬衫|上衣|下装|裤|鞋|袜|手套|腰带|领口|领子|袖|披肩|围巾"
    r"|\b(?:dress(?:ed)?|skirt|gown|outfit|clothes|clothing|costume|robe|coat|jacket|sleeves?|apron|gloves?|shoes?|boots?|cloak|cape|blouse|shirt|pants|trousers|uniform|kimono|sweater|hoodie|scarf)\b)"
    r"[^,，;；。.!！?？\r\n]{0,14}?(?:上有|上缀有|上镶有|上装有|上印着|上绣着|带有|缀有|镶有|饰有|装饰着|装有|表面|裙摆|下摆|\bwith\b|\bhas\b|\bfeatures?\b|\bdecorated\s+with\b|\btrimmed\s+with\b|\bcovered\s+with\b|\bbearing\b)"
)
_ZH_MARK_BEFORE = re.compile(r"(?:印有|印着|印上|绣有|绣着|绣上|图案(?:是|为)?|印花(?:是|为)?|纹样(?:是|为)?)\s*$")
_ZH_MARK_AFTER = re.compile(r"\s*(?:图案|印花|纹样)")
_MARK_BEFORE_ALWAYS = re.compile(
    r"(?i)(?:\b(?:printed|embroidered)\s+(?:with|on)|\b(?:print|pattern|motif|logo|emblem|decal|lettering)\s+of)\s*$"
)
_MARK_AFTER_ALWAYS = re.compile(
    r"(?i)^\s*(?:图案|印花|纹样|\b(?:prints?|patterns?|motifs?|logos?|emblems?|decal|lettering|text|graphic)\b|\b(?:printed|embroidered)\s+on\b)"
)
_MARK_BEFORE_DEPICTION = re.compile(
    r"(?i)\b(?:picture|image|depiction|portrait|drawing|illustration)\s+of\s*$"
)
_MARK_AFTER_DEPICTION = re.compile(
    r"(?i)^\s*(?:picture|image|depiction|portrait|drawing|illustration)\b"
)
_MARK_CUE_ANY = re.compile(
    r"(?i)印有|印着|印上|绣有|绣着|绣上|图案|印花|纹样"
    r"|\b(?:printed|embroidered)\s+(?:with|on)\b"
    r"|\b(?:print|pattern|motif|logo|emblem|decal|lettering)\s+of\b"
    r"|\b(?:prints?|patterns?|motifs?|logos?|emblems?|decal|lettering|graphic)\b"
)
_CLOTHING_TAIL = re.compile(
    r"(?i)^\s*(?:[- ]?(?:trims?|trimmed|embroidery|embroidered|lace|frills?|ruffles?|shaped|designs?)\b|(?:花边|蕾丝|滚边|镶边|装饰|形状|状))"
)
_EXPLICIT_HEAD_ANCHOR = re.compile(
    r"(?i)刘海|额发|马尾|发髻|发间|发上|发侧|头发|鬓|脸|额|眼|瞳|眸"
    r"|\b(?:hair|hairstyle|bangs?|fringe|ponytail|eyes?|irises?|cheek|temple|forehead|eyebrow)\b"
)
_STRONG_HEAD = re.compile(
    r"(?i)刘海|额发|马尾(?!裙)|发饰|头饰|发簪|发夹|发卡|发钗|发梳|发间|发上|发侧|发髻|鬓|脸|耳侧|颊|眼|瞳|眸"
    r"|\b(?:bangs?|fringe|forelocks?|ponytail|hair(?:pin|clip|comb|ornament|accessor(?:y|ies))?|eyes?|irises?|cheek|temple|forehead)\b"
)

_NON_WORK_ANNOTATION = re.compile(
    r"(?i)换装|服装|装束|泳装|便服|制服|校服|铠甲|裙装|裤装|西装|时装|衣|裙|礼服|袍|鞋|袜|手套|头发|发型|发色|发间|发饰|发|头|脸|眼|瞳|眸|眉|刘海|辫|马尾|花结|饰|姿|表情|动作|站|坐|走|持|拿|立绘|皮肤|造型"
    r"|\b(?:outfit|costume|dress|skirt|gown|clothes|clothing|hair|hairstyle|head|face|eyes?|bangs?|braid|ponytail|ornament|flower|pose|standing|sitting|skin|redesign|look)\b"
)
_POSITION_PHRASE = re.compile(
    r"(?i)^(?:head|top|bottom|toe|tip|scratch|memory|behind|above|below|front|back|side|left|right|now|then|here|there|afar|within|inside|outside|head\s+to\s+toe|the\s+(?:front|back|side|left|right|top|bottom)|her\s+(?:head|face|hair|eyes|heart)|a\s+distance)\b"
)
_TAIL_FROM = re.compile(
    r"^\s*[^。；;\r\n]{0,12}?(?:from|来自|出自于|出自)\s*[《【\"']?\s*([^》】\"'，,。；;）)\r\n]{1,40})",
    re.IGNORECASE,
)
_PREFIX_FROM = re.compile(
    r"(?:来自|出自于?|from)\s*[《【\"']?\s*([^》】\"'，,。；;\r\n]{1,40}?)\s*(?:的|['’]s)?\s*$",
    re.IGNORECASE,
)
_PAREN_AFTER = re.compile(r"\s*\\?[（(]\s*([^）)]{1,60}?)\s*\\?[）)]")


def _clean_token(value):
    text = value.strip()
    changed = True
    while changed and len(text) >= 2:
        changed = False
        for left, right in _WRAPPER_PAIRS:
            if text.startswith(left) and text.endswith(right):
                text = text[len(left):-len(right)].strip()
                changed = True
                break
    return text


def _compact(value):
    return re.sub(r"[\s_\-·'’]+", "", _clean_token(value).casefold())


def _generic_guide(name, work):
    return (
        "【身份锁定】来源为简报中的“指定角色：名字；作品”显式锁定："
        f"角色名“{name}”，作品“{work}”。\n"
        "首段不得只用匿名成年女性或匿名人物概括，必须写出锁定的角色名与作品，并保持角色与作品对应；"
        "每个阶段都不能缺失角色，不得把负向或衣服上的装饰当作角色。\n"
        f"中文核心建议：中文阶段保留锁定角色名“{name}”与作品“{work}”。\n"
        "英文核心建议：英文阶段使用已确认的英文角色名与作品名；无法推断翻译时不乱拦截，"
        "无法确认官方译名时保留锁定原名，不擅自音译或臆造译名。\n"
        "该角色没有内置特征表，只核验显式锁定的角色名与作品，不推断未提供的发型、眼色或衣装；"
        "尊重简报明确要求的换装及指定变更，不新增字段、不改写简报原文。"
    )


_EN_COLOR_NAMES = (
    r"(?:red|crimson|scarlet|vermilion|flame|orange|amber|gold(?:en)?|yellow|blonde?|"
    r"white|ivory|snow|silver|gr[ae]y|black|brown|brunette|blue|azure|green|emerald|"
    r"purple|violet|pink|rose|coral|turquoise|teal|cyan|magenta|lavender)"
)
_ZH_COLOR_NAMES = r"(?:红|赤|绯|珊瑚|朱|橙|橘|金|黄|白|雪|银|灰|黑|棕|褐|蓝|青|碧|绿|翠|紫|粉|玫瑰|桃)"
_HAIR_ACCESSORY_SUFFIX = (
    r"(?:ornaments?|accessor(?:y|ies)|pins?|clips?|combs?|ribbons?|bands?|ties?|"
    r"decorations?|flowers?|knots?|braids?|pieces?)"
)
_HAIR_CONFLICT_EN = (
    r"\bhair\b(?![\s_-]*" + _HAIR_ACCESSORY_SUFFIX + r")"
    r"(?:\s+(?:ends?|tips?|roots?|colou?r|shade))?"
    r"[^.,;\r\n]{0,24}?\b(?:is|are|was|were|has|have|turns?|fades?|fading|gradients?|becomes?)\b"
    r"(?!\s+(?:tied|worn|styled|braided|pulled|gathered|adorned|decorated|held|fastened|parted|kept|cut|arranged|framed|swept|drawn|covered|hidden|bound|captured|woven|twisted))"
    r"[^.,;\r\n]{0,28}?\b" + _EN_COLOR_NAMES + r"\b",
    r"\b" + _EN_COLOR_NAMES + r"(?:[- ]colou?red)?\s+(?:hair(?![\s_-]*" + _HAIR_ACCESSORY_SUFFIX + r")|tresses?|locks?|strands?)\b",
    r"\b" + _EN_COLOR_NAMES + r"(?:[- ]colou?red)?\s+(?:roots?|tips?)\b",
    r"\bhair\b[^.,;\r\n]{0,20}?\b(?:ends?|tips?|roots?)\b[^.,;\r\n]{0,16}?\b(?:is|are|were|was|fade|fades|fading|gradient|gradients|turn|turns|becomes?|colou?red|tinted)\b[^.,;\r\n]{0,18}?\b" + _EN_COLOR_NAMES + r"\b",
)
_HAIR_CONFLICT_ZH = (
    r"(?:头发|发色|发丝|发根|发梢|发尾)[^，。；\r\n]{0,16}?" + _ZH_COLOR_NAMES,
    _ZH_COLOR_NAMES + r"[^，。；\r\n]{0,6}?(?:头发|发色|发丝|发根|发梢|发尾)",
)
_HAIR_PRESERVE_EN = (
    r"\b(?:(?:long|short|high|low|side|thick|loose)\s+){0,2}pony[\s_-]*tails?(?:\s+(?:(?:tied|secured|fastened|held|bound|wrapped)\s+)?(?:with|by|in)\s+(?:a|an|the|her)?\s*[^.,;\r\n]{0,32})?",
    r"\b(?:bangs?|fringe|forelocks?)\b",
    r"\b(?:(?:thin|white|long|side|small|short)\s+){0,2}(?:hair\s+)?braids?\b",
    r"\b(?:(?:gold(?:en)?|white|red|black|silver|coral)\s+)?(?:(?:flower[\s_-]*knot|flower|ribbon|band|tie)\s+)?(?:hair\s+)?(?:ornaments?|accessor(?:y|ies)|pins?|clips?|combs?|hairpieces?|ribbons?|bands?|ties?)\b",
)
_HAIR_PRESERVE_ZH = (
    r"(?:(?:长|短|高|低|侧)\s*)?马尾(?:[^，。；\r\n]{0,12}?(?:发带|丝带|扎|系|束)[^，。；\r\n]{0,10})?",
    r"刘海|额发",
    r"(?:白色|细)?(?:脸侧|耳侧|鬓)?(?:细)?辫(?:子)?",
    r"(?:(?:金色|金|白色|红色|黑色|银色)?(?:花结|花朵|花形)?(?:发饰|头饰|发簪|发夹|发卡|发钗|发梳|发带|丝带)|发饰|头饰|发簪|发夹|发卡|发钗|发梳)",
)
_EYE_CONFLICT_EN = (
    r"\b(?:eyes?|irises?|pupils?)\b[^.,;\r\n]{0,40}?\b" + _EN_COLOR_NAMES + r"\b(?![\s_-]*(?:shadow|makeup|liner|eyeliner|lashes?|brows?|glasses|patch|frame))",
    r"\b" + _EN_COLOR_NAMES + r"(?:[- ]colou?red)?\s+(?:eyes?|irises?|pupils?)\b(?![\s_-]*(?:shadow|makeup|liner|eyeliner|lashes?|brows?|glasses|patch|frame))",
)
_EYE_CONFLICT_ZH = (
    r"(?:眼(?!妆|影|线|镜|罩)|眼瞳|瞳孔|瞳(?!环)|眸)[^，。；\r\n]{0,16}?" + _ZH_COLOR_NAMES,
    _ZH_COLOR_NAMES + r"[^，。；\r\n]{0,4}?(?:眼(?!妆|影|线|镜|罩)|眼瞳|瞳孔|瞳(?!环)|眸)",
)
_EYE_PRESERVE_EN = (
    r"\b(?:(?:multiple|several|concentric|layered|nested|double|triple)\s+)?(?:black\s+)?rings?(?:\s+(?:patterns?|around\s+(?:(?:the|her|his|their)\s+)?(?:iris|irises|pupils?|eyes?)))?\b",
    r"\bring(?:ed)?\s+(?:irises?|pupils?|eyes?)\b",
    r"\bblack pupils?\b",
)
_EYE_PRESERVE_ZH = (
    r"(?:多圈|多重|多层|同心)?(?:黑色)?瞳环(?:纹|状)?",
    r"(?:虹膜|瞳孔|眼)[^，。；\r\n]{0,4}?环(?:纹|状)?",
)


_RULE_DATA = (
    {
        "id": "changli",
        "display": "长离 / Changli",
        "guide": _CHANGLI_GUIDE,
        "names": {"zh": ("长离",), "en": ("changli",)},
        "works": {"zh": ("鸣潮",), "en": ("wuthering waves", "wuwa")},
        "name_patterns": {
            "zh": (r"长离",),
            "en": (r"(?<![A-Za-z0-9])chang[\s_-]*li(?![A-Za-z0-9])",),
        },
        "work_patterns": {
            "zh": (r"鸣潮",),
            "en": (
                r"(?<![A-Za-z0-9])wuthering[\s_-]*waves(?![A-Za-z0-9])",
                r"(?<![A-Za-z0-9])wuwa(?![A-Za-z0-9])",
            ),
        },
        "features": {
            "bangs": {
                "zh": (r"刘海", r"额发"),
                "en": (r"(?<![A-Za-z0-9])(?:bangs?|fringe|forelocks?)(?![A-Za-z0-9])",),
            },
            "side_braid": {
                "zh": (
                    r"鬓辫",
                    r"侧辫",
                    r"细辫(?:子)?",
                    r"白色[^，。；\r\n]{0,8}?辫",
                    r"(?:脸侧|耳侧|颊侧|脸旁|耳旁)[^，。；\r\n]{0,12}?辫",
                    r"辫(?:子)?[^，。；\r\n]{0,10}?(?:垂|搭|落|挂)[^，。；\r\n]{0,6}?(?:脸侧|耳侧|颊侧|脸旁|耳旁)",
                ),
                "en": (
                    r"(?<![A-Za-z0-9])(?:(?:thin|white)\s+){1,2}(?:side\s+)?(?:hair\s+)?braids?(?![A-Za-z0-9])",
                    r"(?<![A-Za-z0-9])(?:side|cheek|temple|face)[\s_-]+braids?(?![A-Za-z0-9])",
                    r"(?<![A-Za-z0-9])(?:cheek|face)[\s_-]*side[\s_-]*braids?(?![A-Za-z0-9])",
                    r"(?<![A-Za-z0-9])braids?[^.,;\r\n]{0,35}(?<![A-Za-z0-9])(?:cheek|temple|face)(?![A-Za-z0-9])",
                    r"(?<![A-Za-z0-9])(?:cheek|temple|face)(?![A-Za-z0-9])[^.,;\r\n]{0,35}braids?(?![A-Za-z0-9])",
                ),
            },
            "ornament": {
                "zh": (
                    r"发饰|头饰|发簪|发夹|发卡|发钗|发梳",
                    r"(?:发间|发上|发侧|发髻|鬓边|鬓角|头侧|头顶|头上)[^，。；\r\n]{0,16}?(?:花结|花形|花朵|发饰|头饰|发簪|发夹|发卡|发钗|发梳|饰物|饰品|装饰)",
                    r"(?:金色|金)?花结[^，。；\r\n]{0,12}?(?:别在|戴在|点缀在|插在|固定在)[^，。；\r\n]{0,8}?(?:发|头|鬓)",
                    r"花结[^，。；\r\n]{0,10}?(?:发饰|头饰|发簪|发夹|发卡|发钗|发梳)",
                ),
                "en": (
                    r"(?<![A-Za-z0-9])hair[\s_-]*(?:ornaments?|accessor(?:y|ies)|pieces?|decorations?|pins?|clips?|combs?)(?![A-Za-z0-9])",
                    r"(?<![A-Za-z0-9])(?:ornaments?|accessor(?:y|ies)|pins?|clips?|combs?)[\s_-]+(?:in|on|at)[\s_-]+(?:her|the)[\s_-]+hair(?![A-Za-z0-9])",
                    r"(?<![A-Za-z0-9])(?:gold(?:en)?[\s_-]+)?flower[\s_-]*(?:knot|shape|shaped)?[\s_-]*(?:hair[\s_-]*)?(?:ornaments?|accessor(?:y|ies)|pins?|clips?|combs?)(?![A-Za-z0-9])",
                    r"(?<![A-Za-z0-9])gold(?:en)?[\s_-]+flower[\s_-]*knot[^.,;\r\n]{0,30}(?:hair|head|temple|bangs?)(?![A-Za-z0-9])",
                    r"(?<![A-Za-z0-9])(?:hair|head|temple)[^.,;\r\n]{0,30}gold(?:en)?[\s_-]+flower[\s_-]*knot",
                ),
            },
            "ponytail": {
                "zh": (r"马尾(?!裙)",),
                "en": (r"(?<![A-Za-z0-9])pony[\s_-]*tails?(?![A-Za-z0-9])",),
            },
            "eye_color": {
                "zh": (
                    r"金(?:色)?(?:与|和|及|、|/)?红(?:色)?(?:的)?(?:眼(?!妆|影|线|镜)|眼瞳|瞳|眸)",
                    r"(?:眼(?!妆|影|线|镜)|瞳孔|瞳|眸)[^，。；\r\n]{0,8}?(?:是|为|呈|呈出)?[^，。；\r\n]{0,3}?金(?:色)?(?:与|和|及|、|/)?红(?:色)?",
                ),
                "en": (
                    r"(?<![A-Za-z0-9])gold(?:en)?[\s_-]*(?:red|(?:and|to)[\s_-]*red)[\s_-]+(?:colou?red[\s_-]+)?(?:eyes?|irises?)(?![A-Za-z0-9])(?![\s_-]*(?:shadow|makeup|liner))",
                    r"(?<![A-Za-z0-9])(?:eyes?|irises?)(?![\s_-]*(?:shadow|makeup|liner))[^.,;\r\n]{0,20}(?:gold(?:en)?[\s_-]*(?:and|to)?[\s_-]*red|red[\s_-]*(?:and|to)?[\s_-]*gold(?:en)?)(?![A-Za-z0-9])",
                ),
            },
        },
        "trait_overrides": (
            {
                "id": "hair_color",
                "conflicts": {
                    "zh": _HAIR_CONFLICT_ZH,
                    "en": _HAIR_CONFLICT_EN,
                },
                "preserves": {
                    "zh": _HAIR_PRESERVE_ZH,
                    "en": _HAIR_PRESERVE_EN,
                },
                "replacements": {
                    "zh": ("红色发根渐变纯白发梢",),
                    "en": ("red roots fading to pure white tips",),
                },
                "combine": {
                    "zh": "{base}，{preserved}",
                    "en": "{base}, {preserved}",
                },
            },
            {
                "id": "eye_color",
                "conflicts": {
                    "zh": _EYE_CONFLICT_ZH,
                    "en": _EYE_CONFLICT_EN,
                },
                "preserves": {
                    "zh": _EYE_PRESERVE_ZH,
                    "en": _EYE_PRESERVE_EN,
                },
                "replacements": {
                    "zh": ("金红瞳",),
                    "en": ("golden-red eyes",),
                },
                "combine": {
                    "zh": "{base}，{preserved}",
                    "en": "{base} with {preserved}",
                },
            },
        ),
    },
)


def _build_rule(raw):
    def compiled(patterns, ignore_case=False):
        return tuple(re.compile(pattern, re.IGNORECASE if ignore_case else 0) for pattern in patterns)

    names = tuple(dict.fromkeys(raw["names"]["zh"] + raw["names"]["en"]))
    works = tuple(dict.fromkeys(raw["works"]["zh"] + raw["works"]["en"]))
    mentions = []
    for name in names:
        if _CJK.search(name):
            mentions.append(re.compile(re.escape(name)))
        else:
            mentions.append(re.compile(r"(?<![A-Za-z0-9])" + re.escape(name) + r"(?![A-Za-z0-9])", re.IGNORECASE))
    compiled_overrides = []
    for raw_override in raw.get("trait_overrides", ()):
        compiled_overrides.append({
            "id": raw_override["id"],
            "conflicts": {
                language: compiled(patterns, language == "en")
                for language, patterns in raw_override["conflicts"].items()
            },
            "preserves": {
                language: compiled(patterns, language == "en")
                for language, patterns in raw_override.get("preserves", {}).items()
            },
            "replacements": {
                language: tuple(replacements)
                for language, replacements in raw_override["replacements"].items()
            },
            "combine": dict(raw_override.get("combine", {})),
        })
    return {
        "id": raw["id"],
        "display": raw["display"],
        "guide": raw["guide"],
        "name_patterns": {lang: compiled(pats, lang == "en") for lang, pats in raw["name_patterns"].items()},
        "work_patterns": {lang: compiled(pats, lang == "en") for lang, pats in raw["work_patterns"].items()},
        "features": {
            category: {lang: compiled(pats, lang == "en") for lang, pats in by_lang.items()}
            for category, by_lang in raw["features"].items()
        },
        "trait_overrides": tuple(compiled_overrides),
        "mention_patterns": tuple(mentions),
        "name_keys": frozenset(_compact(name) for name in names),
        "work_keys": frozenset(_compact(work) for work in works),
    }


IDENTITY_RULES = tuple(_build_rule(raw) for raw in _RULE_DATA)


def _check_brief(brief):
    if not isinstance(brief, str):
        raise ValueError("brief 必须是字符串")


def _check_stages(stages):
    if not isinstance(stages, tuple) or not stages:
        raise ValueError("stages 必须是非空元组")
    seen = set()
    for stage in stages:
        if not isinstance(stage, str) or not stage.strip():
            raise ValueError("stages 元素必须是非空阶段名")
        if stage in seen:
            raise ValueError("stages 内存在重复阶段：" + stage)
        seen.add(stage)
    return stages


def _check_people(people):
    if not isinstance(people, int) or isinstance(people, bool) or people <= 0:
        raise ValueError("people 必须是正整数")


def _active_stages(stages):
    return tuple(stage for stage in stages if stage not in SKIP_STAGES)


def _stage_language(stage):
    return "zh" if stage in CHINESE_STAGES else "en"


def _clauses(text):
    return _CLAUSE.findall(text)


def _extract_explicit_lock(brief):
    match = _EXPLICIT_LOCK.search(brief)
    if not match:
        return None
    name = _clean_token(match.group(1))
    work = _clean_token(_WORK_CHANGE_NOTE.sub("", match.group(2).strip()))
    if not name or not work:
        return None
    return {"name": name, "work": work}


def _matching_rule(name, work):
    name_key = _compact(name)
    work_key = _compact(work)
    for rule in IDENTITY_RULES:
        if name_key in rule["name_keys"] and work_key in rule["work_keys"]:
            return rule
    return None


def _contains_work_alias(rule, text):
    compact = _compact(text)
    return any(key in compact for key in rule["work_keys"])


def _mention_conflicts(rule, text, start, end):
    tail = text[end:]
    paren = _PAREN_AFTER.match(tail)
    if paren:
        inside = paren.group(1)
        if not _contains_work_alias(rule, inside) and not _NON_WORK_ANNOTATION.search(inside):
            return True

    tail_from = _TAIL_FROM.match(tail)
    if tail_from:
        captured = tail_from.group(1).strip()
        if (not _contains_work_alias(rule, captured)
                and not _NON_WORK_ANNOTATION.search(captured)
                and not _POSITION_PHRASE.search(captured)):
            return True

    prefix_from = _PREFIX_FROM.search(text[max(0, start - 48):start])
    if prefix_from:
        captured = prefix_from.group(1).strip()
        if not _contains_work_alias(rule, captured) and not _NON_WORK_ANNOTATION.search(captured):
            return True
    return False


def _detect_lock(brief):
    """返回 (内置规则或 None, 显式锁定或 None)；两者皆 None 表示匿名简报。"""
    explicit = _extract_explicit_lock(brief)
    if explicit:
        return _matching_rule(explicit["name"], explicit["work"]), explicit
    for rule in IDENTITY_RULES:
        for pattern in rule["mention_patterns"]:
            for match in pattern.finditer(brief):
                if not _mention_conflicts(rule, brief, match.start(), match.end()):
                    return rule, None
    return None, None


def is_changli(brief):
    rule, _ = _detect_lock(brief)
    return bool(rule and rule["id"] == "changli")


def identity_guide(brief, stages):
    """按简报中的显式/可识别角色锁定，返回中文写作指导；匿名简报返回空串。"""
    _check_brief(brief)
    stage_names = _check_stages(stages)
    if not brief.strip() or not _active_stages(stage_names):
        return ""
    rule, explicit = _detect_lock(brief)
    if rule is not None:
        return rule["guide"]
    if explicit is not None:
        return _generic_guide(explicit["name"], explicit["work"])
    return ""


def trait_overrides(name, work):
    """Return declared trait overrides only when both character and work match."""
    qualified = re.fullmatch(r"(.+?)[ _]*\(([^()]+)\)", name)
    if qualified:
        if _compact(qualified[2]) != _compact(work):
            return ()
        name = qualified[1]
    rule = _matching_rule(name, work)
    return tuple(rule["trait_overrides"]) if rule else ()


def _dedupe_fragments(fragments):
    ordered = []
    for fragment in fragments:
        key = fragment.casefold()
        if any(key == existing.casefold() or key in existing.casefold() for existing in ordered):
            continue
        ordered = [existing for existing in ordered if existing.casefold() not in key]
        ordered.append(fragment)
    return ordered


def _extract_fragments(patterns, text):
    fragments = []
    for pattern in patterns:
        for match in pattern.finditer(text):
            fragment = match.group(0).strip()
            if fragment:
                fragments.append(fragment)
    return _dedupe_fragments(fragments)


def _compose_replacements(replacements, fragments, template, separator):
    if not replacements:
        return list(fragments)
    if not fragments:
        return list(replacements)
    missing = [fragment for fragment in fragments
               if fragment.casefold() not in replacements[0].casefold()]
    if not missing:
        return list(replacements)
    combined = template.format(base=replacements[0], preserved=separator.join(missing))
    return [combined, *replacements[1:]]


def apply_trait_overrides(name, work, traits, language="en"):
    """Project writing traits with exact-match character overrides."""
    projected = list(traits)
    overrides = trait_overrides(name, work)
    if not overrides:
        return projected
    for override in overrides:
        conflict_patterns = override["conflicts"].get(language, ())
        if not conflict_patterns:
            continue
        preserve_patterns = override["preserves"].get(language, ())
        conflicts = []
        fragments = []
        for index, trait in enumerate(projected):
            if any(pattern.search(trait) for pattern in conflict_patterns):
                conflicts.append(index)
                fragments.extend(_extract_fragments(preserve_patterns, trait))
        replacements = list(override["replacements"].get(language, ()))
        if not conflicts and not replacements:
            continue
        conflict_indexes = set(conflicts)
        remaining = [trait for index, trait in enumerate(projected) if index not in conflict_indexes]
        preserved = [fragment for fragment in _dedupe_fragments(fragments)
                     if not any(fragment.casefold() in trait.casefold() for trait in remaining)]
        separator = "、" if language == "zh" else ", "
        template = override["combine"].get(language, "{base}; {preserved}")
        replacement_traits = _compose_replacements(replacements, preserved, template, separator)
        if not conflict_indexes:
            projected.extend(replacement_traits)
            continue
        updated = []
        inserted = False
        for index, trait in enumerate(projected):
            if index in conflict_indexes:
                if not inserted:
                    updated.extend(replacement_traits)
                    inserted = True
                continue
            updated.append(trait)
        projected = updated
    return projected


def _positive_for(compiled, stage):
    if not isinstance(compiled, dict):
        raise ValueError("compiled 必须是映射")
    entry = compiled.get(stage)
    if not isinstance(entry, dict):
        raise ValueError(stage + "：compiled 缺少阶段条目")
    positive = entry.get("positive")
    if not isinstance(positive, str) or not positive.strip():
        raise ValueError(stage + "：compiled.positive 必须是非空字符串")
    return positive


def _is_marking_on_clothing(clause, match):
    before = clause[max(0, match.start() - 30):match.start()]
    after = clause[match.end():match.end() + 24]
    if _ZH_MARK_BEFORE.search(before) or _ZH_MARK_AFTER.match(after):
        return True
    if _MARK_BEFORE_ALWAYS.search(before) or _MARK_AFTER_ALWAYS.match(after):
        return True
    if _CLOTHING.search(before + " " + after):
        if _MARK_BEFORE_DEPICTION.search(before) or _MARK_AFTER_DEPICTION.match(after):
            return True
    if _CLOTHING.search(clause):
        full_before = clause[:match.start()]
        cues = list(_MARK_CUE_ANY.finditer(full_before))
        if cues and not _EXPLICIT_HEAD_ANCHOR.search(full_before[cues[-1].end():]):
            return True
    return False


def _markers_present(text, patterns):
    for clause in _clauses(text):
        for pattern in patterns:
            for match in pattern.finditer(clause):
                if not _is_marking_on_clothing(clause, match):
                    return True
    return False


def _feature_match_allowed(clause, match):
    if _is_marking_on_clothing(clause, match):
        return False
    if not _CLOTHING.search(clause):
        return True
    if _CLOTHING_TAIL.match(clause[match.end():match.end() + 16]):
        return False
    if _CLOTHING_SURFACE.search(clause[:match.start()]):
        return bool(_EXPLICIT_HEAD_ANCHOR.search(match.group(0)))
    if _STRONG_HEAD.search(match.group(0)):
        return True
    outside = clause[:match.start()] + " " + clause[match.end():]
    return bool(_EXPLICIT_HEAD_ANCHOR.search(outside))


def _matched_categories(rule, text, language):
    clauses = _clauses(text)
    found = set()
    for category in _FEATURE_CATEGORIES:
        patterns = rule["features"][category][language]
        for clause in clauses:
            hit = False
            for pattern in patterns:
                for match in pattern.finditer(clause):
                    if _feature_match_allowed(clause, match):
                        found.add(category)
                        hit = True
                        break
                if hit:
                    break
            if hit:
                break
    return found


def _validate_known_stage(rule, stage, positive):
    language = _stage_language(stage)
    if not _markers_present(positive, rule["name_patterns"][language]):
        raise ValueError(stage + "：缺少角色名（" + rule["display"] + "）")
    if not _markers_present(positive, rule["work_patterns"][language]):
        raise ValueError(stage + "：缺少作品名（" + rule["display"] + "）")
    matched = _matched_categories(rule, positive, language)
    if len(matched) < 2:
        current = "、".join(label for category, label in _FEATURE_LABELS.items() if category in matched) or "无"
        raise ValueError(
            stage + "：" + rule["display"] + " 至少需要两个头部特征类别"
            "（刘海、鬓辫、发饰、马尾、眼色），当前仅检测到：" + current
        )


def _token_checkable(token, language):
    has_cjk = bool(_CJK.search(token))
    has_ascii = bool(_ASCII_ALNUM.search(token))
    if language == "zh":
        return has_cjk
    return has_ascii and not has_cjk


def _token_pattern(token):
    parts = [re.escape(part) for part in token.split()]
    body = r"\s+".join(parts) if parts else re.escape(token)
    if token and _ASCII_ALNUM.match(token[0]):
        body = r"(?<![A-Za-z0-9])" + body
    if token and _ASCII_ALNUM.match(token[-1]):
        body = body + r"(?![A-Za-z0-9])"
    return re.compile(body, re.IGNORECASE if _ASCII_ALNUM.search(token) else 0)


def _generic_token_present(text, token):
    pattern = _token_pattern(token)
    for clause in _clauses(text):
        for match in pattern.finditer(clause):
            if not _is_marking_on_clothing(clause, match):
                return True
    return False


def _validate_generic_stage(lock, stage, positive):
    language = _stage_language(stage)
    for label, token in (("角色名", lock["name"]), ("作品", lock["work"])):
        if not _token_checkable(token, language):
            continue
        if not _generic_token_present(positive, token):
            raise ValueError(stage + "：缺少显式锁定的" + label + "“" + token + "”")


def validate_identity(brief, stages, compiled, people):
    """仅对单人且明确锁定的角色检查各中英文阶段的身份覆盖；违规抛 ValueError。"""
    _check_brief(brief)
    stage_names = _check_stages(stages)
    _check_people(people)
    active = _active_stages(stage_names)
    if people != 1 or not active or not brief.strip():
        return None

    rule, explicit = _detect_lock(brief)
    if rule is None and explicit is None:
        return None

    positives = {stage: _positive_for(compiled, stage) for stage in active}
    if rule is not None:
        for stage in active:
            _validate_known_stage(rule, stage, positives[stage])
    else:
        for stage in active:
            _validate_generic_stage(explicit, stage, positives[stage])
    return None
