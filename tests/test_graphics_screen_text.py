"""On-screen template text follows the video's language from BRIEF.md; English stays the fallback."""

import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _paths  # noqa: F401

from getbrolls import graphics
from getbrolls.graphics_screen_text import (
    DEFAULT,
    SUPPORTED,
    TEMPLATE_KEYS,
    TEXT,
    localize,
    screen_language,
    validate,
)

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_SOURCES = {
    "numeric-stat": "NumericStat.jsx",
    "timeline": "Timeline.jsx",
    "map": "MapScene.jsx",
    "custom": "CustomScene.jsx",
}


def _project(tmp, language=None):
    project = Path(tmp)
    if language is not None:
        brief = {"video": {"title": "Test"}, "source": {"language": language}}
        (project / "BRIEF.md").write_text("# Brief\n\n```json\n" + json.dumps(brief) + "\n```\n", encoding="utf-8")
    return project


def _props(claim_status="unverified_scenario", claim_note=graphics.UNVERIFIED_CLAIM_NOTE):
    return {
        "value": "440",
        "unit": "kg",
        "label": "de uranio enriquecido al 60 %",
        "claim_status": claim_status,
        "claim_note": claim_note,
        "narration": "Irán tiene 440 kilos.",
        "timing_basis": "estimated",
    }


class ScreenLanguageTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("GB_BRIEF_FILE", None)

    def test_brief_language_region_is_reduced_to_a_supported_language(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual({"language": "es", "requested": "es-ES"}, screen_language(_project(tmp, "es-ES")))

    def test_missing_brief_or_language_keeps_english(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual({"language": DEFAULT, "requested": None}, screen_language(_project(tmp)))
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual({"language": DEFAULT, "requested": None}, screen_language(_project(tmp, "")))

    def test_russian_is_offered_with_its_own_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual({"language": "ru", "requested": "ru-RU"}, screen_language(_project(tmp, "ru-RU")))
        self.assertEqual("ХРОНОЛОГИЯ", localize(_props(), "timeline", "ru")["screen_text"]["timeline_eyebrow"])

    def test_language_without_template_text_keeps_english_and_says_what_was_asked(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual({"language": DEFAULT, "requested": "fr-FR"}, screen_language(_project(tmp, "fr-FR")))


class LocalizeTests(unittest.TestCase):
    def test_english_leaves_render_props_untouched(self):
        props = _props()
        self.assertIs(props, localize(props, "numeric-stat", "en"))
        self.assertNotIn("screen_text", props)

    def test_spanish_records_language_and_only_the_template_strings(self):
        for template, keys in TEMPLATE_KEYS.items():
            out = localize(_props(), template, "es")
            self.assertEqual("es", out["screen_language"])
            self.assertEqual({key: TEXT["es"][key] for key in keys}, out["screen_text"])
            validate(out)

    def test_stock_claim_notes_are_translated_but_source_titles_are_not(self):
        out = localize(_props(), "numeric-stat", "es")
        self.assertTrue(out["claim_note"].startswith(TEXT["es"]["claim_unverified"]))
        synthetic = localize(_props("synthetic", graphics.SYNTHETIC_CLAIM_NOTE), "numeric-stat", "es")
        self.assertTrue(synthetic["claim_note"].startswith(TEXT["es"]["claim_synthetic"]))
        sourced = localize(_props("sourced", graphics.SOURCED_CLAIM_NOTE), "numeric-stat", "es")
        self.assertNotIn("recorded evidence", sourced["claim_note"])
        titles = "Memorando de Budapest, 1994 (Wikisource)"
        self.assertEqual(titles, localize(_props("sourced", titles), "timeline", "es")["claim_note"])

    def test_every_language_translates_every_key(self):
        for language in SUPPORTED:
            self.assertEqual(set(TEXT[DEFAULT]), set(TEXT[language]), language)


class ValidateTests(unittest.TestCase):
    def test_props_without_screen_text_stay_valid(self):
        validate(_props())
        graphics._validate_clip_props(_props())

    def test_localized_props_pass_clip_validation(self):
        graphics._validate_clip_props(localize(_props(), "timeline", "es"))

    def test_malformed_screen_text_is_refused(self):
        good = localize(_props(), "timeline", "es")
        bad_cases = (
            {**good, "screen_language": "xx"},
            {**good, "screen_language": "en"},
            {**good, "screen_text": {"unknown_key": "x"}},
            {**good, "screen_text": {"timeline_eyebrow": "\x00"}},
            {**good, "screen_text": {"timeline_eyebrow": 3}},
            {**good, "screen_text": {}},
            {key: value for key, value in good.items() if key != "screen_language"},
        )
        for props in bad_cases:
            with self.assertRaises(ValueError):
                graphics._validate_clip_props(props)


class FontTests(unittest.TestCase):
    def test_only_cyrillic_text_brings_the_cyrillic_font_files(self):
        self.assertEqual(graphics.FONT_FILES, graphics.font_files("es"))
        self.assertEqual(graphics.FONT_FILES + graphics.CYRILLIC_FONT_FILES, graphics.font_files("ru"))

    def test_frozen_versions_accept_either_font_set_and_nothing_else(self):
        digest = "0" * 64
        for names in (graphics.FONT_FILES, graphics.FONT_FILES + graphics.CYRILLIC_FONT_FILES):
            graphics._validate_font_hashes(dict.fromkeys(names, digest))
        with self.assertRaises(ValueError):
            graphics._validate_font_hashes(dict.fromkeys(graphics.CYRILLIC_FONT_FILES, digest))

    def test_templates_load_cyrillic_faces_as_optional(self):
        for name in ("LocalFonts.jsx", "NumericStat.jsx"):
            source = (ROOT / "scripts" / "graphics" / "src" / name).read_text(encoding="utf-8")
            self.assertIn("cyrillic", source, name)
            self.assertIn("allSettled", source, name)


class TemplateFallbackTests(unittest.TestCase):
    def test_each_template_reads_its_keys_with_the_english_text_as_fallback(self):
        for template, name in TEMPLATE_SOURCES.items():
            source = (ROOT / "scripts" / "graphics" / "src" / name).read_text(encoding="utf-8")
            self.assertIn("screen_text", source, name)
            for key in TEMPLATE_KEYS[template]:
                self.assertIn(f"{key}: {json.dumps(TEXT[DEFAULT][key], ensure_ascii=False)}", source, (name, key))
                self.assertRegex(source, rf"text\.{re.escape(key)}\b", (name, key))


if __name__ == "__main__":
    unittest.main()
