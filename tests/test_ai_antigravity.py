"""Antigravity still adapter against a fake `agy` process: subscription only, saved image only."""

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest.mock import patch

import _isolation  # noqa: F401
import _paths  # noqa: F401

from getbrolls import ai_antigravity

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
FAKE_AGY = textwrap.dedent(
    """
    import json, os, sys, time
    from pathlib import Path

    log = Path(os.environ["FAKE_AGY_LOG"])
    log.write_text(json.dumps({"argv": sys.argv[1:], "keys": sorted(k for k in os.environ if k.endswith("_API_KEY"))}))
    mode = os.environ.get("FAKE_AGY_MODE", "image")
    if mode == "quota":
        print("Error: quota exceeded for this account", file=sys.stderr)
        print(json.dumps({"conversation_id": "c-quota", "status": "error", "response": ""}))
        sys.exit(1)
    if mode == "silent":
        print("not json")
        sys.exit(1)
    conversation = "c-" + mode
    folder = Path(os.environ["GETBROLLS_AGY_HOME"]) / "brain" / conversation
    folder.mkdir(parents=True, exist_ok=True)
    if mode == "image":
        (folder / "old.png").write_bytes(bytes.fromhex(os.environ["FAKE_AGY_PNG"]))
        os.utime(folder / "old.png", (time.time() - 3600, time.time() - 3600))
        (folder / "scene_1.png").write_bytes(bytes.fromhex(os.environ["FAKE_AGY_PNG"]))
    if mode == "text":
        (folder / "scene_1.png").write_bytes(b"upgrade your plan")
    print(json.dumps({"conversation_id": conversation, "status": "success", "response": "Saved scene_1.png"}))
    """
)


class AntigravityAdapterTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        script = self.root / "agy.py"
        script.write_text(FAKE_AGY, encoding="utf-8")
        self.log = self.root / "log.json"
        self.workdir = self.root / "job"
        env = {
            ai_antigravity.BIN_ENV: str(script),
            ai_antigravity.HOME_ENV: str(self.root / "home"),
            "FAKE_AGY_LOG": str(self.log),
            "FAKE_AGY_PNG": PNG.hex(),
            "GEMINI_API_KEY": "fixture-paid-key",
            "OPENAI_API_KEY": "fixture-paid-key",
        }
        patcher = patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)

    def generate(self, mode="image"):
        submitted = []
        with patch.dict(os.environ, {"FAKE_AGY_MODE": mode}):
            outcome = ai_antigravity.generate_still(
                "A dry reservoir at dawn", self.workdir, timeout=30, on_submitted=submitted.append
            )
        return outcome, submitted

    def test_newest_saved_image_is_retained_and_no_paid_key_reaches_the_cli(self):
        outcome, submitted = self.generate()
        self.assertEqual("complete", outcome["status"], outcome)
        saved = Path(outcome["path"])
        self.assertEqual(self.workdir.resolve(), saved.parent.resolve())
        self.assertEqual(PNG, saved.read_bytes())
        remote = outcome["remote"]
        assert isinstance(remote, dict)
        self.assertEqual("scene_1.png", remote["artifact_name"])
        self.assertEqual("c-image", remote["conversationId"])
        self.assertEqual([{"transport": ai_antigravity.TRANSPORT, "phase": "running"}], submitted)
        call = json.loads(self.log.read_text(encoding="utf-8"))
        # Only paid keys are stripped; catalog keys a loaded .env may hold are not billing keys.
        self.assertEqual([], sorted(set(call["keys"]) & set(ai_antigravity.BILLING_KEYS)))
        self.assertIn("--output-format", call["argv"])
        self.assertTrue(call["argv"][call["argv"].index("-p") + 1].endswith("A dry reservoir at dawn"))

    def test_quota_text_and_silence_are_failures_not_media(self):
        outcome, _ = self.generate("quota")
        self.assertEqual("quota", outcome["status"])
        self.assertEqual("rejected", outcome["submit_outcome"])
        outcome, _ = self.generate("text")
        self.assertEqual("failed", outcome["status"])
        self.assertEqual("artifact", outcome["code"])
        outcome, _ = self.generate("none")
        self.assertEqual("missing_file", outcome["code"])
        outcome, _ = self.generate("silent")
        self.assertEqual("transport", outcome["code"])
        self.assertFalse(any(self.workdir.glob("antigravity-*")))

    def test_timeout_is_unknown_and_missing_cli_is_unsupported(self):
        with patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired(["agy"], 1)):
            outcome, _ = self.generate()
        self.assertEqual("unknown", outcome["status"])
        with patch.dict(os.environ, {ai_antigravity.BIN_ENV: str(self.root / "missing.py")}):
            outcome, submitted = self.generate()
        self.assertEqual("unsupported", outcome["status"])
        self.assertEqual([], submitted)

    def test_interrupted_turn_is_collected_from_its_folder_and_never_resent(self):
        job = {
            "state": "remote_pending",
            "request": {"route": ai_antigravity.ROUTE, "kind": "image"},
            "remote": {"transport": ai_antigravity.TRANSPORT, "phase": "running"},
        }
        self.assertTrue(ai_antigravity.retrievable(job))
        self.assertFalse(ai_antigravity.retrievable(job | {"state": "complete"}))
        self.assertFalse(ai_antigravity.retrievable(job | {"request": {"route": "gpt-subscription", "kind": "image"}}))
        self.workdir.mkdir(parents=True)
        with patch.object(subprocess, "run", side_effect=AssertionError("no new turn")):
            outcome = ai_antigravity.retrieve(job, self.workdir, timeout=5)
            self.assertEqual("unknown", outcome["status"])
            (self.workdir / "antigravity-c1.png").write_bytes(PNG)
            outcome = ai_antigravity.retrieve(job, self.workdir, timeout=5)
            self.assertEqual("complete", outcome["status"], outcome)
            self.assertEqual("antigravity-c1.png", Path(outcome["path"]).name)
            self.assertTrue(outcome["remote"]["recovered"])
            (self.workdir / "antigravity-c2.png").write_bytes(PNG)
            outcome = ai_antigravity.retrieve(job, self.workdir, timeout=5)
            self.assertEqual("ambiguous", outcome["code"])

    def test_python_fake_runs_with_the_current_interpreter(self):
        self.assertEqual(sys.executable, ai_antigravity._command()[0])


if __name__ == "__main__":
    unittest.main()
