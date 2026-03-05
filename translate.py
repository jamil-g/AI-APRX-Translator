# This file has been refactored into focused modules.
# Run the tool via:  python main.py
#
# Module layout:
#   config.py       — project path, DRY_RUN flag, model & cache settings
#   cache.py        — disk-backed JSON translation cache
#   translator.py   — OpenAI batch translation (Portuguese → English)
#   arcgis_utils.py — collect / apply helpers (layers, tables, symbology, schema)
#   main.py         — entry point

from main import main  # noqa: F401  (allows: python translate.py)

if __name__ == "__main__":
    main()