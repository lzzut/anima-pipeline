"""Portable edition: no workstation paths, provider credentials or private integrations."""
from pathlib import Path
from anima_pipeline import config as cfg
from anima_pipeline.prompting import scene_studio as studio, scene_assets as assets, scope_policy as policy
from anima_pipeline.cli import scene_cli as cli
from anima_pipeline.prompting.model_scope import identity_key

ROOT = Path(__file__).resolve().parents[1]
EDITION = "portable"
DEFAULT_DIR = str(cfg.COMFY_DIR or "")
DEFAULT_URL = cfg.SCENE_PRODUCTION_URL
CATALOG = policy.catalog_path()
