# TranslateProject.pyt — ArcGIS Pro Python Toolbox
# Drop this file into your toolbox folder and add it to ArcGIS Pro.

import os
import sys

# Make sure sibling modules (config, main, …) are importable
sys.path.insert(0, os.path.dirname(__file__))

# ── Language list ──────────────────────────────────────────────────────────────
# Sourced from the ISO 639-1 standard (top ~80 world languages by speaker count
# and GIS relevance).  Add or remove entries here as needed.
LANGUAGES = [
    "Afrikaans", "Albanian", "Amharic", "Arabic", "Armenian", "Azerbaijani",
    "Basque", "Belarusian", "Bengali", "Bosnian", "Bulgarian",
    "Catalan", "Chinese (Simplified)", "Chinese (Traditional)",
    "Croatian", "Czech",
    "Danish", "Dutch",
    "English", "Estonian",
    "Finnish", "French",
    "Galician", "Georgian", "German", "Greek", "Gujarati",
    "Hausa", "Hebrew", "Hindi", "Hungarian",
    "Icelandic", "Igbo", "Indonesian", "Irish", "Italian",
    "Japanese",
    "Kannada", "Kazakh", "Khmer", "Korean", "Kurdish",
    "Latvian", "Lithuanian",
    "Macedonian", "Malay", "Maltese", "Marathi", "Mongolian",
    "Nepali", "Norwegian",
    "Pashto", "Persian", "Polish", "Portuguese", "Punjabi",
    "Romanian", "Russian",
    "Serbian", "Sinhala", "Slovak", "Slovenian", "Somali",
    "Spanish", "Swahili", "Swedish",
    "Tagalog", "Tamil", "Telugu", "Thai", "Turkish",
    "Ukrainian", "Urdu", "Uzbek",
    "Vietnamese",
    "Welsh",
    "Xhosa", "Yoruba",
    "Zulu",
]


# ── Toolbox definition ─────────────────────────────────────────────────────────

class Toolbox:
    def __init__(self):
        self.label = "GIS Project Translator"
        self.alias  = "gistranslator"
        self.tools  = [TranslateProject]


class TranslateProject:
    def __init__(self):
        self.label       = "Translate ArcGIS Project"
        self.description = (
            "Translate all layer names, table names, symbology labels, "
            "field aliases, and subtype names in an ArcGIS Pro project "
            "from one language to another using OpenAI GPT-4o.\n\n"
            "The tool batches every string into a single API call and caches "
            "results locally, so repeated runs never re-charge the same text."
        )
        self.canRunInBackground = False

    # ── Parameters ────────────────────────────────────────────────────────────

    def getParameterInfo(self):
        import os
        import arcpy

        # 0 — input project file
        p_input = arcpy.Parameter(
            displayName   = "Input Project (.aprx)",
            name          = "input_aprx",
            datatype      = "DEFile",
            parameterType = "Required",
            direction     = "Input",
        )
        p_input.filter.list = ["aprx"]

        # 1 — output project file
        p_output = arcpy.Parameter(
            displayName   = "Output Project (.aprx)",
            name          = "output_aprx",
            datatype      = "DEFile",
            parameterType = "Required",
            direction     = "Output",
        )
        p_output.filter.list = ["aprx"]

        # 2 — target language (dropdown); source is auto-detected by the AI
        p_target = arcpy.Parameter(
            displayName   = "Target Language",
            name          = "target_language",
            datatype      = "GPString",
            parameterType = "Required",
            direction     = "Input",
        )
        p_target.filter.type = "ValueList"
        p_target.filter.list = LANGUAGES
        p_target.value       = "English"

        # 3 — AI provider
        p_provider = arcpy.Parameter(
            displayName   = "AI Provider",
            name          = "ai_provider",
            datatype      = "GPString",
            parameterType = "Required",
            direction     = "Input",
        )
        p_provider.filter.type = "ValueList"
        p_provider.filter.list = ["OpenAI", "Claude (Anthropic)"]
        p_provider.value       = "OpenAI"

        # 4 — API key (masked); required — without it the AI cannot be called.
        #     Pre-filled from OPENAI_API_KEY on load (matches default provider).
        p_key = arcpy.Parameter(
            displayName   = "API Key",
            name          = "api_key",
            datatype      = "GPStringHidden",
            parameterType = "Required",
            direction     = "Input",
        )
        p_key.value = os.environ.get("OPENAI_API_KEY", "")

        return [p_input, p_output, p_target, p_provider, p_key]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        """Auto-suggest output path; pre-populate API key from environment."""
        import os
        p_input, p_output, _target, p_provider, p_key = parameters

        # Auto-suggest output path when input is filled in
        if p_input.altered and not p_output.altered and p_input.valueAsText:
            from pathlib import Path
            src = Path(p_input.valueAsText)
            p_output.value = str(src.with_stem(src.stem + "_translated"))

        # Pre-fill API key from environment variable when the user hasn't
        # typed their own key.  Switching provider updates the key accordingly.
        if not p_key.altered:
            provider = p_provider.valueAsText or "OpenAI"
            if provider == "Claude (Anthropic)":
                env_key = os.environ.get("ANTHROPIC_API_KEY", "")
            else:
                env_key = os.environ.get("OPENAI_API_KEY", "")
            p_key.value = env_key  # blank if not set — user must fill it in

    def updateMessages(self, parameters):
        pass

    # ── Execution ─────────────────────────────────────────────────────────────

    def execute(self, parameters, messages):
        from main import main
        main(
            aprx_input      = parameters[0].valueAsText,
            aprx_output     = parameters[1].valueAsText,
            target_language = parameters[2].valueAsText or "English",
            provider        = parameters[3].valueAsText or "OpenAI",
            api_key         = parameters[4].valueAsText,
        )