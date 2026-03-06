"""
arcgis_utils.py — Helpers to collect translatable strings from ArcGIS Pro
objects and to write translations back.

Covered surfaces:
  • Layer / table names
  • Symbology labels  (UniqueValue, GraduatedColors/ClassBreaks, Subtype renderers)
  • Field aliases     (local geodatabase layers only — service layers are skipped
                       because their aliases are defined on the service endpoint)
  • Subtype names
"""

import re
import arcpy
import logging
from config import DRY_RUN

logger = logging.getLogger(__name__)


def _norm(s: str) -> str:
    """Normalise whitespace so mapping lookups never miss due to spacing."""
    if s is None:
        return ""
    return re.sub(r"\s+", " ", str(s).strip())


# ── Helpers ───────────────────────────────────────────────────────────────────

def is_service_path(path: str) -> bool:
    """Return True for HTTP/HTTPS sources (feature services)."""
    if not path:
        return True
    lower = path.lower()
    return lower.startswith("http://") or lower.startswith("https://")


# ── Symbology ─────────────────────────────────────────────────────────────────

def collect_symbology_labels(layer) -> list[str]:
    """Return all renderer labels visible in the legend for a feature layer."""
    labels: list[str] = []
    try:
        sym = layer.symbology
        if not hasattr(sym, "renderer"):
            return labels
        renderer = sym.renderer
        rtype = getattr(renderer, "type", "")

        if rtype == "UniqueValueRenderer":
            for grp in renderer.groups:
                if getattr(grp, "heading", None):
                    labels.append(grp.heading)
                for item in grp.items:
                    if getattr(item, "label", None):
                        labels.append(item.label)

        elif rtype in ("GraduatedColorsRenderer", "ClassBreaksRenderer"):
            for cb in getattr(renderer, "classBreaks", []):
                if getattr(cb, "label", None):
                    labels.append(cb.label)

        elif rtype == "SubtypeRenderer":
            for grp in getattr(renderer, "groups", []):
                for item in getattr(grp, "items", []):
                    if getattr(item, "label", None):
                        labels.append(item.label)

    except Exception:
        logger.debug("Could not read symbology for layer '%s'.", getattr(layer, "name", "?"))
    return labels


def apply_symbology_labels(layer, mapping: dict[str, str]) -> int:
    """Write translated labels back to the renderer. Returns the number of changes."""
    changed = 0
    try:
        sym = layer.symbology
        if not hasattr(sym, "renderer"):
            return 0
        renderer = sym.renderer
        rtype = getattr(renderer, "type", "")

        def translate(s: str) -> str:
            return mapping.get(_norm(s), s)

        if rtype == "UniqueValueRenderer":
            for grp in renderer.groups:
                if getattr(grp, "heading", None) and translate(grp.heading) != grp.heading:
                    if not DRY_RUN:
                        grp.heading = translate(grp.heading)
                    changed += 1
                for item in grp.items:
                    if getattr(item, "label", None) and translate(item.label) != item.label:
                        if not DRY_RUN:
                            item.label = translate(item.label)
                        changed += 1

        elif rtype in ("GraduatedColorsRenderer", "ClassBreaksRenderer"):
            for cb in getattr(renderer, "classBreaks", []):
                if getattr(cb, "label", None) and translate(cb.label) != cb.label:
                    if not DRY_RUN:
                        cb.label = translate(cb.label)
                    changed += 1

        elif rtype == "SubtypeRenderer":
            for grp in getattr(renderer, "groups", []):
                for item in getattr(grp, "items", []):
                    if getattr(item, "label", None) and translate(item.label) != item.label:
                        if not DRY_RUN:
                            item.label = translate(item.label)
                        changed += 1

        if changed and not DRY_RUN:
            layer.symbology = sym

    except Exception:
        logger.debug("Could not update symbology for layer '%s'.", getattr(layer, "name", "?"))
        return 0

    return changed


# ── Field aliases (local geodatabase layers only) ─────────────────────────────

def collect_field_aliases(obj) -> list[str]:
    """Return all field alias strings from a local layer or table."""
    try:
        return [
            f.aliasName
            for f in arcpy.ListFields(obj)
            if f.type not in ("OID", "Geometry", "GlobalID") and f.aliasName
        ]
    except Exception:
        return []


def apply_field_aliases(obj, mapping: dict[str, str]) -> int:
    """
    Write translated field aliases directly into the geodatabase schema via
    AlterField.  This is the reliable approach for local data — no CIM
    project-level overrides that can be ignored on project open.
    Only call this for local geodatabase layers (not feature services).
    """
    name = getattr(obj, "name", "?")
    changed = 0
    try:
        ds = obj.dataSource
        for f in arcpy.ListFields(obj):
            if f.type in ("OID", "Geometry"):
                continue
            alias = f.aliasName or f.name
            new_alias = mapping.get(_norm(alias))
            if new_alias and new_alias != alias:
                if not DRY_RUN:
                    arcpy.management.AlterField(ds, f.name, new_field_alias=new_alias)
                changed += 1
    except Exception as e:
        logger.warning("Field alias update failed for '%s': %s", name, e)
    return changed


# ── Subtype names ─────────────────────────────────────────────────────────────

def collect_subtype_names(ds_path: str) -> list[str]:
    """Return all subtype names from a dataset."""
    names: list[str] = []
    try:
        for code, info in arcpy.da.ListSubtypes(ds_path).items():
            if code is not None and info.get("Name"):
                names.append(info["Name"])
    except Exception:
        pass
    return names


def apply_subtype_names(ds_path: str, mapping: dict[str, str]) -> int:
    """Rename subtypes using the translation mapping. Returns change count.

    ArcPy has no direct rename function; the approach is RemoveSubtype +
    AddSubtype with the same code.  Field default values and domain assignments
    for the subtype are re-applied after the rename.

    Edge cases handled:
    - Default subtype: temporarily reassigned before removal, restored after.
    - Domain/field type mismatch: each field restore is attempted individually;
      failures are logged as warnings but do not block the rename.
    """
    changed = 0
    try:
        subtypes = arcpy.da.ListSubtypes(ds_path)

        for code, info in subtypes.items():
            if code is None:
                continue
            old_name = info.get("Name")
            new_name = mapping.get(_norm(old_name), old_name)
            if not old_name or new_name == old_name:
                continue
            changed += 1
            if not DRY_RUN:
                try:
                    field_values = info.get("FieldValues", {})

                    # RemoveSubtype rejects the default subtype code.  Try it
                    # directly first; if it fails, swap the default to another
                    # code and retry once — more reliable than reading
                    # defaultSubtypeCode upfront (that attribute can be absent).
                    swapped_default = False
                    try:
                        arcpy.management.RemoveSubtype(ds_path, code)
                    except Exception:
                        other = next((c for c in subtypes if c is not None and c != code), None)
                        if other is None:
                            logger.warning(
                                "Subtype rename skipped for code %s in '%s': "
                                "cannot remove the only/default subtype.",
                                code, ds_path,
                            )
                            changed -= 1
                            continue
                        arcpy.management.SetDefaultSubtype(ds_path, other)
                        swapped_default = True
                        arcpy.management.RemoveSubtype(ds_path, code)

                    arcpy.management.AddSubtype(ds_path, code, new_name)

                    if swapped_default:
                        arcpy.management.SetDefaultSubtype(ds_path, code)

                    # Restore field defaults and domain assignments individually so
                    # a type-mismatch on one field doesn't silently block the rest.
                    for field_name, (default_val, domain) in field_values.items():
                        if default_val is not None:
                            try:
                                arcpy.management.AssignDefaultToField(
                                    ds_path, field_name, default_val, code
                                )
                            except Exception as e:
                                logger.warning(
                                    "Could not restore default for field '%s' subtype %s in '%s': %s",
                                    field_name, code, ds_path, e,
                                )
                        if domain is not None:
                            # Representation rules domains (RuleID field) are
                            # system-managed and cannot be re-assigned via
                            # AssignDomainToField — skip them silently.
                            if getattr(domain, "domainType", "") == "RepresentationRules":
                                continue
                            try:
                                arcpy.management.AssignDomainToField(
                                    ds_path, field_name, domain.name, code
                                )
                            except Exception as e:
                                logger.warning(
                                    "Could not restore domain '%s' for field '%s' subtype %s in '%s': %s",
                                    domain.name, field_name, code, ds_path, e,
                                )

                except Exception as e:
                    logger.warning("Subtype rename failed for code %s in '%s': %s", code, ds_path, e)
                    changed -= 1
    except Exception:
        return 0
    return changed