"""Synthetic external author transport and lifecycle."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import _isolation  # noqa: F401 - isolate personal storage before importing the CLI
from _cli import run_cli
from _media import skip_unless_ffmpeg
from _paths import ROOT
from test_graphics_review import ENV, _approve, _project, _review_payload, _write_review
from test_graphics_scenes import scene_fixture
from test_graphics_style import pack_fixture

from getbrolls import graphics_agent, scene_footage
from getbrolls.cli import parse_args
from getbrolls.graphics_author import author_command, validate_jsx, written_ahead
from getbrolls.ledger import Ledger, digest
from getbrolls.models import candidate
from getbrolls.runtime import project_lock

JSX = """import {useCurrentFrame,useVideoConfig} from 'remotion';
import {scaleLinear} from 'd3';
export function AuthorScene(){const f=useCurrentFrame();const {fps}=useVideoConfig();return <div>{f/fps}</div>}"""
QUOTA = "Gemini Models\tWeekly Limit Remaining\t50%\t2026-12-23T17:02:07Z\nClaude and GPT models\tFive Hour Limit Remaining\t97%\t2026-12-20T23:25:24Z"
PARSER = bool(shutil.which("node") and (ROOT / "scripts/graphics/node_modules/@babel/parser").is_dir())


class AuthorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = _project(tmp.name)
        _, record = scene_fixture(self.project, "custom")
        self.content = {k: record[k] for k in ("beats", "title", "caption", "data")}
        self.permission = {
            "ref": "graphics-data/AuthorScene.jsx",
            "rendered_use": "permitted",
            "raw_redistribution": "permitted",
            "evidence": ["Synthetic authorship"],
            "conditions": "Synthetic fixture only",
        }
        self.response = {}
        self.code = JSX
        self.calls = []

    def fake(self, work, argv, timeout):
        self.calls.append(argv)
        self.assertNotIn(self.project, str(argv))
        self.assertGreater(timeout, 0)
        if argv[1] == "usage":
            return subprocess.CompletedProcess(argv, 0, QUOTA, "")
        self.assertNotIn(self.project, (work / "packet.json").read_text())
        self.assertFalse((work / "primary.png").exists())
        if self.code:
            (work / "AuthorScene.jsx").write_text(self.code)
        if isinstance(self.response, BaseException):
            raise self.response
        (work / "content.json").write_text(json.dumps(self.content))
        return subprocess.CompletedProcess(argv, 0, json.dumps(self.response), "")

    def conversation(self, *turns):
        """Script consecutive agent turns that share one conversation and report running totals."""
        original, turns = self.fake, list(turns)

        def fake(work, argv, timeout):
            if argv[1] != "usage":
                turn = turns.pop(0)
                self.seen.append({p.name: p.read_text() for p in work.iterdir() if p.is_file()})
                self.content = turn["content"]
                self.response = {
                    "conversation_id": "synthetic-1",
                    "duration_seconds": turn["total"],
                    "usage": {"input_tokens": turn["total"] * 100, "output_tokens": turn["total"] * 10},
                }
            return original(work, argv, timeout)

        self.seen = []
        self.fake = fake

    def prompts(self):
        return [argv for argv in self.calls if argv[1] == "-p"]

    def author(self, *flags, clips=()):
        args = parse_args(
            [
                "graphics-author",
                "--project",
                self.project,
                "--occurrence",
                "scene-01",
                "--material-use",
                json.dumps(self.permission),
                *flags,
            ]
        )
        args.clips = clips
        with patch.object(graphics_agent, "_call", self.fake):
            return author_command(Ledger(self.project), args)

    def state(self):
        return Ledger(self.project, recover=False).data["graphics"]

    def ahead(self, change=lambda written: None):
        """Author one scene the way chapter-graphics does: the model works before the lock is taken."""
        original = self.fake

        def fake(work, argv, timeout):
            with project_lock(self.project, timeout=1):  # fails when the command itself holds the project
                return original(work, argv, timeout)

        flags = ["--project", self.project, "--occurrence", "scene-01"]
        args = parse_args(["graphics-author", *flags, "--material-use", json.dumps(self.permission)])
        with (
            patch.object(graphics_agent, "_call", fake),
            written_ahead(self.project, args),
            project_lock(self.project, timeout=1),
        ):
            change(args.written)
            return author_command(Ledger(self.project), args)

    @patch("getbrolls.graphics_author.validate_jsx", return_value=None)
    def test_a_scene_is_written_while_the_project_is_free_and_bound_under_its_lock(self, _parser):
        self.response = {"conversation_id": "synthetic-1"}
        run = self.ahead()["run"]
        self.assertEqual(("success", "synthetic-1"), (run["status"], run["conversation_id"]))
        self.assertEqual(run["source_ref"], self.state()["occurrences"]["scene-01"]["scene_content"]["source_ref"])
        self.assertEqual([], list((Path(self.project) / "brolls" / "graphics-data" / "written").iterdir()))

    @patch("getbrolls.graphics_author.validate_jsx", return_value=None)
    def test_a_scene_assigned_anew_or_not_written_leaves_a_failed_run(self, _parser):
        with self.assertRaisesRegex(ValueError, "Scene authoring failed"):
            self.ahead(lambda written: written.update(assignment_sha256="0" * 64))
        self.response = subprocess.TimeoutExpired("agent", 5)
        with self.assertRaisesRegex(ValueError, "Scene authoring failed"):
            self.ahead()
        self.assertEqual(["failed", "timeout"], [run["status"] for run in self.state()["author_runs"]])

    def samples(self, **files):
        pack = Path(self.project) / "pack"
        manifest = pack_fixture(pack)
        manifest["samples"] = {name: {"use": "Synthetic " + name, "file": name + ".jsx"} for name in files}
        for name, code in files.items():
            (pack / (name + ".jsx")).write_text(code)
        (pack / "style.json").write_text(json.dumps(manifest))
        run_cli("graphics-style", "--pack", pack, project=self.project)

    def scene(self):
        content = self.state()["occurrences"]["scene-01"]["scene_content"]
        return content, (Path(self.project) / "brolls" / content["source_ref"]).read_text()

    @patch("getbrolls.graphics_author.validate_jsx", return_value=None)
    def test_a_fitting_sample_needs_only_its_content(self, _parser):
        self.samples(term=JSX + "// term", ruler=JSX + "// ruler")
        self.code, right = None, self.content
        long = {**right, "caption": "x" * 141, "sample": "term"}
        self.conversation(
            {"content": {**right, "sample": "atlas"}, "total": 10},
            {"content": {**right, "sample": "ruler"}, "total": 20},
            {"content": long, "total": 10},
            {"content": {**right, "sample": "ruler"}, "total": 20},
        )
        self.author()
        self.assertIn("style.json has no sample 'atlas', only: term, ruler.", self.prompts()[1][2])
        self.assertIn("Synthetic term", self.seen[0]["style.json"])
        content, code = self.scene()
        self.assertEqual((JSX + "// ruler", right["data"]), (code, content["data"]))
        # The copy of a sample is no scene of the author's own: a retry may name another one.
        self.author()
        self.assertEqual(JSX + "// term", self.seen[3]["AuthorScene.jsx"])
        self.assertEqual(JSX + "// ruler", self.scene()[1])

    @patch("getbrolls.graphics_author.validate_jsx", return_value=None)
    def test_a_scene_written_from_a_sample_stays_the_authors_own(self, _parser):
        self.samples(term=JSX + "// term")
        self.content["sample"] = "term"
        self.author()
        self.assertEqual(JSX, self.scene()[1])

    def clip(self, name, **changes):
        """One clip of the film with its small copy, as chapter-fragments leaves it."""
        c = candidate("youtube", name, "Visit")
        c |= {"place": "scene-01", "check": {"fits": "yes", "note": "A plant from the air", "text_over": True}}
        c["draft"] = {"path": f"previews/{name}-r1-draft.mp4", "duration_s": 6.0}
        c["preview"] |= {"contact_sheet_path": f"previews/{name}-r1-sheet.jpg", "frame_times_s": [30.0, 31.5]}
        c["segment"] = {"start_s": 30.0, "end_s": 36.0, "revision": 1}
        for ref in (c["draft"]["path"], c["preview"]["contact_sheet_path"]):
            path = Path(self.project) / "brolls" / ref
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(ref.encode())
        return {**c, **changes}

    @patch("getbrolls.scene_footage.probe", return_value={"duration_s": 6.0, "width": 640, "height": 360})
    @patch("getbrolls.graphics_author.validate_jsx", return_value=None)
    def test_a_scene_shows_the_clips_it_was_offered_and_later_their_fetched_copies(self, _parser, _probe):
        ledger = Ledger(self.project)
        shown, other = self.clip("shown"), self.clip("other")
        ledger.data["items"] += [shown, other]
        ledger.save("test")
        places = [{"id": "scene-01", "chapter": "ch-1", "beat": "scene"}]
        clips = scene_footage.offered(ledger, places, "scene-01")
        self.content["data"] = {"src": "refs/previews/shown-r1-draft.mp4"}
        self.conversation({"content": self.content, "total": 10}, {"content": self.content, "total": 10})
        self.author(clips=clips)
        row = json.loads(self.seen[0]["footage.json"])[0]
        self.assertEqual(
            ("refs/previews/shown-r1-draft.mp4", 6.0, [640, 360], "A plant from the air", True, [0.0, 1.5]),
            tuple(row[key] for key in ("src", "seconds", "size", "shows", "text_over", "frames_s")),
        )
        occ = self.state()["occurrences"]["scene-01"]
        self.assertIn("previews/shown-r1-draft.mp4", occ["asset_refs"])
        self.assertNotIn("previews/other-r1-draft.mp4", occ["asset_refs"])
        bound = next(e for e in occ["material_use"] if e["ref"] == "previews/shown-r1-draft.mp4")
        self.assertEqual(("unknown", "restricted"), (bound["rendered_use"], bound["raw_redistribution"]))

        ledger = Ledger(self.project)
        self.assertFalse(scene_footage.renewed(ledger, "scene-01"))
        c = next(c for c in ledger.data["items"] if c["id"] == shown["id"])
        full = Path(self.project) / "brolls" / "clips" / "shown.mp4"
        full.parent.mkdir(exist_ok=True)
        full.write_bytes(b"full copy")
        c["approval"]["status"], c["rights"]["status"] = "approved", "permitted"
        c["output"] = {"path": "clips/shown.mp4", "sha256": digest(full), "verified": True}
        self.assertTrue(scene_footage.renewed(ledger, "scene-01"))
        occ = self.state()["occurrences"]["scene-01"]
        self.assertEqual({"src": "refs/clips/shown.mp4"}, occ["scene_content"]["data"])
        self.assertNotIn("previews/shown-r1-draft.mp4", occ["asset_refs"])
        bound = next(e for e in occ["material_use"] if e["ref"] == "clips/shown.mp4")
        self.assertEqual("permitted", bound["rendered_use"])
        self.assertFalse(scene_footage.renewed(Ledger(self.project), "scene-01"))

        # A scene written anew without the clip no longer depends on it.
        self.content = {**self.content, "data": {}}
        self.conversation({"content": self.content, "total": 10})
        self.author()
        self.assertNotIn("clips/shown.mp4", self.state()["occurrences"]["scene-01"]["asset_refs"])

    def test_the_author_is_offered_the_nearest_fitting_clips_spare_ones_first(self):
        places = [
            {"id": f"{beat}-{n}", "chapter": "ch-1", "beat": beat} for beat in ("a", "b", "c", "d") for n in (1, 2)
        ]
        places.append({"id": "e-1", "chapter": "ch-2", "beat": "e"})
        bad = {"fits": "weak", "note": "", "text_over": False}
        ledger = Ledger(self.project)
        ledger.data["items"] = [
            self.clip("far", place="d-1"),
            self.clip("next", place="b-1", place_rank=1),
            self.clip("elsewhere", place="e-1"),
            self.clip("shown", place="a-2", place_rank=0),
            self.clip("spare", place="a-2", place_rank=2),
            self.clip("weak", place="a-1", check=bad),
            self.clip("gone", place="a-1", draft={"path": "previews/gone.mp4"}),
            self.clip("after-next", place="c-1", place_rank=1),
            self.clip("last", place="c-2", place_rank=0),
        ]
        names = [clip["candidate"]["source_id"] for clip in scene_footage.offered(ledger, places, "a-1")]
        self.assertEqual(["spare", "shown", "next", "after-next"], names)
        self.assertEqual([], scene_footage.offered(ledger, places, "unknown"))

    def test_interruption_timeout_and_malformed_response(self):
        for exc, status in (
            (KeyboardInterrupt(), "interrupted"),
            (subprocess.TimeoutExpired("agent", 5), "timeout"),
            ([], "failed"),
        ):
            self.response = exc
            with self.assertRaises(KeyboardInterrupt if status == "interrupted" else ValueError):
                self.author()
            run = self.state()["author_runs"][-1]
            self.assertEqual(status, run["status"])
            self.assertEqual(97, run["quota_after"]["limits"][1]["remaining_percent"])
            self.assertIsNone(run["tokens_in"])
            self.assertTrue(
                (Path(self.project) / "brolls" / run["diagnostics_ref"]).with_name("AuthorScene.jsx").exists()
            )
        self.assertEqual(9, len(self.calls))
        self.assertNotIn("scene_content", self.state()["occurrences"]["scene-01"])

    @patch("getbrolls.graphics_author.validate_jsx", return_value=None)
    def test_rejected_scene_returns_once_to_its_conversation(self, _parser):
        long = {**self.content, "caption": "x" * 141}
        self.conversation({"content": long, "total": 60}, {"content": self.content, "total": 75})
        run = self.author()["run"]
        first, second = self.state()["author_runs"]
        self.assertEqual(("failed", "success"), (first["status"], second["status"]))
        self.assertEqual((run["id"], first["id"]), (second["id"], second["resumed_from"]))
        # The agent reports conversation totals; each run records only its own share.
        self.assertEqual((60000, 6000, 600), (first["duration_ms"], first["tokens_in"], first["tokens_out"]))
        self.assertEqual((15000, 1500, 150), (second["duration_ms"], second["tokens_in"], second["tokens_out"]))
        fresh, retry = self.prompts()
        self.assertIn("--new-project", fresh)
        self.assertNotIn("--new-project", retry)
        self.assertEqual("synthetic-1", retry[retry.index("--conversation") + 1])
        self.assertIn("Scene caption must be nonempty single-line text of at most 140 characters.", retry[2])
        self.assertNotIn("AuthorScene.jsx", self.seen[0])
        self.assertEqual(long, json.loads(self.seen[1]["content.json"]))
        self.assertIn("packet.json", self.seen[1])

    @patch("getbrolls.graphics_author.validate_jsx", return_value=None)
    def test_claude_continues_its_own_session(self, _parser):
        long = {**self.content, "caption": "x" * 141}
        self.conversation(
            {"content": long, "total": 60}, {"content": self.content, "total": 15}, {"content": long, "total": 5}
        )
        original = self.fake

        def fake(work, argv, timeout):
            self.assertNotEqual("usage", argv[1])
            turn = json.loads(original(work, argv, timeout).stdout)
            response = {
                "session_id": "synthetic-2",
                "is_error": self.failing,
                "duration_ms": turn["duration_seconds"] * 1000,
                "usage": {"input_tokens": 2, "cache_creation_input_tokens": 40, "output_tokens": 7},
            }
            return subprocess.CompletedProcess(argv, 0, json.dumps(response), "")

        self.fake = fake
        self.failing = False
        self.author("--model", "claude-example")
        first, second = self.state()["author_runs"]
        self.assertEqual(("failed", "success"), (first["status"], second["status"]))
        # Claude Code reports each turn separately, so nothing is subtracted.
        self.assertEqual((15000, 42, 7), (second["duration_ms"], second["tokens_in"], second["tokens_out"]))
        fresh, retry = self.prompts()
        self.assertEqual(("claude", "claude"), (fresh[0], retry[0]))
        self.assertNotIn("--resume", fresh)
        self.assertEqual("synthetic-2", retry[retry.index("--resume") + 1])
        self.assertIn("Scene caption", retry[2])
        self.assertNotIn("Bash", retry[retry.index("--tools") + 1])
        # An agent error is not a rejected scene.
        self.failing = True
        with self.assertRaises(ValueError):
            self.author("--model", "claude-example")
        self.assertEqual(3, len(self.prompts()))

    @patch("getbrolls.graphics_author.validate_jsx", return_value=None)
    def test_second_rejection_and_missing_tools_stop(self, parser):
        long = {**self.content, "title": "x" * 141}
        self.conversation(*[{"content": long, "total": n} for n in (10, 20, 30)])
        with self.assertRaises(ValueError):
            self.author()
        self.assertEqual(2, len(self.prompts()))
        self.assertNotIn("scene_content", self.state()["occurrences"]["scene-01"])
        parser.side_effect = OSError("Node is required for JSX validation.")
        with self.assertRaises(ValueError):
            self.author()
        self.assertEqual(3, len(self.prompts()))

    @patch("getbrolls.graphics_author.validate_jsx", return_value=None)
    def test_failed_render_returns_to_its_conversation(self, _parser):
        failure = {"GB_GRAPHICS_WORKER": str(ROOT / "tests/fixtures/graphics_worker_fail.py")}
        good = self.content
        broken = {**good, "caption": "x" * 141}
        self.conversation(
            *[{"content": c, "total": n} for c, n in ((good, 10), (broken, 20), (broken, 30), (good, 40))]
        )
        self.author()
        run_cli("graphics-render", "--occurrence", "scene-01", project=self.project, env=failure, expect=2)
        message = next(reversed(self.state()["versions"].values()))["diagnostics"]["message"]
        with self.assertRaises(ValueError):
            self.author("--repair")
        repair = self.prompts()[1]
        self.assertIn("--conversation", repair)
        self.assertIn(message.split()[0], repair[2])
        self.assertEqual(3, len(self.prompts()))
        # After a failed resume the next repair starts clean, so a lost conversation cannot block the scene.
        self.author("--repair")
        self.assertIn("--new-project", self.prompts()[3])

    def test_agent_environment_and_quota_bounds(self):
        profile = {"EXAMPLE_SECRET": "synthetic", "USERPROFILE": "synthetic-profile", "APPDATA": "synthetic-roaming"}
        with patch.dict("os.environ", profile), patch("subprocess.run") as call:
            graphics_agent._call(Path(self.project), ["synthetic", "usage"], 10)
            self.assertNotIn("EXAMPLE_SECRET", call.call_args.kwargs["env"])
            # Regression: the agent CLI cannot find its sign-in without the user profile.
            self.assertEqual(call.call_args.kwargs["env"]["USERPROFILE"], "synthetic-profile")
            self.assertEqual(call.call_args.kwargs["env"]["APPDATA"], "synthetic-roaming")
            self.assertNotIn("shell", call.call_args.kwargs)
        usage = graphics_agent.parse_usage(QUOTA + "\n" + "x" * 5000)
        self.assertEqual(4096, len(usage["raw"]))
        self.assertEqual("2026-12-23T17:02:07Z", usage["limits"][0]["reset_at"])

    @skip_unless_ffmpeg
    @patch("getbrolls.graphics_author.validate_jsx", return_value=None)
    def test_saved_request_cannot_follow_a_changed_style(self, _parser):
        self.author()
        run_cli("graphics-render", "--occurrence", "scene-01", project=self.project, env=ENV)
        payload = _review_payload(self.project)
        payload["graphics"][0].update(state="changes", comment="Revise the synthetic scene")
        review = _write_review(self.project, payload)
        run_cli("import-review", "--file", review, "--by", "Synthetic reviewer", project=self.project)
        request = self.state()["requests"][0]
        run_cli("graphics-style", "--note", "Changed assignment", project=self.project)
        with self.assertRaisesRegex(ValueError, "Stale"):
            self.author("--request", request["id"])
        self.assertEqual(3, len(self.calls))

    def test_request_and_rights_precede_launch(self):
        with self.assertRaises(ValueError):
            self.author("--request", "missing")
        self.permission["raw_redistribution"] = "restricted"
        with self.assertRaises(ValueError):
            self.author()
        self.assertFalse(self.calls)

    @unittest.skipUnless(PARSER, "Optional pinned graphics parser required")
    def test_validation_and_rebinding(self):
        path = Path(self.project) / "scene.jsx"
        for code in ("import 'node:fs';", "import '../other';", "import('three');", "require('d3');"):
            path.write_text(code + JSX)
            with self.assertRaises(ValueError):
                validate_jsx(path)
        path.write_text("import './font.css';" + JSX)
        with self.assertRaisesRegex(ValueError, r"Unsupported scene import: \./font\.css$"):
            validate_jsx(path)
        first = self.author("--model", "example")["run"]
        self.assertIsNone(first["duration_ms"])
        self.assertEqual("example", first["model"])
        self.content["beats"][0]["at_s"] = 500
        with self.assertRaises(ValueError):
            self.author()
        self.assertEqual(first["source_ref"], self.state()["occurrences"]["scene-01"]["scene_content"]["source_ref"])

    @patch("getbrolls.graphics_author.validate_jsx", return_value=None)
    def test_generated_repair_rebinds_without_resetting_budget(self, _parser):
        failure = {"GB_GRAPHICS_WORKER": str(ROOT / "tests/fixtures/graphics_worker_fail.py")}
        first = self.author()["run"]
        run_cli("graphics-render", "--occurrence", "scene-01", project=self.project, env=failure, expect=2)
        for _ in range(2):
            new = self.author("--repair")["run"]
            self.assertNotEqual(first["source_ref"], new["source_ref"])
            run_cli(
                "graphics-render", "--occurrence", "scene-01", "--repair", project=self.project, env=failure, expect=2
            )
        with self.assertRaisesRegex(ValueError, "exhausted"):
            self.author("--repair")
        self.assertEqual(3, len(self.state()["author_runs"]))

    @skip_unless_ffmpeg
    @unittest.skipUnless(PARSER, "Optional pinned graphics parser required")
    def test_author_deliver_rerender(self):
        pack = Path(self.project) / "pack"
        self.samples(term="private synthetic sample")
        pack.rename(pack.with_name("unavailable"))
        self.response = {"duration_seconds": 83.8, "usage": {"input_tokens": 14107, "output_tokens": 10836}}
        run = self.author()["run"]
        self.assertEqual((83800, 14107, 10836), (run["duration_ms"], run["tokens_in"], run["tokens_out"]))
        self.assertEqual("9m", self.calls[1][-1])
        run_cli("graphics-render", "--occurrence", "scene-01", project=self.project, env=ENV)
        _approve(self.project, "scene-01", "v1")
        run_cli("graphics-select", "--occurrence", "scene-01", "--version", "v1", project=self.project)
        run_cli("deliver", project=self.project)
        version = self.state()["versions"]["v1"]
        self.assertEqual(run["id"], version["author_run_id"])
        self.assertTrue((Path(self.project) / "brolls/graphics/custom/v1/inputs/style/layout.md").is_file())
        self.assertNotIn("rules", version["props"]["style"])
        pkg = Path(self.project) / version["delivery"]["package_dir"]
        for name in ("layout.md", "term.jsx", "diagnostics.json", "primary.png", "node_modules"):
            self.assertFalse(list(pkg.rglob(name)))
        held = json.loads((pkg / "separately-held.json").read_text())
        ref = held[0]["ref"]
        command = [sys.executable, "rerender.py", "--held-ref", ref + "=" + str(Path(self.project) / "brolls" / ref)]
        self.assertTrue((pkg / "inputs/style/license.txt").is_file())
        self.assertNotEqual(
            0, subprocess.run([*command[:2], "--check"], cwd=pkg, capture_output=True, check=False).returncode
        )
        subprocess.run(command, cwd=pkg, check=True, capture_output=True)
        (pkg / "public/fonts/style/bold.woff2").write_bytes(b"changed")
        self.assertNotEqual(
            0, subprocess.run([*command, "--check"], cwd=pkg, capture_output=True, check=False).returncode
        )
