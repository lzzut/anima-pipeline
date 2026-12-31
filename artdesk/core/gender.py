"""性别适配：男装预设与性别化提示词片段。"""

MALE = "male"
FEMALE = "female"

_MALE_THEMES = {
    "autumn": ("暖棕针织衫与格纹长裤", "a warm brown knit sweater with plaid trousers", "autumn outfit, knitwear"),
    "kimono": ("传统和服配羽织与袴", "a traditional kimono with a haori jacket and hakama", "kimono, haori, hakama"),
    "beach": ("轻便泳裤配敞开的短袖衬衫", "light swim trunks with an open short-sleeve shirt", "swim trunks, beach outfit"),
    "spring": ("浅色衬衫配薄开衫与休闲长裤", "a pale shirt layered with a thin cardigan and casual trousers", "spring outfit, cardigan"),
    "campus": ("校服西装外套与长裤", "a school blazer with trousers", "school uniform, blazer"),
    "picnic": ("浅色休闲衬衫配长裤与草编帽", "a light casual shirt with trousers and a straw hat", "picnic outfit, straw hat"),
    "tea": ("雅致衬衫配马甲与长裤", "an elegant shirt with a vest and trousers", "shirt, vest"),
}


def person_gender(form, slot=1):
    key = "gender2" if slot == 2 else "gender"
    return MALE if form.get(key) == MALE else FEMALE


def pair_genders(form, people):
    if people == 2:
        return person_gender(form, 1), person_gender(form, 2)
    return (person_gender(form, 1),)


def any_male(form, people):
    return MALE in pair_genders(form, people)


def cast_tags(form, people):
    if people == 2:
        first, second = pair_genders(form, 2)
        if first == MALE and second == MALE:
            return ["2boys"]
        if first == MALE or second == MALE:
            return ["1boy", "1girl"]
        return ["2girls"]
    if person_gender(form, 1) == MALE:
        return ["1boy", "male focus"]
    return ["1girl"]


def theme_entry(form, people, code, entry):
    male_variant = _MALE_THEMES.get(code)
    if male_variant and people == 2 and person_gender(form) != person_gender(form, 2):
        left, right = (male_variant, entry[1:]) if person_gender(form) == MALE else (entry[1:], male_variant)
        return (entry[0], f"左侧穿{left[0]}，右侧穿{right[0]}",
                f"the left figure wears {left[1]} and the right figure wears {right[1]}", "coordinated outfits")
    if male_variant and any_male(form, people):
        return (entry[0], male_variant[0], male_variant[1], male_variant[2])
    return entry


def duo_zh_label(form):
    first, second = pair_genders(form, 2)
    if first == MALE and second == MALE:
        return "两位成年男性"
    if first == MALE:
        return "一位成年男性与一位成年女性"
    if second == MALE:
        return "一位成年女性与一位成年男性"
    return "两位成年女性"


def possessive(form, people, slot=1):
    if people == 2:
        return "their"
    return "his" if person_gender(form, slot) == MALE else "her"


def object_pronoun(form, people):
    if people == 2:
        return "them"
    return "him" if person_gender(form, 1) == MALE else "her"


def face_phrase(form, people):
    return "both faces" if people == 2 else possessive(form, people, 1) + " face"


def hidden_face_phrase(form, people):
    return "their faces" if people == 2 else face_phrase(form, people)
