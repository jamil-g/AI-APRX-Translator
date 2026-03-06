# AI APRX Translator

Translate every visible string in an **ArcGIS Pro project file (`.aprx`)** from any language to any other language using **OpenAI GPT-4o** — with a single click from the ArcGIS Pro Geoprocessing pane.

---

## What gets translated

| Element | Feature Service layers | Local GDB layers |
|---|:---:|:---:|
| Layer & table names | ✅ | ✅ |
| Symbology legend labels | ✅ | ✅ |
| Field aliases | ❌ *(defined on service)* | ✅ |
| Subtype names | ❌ *(defined on service)* | ✅ |

> **Why the difference?**
> For hosted feature service layers the field aliases and subtype names live on the service endpoint — they can only be changed in ArcGIS Online / Enterprise portal.
> For local File Geodatabase layers the tool writes aliases directly into the GDB schema (`AlterField`) and renames subtypes (`RemoveSubtype` + `AddSubtype`), so any project that opens the data sees the translated text.

---

## Requirements

| Requirement | Details |
|---|---|
| ArcGIS Pro | 3.x (ArcPy must be available) |
| Python | 3.9+ (bundled with ArcGIS Pro) |
| OpenAI SDK | `pip install openai` |
| OpenAI API key | Set as `OPENAI_API_KEY` environment variable |

---

## Setup

1. Clone or download this repository.
2. Install the required SDKs inside ArcGIS Pro's conda environment:
   ```
   conda activate arcgispro-py3
   pip install -r requirements.txt
   ```
3. In ArcGIS Pro, go to **Insert → Toolbox → Add Toolbox** and select `TranslateProject.pyt`.
4. Enter your API key directly in the **Geoprocessing pane** when running the tool.

   **Optional — skip step 4 on every run** by setting the key as an environment variable once:
   ```
   set OPENAI_API_KEY=sk-...        # for OpenAI
   set ANTHROPIC_API_KEY=sk-ant-... # for Claude
   ```
   The toolbox will detect it automatically and pre-fill the key field.

---

## Usage

### From the ArcGIS Pro Geoprocessing pane

Open **GIS Project Translator → Translate ArcGIS Project** and fill in:

| Parameter | Description |
|---|---|
| Input Project (.aprx) | The project you want to translate |
| Output Project (.aprx) | Where to save the translated copy (auto-suggested) |
| Target Language | Any of ~80 supported languages |
| AI Provider | `OpenAI` or `Claude (Anthropic)` |
| API Key | Your API key (masked). Auto-loaded from `OPENAI_API_KEY` or `ANTHROPIC_API_KEY` environment variable if set — you can override it by typing your own. |

The source language is **auto-detected** — no need to specify it.

### From the command line

```python
import arcpy
from main import main

main(
    aprx_input      = r"C:\path\to\project.aprx",
    aprx_output     = r"C:\path\to\project_translated.aprx",
    target_language = "Hebrew",
    provider        = "OpenAI",          # or "Claude (Anthropic)"
    api_key         = "sk-...",
)
```

---

## How it works

```
1. Collect   — walk every map in the project and gather all translatable strings
               (layer names, table names, symbology labels, field aliases, subtype names)

2. Translate — send the de-duplicated list to OpenAI GPT-4o in a single batched call.
               Results are stored in a local JSON cache per target language, so
               repeated runs never re-charge the same text.

3. Apply     — write every translation back:
               • Layer / table names    → ArcPy layer.name
               • Symbology labels       → ArcPy layer.symbology
               • Field aliases (GDB)    → arcpy.management.AlterField
               • Subtype names (GDB)    → arcpy.management.RemoveSubtype / AddSubtype

4. Save      — save a translated copy of the project (original is never modified)
```

---

## Configuration

Edit `config.py` to change defaults:

| Setting | Default | Description |
|---|---|---|
| `DRY_RUN` | `False` | If `True`, logs changes without writing anything |
| `TRANSLATE_MODEL` | `gpt-4o` | OpenAI model to use |
| `MAX_OUTPUT_TOKENS` | `8000` | Max tokens for the translation response |
| `CACHE_DIR` | Script directory | Where per-language cache JSON files are stored |

---

## Project structure

```
TranslateProject.pyt   — ArcGIS Pro Python Toolbox (entry point from the UI)
main.py                — Orchestration: collect → translate → apply → save
arcgis_utils.py        — ArcPy helpers: collect and apply per element type
translator.py          — OpenAI batch translation with local cache
cache.py               — Disk-backed JSON cache (one file per target language)
config.py              — Static settings
.env.example           — Template for environment variables
```

---

## License

MIT