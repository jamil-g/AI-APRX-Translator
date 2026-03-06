"""
translator.py — Batch GIS label translation via OpenAI or Claude.

Key design decisions:
- Provider (OpenAI / Claude) and API key are passed at call time — no
  module-level client that crashes on import when the key is not set.
- All strings are sent in a single API call (batched) to minimise cost
  and latency.
- A local JSON cache is consulted first; only missing strings reach the
  API.  The cache is shared across providers and is language-specific so
  results never collide across target languages.
"""

from __future__ import annotations

import json
import logging
import re

import cache as translation_cache
from config import MAX_OUTPUT_TOKENS

logger = logging.getLogger(__name__)

PROVIDER_OPENAI = "OpenAI"
PROVIDER_CLAUDE = "Claude (Anthropic)"

_DEFAULT_MODELS = {
    PROVIDER_OPENAI: "gpt-4o",
    PROVIDER_CLAUDE: "claude-sonnet-4-6",
}

_PROMPT_TEMPLATE = (
    "You are a GIS localisation assistant.\n"
    "Auto-detect the language of each input string and translate it to {target}.\n"
    "Return ONLY a valid JSON object mapping each input string to its {target} translation.\n"
    'Example: {{"Área Urbana": "Urban Area"}}\n'
    "No markdown, no explanations.\n\n"
    "Input: {data}"
)


def _norm(text: str) -> str:
    if text is None:
        return ""
    return re.sub(r"\s+", " ", str(text).strip())


def _strip_markdown_fences(raw: str) -> str:
    raw = re.sub(r"^```json", "", raw, flags=re.IGNORECASE).strip()
    raw = re.sub(r"^```", "", raw).strip()
    return re.sub(r"```$", "", raw).strip()


def _parse_result(raw_output: str) -> dict:
    raw_output = _strip_markdown_fences(raw_output.strip())
    try:
        result = json.loads(raw_output)
        if not isinstance(result, dict):
            raise ValueError("Model did not return a JSON object.")
        return result
    except Exception as exc:
        raise RuntimeError(
            f"Translation API returned unexpected output:\n{raw_output[:400]}"
        ) from exc


def _call_openai(prompt: str, api_key: str) -> str:
    from openai import OpenAI
    client = OpenAI(api_key=api_key)
    resp = client.responses.create(
        model=_DEFAULT_MODELS[PROVIDER_OPENAI],
        input=prompt,
        store=False,
        max_output_tokens=MAX_OUTPUT_TOKENS,
    )
    return resp.output_text


def _call_claude(prompt: str, api_key: str) -> str:
    import anthropic
    client = anthropic.Anthropic(api_key=api_key)
    message = client.messages.create(
        model=_DEFAULT_MODELS[PROVIDER_CLAUDE],
        max_tokens=MAX_OUTPUT_TOKENS,
        messages=[{"role": "user", "content": prompt}],
    )
    return message.content[0].text


def translate_batch(
    texts: list[str],
    target_language: str,
    provider: str,
    api_key: str,
) -> dict[str, str]:
    """
    Translate a list of strings to ``target_language`` (source auto-detected).

    Returns a mapping ``{original: translation}`` for every non-empty input.
    Already-cached strings are returned instantly; only new strings hit the API.

    Args:
        texts:           Strings to translate.
        target_language: e.g. "Hebrew", "English".
        provider:        PROVIDER_OPENAI or PROVIDER_CLAUDE.
        api_key:         API key for the chosen provider.
    """
    cache = translation_cache.load(target_language)

    seen: set[str] = set()
    originals: list[str] = []
    for raw in texts:
        t = _norm(raw)
        if t and t not in seen:
            seen.add(t)
            originals.append(t)

    missing = [t for t in originals if t not in cache]

    if missing:
        model = _DEFAULT_MODELS.get(provider, provider)
        logger.info("Sending %d new string(s) to %s (%s).", len(missing), provider, model)
        payload = json.dumps(missing, ensure_ascii=False, indent=2)
        prompt  = _PROMPT_TEMPLATE.format(target=target_language, data=payload)

        if provider == PROVIDER_CLAUDE:
            raw_output = _call_claude(prompt, api_key)
        else:
            raw_output = _call_openai(prompt, api_key)

        result = _parse_result(raw_output)

        for k, v in result.items():
            k2, v2 = _norm(k), _norm(v)
            if k2 and v2:
                cache[k2] = v2

        translation_cache.save(cache, target_language)
        logger.info("Cache updated with %d new translation(s).", len(missing))

    return {t: cache.get(t, t) for t in originals}