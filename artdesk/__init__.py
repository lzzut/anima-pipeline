"""Local illustration desk (画笺 ArtDesk). Use ``python -m artdesk``."""

import importlib
import sys

from . import bridge, harness
from .core import (
    authoring,
    customizations,
    engine,
    export,
    gender,
    group_detail,
    lexicon,
    offline,
    palette,
    required_actors,
    roster,
    wordbank,
)
from .pose import ensemble, pose_files, regions, skeleton
from .media import (
    catalog,
    classify,
    gallery,
    graph_convert,
    img2img,
    imports,
    net_search,
    node_edits,
    personal,
    remap,
    runtime,
    sources,
    upscale,
)
from .ai import assistant, conversation, voice

for _alias, _module in (
    ("authoring", authoring), ("customizations", customizations), ("engine", engine), ("export", export), ("gender", gender),
    ("group_detail", group_detail), ("lexicon", lexicon), ("offline", offline), ("palette", palette),
    ("required_actors", required_actors), ("roster", roster), ("wordbank", wordbank),
    ("ensemble", ensemble), ("pose_files", pose_files), ("regions", regions), ("skeleton", skeleton),
    ("catalog", catalog), ("classify", classify), ("gallery", gallery), ("graph_convert", graph_convert),
    ("img2img", img2img), ("imports", imports), ("net_search", net_search), ("node_edits", node_edits), ("personal", personal), ("remap", remap),
    ("runtime", runtime), ("sources", sources), ("upscale", upscale),
    ("assistant", assistant), ("conversation", conversation), ("voice", voice),
):
    sys.modules.setdefault(f"{__name__}.{_alias}", _module)


def __getattr__(name):
    if name == "server":
        module = importlib.import_module(f"{__name__}.server")
        globals()["server"] = module
        return module
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
