"""The `entrega/` layer: the same collection, organized by beat, without touching the canonical.

`brolls/` is still the truth; `entrega/` is derived and can be regenerated. So the
tests cover: stable names, repeating without damage, removed orphan links, falling back
to a copy when the system refuses to link, a dry run that writes nothing, refused
dangerous paths, preserved files the person edited and a `verify` that warns instead
of failing.
"""

import json
import os
import stat
import tempfile
import types
import unittest
from pathlib import Path
from typing import ClassVar

# The skill's personal folder goes to a temporary one: no test touches ~/.getbrolls.
import _isolation  # noqa: F401  (import side effect: sets GB_HOME)
from _paths import ROOT

from getbrolls import delivery
from getbrolls.ledger import Ledger
from getbrolls.models import candidate, now, set_segment


def fetched(source_id, title, shot=None, clip: str | None = "clips/x.mp4", sheet: str | None = "previews/x.jpg"):
    c = candidate("local", source_id, title, source_url="https://example.org/" + source_id)
    set_segment(c, 0, 2)
    c["creator"]["name"] = "Autora Exemplo"
    c["preview"]["contact_sheet_path"] = sheet
    c["approval"] = {
        "status": "approved",
        "by": "Humano",
        "at": now(),
        "revision": 1,
        "channel": "chat",
        "statement": "aprovo",
    }
    c["rights"]["status"] = "permitted"
    c["rights"]["evidence"] = ["Condições conferidas na página da fonte"]
    c["output"] = {"path": clip, "sha256": "a" * 64, "verified": True}
    c["state"] = "verified"
    if shot:
        c["shot"] = shot
        c["id"] += ":shot:" + shot
    return c


def with_brief(tmp):
    """Valid BRIEF.md with an `opening` beat, so the ladder has somewhere to arrive."""
    import re

    raw = (ROOT / "docs" / "BRIEF.md").read_text(encoding="utf-8")
    block = re.findall(r"```json\s*\n(.*?)\n```", raw, re.DOTALL)[0]
    data = json.loads(block)
    data["beats"] = [data["beats"][0]]
    Path(tmp, "BRIEF.md").write_text(
        raw.replace(block, json.dumps(data, ensure_ascii=False, indent=2), 1),
        encoding="utf-8",
    )


def project(tmp, items):
    """Synthetic project with the `brolls/` files really on disk."""
    ledger = Ledger(tmp)
    stored = [ledger.add(c) for c in items]
    ledger.save_many("fixture", stored)
    for c in stored:
        for rel in (c["output"]["path"], c["preview"].get("contact_sheet_path")):
            if rel:
                path = ledger.root / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                if not path.exists():
                    path.write_bytes(b"conteudo de " + rel.encode())
    return ledger


class DirectoryNames(unittest.TestCase):
    def test_slug_is_ascii_lowercase_and_bounded(self):
        name = delivery.beat_dir_name(1, "opening", "Jensen Huang na GTC — palco, luzes & público")
        self.assertTrue(name.startswith("01-opening-"))
        self.assertLessEqual(len(name), 60)
        self.assertRegex(name, r"^[a-z0-9-]+$")
        # Same target, same name: the folder does not move between two runs.
        self.assertEqual(
            name,
            delivery.beat_dir_name(1, "opening", "Jensen Huang na GTC — palco, luzes & público"),
        )

    def test_path_separators_and_parent_refs_are_refused(self):
        for bad in ("../fuga", "..", "a/b", "a\\b"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                delivery.beat_dir_name(1, bad, "alvo")
        with self.assertRaises(ValueError):
            delivery.beat_dir_name(1, "beat", "../fuga")


class Build(unittest.TestCase):
    def test_creates_one_folder_per_beat_with_media_sheet_and_origin(self):
        with tempfile.TemporaryDirectory() as tmp:
            project(
                tmp,
                [
                    fetched("a", "Palco", shot="opening", clip="clips/a.mp4", sheet="previews/a.jpg"),
                    fetched("b", "Sem beat", clip="clips/b.mp4", sheet="previews/b.jpg"),
                ],
            )
            report = delivery.build_delivery(tmp)
            root = Path(tmp) / "entrega"
            self.assertTrue((root / "README.md").is_file())
            folders = sorted(p.name for p in root.iterdir() if p.is_dir())
            self.assertEqual(2, len(folders))
            self.assertIn(delivery.NO_BEAT, folders)
            beat_dir = next(p for p in root.iterdir() if p.is_dir() and p.name != delivery.NO_BEAT)
            self.assertTrue((beat_dir / (beat_dir.name + ".mp4")).exists())
            self.assertTrue((beat_dir / "contact-sheet.jpg").exists())
            origin = (beat_dir / "ORIGEM.md").read_text(encoding="utf-8")
            self.assertIn("type: delivery-origin", origin)
            self.assertIn("https://example.org/a", origin)
            self.assertIn("a" * 64, origin)
            readme = (root / "README.md").read_text(encoding="utf-8")
            self.assertIn("Palco", readme)
            self.assertIn("| Beat |", readme)
            # The manifest records where the file ended up and how it was linked.
            fresh = Ledger(tmp, recover=False).data["items"]
            for c in fresh:
                self.assertIn(c["delivery"]["method"], ("hardlink", "symlink", "copy"))
                self.assertTrue(c["delivery"]["path"].startswith("entrega/"))
            self.assertEqual(2, len(report["items"]))

    def test_running_twice_changes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            project(tmp, [fetched("a", "Palco", shot="opening")])
            first = delivery.build_delivery(tmp)
            before = {
                str(p.relative_to(tmp)): (p.read_bytes() if p.is_file() else None)
                for p in sorted((Path(tmp) / "entrega").rglob("*"))
            }
            second = delivery.build_delivery(tmp)
            after = {
                str(p.relative_to(tmp)): (p.read_bytes() if p.is_file() else None)
                for p in sorted((Path(tmp) / "entrega").rglob("*"))
            }
            self.assertEqual(before, after)
            self.assertEqual([i["path"] for i in first["items"]], [i["path"] for i in second["items"]])
            self.assertEqual([], second["removed"])

    def test_orphan_links_are_removed_when_the_beat_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = project(tmp, [fetched("a", "Palco", shot="opening")])
            delivery.build_delivery(tmp)
            old = sorted(p.name for p in (Path(tmp) / "entrega").iterdir() if p.is_dir())
            ledger.data["items"][0]["shot"] = "fechamento"
            ledger.save_many("fixture", ledger.data["items"])
            report = delivery.build_delivery(tmp)
            new = sorted(p.name for p in (Path(tmp) / "entrega").iterdir() if p.is_dir())
            self.assertNotEqual(old, new)
            self.assertTrue(report["removed"])
            for name in old:
                self.assertFalse((Path(tmp) / "entrega" / name).exists())

    def test_copy_is_the_last_resort_when_the_system_refuses_to_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            project(tmp, [fetched("a", "Palco", shot="opening")])

            def refuse(*args, **kwargs):
                raise OSError("sem privilégio para linkar")

            original = (os.link, os.symlink)
            os.link, os.symlink = refuse, refuse
            try:
                report = delivery.build_delivery(tmp)
            finally:
                os.link, os.symlink = original
            self.assertEqual(["copy"], [i["method"] for i in report["items"]])
            media = Path(tmp) / report["items"][0]["path"]
            self.assertTrue(media.is_file() and not media.is_symlink())

    def test_dry_run_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            project(tmp, [fetched("a", "Palco", shot="opening")])
            report = delivery.build_delivery(tmp, dry_run=True)
            self.assertTrue(report["dry_run"])
            self.assertEqual(1, len(report["items"]))
            self.assertFalse((Path(tmp) / "entrega").exists())
            self.assertNotIn("delivery", Ledger(tmp, recover=False).data["items"][0])

    def test_dry_run_leaves_the_manifest_byte_identical(self):
        # The dry run takes the same path as `deliver`, including `sync_formats`:
        # none of its steps may rewrite the manifest.
        from getbrolls.commands import execute
        from getbrolls.runtime import audited

        with tempfile.TemporaryDirectory() as tmp:
            project(tmp, [fetched("a", "Palco", shot="opening")])
            Path(tmp, "RULES.md").write_text((ROOT / "docs" / "RULES.md").read_text(encoding="utf-8"), encoding="utf-8")
            manifest = Path(tmp) / "brolls" / "manifest.json"
            before = manifest.read_bytes()
            args = types.SimpleNamespace(
                command="deliver",
                project=tmp,
                env_file=None,
                dry_run=True,
                confirm_format_change=False,
            )
            report = audited(args, execute)
            self.assertEqual(before, manifest.read_bytes())
            self.assertFalse((Path(tmp) / "entrega").exists())
            self.assertEqual(["planned"], [i["method"] for i in report["items"]])

    def test_delivered_media_is_read_only_because_the_inode_is_shared(self):
        with tempfile.TemporaryDirectory() as tmp:
            project(tmp, [fetched("a", "Palco", shot="opening")])
            report = delivery.build_delivery(tmp)
            self.assertEqual("hardlink", report["items"][0]["method"])
            media = Path(tmp) / report["items"][0]["path"]
            self.assertFalse(media.stat().st_mode & stat.S_IWUSR)
            index = (Path(tmp) / "entrega" / "README.md").read_text(encoding="utf-8")
            self.assertIn("editing the original", index)
            origin = next((Path(tmp) / "entrega").rglob("ORIGEM.md")).read_text(encoding="utf-8")
            self.assertIn("editing the original", origin)

    def test_copies_are_forced_by_env_for_people_who_edit_in_place(self):
        with tempfile.TemporaryDirectory() as tmp:
            project(tmp, [fetched("a", "Palco", shot="opening")])
            os.environ["GB_DELIVERY_COPY"] = "1"
            try:
                report = delivery.build_delivery(tmp)
            finally:
                del os.environ["GB_DELIVERY_COPY"]
            self.assertEqual(["copy"], [i["method"] for i in report["items"]])
            media = Path(tmp) / report["items"][0]["path"]
            source = Path(tmp) / "brolls" / "clips" / "x.mp4"
            self.assertFalse(os.path.samestat(media.stat(), source.stat()))
            # The variable's promise is precisely that `entrega/` can be edited.
            self.assertTrue(media.stat().st_mode & stat.S_IWUSR)
            media.write_bytes(b"editei aqui mesmo")
            origin = next((Path(tmp) / "entrega").rglob("ORIGEM.md")).read_text(encoding="utf-8")
            self.assertIn("independent copy", origin)
            self.assertNotIn("editing the original", origin)
            index = (Path(tmp) / "entrega" / "README.md").read_text(encoding="utf-8")
            self.assertIn("independent copy", index)

    def test_the_index_points_at_what_comes_after_the_delivery(self):
        from getbrolls.commands import execute
        from getbrolls.runtime import audited

        with tempfile.TemporaryDirectory() as tmp:
            project(tmp, [fetched("a", "Palco", shot="opening")])
            Path(tmp, "RULES.md").write_text((ROOT / "docs" / "RULES.md").read_text(encoding="utf-8"), encoding="utf-8")
            with_brief(tmp)
            args = types.SimpleNamespace(
                command="deliver",
                project=tmp,
                env_file=None,
                dry_run=False,
                confirm_format_change=False,
            )
            audited(args, execute)
            index = (Path(tmp) / "entrega" / "README.md").read_text(encoding="utf-8")
            # With a valid brief and everything checked, the step before delivery would be
            # `deliver` itself: the index must describe the state AFTER it.
            self.assertNotIn("organizar os trechos conferidos", index)
            self.assertIn("Flow complete", index)

    def test_the_index_never_points_at_a_candidate_the_human_never_saw(self):
        """Friction 1 of round 2: the README was born telling people to inspect a discard."""
        from getbrolls.commands import execute
        from getbrolls.runtime import audited

        with tempfile.TemporaryDirectory() as tmp:
            leftover = candidate("youtube", "descartado", "Livestream 24/7")
            leftover["source_url"] = "https://www.youtube.com/watch?v=descartadoXY"
            project(tmp, [fetched("a", "Palco", shot="opening"), leftover])
            Path(tmp, "RULES.md").write_text((ROOT / "docs" / "RULES.md").read_text(encoding="utf-8"), encoding="utf-8")
            with_brief(tmp)
            args = types.SimpleNamespace(
                command="deliver",
                project=tmp,
                env_file=None,
                dry_run=False,
                confirm_format_change=False,
            )
            audited(args, execute)
            index = (Path(tmp) / "entrega" / "README.md").read_text(encoding="utf-8")
            self.assertIn("Flow complete", index)
            # The discard becomes an aside that names its way out (`reject`), never the next step.
            self.assertIn("1 candidate is left without a decision", index)
            self.assertIn("reject", index)
            self.assertNotIn("Before generating a preview", index)
            self.assertNotIn("inspect --project", index)

    def test_the_index_asks_for_the_pending_decision_instead_of_saying_it_is_done(self):
        """Delivering what was approved does not close the flow while a preview is undecided."""
        from getbrolls.commands import execute
        from getbrolls.runtime import audited

        with tempfile.TemporaryDirectory() as tmp:
            waiting = candidate("local", "espera", "Prévia esperando decisão")
            set_segment(waiting, 0, 2)
            waiting["preview"]["contact_sheet_path"] = "previews/espera.jpg"
            waiting["state"] = "awaiting_approval"
            project(tmp, [fetched("a", "Palco", shot="opening"), waiting])
            Path(tmp, "RULES.md").write_text((ROOT / "docs" / "RULES.md").read_text(encoding="utf-8"), encoding="utf-8")
            with_brief(tmp)
            args = types.SimpleNamespace(
                command="deliver",
                project=tmp,
                env_file=None,
                dry_run=False,
                confirm_format_change=False,
            )
            audited(args, execute)
            index = (Path(tmp) / "entrega" / "README.md").read_text(encoding="utf-8")
            self.assertNotIn("Flow complete", index)
            # The "Next step" section says what is ready and what is still pending.
            self.assertIn(
                "Delivery ready (1 clip). 1 preview without a decision in the project — decide or reject.",
                index,
            )
            # Whoever reads this file is in the folder, not in the conversation: promising that the
            # agent "will open the Storyboard" here is a promise the README cannot keep.
            self.assertNotIn("I will bring up the Storyboard", index)
            self.assertNotIn("Now it is up to you", index)

    def test_a_stray_note_inside_a_beat_folder_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            project(tmp, [fetched("a", "Palco", shot="opening")])
            report = delivery.build_delivery(tmp)
            folder = Path(tmp) / report["items"][0]["path"]
            note = folder.parent / "minhas-anotacoes.txt"
            note.write_text("lembrar de cortar no 3s", encoding="utf-8")
            again = delivery.build_delivery(tmp)
            self.assertTrue(note.is_file())
            self.assertIn(f"{folder.parent.name}/{note.name}", again["kept"])
            self.assertEqual("lembrar de cortar no 3s", note.read_text(encoding="utf-8"))

    def test_one_edited_file_does_not_abort_the_rest_of_the_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            project(
                tmp,
                [
                    fetched("a", "Palco", shot="opening", clip="clips/a.mp4", sheet="previews/a.jpg"),
                    fetched("b", "Plateia", shot="fechamento", clip="clips/b.mp4", sheet="previews/b.jpg"),
                ],
            )
            # The dry run says where each file would land; we plant a conflict before the
            # first delivery, so the item never had a valid record.
            plan = delivery.build_delivery(tmp, dry_run=True)
            first = Path(tmp) / plan["items"][0]["path"]
            second = Path(tmp) / plan["items"][1]["path"]
            first.parent.mkdir(parents=True, exist_ok=True)
            first.write_bytes(b"corte que a pessoa mexeu na mao")
            with self.assertRaises(ValueError) as caught:
                delivery.build_delivery(tmp)
            self.assertIn(first.name, str(caught.exception))
            # The healthy item was materialized despite the other one's conflict.
            self.assertTrue(second.exists())
            self.assertEqual(b"corte que a pessoa mexeu na mao", first.read_bytes())
            # The conflicting item does not count as delivered and leaves the table, so
            # `status` keeps asking for `deliver` instead of saying it is finished.
            stored = Ledger(tmp, recover=False).data["items"]
            delivered = [c["id"] for c in stored if (c.get("delivery") or {}).get("path")]
            conflicted = next(c for c in stored if c["output"]["path"] == "clips/a.mp4")
            self.assertNotIn(conflicted["id"], delivered)
            index = (Path(tmp) / "entrega" / "README.md").read_text(encoding="utf-8")
            self.assertIn("## Conflicts", index)
            self.assertIn(first.name, index.split("## Conflicts", 1)[1])
            self.assertNotIn(first.name, index.split("## Conflicts", 1)[0])

    def test_a_file_the_person_edited_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            project(tmp, [fetched("a", "Palco", shot="opening")])
            report = delivery.build_delivery(tmp)
            media = Path(tmp) / report["items"][0]["path"]
            media.chmod(0o644)
            media.unlink()
            media.write_bytes(b"corte que a pessoa mexeu na mao")
            with self.assertRaises(ValueError) as caught:
                delivery.build_delivery(tmp)
            self.assertIn(media.name, str(caught.exception))
            self.assertEqual(b"corte que a pessoa mexeu na mao", media.read_bytes())


class FrozenFiles(unittest.TestCase):
    """What `deliver` freezes must stay deletable, including on Windows."""

    def test_thaw_unlink_removes_a_read_only_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "congelado.mp4"
            path.write_bytes(b"bytes")
            delivery._freeze(path, "hardlink")
            self.assertFalse(os.access(path, os.W_OK))
            delivery._thaw_unlink(path)
            self.assertFalse(path.exists())

    def test_thaw_unlink_gives_the_write_bit_back_when_unlink_is_refused(self):
        """Simula o Windows: o atributo somente-leitura barra o primeiro `unlink`."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "congelado.mp4"
            path.write_bytes(b"bytes")
            delivery._freeze(path, "hardlink")
            real = Path.unlink
            refused = []

            def windowsish(self, *args, **kwargs):
                if not refused and not os.access(self, os.W_OK):
                    refused.append(str(self))
                    raise PermissionError(13, "read-only file")
                return real(self, *args, **kwargs)

            Path.unlink = windowsish
            try:
                delivery._thaw_unlink(path)
            finally:
                Path.unlink = real
            self.assertEqual([str(path)], refused)
            self.assertFalse(path.exists())

    def test_thaw_unlink_is_used_when_a_frozen_link_becomes_an_orphan(self):
        """Renaming the beat deletes the old link even when it is read-only."""
        with tempfile.TemporaryDirectory() as tmp:
            ledger = project(tmp, [fetched("a", "Palco", shot="opening")])
            delivery.build_delivery(tmp)
            old = sorted(p.name for p in (Path(tmp) / "entrega").iterdir() if p.is_dir())
            frozen = list((Path(tmp) / "entrega").rglob("*.mp4"))
            self.assertTrue(frozen and not os.access(frozen[0], os.W_OK))
            ledger.data["items"][0]["shot"] = "fechamento"
            ledger.save_many("fixture", ledger.data["items"])
            delivery.build_delivery(tmp)
            for name in old:
                self.assertFalse((Path(tmp) / "entrega" / name).exists())


class OriginAuthor(unittest.TestCase):
    def test_channel_is_the_credit_when_the_provider_gave_no_creator_name(self):
        c = fetched("a", "Palco", shot="opening")
        c["creator"]["name"] = None
        c["channel"] = "Canal do Exemplo"
        self.assertIn("- Author: Canal do Exemplo", delivery.render_origin(c, "a.mp4"))

    def test_creator_name_still_wins_over_the_channel(self):
        c = fetched("a", "Palco", shot="opening")
        c["channel"] = "Canal do Exemplo"
        self.assertIn("- Author: Autora Exemplo", delivery.render_origin(c, "a.mp4"))

    def test_without_any_credit_the_line_stays_explicit(self):
        c = fetched("a", "Palco", shot="opening")
        c["creator"]["name"] = None
        self.assertIn("- Author: not provided", delivery.render_origin(c, "a.mp4"))


class VerifyHook(unittest.TestCase):
    def test_delivery_failure_only_warns_and_verify_still_succeeds(self):
        from getbrolls import delivery as module
        from getbrolls.commands import execute
        from getbrolls.runtime import audited

        with tempfile.TemporaryDirectory() as tmp:
            project(tmp, [fetched("a", "Palco", shot="opening", clip=None)])
            Path(tmp, "RULES.md").write_text((ROOT / "docs" / "RULES.md").read_text(encoding="utf-8"), encoding="utf-8")
            original = module.build_delivery

            def boom(*args, **kwargs):
                raise OSError("disco cheio")

            module.build_delivery = boom
            try:
                args = types.SimpleNamespace(
                    command="verify",
                    project=tmp,
                    env_file=None,
                    confirm_format_change=False,
                )
                result = audited(args, execute)
            finally:
                module.build_delivery = original
            self.assertEqual(0, result["count"])
            self.assertIn("DELIVERY_LINK_FAILED", [w["code"] for w in result.get("warnings", [])])


class MixedDeliveryIndex(unittest.TestCase):
    """Part link, part copy: no global notice is true for both."""

    ROWS: ClassVar[list] = [
        {
            "beat": "opening",
            "narration": "Fala 1",
            "target": "Palco",
            "file": "01/a.mp4",
            "state": "verified",
            "rights": "permitted",
            "method": "hardlink",
        },
        {
            "beat": "meio",
            "narration": "Fala 2",
            "target": "Plateia",
            "file": "02/b.mp4",
            "state": "verified",
            "rights": "permitted",
            "method": "copy",
        },
    ]

    def test_the_column_answers_per_row_instead_of_one_global_warning(self):
        index = delivery.render_index(self.ROWS, "nada pendente")
        self.assertIn("| Beat | Narration | Target | File | State | Rights | Editing |", index)
        self.assertIn("| 01/a.mp4 | verified | permitted | shared original |", index)
        self.assertIn("| 02/b.mp4 | verified | permitted | editable |", index)
        self.assertIn("**This delivery has both cases.**", index)
        # The global notices would lie about half of the files.
        self.assertNotIn("**Editing here is editing the original.**", index)
        self.assertNotIn("**This is an independent copy**", index)

    def test_a_uniform_delivery_keeps_the_single_warning_and_no_column(self):
        links = delivery.render_index([self.ROWS[0]], "x")
        self.assertIn("**Editing here is editing the original.**", links)
        self.assertNotIn("Editing |", links)
        self.assertNotIn("shared original", links)
        copies = delivery.render_index([self.ROWS[1]], "x", copies=True)
        self.assertIn("**This is an independent copy**", copies)
        self.assertNotIn("Editing |", copies)

    def test_a_real_mixed_delivery_produces_the_column(self):
        from unittest.mock import patch

        real = delivery.link_or_copy
        calls = {"n": 0}

        def alternating(src, dest, read_only=False):
            # The first file becomes a link, the second falls back to a copy. The real case is
            # the system refusing the link for a single file (another volume, for example).
            calls["n"] += 1
            if calls["n"] == 2:  # noqa: PLR2004 - second file of the pair (see the comment above)
                import shutil

                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dest)
                return "copy"
            return real(src, dest, read_only=read_only)

        with tempfile.TemporaryDirectory() as tmp:
            project(
                tmp,
                [
                    fetched("a", "Palco", shot="opening", clip="clips/a.mp4", sheet=None),
                    fetched("b", "Plateia", shot="meio", clip="clips/b.mp4", sheet=None),
                ],
            )
            with patch.object(delivery, "link_or_copy", alternating):
                report = delivery.build_delivery(tmp)
            self.assertEqual({"hardlink", "copy"}, {i["method"] for i in report["items"]})
            index = Path(report["readme"]).read_text(encoding="utf-8")
            self.assertIn("| Editing |", index)
            self.assertIn("shared original", index)
            self.assertIn("editable", index)
            self.assertIn("**This delivery has both cases.**", index)


class EmptyDeliveryIndex(unittest.TestCase):
    """Project without any clip yet: the README table must still be a table."""

    def cells(self, line):
        return [cell.strip() for cell in line.strip().strip("|").split("|")]

    def test_the_empty_row_has_exactly_one_cell_per_header(self):
        index = delivery.render_index([], "nada pendente")
        table = [line for line in index.splitlines() if line.startswith("|")]
        header, divider, row = table
        self.assertEqual(len(self.cells(header)), len(self.cells(row)))
        self.assertEqual(len(self.cells(header)), len(self.cells(divider)))
        # The message stays in that file's column, and the others stay blank.
        self.assertEqual(["—", "—", "—", "no clip collected yet", "—", "—"], self.cells(row))

    def test_a_real_empty_project_writes_the_same_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            project(tmp, [])
            report = delivery.build_delivery(tmp)
            self.assertEqual([], report["rows"])
            table = [
                line for line in Path(report["readme"]).read_text(encoding="utf-8").splitlines() if line.startswith("|")
            ]
            self.assertEqual(3, len(table))
            self.assertEqual({6}, {len(self.cells(line)) for line in table})


if __name__ == "__main__":
    unittest.main()
