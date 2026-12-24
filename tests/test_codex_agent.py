"""One answer from a Codex model: no secrets, no shell, a usage record, and failures that stay local."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import _isolation  # noqa: F401

from getbrolls import codex_agent, runtime
from getbrolls.http import ProviderError

EVENTS = json.dumps(
    {"type": "turn.completed", "usage": {"input_tokens": 90, "cached_input_tokens": 40, "output_tokens": 7}}
)


class CodexAgentTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.log = Path(temp.name) / "chapter" / "usage.jsonl"
        self.calls = []

    def ask(self, answer='{"ok": true}', returncode=0, error=None, **options):
        def fake(argv, **kwargs):
            self.calls.append((argv, kwargs))
            if error:
                raise error
            if answer:
                Path(argv[argv.index("-o") + 1]).write_text(answer, encoding="utf-8")
            return subprocess.CompletedProcess(argv, returncode, EVENTS, "it broke")

        program = patch.object(codex_agent.shutil, "which", return_value="codex")
        with program, patch.object(codex_agent.subprocess, "run", side_effect=fake):
            return codex_agent.ask("Look.", {"type": "object"}, step="view", log=self.log, **options)

    def rows(self):
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def test_the_model_gets_pictures_and_a_schema_but_no_keys_and_no_write_access(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "secret", "PEXELS_API_KEY": "secret"}):
            self.assertEqual({"ok": True}, self.ask(images=["one.jpg", "two.jpg"]))
        argv, options = self.calls[0]
        self.assertNotIn("secret", json.dumps(options["env"]))
        self.assertEqual("read-only", argv[argv.index("-s") + 1])
        self.assertIn("--ephemeral", argv)
        self.assertEqual(2, argv.count("-i"))
        self.assertIn("model_reasoning_effort=high", argv)
        self.assertEqual("-", argv[-1])
        self.assertTrue(options["input"].endswith("Look."))

    def test_every_call_leaves_its_tokens_and_failures_are_counted(self):
        self.ask()
        before = codex_agent.usage_lines(self.log)
        with self.assertRaisesRegex(ProviderError, "no answer for view: it broke"):
            self.ask(answer="", returncode=1)
        with self.assertRaisesRegex(ProviderError, "invalid JSON"):
            self.ask(answer="not json")
        with self.assertRaisesRegex(ProviderError, "within 600 s"):
            self.ask(error=subprocess.TimeoutExpired("codex", 600))
        self.assertEqual([True, False, False, False], [row["ok"] for row in self.rows()])
        self.assertEqual(90, self.rows()[0]["input_tokens"])
        total = codex_agent.usage_since(self.log, before)
        self.assertEqual([(3, 3)], [(row["calls"], row["failed"]) for row in total])
        self.assertEqual([], codex_agent.usage_since(self.log.with_name("missing.jsonl")))

    def test_a_missing_program_is_explained(self):
        program = patch.object(codex_agent.shutil, "which", return_value=None)
        with program, self.assertRaisesRegex(ProviderError, "codex login"):
            codex_agent.ask("x", {}, step="view")

    def test_one_failed_job_never_stops_the_others(self):
        def work(job):
            if job == "two":
                raise ProviderError("job two broke")
            return job.upper()

        with patch.object(codex_agent, "record_warning") as warned:
            done = codex_agent.in_parallel(work, ["one", "two", "three"])
        self.assertEqual([("one", "ONE"), ("two", None), ("three", "THREE")], done)
        warned.assert_called_once_with("CHAPTER_ITEM_FAILED", "job two broke")

    def test_a_warning_inside_a_job_reaches_the_answer_of_the_command(self):
        command = {"warnings": []}
        token = runtime.ACTIVE.set(command)
        self.addCleanup(runtime.ACTIVE.reset, token)
        codex_agent.in_parallel(lambda job: runtime.record_warning("SMALL_COPY_FALLBACK", job), ["one"])
        self.assertEqual([{"code": "SMALL_COPY_FALLBACK", "message": "one"}], command["warnings"])


if __name__ == "__main__":
    unittest.main()
