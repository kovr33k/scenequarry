"""Human approval through chat: channel, literal phrase, batch and board compatibility."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

# The skill's personal folder goes to a temporary one: no test touches ~/.getbrolls.
import _isolation  # noqa: F401  (import side effect: sets GB_HOME)
from _cli import run_cli
from _paths import CLI, ROOT  # noqa: F401  (import side effect: adds scripts/ to sys.path)

from getbrolls.ledger import Ledger
from getbrolls.models import candidate, now, set_segment, signature
from getbrolls.review import (
    import_review,
    legacy_review_epoch,
    project_id,
    review_epoch,
)


def fixture(root):
    """Two candidates with a preview, one without and one already approved and valid."""
    ledger = Ledger(root)
    ready_one = candidate("local", "a", "Com prévia 1")
    set_segment(ready_one, 0, 1)
    ready_one["preview"]["gif_path"] = "previews/a.gif"

    ready_two = candidate("local", "b", "Com prévia 2")
    set_segment(ready_two, 0, 2)
    ready_two["preview"]["contact_sheet_path"] = "previews/b.png"

    no_preview = candidate("local", "c", "Sem prévia")
    set_segment(no_preview, 0, 3)

    for item in (ready_one, ready_two, no_preview):
        ledger.add(item)
    ledger.save("fixture")
    return ledger


class ApproveChatTests(unittest.TestCase):
    def test_candidate_repeats_and_approves_exactly_those_ids(self):
        """Friction 2 of round 2: `--all` approved a discard that still had a preview."""
        with tempfile.TemporaryDirectory() as tmp:
            ledger = fixture(tmp)
            discarded = candidate("local", "d", "Descartado, mas com prévia em disco")
            set_segment(discarded, 0, 4)
            discarded["preview"]["gif_path"] = "previews/d.gif"
            ledger.add(discarded)
            ledger.save("fixture")
            result = run_cli(
                "approve",
                "--candidate",
                "local:a",
                "--candidate",
                "local:b",
                "--by",
                "Ana",
                "--statement",
                "Aprovo esses dois que você me mostrou.",
                "--project",
                tmp,
            )
            self.assertEqual(["local:a", "local:b"], sorted(result["approved"]))
            self.assertEqual([], result["skipped"])
            fresh = Ledger(tmp)
            self.assertEqual("approved", fresh.get("local:a")["approval"]["status"])
            self.assertEqual("approved", fresh.get("local:b")["approval"]["status"])
            # What the agent did not name stays undecided, even with a preview.
            self.assertEqual("pending", fresh.get("local:d")["approval"]["status"])

    def test_a_single_candidate_keeps_the_item_response(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture(tmp)
            result = run_cli(
                "approve",
                "--candidate",
                "local:a",
                "--by",
                "Ana",
                "--statement",
                "Aprovo o primeiro.",
                "--project",
                tmp,
            )
            # Without `--start/--end`: approving confirms the interval the person saw.
            self.assertEqual("local:a", result["id"])
            self.assertEqual("approved", result["approval"]["status"])
            self.assertEqual(1, result["segment"]["revision"])

    def test_an_unknown_id_in_the_list_is_an_error_not_a_silent_skip(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture(tmp)
            failed = run_cli(
                "approve",
                "--candidate",
                "local:a",
                "--candidate",
                "local:inexistente",
                "--by",
                "Ana",
                "--statement",
                "Aprovo os dois.",
                "--project",
                tmp,
                expect=2,
            )
            self.assertIn("local:inexistente", json.dumps(failed, ensure_ascii=False))
            self.assertEqual("pending", Ledger(tmp).get("local:a")["approval"]["status"])

    def test_approve_all_warns_in_portuguese_naming_what_it_approved(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture(tmp)
            result = run_cli(
                "approve",
                "--all",
                "--by",
                "Ana",
                "--statement",
                "Aprovei todos.",
                "--project",
                tmp,
            )
            warnings = [w for w in result.get("warnings", []) if w["code"] == "APPROVE_ALL_WIDE"]
            self.assertEqual(1, len(warnings), result.get("warnings"))
            message = warnings[0]["message"]
            self.assertIn("local:a", message)
            self.assertIn("local:b", message)
            self.assertIn("discarded without rejecting", message)
            self.assertIn("--candidate", message)

    def test_approve_all_covers_previewed_items_and_lists_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture(tmp)
            result = run_cli(
                "approve",
                "--all",
                "--by",
                "Ana",
                "--statement",
                "Aprovo os dois primeiros trechos.",
                "--project",
                tmp,
            )
            self.assertEqual(["local:a", "local:b"], sorted(result["approved"]))
            self.assertEqual(["local:c"], [item["id"] for item in result["skipped"]])
            self.assertIn("preview", result["skipped"][0]["reason"])
            self.assertIn("Recorded", result["summary"]["line"])

            ledger = Ledger(tmp)
            approval = ledger.get("local:a")["approval"]
            self.assertEqual("approved", approval["status"])
            self.assertEqual("chat", approval["channel"])
            self.assertEqual("Aprovo os dois primeiros trechos.", approval["statement"])
            self.assertEqual("pending", ledger.get("local:c")["approval"]["status"])

            # Running again does not re-approve what already has a valid approval.
            again = run_cli(
                "approve",
                "--all",
                "--by",
                "Ana",
                "--statement",
                "Aprovo os dois primeiros trechos.",
                "--project",
                tmp,
            )
            self.assertEqual([], again["approved"])
            self.assertEqual(
                ["local:a", "local:b", "local:c"],
                sorted(item["id"] for item in again["skipped"]),
            )

    def test_events_distinguish_chat_from_board(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture(tmp)
            run_cli(
                "approve",
                "--candidate",
                "local:a",
                "--start",
                0,
                "--end",
                1,
                "--by",
                "Ana",
                "--channel",
                "chat",
                "--statement",
                "Pode aprovar o trecho a.",
                "--project",
                tmp,
            )
            run_cli(
                "approve",
                "--candidate",
                "local:b",
                "--start",
                0,
                "--end",
                2,
                "--by",
                "Ana",
                "--channel",
                "storyboard",
                "--project",
                tmp,
            )
            events = [
                json.loads(line)
                for line in (Path(tmp) / "brolls" / "events.jsonl").read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            operations = [event["operation"] for event in events]
            self.assertIn("approve-chat", operations)
            self.assertIn("approve", operations)
            ledger = Ledger(tmp)
            self.assertEqual("storyboard", ledger.get("local:b")["approval"]["channel"])
            self.assertIsNone(ledger.get("local:b")["approval"]["statement"])

    def test_approve_all_rejects_candidate_and_interval_flags(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture(tmp)
            error = run_cli(
                "approve",
                "--all",
                "--candidate",
                "local:a",
                "--by",
                "Ana",
                "--statement",
                "Aprovo.",
                "--project",
                tmp,
                expect=2,
            )
            self.assertIn("--all", error["error"])
            missing = run_cli("approve", "--by", "Ana", "--statement", "Aprovo.", "--project", tmp, expect=2)
            self.assertIn("--candidate", missing["error"])


class RejectManyTests(unittest.TestCase):
    """`reject` accepts the repeated flag: discarding 37 items one by one was the friction."""

    def test_candidate_repeats_and_rejects_every_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture(tmp)
            result = run_cli(
                "reject",
                "--candidate",
                "local:a",
                "--candidate",
                "local:b",
                "--project",
                tmp,
            )
            self.assertEqual(["local:a", "local:b"], result["rejected"])
            self.assertIn("Rejected 2 items", result["summary"]["line"])
            ledger = Ledger(tmp)
            for ident in ("local:a", "local:b"):
                self.assertEqual("rejected", ledger.get(ident)["approval"]["status"])
                self.assertEqual("rejected", ledger.get(ident)["state"])
            # Whatever was not named stays untouched.
            self.assertNotEqual("rejected", ledger.get("local:c")["state"])

    def test_a_single_candidate_keeps_the_old_shape(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture(tmp)
            result = run_cli("reject", "--candidate", "local:a", "--project", tmp)
            self.assertEqual("local:a", result["id"])
            self.assertEqual("rejected", result["state"])
            self.assertIn("Rejected local:a", result["summary"]["line"])

    def test_an_unknown_id_stops_the_batch_before_anything_is_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture(tmp)
            error = run_cli(
                "reject",
                "--candidate",
                "local:a",
                "--candidate",
                "local:nao-existe",
                "--project",
                tmp,
                expect=2,
            )
            self.assertIn("local:nao-existe", error["error"])
            # Validation before writing: the valid item of the same batch did not change.
            self.assertNotEqual("rejected", Ledger(tmp).get("local:a")["state"])

    def test_the_batch_is_one_transaction(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture(tmp)
            run_cli("reject", "--candidate", "local:a", "--candidate", "local:b", "--project", tmp)
            events = [
                json.loads(line)
                for line in (Path(tmp) / "brolls" / "events.jsonl").read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            batch = [e for e in events if e["operation"] == "reject"]
            self.assertEqual(["local:a", "local:b"], [e["id"] for e in batch])
            self.assertEqual(1, len({e["transaction"].split(":")[0] for e in batch}))

    def test_reject_still_requires_a_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture(tmp)
            done = subprocess.run(
                [sys.executable, str(CLI), "reject", "--project", tmp],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertNotEqual(0, done.returncode)
            self.assertIn("--candidate", done.stderr)


class ApprovedItemsCarryTheAuditTrailTests(unittest.TestCase):
    """The output must say what was approved, not just how many items."""

    def test_approve_all_lists_contact_sheet_and_segment_per_item(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture(tmp)
            result = run_cli(
                "approve",
                "--all",
                "--by",
                "Ana Moreira",
                "--statement",
                "Aprovo os dois que você mostrou.",
                "--project",
                tmp,
            )
            rows = {row["id"]: row for row in result["approved_items"]}
            self.assertEqual(sorted(result["approved"]), sorted(rows))
            self.assertEqual("previews/b.png", rows["local:b"]["contact_sheet"])
            # Without a contact sheet the field exists and says `null`; it never disappears.
            self.assertIsNone(rows["local:a"]["contact_sheet"])
            self.assertEqual(
                {"start_s": 0, "end_s": 2, "revision": 1},
                rows["local:b"]["segment"],
            )
            self.assertEqual("Com prévia 2", rows["local:b"]["title"])

    def test_candidate_list_carries_the_same_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture(tmp)
            result = run_cli(
                "approve",
                "--candidate",
                "local:a",
                "--candidate",
                "local:b",
                "--by",
                "Ana Moreira",
                "--statement",
                "Aprovo esses dois.",
                "--project",
                tmp,
            )
            self.assertEqual(2, len(result["approved_items"]))
            for row in result["approved_items"]:
                self.assertEqual({"id", "title", "contact_sheet", "segment"}, set(row))


class ChatStatementRequiredTests(unittest.TestCase):
    def test_chat_approval_without_statement_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture(tmp)
            single = run_cli(
                "approve",
                "--candidate",
                "local:a",
                "--start",
                0,
                "--end",
                1,
                "--by",
                "Ana",
                "--project",
                tmp,
                expect=2,
            )
            self.assertIn("--statement", single["error"])
            batch = run_cli("approve", "--all", "--by", "Ana", "--project", tmp, expect=2)
            self.assertIn("--statement", batch["error"])
            # Nothing was written: the refusal happens before the ledger is touched.
            self.assertEqual("pending", Ledger(tmp).get("local:a")["approval"]["status"])

    def test_storyboard_channel_still_works_without_statement(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture(tmp)
            run_cli(
                "approve",
                "--all",
                "--channel",
                "storyboard",
                "--by",
                "Ana",
                "--project",
                tmp,
            )
            self.assertEqual("approved", Ledger(tmp).get("local:a")["approval"]["status"])


class ReviewEpochCompatibilityTests(unittest.TestCase):
    def old_style(self):
        c = candidate("local", "a", "Aprovado antes da 2.4")
        set_segment(c, 0, 1)
        c["preview"]["gif_path"] = "previews/a.gif"
        c["approval"] = {
            "status": "approved",
            "by": "Ana",
            "at": now(),
            "revision": c["segment"]["revision"],
            "signature": signature(c),
        }
        c["state"] = "approved"
        return c

    def test_epoch_ignores_keys_added_after_the_export(self):
        c = self.old_style()
        before = review_epoch(c)
        c["approval"]["channel"] = "chat"
        c["approval"]["statement"] = "Aprovo."
        self.assertEqual(before, review_epoch(c))

    def test_legacy_epoch_differs_from_the_new_one_for_an_approved_item(self):
        c = self.old_style()
        self.assertNotEqual(review_epoch(c), legacy_review_epoch(c))

    def test_board_exported_with_old_approval_still_imports(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Ledger(tmp)
            c = self.old_style()
            ledger.add(c)
            ledger.save("fixture")
            export = {
                "type": "getbrolls-review",
                "templateVersion": 2,
                "project": project_id(ledger),
                "items": [
                    {
                        "id": c["id"],
                        "signature": signature(c),
                        # Epoch in the 2.3.x format: the whole `approval` dictionary,
                        # with the signature the new formula no longer considers.
                        "reviewEpoch": legacy_review_epoch(c),
                        "state": "approved",
                        "comment": "",
                        "suggestion": "",
                    }
                ],
            }
            path = Path(tmp) / "board.json"
            path.write_text(json.dumps(export), encoding="utf-8")
            result = import_review(Ledger(tmp), str(path), "Ana")
            self.assertEqual(1, result["imported"])
            self.assertEqual("storyboard", Ledger(tmp).get(c["id"])["approval"]["channel"])


if __name__ == "__main__":
    unittest.main()
