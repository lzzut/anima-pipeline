"""Rebuild original, anonymous, ComfyUI API-format templates from the scene registry."""
import json
from ..bridge import ROOT, studio
from .engine import template


def main():
    target = ROOT / "assets" / "workflows" / "artdesk"
    target.mkdir(parents=True, exist_ok=True)
    for profile in studio.routes.REGISTRY:
        size = (896, 1152) if profile.requires_character_lora else (768, 1024)
        graph = template(profile, *size)
        content = json.dumps(graph, ensure_ascii=False, indent=2) + "\n"
        (target / (profile.id + ".json")).write_text(content, encoding="utf-8")
    print(f"导出 {len(studio.routes.REGISTRY)} 份工作流")


if __name__ == "__main__":
    main()
