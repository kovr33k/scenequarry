"""On-screen text of the graphics templates in the video's language.

The templates keep the English text as their fallback. A render in another supported
language records the language and the exact strings in its frozen props, so a version
keeps showing what it was rendered with even after the dictionary changes. The
language comes from BRIEF.md `source.language`, which import-beats fills from the
approved beat file. A Russian render also freezes the Cyrillic IBM Plex Sans files, so
Cyrillic text never falls back to a system font.
"""

import re

DEFAULT = "en"

TEXT = {
    "en": {
        "claim_synthetic": "Synthetic draft value",
        "claim_sourced": "Sourced from recorded evidence",
        "claim_unverified": "Unverified scenario claim",
        "estimated_timing": "Estimated draft timing",
        "estimated_draft": "Estimated draft · no narration timing",
        "timeline_eyebrow": "CHRONOLOGY",
        "timeline_synthetic": "Synthetic dated milestones",
        "timeline_sourced": "Dates and labels tied to saved evidence",
        "timeline_unverified": "Unverified scenario dates",
        "timeline_spacing": "Spacing is illustrative; no event duration implied.",
        "map_eyebrow": "GEOGRAPHY",
        "map_synthetic": "Synthetic geography",
        "map_sourced": "Selected source geometry; treatments follow saved evidence",
        "map_projection": "Equirectangular framing, not an area measurement.",
        "map_legend": (
            "Solid: selected geography / recognized border · Dashed amber: claim · "
            "Hollow marker: illustration, not a real site"
        ),
    },
    "es": {
        "claim_synthetic": "Valor sintético de borrador",
        "claim_sourced": "Según las fuentes registradas",
        "claim_unverified": "Dato del guion sin verificar",
        "estimated_timing": "Tiempos de borrador estimados",
        "estimated_draft": "Borrador estimado · sin tiempos de narración",
        "timeline_eyebrow": "CRONOLOGÍA",
        "timeline_synthetic": "Hitos sintéticos",
        "timeline_sourced": "Fechas y textos según las fuentes registradas",
        "timeline_unverified": "Fechas del guion sin verificar",
        "timeline_spacing": "Espaciado ilustrativo; no indica la duración de los hechos.",
        "map_eyebrow": "GEOGRAFÍA",
        "map_synthetic": "Geografía sintética",
        "map_sourced": "Geometría de las fuentes seleccionadas; el tratamiento sigue las pruebas registradas",
        "map_projection": "Proyección equirectangular; no mide superficies.",
        "map_legend": (
            "Sólido: geografía seleccionada / frontera reconocida · Discontinuo ámbar: territorio reclamado · "
            "Marcador hueco: ilustración, no un lugar real"
        ),
    },
    "ru": {
        "claim_synthetic": "Синтетическое черновое значение",
        "claim_sourced": "По записанным источникам",
        "claim_unverified": "Утверждение сценария не проверено",
        "estimated_timing": "Черновой оценочный тайминг",
        "estimated_draft": "Черновик · без тайминга озвучки",
        "timeline_eyebrow": "ХРОНОЛОГИЯ",
        "timeline_synthetic": "Синтетические вехи",
        "timeline_sourced": "Даты и подписи по записанным источникам",
        "timeline_unverified": "Даты сценария не проверены",
        "timeline_spacing": "Интервалы условные; длительность событий не показана.",
        "map_eyebrow": "ГЕОГРАФИЯ",
        "map_synthetic": "Синтетическая география",
        "map_sourced": "Геометрия выбранных источников; оформление по записанным данным",
        "map_projection": "Равнопромежуточная проекция; площади не сравниваются.",
        "map_legend": (
            "Сплошная: выбранная территория / признанная граница · Янтарный пунктир: заявленная территория · "
            "Полый маркер: иллюстрация, не реальное место"
        ),
    },
}
SUPPORTED = tuple(TEXT)
CYRILLIC = ("ru",)

TEMPLATE_KEYS = {
    "numeric-stat": ("claim_synthetic", "claim_sourced", "claim_unverified", "estimated_timing"),
    "timeline": (
        "timeline_eyebrow",
        "timeline_synthetic",
        "timeline_sourced",
        "timeline_unverified",
        "estimated_timing",
        "timeline_spacing",
    ),
    "map": ("map_eyebrow", "map_synthetic", "map_sourced", "map_projection", "map_legend", "estimated_draft"),
    "custom": ("estimated_draft",),
}

_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
TEXT_LIMIT = 500


def _stock_notes():
    # The English notes graphics-assign and graphics-facts write into an occurrence.
    from .graphics import SOURCED_CLAIM_NOTE, SYNTHETIC_CLAIM_NOTE, UNVERIFIED_CLAIM_NOTE

    return {
        "es": {
            SYNTHETIC_CLAIM_NOTE: "Valor sintético de borrador.",
            UNVERIFIED_CLAIM_NOTE: "Dato del guion sin verificar; no investigado ni publicado como hecho.",
            SOURCED_CLAIM_NOTE: "Según las fuentes registradas para este gráfico.",
        },
        "ru": {
            SYNTHETIC_CLAIM_NOTE: "Синтетическое черновое значение.",
            UNVERIFIED_CLAIM_NOTE: "Утверждение сценария не проверено; не исследовано и не подаётся как факт.",
            SOURCED_CLAIM_NOTE: "По записанным источникам для этой графики.",
        },
    }


def screen_language(project):
    """The on-screen language for a project, with what BRIEF.md asked for."""
    from .brief import load_brief

    try:
        brief = load_brief(project)
    except (ValueError, OSError):
        return {"language": DEFAULT, "requested": None}
    source = brief.get("source") if isinstance(brief, dict) else None
    requested = source.get("language") if isinstance(source, dict) else None
    if not isinstance(requested, str) or not requested.strip():
        return {"language": DEFAULT, "requested": None}
    requested = requested.strip()
    primary = re.split(r"[-_]", requested, maxsplit=1)[0].lower()
    return {"language": primary if primary in SUPPORTED else DEFAULT, "requested": requested}


def localize(props, template, language):
    """Render props with the template's strings in `language`; English returns props as they are."""
    if language == DEFAULT:
        return props
    out = dict(props)
    out["screen_language"] = language
    out["screen_text"] = {key: TEXT[language][key] for key in TEMPLATE_KEYS[template]}
    note = _stock_notes()[language].get(props.get("claim_note"))
    if note:
        out["claim_note"] = note
    return out


def validate(props):
    """Frozen props either carry no screen text or a supported non-English language with known keys."""
    language = props.get("screen_language")
    text = props.get("screen_text")
    if language is None and text is None:
        return
    if language not in SUPPORTED or language == DEFAULT or not isinstance(text, dict) or not text:
        raise ValueError("Graphics screen text must name a supported non-English language and its strings.")
    for key, value in text.items():
        if key not in TEXT[DEFAULT] or not isinstance(value, str) or not value.strip():
            raise ValueError("Graphics screen text has an unknown key or an empty value.")
        if len(value) > TEXT_LIMIT or _CONTROL.search(value):
            raise ValueError("Graphics screen text must be short text without control characters.")
