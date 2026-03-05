"""
cache.py — Disk-backed translation cache (JSON).

Each target language gets its own file so results never collide across language pairs.
"""

import json
from pathlib import Path

from config import CACHE_DIR


def cache_path(target_language: str) -> Path:
    slug = target_language.lower().split()[0]   # "English" → "english"
    return CACHE_DIR / f"gis_translate_to_{slug}.json"


def load(target_language: str) -> dict[str, str]:
    path = cache_path(target_language)
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


def save(cache: dict[str, str], target_language: str) -> None:
    path = cache_path(target_language)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")