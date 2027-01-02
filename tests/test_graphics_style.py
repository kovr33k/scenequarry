"""Offline private pack tests."""

import json
import tempfile
import unittest
from pathlib import Path

import _isolation  # noqa: F401 - isolate personal storage before importing the CLI
from _cli import run_cli
from test_graphics_review import _assign, _project

from getbrolls import graphics_style
from getbrolls.ledger import Ledger


def pack_fixture(folder):
    folder.mkdir()
    manifest = {
        "schema_version": 1,
        "id": "example",
        "colors": {"background": "#101010", "accent": "#FFC000"},
        "fonts": [
            {"family": "Example", "weight": 700, "style": "normal", "file": "bold.woff2", "license": "license.txt"}
        ],
        "text_sizes": {"title": 96, "body": 48},
        "rules": ["layout.md"],
        "logos": {"primary": "primary.png"},
        "terms": {
            ref: {
                "rendered_use": "permitted",
                "raw_redistribution": raw,
                "conditions": "Synthetic fixture only",
                "evidence": ["Synthetic declaration"],
            }
            for ref, raw in (("primary.png", "restricted"), ("bold.woff2", "permitted"))
        },
    }
    for name in ("bold.woff2", "primary.png", "layout.md", "license.txt"):
        (folder / name).write_text("private synthetic " + name)
    (folder / "style.json").write_text(json.dumps(manifest))
    return manifest


class PackTests(unittest.TestCase):
    def test_strict_schema_and_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            m = pack_fixture(Path(tmp) / "pack")
            for changes in (
                {"extra": 1},
                {"schema_version": True},
                {"colors": {}},
                {"text_sizes": {"title": 0, "body": 10}},
                {"fonts": m["fonts"] * 2},
                *(
                    {"rules": [ref]}
                    for ref in (
                        "../rule.md",
                        "bad./a.md",
                        "https://invalid",
                        "bad:stream.md",
                        "NUL.md",
                        "node_modules/a.md",
                    )
                ),
                {"rules": ["layout.md", "LAYOUT.md"]},
            ):
                with self.subTest(changes=changes), self.assertRaises(ValueError):
                    graphics_style._layout({**m, **changes})

    def test_samples_and_numbers_are_part_of_the_pack_but_not_of_a_rendered_scene(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "pack"
            m = pack_fixture(folder)
            m |= {"samples": {"term": {"use": "A date on a scale", "file": "samples/term.jsx"}}, "numbers": "scene"}
            (folder / "style.json").write_text(json.dumps(m))
            with self.assertRaisesRegex(ValueError, "term.jsx"):
                graphics_style.snapshot(root, folder)
            (folder / "samples").mkdir()
            (folder / "samples" / "term.jsx").write_text("private synthetic sample")
            style = graphics_style.snapshot(root, folder)
            self.assertIn(("sample", "samples/term.jsx"), {(f["role"], f["ref"]) for f in style["files"]})
            self.assertFalse({"samples", "numbers"} & set(graphics_style.props(style)))
            for changes in (
                {"numbers": "always"},
                {"samples": {"term": {"file": "samples/term.jsx"}}},
                {"samples": {"term": {"use": "A date", "file": "layout.md"}}},
                {"samples": {"term": {"use": "A date", "file": "../term.jsx"}}},
            ):
                with self.subTest(changes=changes), self.assertRaises(ValueError):
                    graphics_style._layout({**m, **changes})

    def test_non_latin_names_and_svg_logo_are_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "pack"
            m = pack_fixture(folder)
            (folder / "правила").mkdir()
            (folder / "правила" / "вид.md").write_text("private synthetic rule", encoding="utf-8")
            (folder / "знак.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
            m["rules"] = ["правила/вид.md"]
            m["logos"] = {"primary": "знак.svg"}
            m["terms"]["знак.svg"] = m["terms"].pop("primary.png")
            (folder / "style.json").write_text(json.dumps(m), encoding="utf-8")
            style = graphics_style.snapshot(root, folder)
            self.assertIn("знак.svg", {Path(a["ref"]).name for a in graphics_style.assets(style)})

    def test_permissions_are_per_asset_and_snapshot_tampering_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "pack"
            m = pack_fixture(folder)
            m["terms"]["primary.png"]["raw_redistribution"] = "permitted"
            m["terms"]["bold.woff2"]["raw_redistribution"] = "restricted"
            (folder / "style.json").write_text(json.dumps(m))
            style = graphics_style.snapshot(root, folder)
            font, logo = graphics_style.assets(style)
            self.assertEqual("restricted", font["raw_redistribution"])
            self.assertEqual("permitted", logo["raw_redistribution"])
            (graphics_style.location(root, style) / "layout.md").write_text("modified")
            with self.assertRaisesRegex(ValueError, "changed"):
                graphics_style.freeze(root, root / "frozen", style)
            del m["terms"]["primary.png"]
            (folder / "style.json").write_text(json.dumps(m))
            with self.assertRaisesRegex(ValueError, "primary.png"):
                list(graphics_style.assets(graphics_style.snapshot(root, folder)))

    def test_refresh_preserves_documentary_revision(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = _project(tmp)
            _assign(tmp)
            pack = Path(tmp) / "pack"
            pack_fixture(pack)
            first = run_cli("graphics-style", "--pack", pack, project=project)
            again = run_cli("graphics-style", "--refresh", project=project)
            self.assertEqual(first["style"], again["style"])
            (pack / "layout.md").write_text("changed")
            changed = run_cli("graphics-style", "--refresh", project=project)
            self.assertNotEqual(first["style"]["pack_sha256"], changed["style"]["pack_sha256"])
            data = Ledger(project, recover=False).data["graphics"]
            self.assertEqual(1, data["occurrences"]["stat-01"]["style_revision"])
            self.assertEqual(3, len(data["style_revisions"]))
            self.assertNotIn(str(pack), str(data))
