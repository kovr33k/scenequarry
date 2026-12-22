"""Observability: `status` answers where the project stands and commands summarize the result."""

import copy
import hashlib
import json
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import ClassVar

# The skill's personal folder goes to a temporary one: no test touches ~/.getbrolls.
import _isolation  # noqa: F401  (import side effect: sets GB_HOME)
from _paths import CLI, ROOT

from getbrolls.commands import (
    FLOW_SUMMARIES,
    STATUS_STAGES,
    status_next,
    with_summary,
)
from getbrolls.ledger import Ledger
from getbrolls.models import candidate, now, set_segment

# Audit infrastructure: `audited()` writes these files for any command.
AUDIT_FILES = {"diagnostics.jsonl", ".command.lock"}


def run_cli(test, *args):
    """Cheap CLI call: the real FFmpeg cycle lives in tests/test_cli.py."""
    done = subprocess.run(
        [sys.executable, str(CLI), *map(str, args)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    test.assertEqual(0, done.returncode, done.stderr)
    return json.loads(done.stdout)


def fixture(root):
    """Synthetic project with one item at each stage of the flow."""
    ledger = Ledger(root)
    pending = candidate("local", "a", "Sem prévia")
    set_segment(pending, 0, 1)

    delivered = candidate("local", "b", "Entregue")
    set_segment(delivered, 0, 2)
    delivered["preview"]["gif_path"] = "previews/b.gif"
    delivered["approval"] = {
        "status": "approved",
        "by": "Revisor humano",
        "at": now(),
        "revision": 1,
    }
    delivered["rights"]["status"] = "permitted"
    delivered["rights"]["evidence"] = ["Evidência sintética do teste"]
    delivered["output"] = {"path": "clips/b.mp4", "sha256": "0" * 64, "verified": True}
    delivered["state"] = "verified"

    rejected = candidate("local", "c", "Rejeitado")
    set_segment(rejected, 0, 1)
    rejected["preview"]["contact_sheet_path"] = "previews/c.jpg"
    rejected["approval"]["status"] = "rejected"
    rejected["state"] = "rejected"

    # It has a frame and nobody decided: this is the only item truly awaiting a decision.
    undecided = candidate("local", "d", "Aguardando decisão")
    set_segment(undecided, 0, 1)
    undecided["preview"]["contact_sheet_path"] = "previews/d.jpg"
    undecided["state"] = "awaiting_approval"

    items = [ledger.add(item) for item in (pending, delivered, rejected, undecided)]
    ledger.save_many("fixture", items)
    return ledger


def snapshot(root):
    """Content and mtime of each project file, outside the CLI audit."""
    state = {}
    for path in sorted(root.rglob("*")):
        relative = str(path.relative_to(root))
        if path.is_dir():
            state[relative] = "dir"
            continue
        if path.name in AUDIT_FILES:
            continue
        state[relative] = (
            path.stat().st_mtime_ns,
            hashlib.sha256(path.read_bytes()).hexdigest(),
        )
    return state


class StatusCommandTests(unittest.TestCase):
    def call(self, *args):
        return run_cli(self, *args)

    def test_legacy_generation_data_is_opaque(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Ledger(tmp)
            opaque = {"versions": ["private-marker", None], "beats": 17}
            ledger.data["ai"] = opaque
            ledger.save("ai-plan")
            files = [
                Path(tmp, name)
                for name in ("entrega/ai/beat/version/ORIGEM.md", "brolls/ai-work/file", "brolls/previews/ai-old/file")
            ]
            for path in files:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"keep")
            settings = Path(tmp, "empty.txt")
            settings.touch()
            for command in ("status", "review", "deliver"):
                result = self.call("--env-file", settings, command, "--project", tmp)
                self.assertNotIn("ai", result)
                self.assertNotIn("private-marker", json.dumps(result))
            self.assertNotIn("private-marker", (ledger.root / "review.html").read_text("utf-8"))
            reopened = Ledger(tmp)
            reopened.save("review")
            self.assertEqual(opaque, Ledger(tmp).data["ai"])
            for path in files:
                self.assertEqual(b"keep", path.read_bytes())
            reopened.data["ai"] = []
            with self.assertRaisesRegex(ValueError, "object"):
                reopened.save("review")

    def test_status_counts_and_lists_every_stage(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture(tmp)
            payload = self.call("status", "--project", tmp)
            self.assertEqual(
                {
                    "candidates": 4,
                    "previews": 3,
                    "pending": 1,
                    "approved": 1,
                    "rejected": 1,
                    "permitted": 1,
                    "delivered": 1,
                    "verified": 1,
                },
                payload["counts"],
            )
            # `local:a` has no frame: nobody can decide on it, so it is not a pending
            # decision but an item that still needs a preview.
            self.assertEqual(["local:d"], payload["stages"]["pending"])
            self.assertEqual(["local:b"], payload["stages"]["delivered"])
            self.assertEqual(["local:c"], payload["stages"]["rejected"])
            self.assertEqual(
                ["local:a", "local:b", "local:c", "local:d"],
                [item["id"] for item in payload["items"]],
            )
            self.assertEqual(4, payload["journal"]["events"])
            self.assertEqual("fixture", payload["journal"]["last"]["operation"])
            self.assertIsNone(payload["review_page"])

    def test_status_summary_comes_first_and_names_the_next_step(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture(tmp)
            payload = self.call("status", "--project", tmp)
            self.assertEqual("summary", next(iter(payload)))
            summary = payload["summary"]
            # `line/stages/next` stay in front; `do` and `brief` are additive.
            self.assertEqual(["line", "stages", "next"], list(summary)[:3])
            self.assertLessEqual({"line", "stages", "next", "do", "brief"}, set(summary))
            self.assertIn("candidates found", summary["line"])
            self.assertEqual(
                [plural for _, _, plural in STATUS_STAGES],
                [stage["stage"] for stage in summary["stages"]],
            )
            # Item `d` has a preview and nobody decided: the human decision beats the
            # step of generating more previews for whatever still has no frame.
            self.assertIn("human decision", summary["next"])
            # `do` is additive and has more steps than `next`: without BRIEF.md the real
            # step is writing the brief, and `summary["brief"]` stays None.
            self.assertEqual("init-brief", summary["do"]["step"])
            self.assertIn("init-brief --project", summary["do"]["command"])
            self.assertIn("/scenequarry-brief", summary["do"]["for_human"])
            self.assertFalse(summary["do"]["blocking_human"])
            self.assertIsNone(summary["do"]["url"])
            self.assertIsNone(summary["brief"])

    def test_status_counts_brief_coverage_without_writing(self):
        from test_brief import VALID, write_brief

        with tempfile.TemporaryDirectory() as tmp:
            fixture(tmp)
            write_brief(tmp, VALID)
            before = sorted(p.name for p in Path(tmp).iterdir())
            payload = self.call("status", "--project", tmp)
            summary = payload["summary"]
            self.assertEqual({"beats": 2, "covered": 0, "missing": 2, "blocked": 0}, summary["brief"])
            # No beat has a candidate, but item `d` has a preview and nobody decided:
            # the human decision beats the step of searching material for the first beat.
            self.assertEqual("approve", summary["do"]["step"])
            self.assertTrue(summary["do"]["blocking_human"])
            self.assertNotIn("abertura", summary["do"]["for_human"])
            self.assertEqual(before, sorted(p.name for p in Path(tmp).iterdir()))

    def test_brief_search_comes_back_once_nobody_owes_a_decision(self):
        from test_brief import VALID, write_brief

        with tempfile.TemporaryDirectory() as tmp:
            ledger = fixture(tmp)
            # Decides the only item with a pending preview: the ladder returns to the beat without material.
            undecided = next(c for c in ledger.data["items"] if c["title"] == "Aguardando decisão")
            undecided["approval"]["status"] = "rejected"
            undecided["state"] = "rejected"
            ledger.save_many("decide", [undecided])
            write_brief(tmp, VALID)
            summary = self.call("status", "--project", tmp)["summary"]
            self.assertEqual("brief-search", summary["do"]["step"])
            self.assertIn("abertura", summary["do"]["for_human"])
            self.assertIn("search --project", summary["do"]["command"])

    def test_status_tells_a_broken_brief_apart_from_a_missing_one(self):
        from test_brief import VALID, write_brief

        with tempfile.TemporaryDirectory() as tmp:
            fixture(tmp)
            broken = copy.deepcopy(VALID)
            broken["beats"][1]["id"] = broken["beats"][0]["id"]
            write_brief(tmp, broken)
            summary = self.call("status", "--project", tmp)["summary"]
            self.assertEqual("brief-invalid", summary["do"]["step"])
            self.assertIn("brief --validate", summary["do"]["command"])
            self.assertTrue(summary["do"]["why"])
            self.assertIsNone(summary["brief"])

    def test_status_command_points_at_the_same_project_it_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture(tmp)
            payload = self.call("status", "--project", tmp)
            # The report's `project` is the brolls/ folder; the command points to its
            # root, without resolving symbolic links on its own.
            self.assertIn(
                shlex.quote(str(Path(payload["project"]).parent)),
                payload["summary"]["do"]["command"],
            )

    def test_status_next_step_follows_the_flow(self):
        base = dict.fromkeys(
            (
                "candidates",
                "previews",
                "pending",
                "approved",
                "rejected",
                "permitted",
                "delivered",
                "verified",
            ),
            0,
        )
        self.assertIn("search", status_next(base))
        self.assertIn("preview", status_next({**base, "candidates": 2}))
        self.assertIn("review", status_next({**base, "candidates": 2, "previews": 2}))
        self.assertIn(
            "permit",
            status_next({**base, "candidates": 2, "previews": 2, "approved": 2}),
        )
        self.assertIn(
            "fetch",
            status_next({**base, "candidates": 2, "previews": 2, "approved": 2, "permitted": 2}),
        )
        self.assertIn(
            "verify",
            status_next(
                {
                    **base,
                    "candidates": 2,
                    "previews": 2,
                    "approved": 2,
                    "permitted": 2,
                    "delivered": 2,
                }
            ),
        )
        self.assertIn(
            "complete",
            status_next(
                {
                    **base,
                    "candidates": 2,
                    "previews": 2,
                    "approved": 2,
                    "permitted": 2,
                    "delivered": 2,
                    "verified": 2,
                }
            ),
        )

    def test_a_candidate_without_a_preview_is_not_a_pending_decision(self):
        """Counting as "pending decision" what nobody can decide inflated the number."""
        with tempfile.TemporaryDirectory() as tmp:
            fixture(tmp)
            payload = self.call("status", "--project", tmp)
            self.assertNotIn("local:a", payload["stages"]["pending"])
            self.assertEqual(["local:d"], payload["stages"]["pending"])
            self.assertIn("human decision", payload["summary"]["next"])

    def test_a_storyboard_without_previews_is_reported_as_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Ledger(tmp)
            bare = candidate("local", "a", "Sem prévia")
            set_segment(bare, 0, 1)
            ledger.save_many("fixture", [ledger.add(bare)])
            reviewed = self.call("review", "--project", tmp)
            self.assertIn(
                "EMPTY_STORYBOARD",
                [w["code"] for w in reviewed.get("warnings", [])],
            )
            payload = self.call("status", "--project", tmp)
            self.assertTrue(any("Empty Storyboard" in w for w in payload["summary"]["warnings"]))

    def test_a_fully_delivered_project_reports_the_flow_as_complete(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Ledger(tmp)
            done = candidate("local", "b", "Entregue")
            set_segment(done, 0, 2)
            done["preview"]["gif_path"] = "previews/b.gif"
            done["approval"] = {"status": "approved", "by": "Humano", "at": now(), "revision": 1}
            done["rights"]["status"] = "permitted"
            done["rights"]["evidence"] = ["Evidência sintética"]
            done["output"] = {"path": "clips/b.mp4", "sha256": "0" * 64, "verified": True}
            done["delivery"] = {"path": "entrega/00-b/b.mp4", "method": "hardlink"}
            done["state"] = "verified"
            # A rejected item without a preview must not trap the ladder in "generate previews".
            out = candidate("local", "c", "Rejeitado")
            set_segment(out, 0, 1)
            out["approval"]["status"] = "rejected"
            out["state"] = "rejected"
            ledger.save_many("fixture", [ledger.add(done), ledger.add(out)])
            payload = self.call("status", "--project", tmp)
            self.assertIn("complete", payload["summary"]["next"])

    def test_a_finished_delivery_is_not_undone_by_an_undecided_candidate(self):
        """Friction 1 of round 2: `do` told people to inspect a discard after the delivery."""
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Ledger(tmp)
            done = candidate("local", "b", "Entregue")
            set_segment(done, 0, 2)
            done["preview"]["gif_path"] = "previews/b.gif"
            done["approval"] = {"status": "approved", "by": "Humano", "at": now(), "revision": 1}
            done["rights"]["status"] = "permitted"
            done["rights"]["evidence"] = ["Evidência sintética"]
            done["output"] = {"path": "clips/b.mp4", "sha256": "0" * 64, "verified": True}
            done["delivery"] = {"path": "entrega/00-b/b.mp4", "method": "hardlink"}
            done["state"] = "verified"
            # A candidate the agent left behind: no preview, no duration, no decision.
            leftover = candidate("youtube", "descartado", "Livestream 24/7")
            leftover["source_url"] = "https://www.youtube.com/watch?v=descartadoXY"
            ledger.save_many("fixture", [ledger.add(done), ledger.add(leftover)])
            payload = self.call("status", "--project", tmp)
            self.assertIn("complete", payload["summary"]["next"])
            # The discard becomes an aside with its way out stated, never the next step.
            self.assertIn("1 candidate is left without a decision", payload["summary"]["next"])
            self.assertIn("reject", payload["summary"]["next"])
            self.assertNotIn("preview", payload["summary"]["next"])

    def test_a_partial_approval_does_not_close_the_flow(self):
        """Approving 2 of 5 and delivering is not "finished": 3 previews are still undecided."""
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Ledger(tmp)
            items = []
            for index in range(2):
                done = candidate("local", f"ok{index}", f"Entregue {index}")
                set_segment(done, 0, 2)
                done["preview"]["gif_path"] = f"previews/ok{index}.gif"
                done["approval"] = {"status": "approved", "by": "Humano", "at": now(), "revision": 1}
                done["rights"]["status"] = "permitted"
                done["rights"]["evidence"] = ["Evidência sintética"]
                done["output"] = {"path": f"clips/ok{index}.mp4", "sha256": "0" * 64, "verified": True}
                done["delivery"] = {"path": f"entrega/00-ok{index}/ok{index}.mp4", "method": "hardlink"}
                done["state"] = "verified"
                items.append(done)
            for index in range(3):
                waiting = candidate("local", f"espera{index}", f"Esperando {index}")
                set_segment(waiting, 0, 2)
                waiting["preview"]["contact_sheet_path"] = f"previews/espera{index}.jpg"
                waiting["state"] = "awaiting_approval"
                items.append(waiting)
            ledger.save_many("fixture", [ledger.add(item) for item in items])
            payload = self.call("status", "--project", tmp)
            self.assertNotIn("complete", payload["summary"]["next"])
            self.assertIn("human decision", payload["summary"]["next"])
            self.assertEqual(
                3, next(s["count"] for s in payload["summary"]["stages"] if s["stage"] == "pending decisions")
            )

    def test_a_decision_waiting_on_the_human_outranks_more_previews(self):
        """With a preview on the table, the step is to decide, not to generate previews for the rest."""
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Ledger(tmp)
            waiting = candidate("local", "b", "Esperando decisão")
            set_segment(waiting, 0, 2)
            waiting["preview"]["gif_path"] = "previews/b.gif"
            leftover = candidate("youtube", "semquadro", "Sem prévia e sem duração")
            leftover["source_url"] = "https://www.youtube.com/watch?v=semquadroXY"
            ledger.save_many("fixture", [ledger.add(waiting), ledger.add(leftover)])
            payload = self.call("status", "--project", tmp)
            self.assertIn("human decision", payload["summary"]["next"])
            self.assertNotIn("Generate previews", payload["summary"]["next"])

    def test_status_never_writes_to_the_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture(tmp)
            root = Path(tmp) / "brolls"
            before = snapshot(root)
            self.call("status", "--project", tmp)
            self.call("status", "--project", tmp)
            self.assertEqual(before, snapshot(root))
            self.assertTrue(before, "fixture vazio não provaria nada")

    def test_status_on_missing_project_fails_without_creating_anything(self):
        with tempfile.TemporaryDirectory() as tmp:
            absent = Path(tmp) / "projeto-inexistente"
            done = subprocess.run(
                [sys.executable, str(CLI), "status", "--project", str(absent)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(2, done.returncode, done.stdout)
            self.assertIn("Project not found", done.stderr)
            self.assertIn("no file was created", done.stderr)
            self.assertEqual([], list(Path(tmp).iterdir()), "status criou arquivos")

    def test_status_reports_pending_write_without_completing_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture(tmp)
            root = Path(tmp) / "brolls"
            pending = root / ".pending-transaction.json"
            pending.write_text(
                json.dumps({"data": {"schema_version": 1, "items": []}, "events": []}),
                encoding="utf-8",
            )
            before = snapshot(root)
            payload = self.call("status", "--project", tmp)
            self.assertEqual("pending", payload["journal"]["recovered_write"])
            self.assertIn("interrupted write", payload["summary"]["line"])
            self.assertTrue(pending.is_file(), "status concluiu a transação pendente")
            self.assertEqual(before, snapshot(root))
            self.assertEqual(4, payload["counts"]["candidates"])

    def test_status_answers_while_another_command_holds_the_lock(self):
        from getbrolls.runtime import project_lock

        with tempfile.TemporaryDirectory() as tmp:
            fixture(tmp)
            with project_lock(tmp):
                payload = self.call("status", "--project", tmp)
            self.assertEqual(4, payload["counts"]["candidates"])

    def test_status_degrades_on_corrupt_journal_and_references(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture(tmp)
            root = Path(tmp) / "brolls"
            (root / "events.jsonl").write_text("{não é json}\n", encoding="utf-8")
            (root / "references.json").write_text("[]", encoding="utf-8")
            payload = self.call("status", "--project", tmp)
            self.assertIsNone(payload["journal"]["last"])
            self.assertIn("events.jsonl", payload["journal"]["error"])
            self.assertEqual(0, payload["references"])
            self.assertIn("references.json", payload["references_error"])

    def test_status_warns_when_editorial_rules_changed_the_target_format(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture(tmp)
            rules = Path(tmp) / "RULES.md"
            source = json.loads(
                (ROOT / "docs" / "RULES.md").read_text(encoding="utf-8").split("```json")[1].split("```")[0]
            )
            source["video_format"] = "reels"
            rules.write_text(
                "# Regras\n\n```json\n" + json.dumps(source) + "\n```\n",
                encoding="utf-8",
            )
            payload = self.call("status", "--project", tmp)
            self.assertEqual(4, payload["format_pending"])
            self.assertIsNone(payload["rules_error"])
            self.assertTrue(all(item["format_pending"] for item in payload["items"]))
            self.assertIn("editorial rules changed", payload["summary"]["next"])

    def test_status_reports_broken_rules_instead_of_failing(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture(tmp)
            (Path(tmp) / "RULES.md").write_text("sem bloco json", encoding="utf-8")
            payload = self.call("status", "--project", tmp)
            self.assertIn("RULES.md", payload["rules_error"])
            self.assertEqual(0, payload["format_pending"])
            self.assertIsNone(payload["items"][0]["format_pending"])
            self.assertEqual(4, payload["counts"]["candidates"])


class BoardUrlTests(unittest.TestCase):
    """The board URL comes from the real server; `serve --background` uses a free port."""

    def project(self, tmp, *, pid_record=None):
        ledger = Ledger(tmp)
        item = candidate("local", "d", "Com prévia")
        set_segment(item, 0, 1)
        item["preview"]["gif_path"] = "previews/d.gif"
        ledger.save_many("fixture", [ledger.add(item)])
        (ledger.root / "review.html").write_text("<html></html>", encoding="utf-8")
        if pid_record is not None:
            (ledger.root / ".serve.pid").write_text(json.dumps(pid_record), encoding="utf-8")
        return ledger

    def do(self, ledger):
        """Same `summary.do` as `status`, with the brief already taken as valid."""
        from getbrolls.commands import _flow_state
        from getbrolls.guidance import next_action

        brief = {"beats": 1, "covered": 1, "missing": [], "conflicts": []}
        return next_action(_flow_state(ledger, None, brief=brief))

    def test_without_a_pid_file_no_port_is_promised(self):
        with tempfile.TemporaryDirectory() as tmp:
            do = self.do(self.project(tmp))
            self.assertEqual("approve", do["step"])
            self.assertIsNone(do["url"])
            self.assertIn("serve --background", do["for_human"])
            self.assertNotIn("127.0.0.1", do["for_human"])

    def test_a_stale_pid_file_does_not_become_a_url(self):
        """Dead PID: `serve.state` answers `running: False` and nothing is promised."""
        with tempfile.TemporaryDirectory() as tmp:
            record = {"pid": 999999999, "port": 57114, "session": "x", "urls": []}
            do = self.do(self.project(tmp, pid_record=record))
            self.assertIsNone(do["url"])
            self.assertNotIn("57114", do["for_human"])

    def test_a_running_server_lends_its_own_port(self):
        from unittest import mock

        from getbrolls import serve

        with tempfile.TemporaryDirectory() as tmp:
            record = {"pid": 4321, "port": 57219, "session": "s", "urls": []}
            ledger = self.project(tmp, pid_record=record)
            live = {
                "running": True,
                "pid": 4321,
                "port": 57219,
                "urls": [
                    "http://localhost:57219/review.html",
                    "http://127.0.0.1:57219/review.html",
                ],
                "pid_file": str(ledger.root / ".serve.pid"),
            }
            with mock.patch.object(serve, "state", return_value=live):
                do = self.do(ledger)
            self.assertEqual("http://127.0.0.1:57219/review.html", do["url"])
            self.assertIn("http://127.0.0.1:57219/review.html", do["for_human"])
            self.assertNotIn("8767", do["for_human"])

    def test_asking_the_server_never_writes_to_the_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            record = {"pid": 999999999, "port": 57114, "session": "x", "urls": []}
            ledger = self.project(tmp, pid_record=record)
            before = snapshot(ledger.root)
            self.do(ledger)
            self.do(ledger)
            self.assertEqual(before, snapshot(ledger.root))


class ProgressSummaryTests(unittest.TestCase):
    def test_every_flow_command_declares_a_one_line_summary(self):
        for command in (
            "search",
            "resolve",
            "preview",
            "approve",
            "reject",
            "review",
            "import-review",
            "permit",
            "fetch",
            "verify",
            "status",
        ):
            self.assertIn(command, FLOW_SUMMARIES, command)

    def test_summary_is_additive_and_keeps_existing_keys(self):
        result = {"items": [{"id": "a"}], "errors": [], "excluded_by_rules": 2}
        enriched = with_summary("search", result)
        self.assertEqual(result, {k: v for k, v in enriched.items() if k != "summary"})
        self.assertNotIn("summary", result, "o resultado original não pode ser mutado")
        self.assertIn("1 registered", enriched["summary"]["line"])
        self.assertIn("2 excluded by the rules", enriched["summary"]["line"])

    def test_summary_lines_describe_verb_object_and_result(self):
        lines = {
            "preview": with_summary(
                "preview",
                {"id": "local:a", "state": "awaiting_approval", "approval": {"status": "pending"}},
            )["summary"]["line"],
            "fetch": with_summary("fetch", {"id": "local:a", "output": {"path": "clips/a.mp4"}})["summary"]["line"],
            "verify": with_summary("verify", {"verified": [], "count": 2})["summary"]["line"],
            "permit": with_summary("permit", {"id": "local:a", "rights": {"status": "permitted"}})["summary"]["line"],
            "import-review": with_summary("import-review", {"imported": 3, "by": "Revisor"})["summary"]["line"],
        }
        self.assertIn("Generated the preview for local:a", lines["preview"])
        self.assertIn("clips/a.mp4", lines["fetch"])
        self.assertIn("2 collected files", lines["verify"])
        self.assertIn("permitted", lines["permit"])
        self.assertIn("3 decisions", lines["import-review"])

    def test_unknown_and_already_summarised_results_are_untouched(self):
        self.assertEqual({"a": 1}, with_summary("doctor", {"a": 1}))
        self.assertEqual({"summary": {"line": "x"}}, with_summary("status", {"summary": {"line": "x"}}))

    def test_search_summary_keeps_the_provider_note(self):
        enriched = with_summary(
            "search",
            {"items": [], "errors": [], "note": "Current APIs search videos."},
        )
        self.assertIn("0 registered", enriched["summary"]["line"])
        self.assertIn("Current APIs search videos.", enriched["summary"]["line"])

    def test_reference_only_preview_says_whether_an_image_was_made(self):
        with_poster = with_summary(
            "preview",
            {
                "id": "local:a",
                "state": "reference_only",
                "approval": {"status": "pending"},
                "preview": {"poster_path": "previews/a.jpg"},
            },
        )["summary"]["line"]
        self.assertIn("Generated a static reference only", with_poster)
        without = with_summary(
            "preview",
            {"id": "local:a", "state": "reference_only", "approval": {"status": "pending"}},
        )["summary"]["line"]
        self.assertIn("without an image file", without)

    def test_singular_and_plural_agree_with_the_counts(self):
        self.assertIn(
            "1 collected file: intact and decodable",
            with_summary("verify", {"verified": [], "count": 1})["summary"]["line"],
        )
        self.assertIn(
            "2 collected files: intact and decodable",
            with_summary("verify", {"verified": [], "count": 2})["summary"]["line"],
        )
        line = FLOW_SUMMARIES["status"]({"counts": {"candidates": 1, "previews": 2}})
        self.assertIn("1 candidate found", line)
        self.assertIn("2 previews generated", line)

    def test_approve_and_reject_have_their_own_summary(self):
        self.assertIn(
            "Recorded the human approval of local:a",
            with_summary(
                "approve",
                {"id": "local:a", "state": "approved", "approval": {"by": "Humano"}},
            )["summary"]["line"],
        )
        rejected = with_summary("reject", {"id": "local:a", "state": "rejected"})["summary"]
        assert isinstance(rejected, dict)
        self.assertIn("Rejected local:a", rejected["line"])


class EverySummaryIsAnObjectWithALine(unittest.TestCase):
    """A single reading serves every command: `summary.line`."""

    SAMPLES: ClassVar = {
        "search": {"items": [], "errors": [], "excluded_by_rules": 0},
        "resolve": {"id": "local:a", "state": "registered"},
        "preview": {"id": "local:a", "state": "awaiting_approval", "approval": {"status": "pending"}},
        "approve": {"id": "local:a", "state": "approved", "approval": {"by": "Humano"}},
        "reject": {"id": "local:a", "state": "rejected"},
        "review": {"items": 2, "path": "brolls/review.html"},
        "import-review": {"imported": 1, "by": "Revisor"},
        "permit": {"id": "local:a", "rights": {"status": "permitted"}},
        "fetch": {"id": "local:a", "output": {"path": "clips/a.mp4"}},
        "verify": {"verified": [], "count": 1},
        "status": {"counts": {"candidates": 1}},
    }

    def test_every_flow_command_answers_with_a_dict_carrying_line(self):
        for command in FLOW_SUMMARIES:
            with self.subTest(command=command):
                summary = with_summary(command, dict(self.SAMPLES.get(command, {})))["summary"]
                self.assertIsInstance(summary, dict, f"{command} devolveu summary fora de objeto")
                self.assertIn("line", summary)
                self.assertTrue(str(summary["line"]).strip())

    def test_a_command_that_already_built_its_own_summary_is_left_alone(self):
        self.assertEqual({"summary": {"line": "x"}}, with_summary("status", {"summary": {"line": "x"}}))


class StepCandidateTests(unittest.TestCase):
    """Each step names an item of its own stage, never a rejected one from the front."""

    def project(self, tmp):
        ledger = Ledger(tmp)
        # Decoy: rejected, first in manifest order. It used to come out as the `--candidate`
        # of `permit`, and the CLI refused the command the ladder had handed over.
        decoy = candidate("local", "rejeitado", "Descartado")
        set_segment(decoy, 0, 1)
        decoy["preview"]["contact_sheet_path"] = "previews/r.jpg"
        decoy["approval"]["status"] = "rejected"
        decoy["state"] = "rejected"

        sem_previa = candidate("local", "sem-previa", "Sem quadro")
        set_segment(sem_previa, 0, 1)
        sem_previa["source_url"] = "https://exemplo.test/video"

        pendente = candidate("local", "pendente", "Esperando decisão")
        set_segment(pendente, 0, 1)
        pendente["preview"]["contact_sheet_path"] = "previews/p.jpg"

        aprovado = candidate("local", "aprovado", "Aprovado sem permit")
        set_segment(aprovado, 0, 1)
        aprovado["preview"]["gif_path"] = "previews/a.gif"
        aprovado["approval"] = {"status": "approved", "by": "Humano", "at": now(), "revision": 1}

        permitido = candidate("local", "permitido", "Permitido sem corte")
        set_segment(permitido, 0, 1)
        permitido["preview"]["gif_path"] = "previews/pe.gif"
        permitido["approval"] = {"status": "approved", "by": "Humano", "at": now(), "revision": 1}
        permitido["rights"]["status"] = "permitted"

        coletado = candidate("local", "coletado", "Coletado sem verify")
        set_segment(coletado, 0, 1)
        coletado["preview"]["gif_path"] = "previews/co.gif"
        coletado["approval"] = {"status": "approved", "by": "Humano", "at": now(), "revision": 1}
        coletado["rights"]["status"] = "permitted"
        coletado["output"] = {"path": "clips/co.mp4", "sha256": "0" * 64, "verified": False}

        order = (decoy, sem_previa, pendente, aprovado, permitido, coletado)
        ledger.save_many("fixture", [ledger.add(item) for item in order])
        return ledger

    def test_each_rung_names_an_item_of_its_own_stage(self):
        from getbrolls.commands import _step_candidates

        with tempfile.TemporaryDirectory() as tmp:
            chosen = _step_candidates(self.project(tmp).data["items"])
        self.assertEqual(
            {
                "inspect": "local:sem-previa",
                "preview": "local:sem-previa",
                "approve": "local:pendente",
                "permit": "local:aprovado",
                "fetch": "local:permitido",
                "verify": "local:coletado",
            },
            chosen,
        )

    def test_no_rung_ever_names_the_rejected_decoy(self):
        from getbrolls.commands import _step_candidates

        with tempfile.TemporaryDirectory() as tmp:
            chosen = _step_candidates(self.project(tmp).data["items"])
        for step, ident in chosen.items():
            with self.subTest(step=step):
                self.assertNotEqual("local:rejeitado", ident)

    def test_the_permit_rung_command_carries_the_approved_item(self):
        """The real bug: `permit --candidate <rejected>` came out ready-made in `status.do`."""
        from getbrolls.commands import _flow_state
        from getbrolls.guidance import next_action

        brief = {"beats": 1, "covered": 1, "missing": [], "conflicts": []}
        with tempfile.TemporaryDirectory() as tmp:
            ledger = self.project(tmp)
            # Discards what was open so the ladder reaches the permit step; both become
            # rejected and compete with the decoy for the front of the order.
            for item in ledger.data["items"]:
                if item["id"] in ("local:pendente", "local:sem-previa"):
                    item["approval"]["status"] = "rejected"
                    item["state"] = "rejected"
            ledger.save_many("decide", ledger.data["items"])
            action = next_action(_flow_state(ledger, None, brief=brief))
        self.assertEqual("permit", action["step"])
        self.assertIn("--candidate local:aprovado", action["command"])
        self.assertNotIn("local:rejeitado", action["command"])

    def test_the_approve_rung_command_approves_instead_of_starting_a_server(self):
        """Step and command must name the same action."""
        from getbrolls.commands import _flow_state
        from getbrolls.guidance import next_action

        brief = {"beats": 1, "covered": 1, "missing": [], "conflicts": []}
        with tempfile.TemporaryDirectory() as tmp:
            ledger = self.project(tmp)
            (ledger.root / "review.html").write_text("<html></html>", encoding="utf-8")
            action = next_action(_flow_state(ledger, None, brief=brief))
        self.assertEqual("approve", action["step"])
        self.assertIn(" approve --project", action["command"])
        self.assertIn("--candidate local:pendente", action["command"])
        self.assertNotIn(" serve ", action["command"])
        # The board route is still offered, but in the sentence and the url, not in the command.
        self.assertIn("Storyboard", action["for_human"])


if __name__ == "__main__":
    unittest.main()
