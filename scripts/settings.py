"""Read config.env, written by 00_preflight.py."""

import sys
from pathlib import Path


def load_settings():
    path = Path(__file__).resolve().parents[1] / "config.env"
    if not path.exists():
        sys.exit("Run python3 scripts/00_preflight.py first.")
    return dict(line.split("=", 1) for line in path.read_text(encoding="utf-8").split())
