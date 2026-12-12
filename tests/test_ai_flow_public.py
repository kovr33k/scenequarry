"""Storyboard → Antigravity still turn and Google Flow handoff → synthetic decoded media, review and resume.

The Antigravity CLI turn is replaced at its process boundary: the fake saves the queued bytes where
`agy` saves generated images and answers with the same JSON shape. The Flow handoff runs for real;
the editor's part (generate in Flow, save the take into the inbox) is simulated by writing the queued
clip into the job inbox. `requests` records each native submission as POST and each inbox check as GET.
"""

import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import patch

import _isolation  # noqa: F401
import test_ai_timing_public as timing_helpers
from _media import skip_unless_ffmpeg, synth_image, synth_video
from test_ai_timing_public import SENTENCE, _words

from getbrolls import ai_antigravity, ai_flow
from getbrolls.ai import _brolls_root, _job_dir, _probe_clip, handle_reference_upload, run_worker
from getbrolls.ai_state import version_signature
from getbrolls.ledger import Ledger

if TYPE_CHECKING:
    from collections.abc import Callable

FLOW_MODEL = "veo-fixture"


class NativeCall:
    """One recorded native operation, shaped like the urllib requests the paid fake records."""

    def __init__(self, method, full_url, data=b""):
        self.method = method
        self.full_url = full_url
        self.data = data

    def get_method(self):
        return self.method


class Quota:
    """Queue item: the Antigravity turn answers with a quota message and saves no image."""


class LostTurnError(Exception):
    """Queue item: the Antigravity turn never answers in time (outcome unknown)."""


def _agy_fake(case, home):
    turns = []

    def agy_turn(argv, workdir, budget):
        del workdir, budget
        case.requests.append(NativeCall("POST", "agy://image", argv[argv.index("-p") + 1].encode()))
        item = case.responses.pop(0) if case.responses else LostTurnError()
        if isinstance(item, Exception):
            return ai_antigravity._failure("unknown", "The turn did not finish in time; it was not resent.", "unknown")
        turns.append(item)
        conversation = f"conversation-{len(turns)}"
        if isinstance(item, Quota):
            return {"conversation_id": conversation, "status": "error", "response": "Quota exhausted."}, ""
        folder = home / "brain" / conversation
        folder.mkdir(parents=True, exist_ok=True)
        suffix = ".jpg" if bytes(item).startswith(b"\xff\xd8\xff") else ".png"
        (folder / ("image_" + str(len(turns)) + suffix)).write_bytes(item)
        return {"conversation_id": conversation, "status": "success", "response": "Saved image."}, ""

    return agy_turn


def _editor_delivers(case, workdir, remote):
    """The editor saves the next queued take into the inbox; None means not generated yet."""
    item = case.responses.pop(0) if case.responses else None
    if isinstance(item, (bytes, bytearray)):
        inbox = Path(workdir) / (remote.get("inbox") or "flow/inbox")
        inbox.mkdir(parents=True, exist_ok=True)
        (inbox / ("take-" + str(len(list(inbox.iterdir())) + 1) + ".mp4")).write_bytes(item)


def _flow_fakes(case):
    real_produce, real_retrieve = ai_flow.produce, ai_flow.retrieve

    def produce(project, job, workdir, *, timeout, on_submitted):
        def handed_off(remote):
            # The handoff counts as the one submission only once its folder is written.
            case.requests.append(NativeCall("POST", "flow://handoff/" + job["id"]))
            on_submitted(remote)

        outcome = real_produce(project, job, workdir, timeout=timeout, on_submitted=handed_off)
        if outcome.get("status") != "pending":
            return outcome
        _editor_delivers(case, workdir, outcome["remote"])
        return real_retrieve({**job, "remote": outcome["remote"]}, workdir, timeout=timeout)

    def retrieve(job, workdir, *, timeout):
        case.requests.append(NativeCall("GET", "flow://inbox/" + job["id"]))
        if case.retrieve_hook is not None:
            case.retrieve_hook()
        _editor_delivers(case, workdir, job.get("remote") or {})
        return real_retrieve(job, workdir, timeout=timeout)

    return produce, retrieve


def native_fakes(case):
    """Install the Antigravity process fake and the simulated Flow editor on a test case."""
    home = Path(case.temp.name) / "agy-home"
    patch.dict(os.environ, {ai_antigravity.HOME_ENV: str(home)}).start()
    patch("getbrolls.ai_antigravity._command", return_value=["agy"]).start()
    patch("getbrolls.ai_antigravity._run", side_effect=_agy_fake(case, home)).start()
    produce, retrieve = _flow_fakes(case)
    patch("getbrolls.ai_flow.produce", side_effect=produce).start()
    patch("getbrolls.ai_flow.retrieve", side_effect=retrieve).start()


def handoff_dir(project, job_id):
    return _job_dir(_brolls_root(project), job_id) / ai_flow.HANDOFF_DIR


@skip_unless_ffmpeg
class FlowPublicTests(unittest.TestCase):
    base: str
    token: str

    call = timing_helpers.PublicTimingTests.call
    ai = timing_helpers.PublicTimingTests.ai
    plant = timing_helpers.PublicTimingTests.plant
    start_server = timing_helpers.PublicTimingTests.start_server
    http = timing_helpers.PublicTimingTests.http

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "project"
        self.env = {**os.environ, "GETBROLLS_AI_INLINE": "1", "GETBROLLS_AI_TIMEOUT": timing_helpers.FIXTURE_TIMEOUT_S}
        self.call("init-rules")
        plan = {
            "scenario": SENTENCE,
            "style": "Restrained illustration",
            "still_provider": {"route": "antigravity-subscription"},
            "native_video": {"model": FLOW_MODEL, "tool": "image_to_video"},
            "beats": [
                {
                    "id": "scarcity",
                    "route": "ai",
                    "text": SENTENCE,
                    "purpose": "Explain scarcity",
                    "alternatives": ["Empty reservoir", "Final drop", "Dry spillway"],
                }
            ],
        }
        path = Path(self.temp.name) / "plan.json"
        path.write_text(json.dumps(plan), encoding="utf-8")
        self.call("ai-plan", "--file", path)
        self.call("ai-select", "--beat", "scarcity", "--alternative", "option-1")
        original = Path(self.temp.name) / "original.png"
        synth_image(original)
        self.image_bytes = original.read_bytes()
        clip = Path(self.temp.name) / "clip.mp4"
        synth_video(clip, duration=1)
        self.clip_bytes = clip.read_bytes()
        self.requests = []
        self.responses = []
        self.retrieve_hook: Callable[[], None] | None = None
        self.addCleanup(patch.stopall)
        patch.dict(
            os.environ, {"GETBROLLS_AI_INLINE": "1", "GETBROLLS_AI_TIMEOUT": timing_helpers.FIXTURE_TIMEOUT_S}
        ).start()
        native_fakes(self)
        self.start_server()

    def launch_still(self, nonce="native-still"):
        self.responses = [self.image_bytes]
        body = {"action": "generate", "beat": "scarcity", "requestId": nonce}
        status, raw = self.http("/__ai", body)
        self.assertEqual(200, status, raw)
        job = json.loads(raw)["job"]
        self.assertEqual("complete", job["state"], raw)
        self.still = self.ai()["versions"][job["result"]]
        return body, job

    def approve_and_time(self):
        self.launch_still()
        status, raw = self.http(
            "/__ai",
            {
                "action": "review",
                "version": self.still["id"],
                "signature": version_signature(self.still),
                "by": "Test editor",
                "decision": "approved",
            },
        )
        self.assertEqual(200, status, raw)
        self.plant(SENTENCE, _words(SENTENCE, 0, 2000))
        self.call("ai-timing", "--beat", "scarcity", "--analysis", "na-1", "--still", self.still["id"])
        self.call(
            "ai-timing-resolve",
            "--beat",
            "scarcity",
            "--analysis",
            "na-1",
            "--by",
            "Test editor",
            "--statement",
            "Use this fixture span",
            "--start",
            "0",
            "--end",
            "8",
        )

    def video(self, nonce="native-video"):
        return {
            "action": "video",
            "beat": "scarcity",
            "version": self.still["id"],
            "requestId": nonce,
            "resolution": "720p",
            "speech": False,
            "music": False,
            "atmosphere": False,
            "effects": False,
        }

    def done(self):
        return [self.clip_bytes]

    def server_restart(self):
        self.start_server()

    def posts(self):
        return sum(row.get_method() == "POST" for row in self.requests)

    def test_still_exact_handoff_duplicate_and_separate_review(self):
        self.approve_and_time()
        self.assertTrue(
            self.requests[0].data.decode("utf-8").endswith(self.ai()["jobs"][self.still["job"]]["request"]["prompt"])
        )
        self.responses = self.done()
        body = self.video()
        status, raw = self.http("/__ai", body)
        self.assertEqual(200, status, raw)
        job = json.loads(raw)["job"]
        self.assertEqual("complete", job["state"], raw)
        version = self.ai()["versions"][job["result"]]
        self.assertEqual("pending", version["approval"]["state"])
        self.assertEqual("approved", self.ai()["versions"][self.still["id"]]["approval"]["state"])
        self.assertFalse(version["native_full_hd"])
        self.assertEqual("short", version["coverage"])
        self.assertFalse(version["audio"])
        folder = handoff_dir(self.project, job["id"])
        self.assertEqual(self.image_bytes, (folder / "first-frame.png").read_bytes())
        instructions = (folder / "prompt.txt").read_text(encoding="utf-8")
        self.assertIn("Frames to Video", instructions)
        self.assertIn(FLOW_MODEL, instructions)
        self.assertIn(self.ai()["jobs"][job["id"]]["request"]["prompt"], instructions)
        count = len(self.requests)
        self.assertEqual(200, self.http("/__ai", body)[0])
        self.assertEqual(count, len(self.requests))
        self.assertEqual(
            200,
            self.http(
                "/__ai",
                {
                    "action": "review",
                    "version": version["id"],
                    "signature": version_signature(version),
                    "by": "Test editor",
                    "decision": "approved",
                },
            )[0],
        )
        self.assertEqual("approved", self.ai()["versions"][version["id"]]["approval"]["state"])
        self.assertTrue(json.loads(self.http("/__ai/state")[1])["beats"][0]["video"]["context_current"])
        self.plant(SENTENCE, _words(SENTENCE, 0, 2000), amplitude=1100)
        self.assertFalse(json.loads(self.http("/__ai/state")[1])["beats"][0]["video"]["context_current"])
        self.assertEqual(count, len(self.requests), "Read-only state must not retrieve or regenerate media")

    def test_handoff_waits_for_the_editor_across_restart_and_imports_one_take(self):
        self.approve_and_time()
        status, raw = self.http("/__ai", self.video())
        self.assertEqual(200, status, raw)
        job = json.loads(raw)["job"]
        self.assertEqual("remote_pending", job["state"], raw)
        self.assertEqual("retrieve", job["recovery"]["action"])
        inbox = handoff_dir(self.project, job["id"]) / "inbox"
        self.assertEqual([], list(inbox.iterdir()))
        self.server_restart()
        status, raw = self.http("/__ai", {"action": "resume", "job": job["id"]})
        self.assertEqual(200, status, raw)
        self.assertEqual("remote_pending", self.ai()["jobs"][job["id"]]["state"])
        (inbox / "take-a.mp4").write_bytes(self.clip_bytes)
        (inbox / "take-b.mp4").write_bytes(self.clip_bytes)
        self.assertEqual(200, self.http("/__ai", {"action": "resume", "job": job["id"]})[0])
        stored = self.ai()["jobs"][job["id"]]
        self.assertEqual("failed", stored["state"])
        self.assertEqual("ambiguous", stored["error"]["code"])
        (inbox / "take-b.mp4").unlink()
        self.assertEqual(200, self.http("/__ai", {"action": "resume", "job": job["id"]})[0])
        stored = self.ai()["jobs"][job["id"]]
        self.assertEqual("complete", stored["state"], stored)
        self.assertEqual(self.clip_bytes, (inbox / "take-a.mp4").read_bytes(), "The editor's download stays")
        version = self.ai()["versions"][stored["result"]]
        self.assertEqual(self.clip_bytes, (self.project / "brolls" / version["path"]).read_bytes())
        self.assertEqual(2, self.posts(), "One still turn and one handoff; resume never prepares another")

    def test_lost_still_turn_and_missing_file_do_not_generate_again(self):
        self.responses = [LostTurnError()]
        body = {"action": "generate", "beat": "scarcity", "requestId": "lost-image"}
        status, raw = self.http("/__ai", body)
        self.assertEqual(200, status, raw)
        job = json.loads(raw)["job"]
        self.assertEqual("unknown", job["state"])
        self.assertEqual(200, self.http("/__ai", body)[0])
        self.assertEqual(200, self.http("/__ai", {"action": "resume", "job": job["id"]})[0])
        self.assertEqual(1, len(self.requests))
        self.assertEqual({}, self.ai()["versions"])
        self.approve_and_time()
        (self.project / "brolls" / self.still["path"]).unlink()
        count = len(self.requests)
        self.assertEqual(400, self.http("/__ai", self.video())[0])
        self.assertEqual(count, len(self.requests))

    def test_quota_answer_is_a_known_rejection_without_media(self):
        self.responses = [Quota()]
        status, raw = self.http("/__ai", {"action": "generate", "beat": "scarcity", "requestId": "quota-image"})
        self.assertEqual(200, status, raw)
        job = json.loads(raw)["job"]
        self.assertEqual("failed", job["state"])
        self.assertEqual("rejected", job["submit_outcome"])
        self.assertEqual("quota", self.ai()["jobs"][job["id"]]["error"]["code"])
        self.assertEqual(200, self.http("/__ai", {"action": "resume", "job": job["id"]})[0])
        self.assertEqual(1, len(self.requests))
        self.assertEqual({}, self.ai()["versions"])

    def test_corrupt_provider_bytes_are_not_reviewable_results(self):
        self.responses = [b"\x89PNG\r\n\x1a\nnot decodable"]
        status, raw = self.http("/__ai", {"action": "generate", "beat": "scarcity", "requestId": "bad-image"})
        self.assertEqual(200, status, raw)
        self.assertEqual("failed", json.loads(raw)["job"]["state"])
        self.assertEqual({}, self.ai()["versions"])

    def test_attached_cover_is_not_a_second_motion_video_stream(self):
        clip = Path(self.temp.name) / "clip.mp4"
        image = Path(self.temp.name) / "original.png"
        covered = Path(self.temp.name) / "with-cover.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                str(clip),
                "-i",
                str(image),
                "-map",
                "0:v",
                "-map",
                "1:v",
                "-c",
                "copy",
                "-disposition:v:1",
                "attached_pic",
                str(covered),
            ],
            check=True,
            capture_output=True,
        )
        info = _probe_clip(covered)
        self.assertEqual((160, 90), (info["width"], info["height"]))

    def test_reference_guided_still_and_exact_apply_need_the_gpt_route(self):
        self.launch_still()
        beat = self.ai()["beats"]["scarcity"]
        handle_reference_upload(
            self.project,
            io.BytesIO(self.image_bytes),
            len(self.image_bytes),
            {
                "beat": "scarcity",
                "fingerprint": beat["fingerprint"],
                "identity": "ref-1",
                "name": "reference.png",
                "declared_type": "image/png",
                "instructions": "Keep the red background",
                "role": "appearance",
                "scope": "beat",
            },
        )
        count = len(self.requests)
        self.responses = [self.image_bytes]
        status, raw = self.http("/__ai", {"action": "generate", "beat": "scarcity", "requestId": "guided"})
        self.assertEqual(200, status, raw)
        guided = json.loads(raw)["job"]
        self.assertEqual("failed", guided["state"])
        self.assertEqual("unsupported", self.ai()["jobs"][guided["id"]]["error"]["code"])
        status, raw = self.http(
            "/__ai",
            {
                "action": "apply",
                "beat": "scarcity",
                "still": {"id": self.still["id"], "signature": version_signature(self.still)},
                "instruction": "Darken the sky",
                "requestId": "exact-revision",
            },
        )
        self.assertEqual(400, status, raw)
        self.assertIn(b"GPT subscription", raw)
        self.assertEqual(count, len(self.requests))

    def test_queued_video_rechecks_approval_before_the_only_handoff(self):
        self.approve_and_time()
        with patch("getbrolls.ai.start_worker"):
            status, raw = self.http("/__ai", self.video())
        self.assertEqual(200, status, raw)
        job = json.loads(raw)["job"]
        ledger = Ledger(self.project)
        ledger.data["ai"]["versions"][self.still["id"]]["approval"] = {"state": "pending"}
        ledger.save("test-revoked-approval")
        before = len(self.requests)
        run_worker(self.project, job["id"])
        self.assertEqual(before, len(self.requests))
        self.assertEqual("not_sent", self.ai()["jobs"][job["id"]]["submit_outcome"])
        self.assertEqual("failed", self.ai()["jobs"][job["id"]]["state"])
        self.assertFalse(handoff_dir(self.project, job["id"]).exists())

    def test_same_interval_on_replaced_recording_does_not_authorize_queued_video(self):
        self.approve_and_time()
        with patch("getbrolls.ai.start_worker"):
            status, raw = self.http("/__ai", self.video())
        self.assertEqual(200, status, raw)
        job = json.loads(raw)["job"]
        self.plant(SENTENCE, _words(SENTENCE, 0, 2000), amplitude=1100)
        self.call("ai-timing", "--beat", "scarcity", "--analysis", "na-1", "--still", self.still["id"])
        self.call(
            "ai-timing-resolve",
            "--beat",
            "scarcity",
            "--analysis",
            "na-1",
            "--by",
            "Test editor",
            "--statement",
            "Same interval on a changed recording",
            "--start",
            "0",
            "--end",
            "8",
        )
        before = len(self.requests)
        self.responses = self.done()
        run_worker(self.project, job["id"])
        self.assertEqual(before, len(self.requests))
        self.assertEqual("failed", self.ai()["jobs"][job["id"]]["state"])


if __name__ == "__main__":
    unittest.main()
