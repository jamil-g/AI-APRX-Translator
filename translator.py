"""
translator.py — Batch GIS label translation via OpenAI (any language pair).

Key design decisions:
- Target language is passed as an argument, not read from module-level config.
- All strings are sent in a single API call (batched) to minimise cost and latency.
- A local JSON cache is consulted first; only missing strings reach the API.
- The cache is language-specific so results never collide across target languages.
"""

import json
import logging
import re

from openai import OpenAI

import cache as translation_cache
from config import MAX_OUTPUT_TOKENS, TRANSLATE_MODEL

logger = logging.getLogger(__name__)
client = OpenAI()

_PROMPT_TEMPLATE = (
    "You are a GIS localisation assistant.\n"
    "Auto-detect the language of each input string and translate it to {target}.\n"
    "Return ONLY a valid JSON object mapping each input string to its {target} translation.\n"
    'Example: {{"Área Urbana": "Urban Area"}}\n'
    "No markdown, no explanations.\n\n"
    "Input: {data}"
)


def _norm(text: str) -> str:
    """Normalise whitespace and strip leading/trailing spaces."""
    if text is None:
        return ""
    return re.sub(r"\s+", " ", str(text).strip())


def _strip_markdown_fences(raw: str) -> str:
    raw = re.sub(r"^```json", "", raw, flags=re.IGNORECASE).strip()
    raw = re.sub(r"^```", "", raw).strip()
    return re.sub(r"```$", "", raw).strip()


def translate_batch(texts: list[str], target_language: str) -> dict[str, str]:
    """
    Translate a list of strings to ``target_language`` (source auto-detected).

    Returns a mapping ``{original: translation}`` for every non-empty input.
    Already-cached strings are returned instantly; only new strings hit the API.
    """
    cache = translation_cache.load(target_language)

    # Normalise, remove blanks, de-duplicate while preserving order
    seen: set[str] = set()
    originals: list[str] = []
    for raw in texts:
        t = _norm(raw)
        if t and t not in seen:
            seen.add(t)
            originals.append(t)

    missing = [t for t in originals if t not in cache]

    if missing:
        logger.info("Sending %d new strings to OpenAI (%s).", len(missing), TRANSLATE_MODEL)
        payload = json.dumps(missing, ensure_ascii=False, indent=2)
        prompt  = _PROMPT_TEMPLATE.format(target=target_language, data=payload)

        resp = client.responses.create(
            model=TRANSLATE_MODEL,
            input=prompt,
            store=False,
            max_output_tokens=MAX_OUTPUT_TOKENS,
        )

        raw_output = _strip_markdown_fences(resp.output_text.strip())
        try:
            result = json.loads(raw_output)
            if not isinstance(result, dict):
                raise ValueError("Model did not return a JSON object.")
        except Exception as exc:
            raise RuntimeError(
                f"Translation API returned unexpected output:\n{raw_output[:400]}"
            ) from exc

        for k, v in result.items():
            k2, v2 = _norm(k), _norm(v)
            if k2 and v2:
                cache[k2] = v2

        translation_cache.save(cache, target_language)
        logger.info("Cache updated with %d new translations.", len(missing))

    return {t: cache.get(t, t) for t in originals}