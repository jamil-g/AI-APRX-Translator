"""
config.py — Static settings only. Runtime values (paths, target language)
are passed as arguments at call time, not read here.
"""

import os
from pathlib import Path

# ── Behaviour ─────────────────────────────────────────────────────────────────
DRY_RUN = False

# ── AI model ──────────────────────────────────────────────────────────────────
# Max tokens returned by the translation call (applies to both providers).
MAX_OUTPUT_TOKENS = 8_000

# ── Translation cache ─────────────────────────────────────────────────────────
# Directory where per-language cache files are stored.
# Each language gets its own file: gis_translate_to_hebrew.json, etc.
CACHE_DIR = Path(os.getenv("PTEN_CACHE_DIR", str(Path(__file__).parent)))