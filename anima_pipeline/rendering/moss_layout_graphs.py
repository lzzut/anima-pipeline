"""Legacy layout calls use the same validation and graph builder as route F."""
from anima_pipeline.rendering import scene_graphs
from anima_pipeline.prompting import scene_formats


class MOSSLayoutGraphError(ValueError):
    pass


def _build(prompt, boxes, character_boxes, seed, width, height, denoise, prefix, gem=None):
    try:
        if not isinstance(character_boxes, str) or not isinstance(boxes, list):
            raise ValueError("expected character_boxes as text and boxes as a list")
        count = len(character_boxes.split(","))
        clean = []
        for box in boxes:
            if not isinstance(box, dict) or not isinstance(box.get("metadata"), dict):
                raise ValueError("each box requires metadata.desc")
            clean.append({**box, "metadata": {"desc": box["metadata"].get("desc")}})
        scene_formats.validate_layout(clean, character_boxes, width, height, count)
        compiled = {"layout": dict(positive=prompt, boxes=clean, character_boxes=character_boxes,
                                   negative="low quality, blurry, bad anatomy, extra people, text, watermark")}
        if gem is not None:
            if not isinstance(gem["negative"], str) or not gem["negative"].strip():
                raise ValueError("negative must be non-empty")
            compiled["gem"] = gem
        graph = scene_graphs.build_graph(tuple(compiled), compiled, seed, width, height, denoise, prefix)
        if gem is None:
            for node in graph.values():
                if node["class_type"] == "SaveImage":
                    node["inputs"]["filename_prefix"] = prefix
        return graph
    except ValueError as error:
        raise MOSSLayoutGraphError(str(error)) from error


def build_moss_base_layout_graph(prompt, boxes, character_boxes, seed, width=768, height=1024, prefix="MOSS_Layout"):
    return _build(prompt, boxes, character_boxes, seed, width, height, 1.0, prefix)


def build_moss_layout_gem_graph(prompt, boxes, character_boxes, gem_prompt, negative, seed,
                                width=768, height=1024, denoise=0.38, prefix="MOSS_Layout_Gem"):
    return _build(prompt, boxes, character_boxes, seed, width, height, denoise, prefix,
                  dict(positive=gem_prompt, negative=negative))
