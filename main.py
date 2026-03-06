"""
main.py — Translate all GIS strings in an ArcGIS Pro project to a target language.

Pipeline:
  1. Collect  — walk every map; gather layer names, table names, symbology
                labels, field aliases (local data only), and subtype names.
  2. Translate — send the deduplicated list to OpenAI or Claude in one batched
                call (cached results never hit the API again).
  3. Apply    — write every translation back; save a copy of the project.

Note on field aliases:
  Aliases for feature-service layers (HTTP/HTTPS sources) are defined on the
  service endpoint and cannot be overridden at the project level — they are
  skipped.  Aliases for local geodatabase layers are written directly into the
  GDB schema via AlterField(), so any project that opens the data sees the
  translated text.

Entry points:
  • ArcGIS toolbox  → TranslateProject.pyt calls main(...)
  • Command line    → python main.py  (reads arcpy tool parameters)
"""
from __future__ import annotations

import logging
import shutil
from pathlib import Path

import arcpy

from arcgis_utils import (
    apply_field_aliases,
    apply_subtype_names,
    apply_symbology_labels,
    collect_field_aliases,
    collect_subtype_names,
    collect_symbology_labels,
    is_service_path,
)
from config import DRY_RUN
from translator import translate_batch

LOG_PATH = Path(__file__).parent / "translate_run.log"


class _ArcpyHandler(logging.Handler):
    """Forwards log records to the ArcGIS Pro Geoprocessing pane."""
    def emit(self, record):
        try:
            msg = self.format(record)
            if record.levelno >= logging.WARNING:
                arcpy.AddWarning(msg)
            else:
                arcpy.AddMessage(msg)
        except Exception:
            pass


def _setup_logging():
    fmt = logging.Formatter("%(asctime)s  %(levelname)-8s  %(message)s", datefmt="%H:%M:%S")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    fh = logging.FileHandler(LOG_PATH, encoding="utf-8", mode="w")
    fh.setFormatter(fmt)
    root.addHandler(fh)
    ah = _ArcpyHandler()
    ah.setFormatter(fmt)
    root.addHandler(ah)


_setup_logging()
logger = logging.getLogger(__name__)
logger.info("Log file: %s", LOG_PATH)


# ── Collection ────────────────────────────────────────────────────────────────

def _collect(aprx: arcpy.mp.ArcGISProject):
    to_translate:     list[str]   = []
    layer_jobs:       list[tuple] = []   # (lyr, old_name)
    table_jobs:       list[tuple] = []   # (tbl, old_name)
    sym_jobs:         list[tuple] = []   # (lyr, labels)
    field_alias_jobs: list[tuple] = []   # (obj, aliases) — local data only
    subtype_paths:    set[str]    = set()

    for m in aprx.listMaps():
        for lyr in m.listLayers():
            layer_jobs.append((lyr, lyr.name))
            to_translate.append(lyr.name)

            if getattr(lyr, "isFeatureLayer", False):
                labels = collect_symbology_labels(lyr)
                if labels:
                    sym_jobs.append((lyr, labels))
                    to_translate.extend(labels)

            ds = _safe_datasource(lyr)
            if ds and not is_service_path(ds):
                aliases = collect_field_aliases(lyr)
                if aliases:
                    field_alias_jobs.append((lyr, aliases))
                    to_translate.extend(aliases)
                to_translate.extend(collect_subtype_names(ds))
                subtype_paths.add(ds)

        for tbl in m.listTables():
            table_jobs.append((tbl, tbl.name))
            to_translate.append(tbl.name)

            ds = _safe_datasource(tbl)
            if ds and not is_service_path(ds):
                aliases = collect_field_aliases(tbl)
                if aliases:
                    field_alias_jobs.append((tbl, aliases))
                    to_translate.extend(aliases)
                to_translate.extend(collect_subtype_names(ds))
                subtype_paths.add(ds)

    return to_translate, layer_jobs, table_jobs, sym_jobs, field_alias_jobs, subtype_paths


def _safe_datasource(obj) -> str | None:
    try:
        return obj.dataSource
    except Exception:
        return None


# ── Application ───────────────────────────────────────────────────────────────

def _apply(mapping: dict, layer_jobs, table_jobs, sym_jobs, field_alias_jobs, subtype_paths) -> int:
    import re
    total = 0

    def _norm(s: str) -> str:
        return re.sub(r"\s+", " ", str(s).strip()) if s else s

    for lyr, old_name in layer_jobs:
        new_name = mapping.get(_norm(old_name), old_name)
        if new_name != old_name:
            logger.info("Layer  : '%s'  →  '%s'", old_name, new_name)
            if not DRY_RUN:
                try:
                    lyr.name = new_name
                    total += 1
                except Exception as e:
                    logger.warning("Could not rename layer '%s': %s", old_name, e)

    for tbl, old_name in table_jobs:
        new_name = mapping.get(_norm(old_name), old_name)
        if new_name != old_name:
            logger.info("Table  : '%s'  →  '%s'", old_name, new_name)
            if not DRY_RUN:
                try:
                    tbl.name = new_name
                    total += 1
                except Exception as e:
                    logger.warning("Could not rename table '%s': %s", old_name, e)

    for lyr, _ in sym_jobs:
        changed = apply_symbology_labels(lyr, mapping)
        if changed:
            logger.info("Symbology: '%s'  →  %d label(s) updated", lyr.name, changed)
            total += changed

    for obj, _ in field_alias_jobs:
        changed = apply_field_aliases(obj, mapping)
        if changed:
            logger.info("Field aliases: '%s'  →  %d updated", getattr(obj, "name", "?"), changed)
            total += changed

    for ds_path in subtype_paths:
        changed = apply_subtype_names(ds_path, mapping)
        if changed:
            logger.info("Subtypes '%s': %d updated", ds_path, changed)
            total += changed

    return total


# ── Entry point ───────────────────────────────────────────────────────────────

def main(
    aprx_input: str,
    aprx_output: str,
    target_language: str = "English",
    provider: str = "OpenAI",
    api_key: str = "",
) -> None:
    if DRY_RUN:
        logger.info("DRY RUN — no changes will be written.")

    # Work on a copy so the original is never modified.  We use save() (not
    # saveACopy) because saveACopy does not flush setDefinition() changes.
    if not DRY_RUN:
        shutil.copy2(aprx_input, aprx_output)
    aprx_working = aprx_output if not DRY_RUN else aprx_input

    logger.info("Opening project: %s", aprx_working)
    aprx = arcpy.mp.ArcGISProject(aprx_working)

    # 1) Collect
    logger.info("Collecting translatable strings…")
    to_translate, layer_jobs, table_jobs, sym_jobs, field_alias_jobs, subtype_paths = _collect(aprx)
    logger.info(
        "Found: %d layer(s), %d table(s), %d symbology job(s), "
        "%d field-alias job(s), %d subtype path(s).",
        len(layer_jobs), len(table_jobs), len(sym_jobs),
        len(field_alias_jobs), len(subtype_paths),
    )

    # 2) Translate (batched + cached)
    logger.info(
        "Translating %d unique string(s) → %s via %s…",
        len(set(to_translate)), target_language, provider,
    )
    mapping = translate_batch(to_translate, target_language, provider, api_key)

    # 3) Apply
    logger.info("Applying translations…")
    total = _apply(mapping, layer_jobs, table_jobs, sym_jobs, field_alias_jobs, subtype_paths)

    # 4) Save
    if not DRY_RUN:
        aprx.save()
        logger.info("Saved translated project → %s", aprx_output)

    logger.info("Done — %d change(s) applied.", total)


if __name__ == "__main__":
    main(
        aprx_input      = arcpy.GetParameterAsText(0),
        aprx_output     = arcpy.GetParameterAsText(1),
        target_language = arcpy.GetParameterAsText(2) or "English",
        provider        = arcpy.GetParameterAsText(3) or "OpenAI",
        api_key         = arcpy.GetParameterAsText(4),
    )