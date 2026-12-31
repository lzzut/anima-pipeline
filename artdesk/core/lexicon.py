"""Prewritten bilingual phrases. No model calls occur while selecting words."""
import csv
from pathlib import Path


def load_words():
    result = {}
    with (Path(__file__).resolve().parents[1] / "data" / "phrases.psv").open(encoding="utf-8", newline="") as source:
        for group, code, label, chinese, english, tags in csv.reader(source, delimiter="|"):
            choices = result.setdefault(group, {})
            if code in choices or not all((code, label, chinese, english, tags)):
                raise ValueError(f"词卡缺失或重复：{group}/{code}")
            choices[code] = (label, chinese, english, tags)
    return result


WORDS = load_words()
MOODS = WORDS["mood"]
INDOORS = {"kitchen", "hospital_room", "hotel_suite", "piano", "bookstore", "observatory", "subway",
           "greenhouse", "teahouse", "gallery", "bakery", "workshop", "library", "museum", "cafe", "classroom", "atrium"}


def load_interactions():
    result = {}
    with (Path(__file__).resolve().parents[1] / "data" / "interaction.psv").open(encoding="utf-8", newline="") as source:
        for code, label, left, right, scene, left_en, right_en, scene_en in csv.reader(source, delimiter="|"):
            if code in result or not all((code, label, left, right, scene, left_en, right_en, scene_en)):
                raise ValueError("双人互动卡不完整：" + code)
            result[code] = (label, left, right, scene, left_en, right_en, scene_en)
    return result


INTERACTIONS = load_interactions()
