"""Repository paths shared by all entry points, independent of the current directory."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = PROJECT_ROOT / "assets"
DATA_DIR = ASSETS_DIR / "data"
WORKFLOW_DIR = ASSETS_DIR / "workflows"
