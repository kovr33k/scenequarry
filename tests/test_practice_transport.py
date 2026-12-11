"""Transport problems from the first practice run: Commons rate limits and over-cap originals, http-only links."""

import io
import tempfile
import unittest
import urllib.error
from email.message import Message
from pathlib import Path
from unittest.mock import patch

import _isolation  # noqa: F401  (import effect: GB_HOME in a temporary folder)
import _paths  # noqa: F401  (import effect: scripts/ on sys.path)

from getbrolls import acquisition, http
from getbrolls.providers import ProviderError

ORIGINAL = "https://upload.wikimedia.org/wikipedia/commons/a/ab/Session.webm"
D720 = "https://upload.wikimedia.org/wikipedia/commons/transcoded/a/ab/Session.webm/Session.webm.720p.vp9.webm"
D1080 = "https://upload.wikimedia.org/wikipedia/commons/transcoded/a/ab/Session.webm/Session.webm.1080p.vp9.webm"
D2160 = "https://upload.wikimedia.org/wikipedia/commons/transcoded/a/ab/Session.webm/Session.webm.2160p.vp9.webm"


def _derivative(url, height):
    return {"url": url, "mime": "video/webm", "width": height * 16 // 9, "height": height, "role": "derivative"}


class CommonsRateLimitTests(unittest.TestCase):
    def test_a_429_page_is_reported_as_a_rate_limit_without_its_html(self):
        headers = Message()
        headers["Retry-After"] = "120"
        error = urllib.error.HTTPError(
            ORIGINAL, 429, "Too Many Requests", headers, io.BytesIO(b"<!DOCTYPE html><html><body>Wikimedia Error")
        )

        class Opener:
            def open(self, *_args, **_kwargs):
                raise error

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(http, "_opener", return_value=Opener()),
            self.assertRaises(ProviderError) as caught,
        ):
            http.download(ORIGINAL, Path(tmp) / "x.webm")
        message = str(caught.exception)
        self.assertIn("rate-limited", message)
        self.assertIn("upload.wikimedia.org", message)
        self.assertIn("120 s", message)
        self.assertNotIn("<", message)

    def test_other_html_error_pages_are_not_pasted_into_the_message(self):
        error = urllib.error.HTTPError(ORIGINAL, 503, "Unavailable", Message(), io.BytesIO(b"<html><body>busy</body>"))

        class Opener:
            def open(self, *_args, **_kwargs):
                raise error

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(http, "_opener", return_value=Opener()),
            self.assertRaises(ProviderError) as caught,
        ):
            http.download(ORIGINAL, Path(tmp) / "x.webm")
        self.assertIn("503", str(caught.exception))
        self.assertNotIn("<html", str(caught.exception))


class OverCapOriginalTests(unittest.TestCase):
    def fresh(self, *derivatives):
        return {"media_url": ORIGINAL, "representations": list(derivatives)}

    def test_an_over_cap_original_falls_back_to_the_largest_full_hd_transcode(self):
        tried = []

        def fake(url, target, **_):
            tried.append(url)
            if url in (ORIGINAL, D2160):
                raise http.DownloadTooLargeError("too big")
            Path(target).write_bytes(b"webm")
            return target

        fresh = self.fresh(_derivative(D720, 720), _derivative(D2160, 2160), _derivative(D1080, 1080))
        with tempfile.TemporaryDirectory() as tmp, patch.object(http, "download", side_effect=fake):
            used = acquisition.download_https_media(fresh, Path(tmp) / "source.mp4")
        self.assertEqual(D1080, used)
        self.assertEqual([ORIGINAL, D1080], tried)

    def test_without_a_transcode_the_cap_error_names_the_alternative(self):
        def fake(url, target, **_):
            raise http.DownloadTooLargeError("Media exceeds the download cap")

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(http, "download", side_effect=fake),
            self.assertRaises(ProviderError) as caught,
        ):
            acquisition.download_https_media(self.fresh(), Path(tmp) / "source.mp4")
        self.assertIn("no smaller transcode", str(caught.exception))


class DeclaredLicenceTests(unittest.TestCase):
    def test_pending_decisions_show_the_source_licence_without_granting_permission(self):
        from getbrolls import rendering
        from getbrolls.fragment_search import _pending_decisions

        candidate = {
            "id": "commons:1:shot:a",
            "approval": {"status": "pending"},
            "rights": {"status": "unknown", "license_name": "CC BY 4.0"},
        }
        options = [{"option_id": "o1", "identities": [{"candidate": candidate["id"]}]}]
        pending = _pending_decisions(options, [candidate])
        self.assertEqual("unknown", pending[0]["rights"])
        self.assertEqual("CC BY 4.0", pending[0]["licence"])
        html = "".join(rendering._decision_items({"pending_human_decisions": pending}))
        self.assertIn("source licence: CC BY 4.0", html)
        self.assertIn("permit", html)

    def test_dvids_without_its_own_copyright_text_records_us_government_work(self):
        from getbrolls import catalogs

        row = catalogs._dvids_row({"id": "video:123", "title": "Exercise", "files": []})
        self.assertIn("U.S. government work", row["rights"]["license_name"])
        self.assertEqual("unknown", row["rights"]["status"])
        stated = catalogs._dvids_row({"id": "video:124", "title": "Exercise", "files": [], "copyright": "Courtesy X"})
        self.assertEqual("Courtesy X", stated["rights"]["license_name"])


class UnknownCandidateTests(unittest.TestCase):
    def test_a_video_registered_for_another_beat_points_to_resolve_with_shot(self):
        from getbrolls.ledger import Ledger
        from getbrolls.models import candidate

        with tempfile.TemporaryDirectory() as tmp:
            ledger = Ledger(tmp)
            registered = candidate("youtube", "abcdefghijk", "Address", "https://www.youtube.com/watch?v=abcdefghijk")
            registered["id"] += ":shot:first-beat"
            ledger.add(registered)
            with self.assertRaises(ValueError) as caught:
                ledger.get("youtube:abcdefghijk:shot:second-beat")
        message = str(caught.exception)
        self.assertIn("youtube:abcdefghijk:shot:first-beat", message)
        self.assertIn("resolve --url https://www.youtube.com/watch?v=abcdefghijk --shot second-beat", message)


class ReferenceOnlySummaryTests(unittest.TestCase):
    def test_a_reference_without_an_image_file_says_so(self):
        from getbrolls.commands import FLOW_SUMMARIES

        result = {
            "id": "youtube:abcdefghijk",
            "state": "reference_only",
            "approval": {"status": "pending"},
            "preview": {"poster_path": None, "embed_url": "https://www.youtube-nocookie.com/embed/abcdefghijk"},
        }
        line = FLOW_SUMMARIES["preview"](result)
        self.assertIn("without an image file", line)
        self.assertNotIn("Generated a static reference", line)
        result["preview"]["poster_path"] = "previews/x-ref.jpg"
        self.assertIn("static reference", FLOW_SUMMARIES["preview"](result))

    def test_reference_only_with_nothing_to_show_changes_nothing(self):
        from _cli import run_cli

        from getbrolls.ledger import Ledger
        from getbrolls.models import candidate

        with tempfile.TemporaryDirectory() as tmp:
            ledger = Ledger(tmp)
            item = candidate("archive", "item-1", "Item", "https://archive.org/details/item-1")
            ledger.add(item)
            ledger.save("test", item)
            before = ledger.path.read_bytes()
            error = run_cli("preview", "--candidate", item["id"], "--reference-only", project=tmp, expect=2)
            self.assertIn("Nothing was changed", error["error"])
            self.assertEqual(before, ledger.path.read_bytes())


class CatalogScanTests(unittest.TestCase):
    def test_a_dvids_scan_selects_the_catalog_file_itself_instead_of_asking_for_inspect(self):
        import copy

        from getbrolls import catalogs, commands
        from getbrolls.ledger import Ledger

        row = catalogs._dvids_row({"id": "video:123", "title": "Exercise", "files": []})
        self.assertFalse(row.get("media_url"))
        fresh = copy.deepcopy(row)
        fresh["media_url"] = "https://d34w7g4gy10iej.cloudfront.net/video/123.mp4"
        fresh["acquisition"].update(status="available", method="https")
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Ledger(tmp)
            ledger.add(row)
            with (
                patch.object(catalogs, "refresh", return_value=fresh) as refreshed,
                patch.object(commands, "probe_direct", return_value={"duration_s": 30.0}),
                patch("getbrolls.acquisition.prepare_source", side_effect=ValueError("stop after selection")),
                self.assertRaisesRegex(ValueError, "stop after selection"),
            ):
                commands.scan_candidate(ledger, row, {"scan_max_seconds": 600})
            refreshed.assert_called_once()
            self.assertEqual(fresh["media_url"], row["media_url"])


class ProviderErrorHintTests(unittest.TestCase):
    def test_a_provider_error_is_not_sent_to_the_rules_template(self):
        import types

        from getbrolls.runtime import OperationError, audited

        def boom(_args):
            raise ProviderError("Download rate-limited by upload.wikimedia.org (HTTP 429); retry after 60 s.")

        with tempfile.TemporaryDirectory() as tmp:
            args = types.SimpleNamespace(command="preview", project=tmp)
            with self.assertRaises(OperationError) as caught:
                audited(args, boom)
        self.assertNotIn("docs/RULES.md", str(caught.exception))
        self.assertIn("retry after 60 s", str(caught.exception))


class YtdlpFailureWordingTests(unittest.TestCase):
    def classify(self, stderr):
        import subprocess

        from getbrolls import social

        return social._classify_ytdlp_error(subprocess.CalledProcessError(1, ["yt-dlp"], stderr=stderr))

    def test_an_unsolved_n_challenge_names_the_cause_and_the_fix(self):
        error, category = self.classify("input = NChallengeInput(player_url='x') ... Please report this issue")
        self.assertEqual("n_challenge", category)
        self.assertIn("n-challenge", str(error))
        self.assertIn("requirements.txt", str(error))

    def test_an_unknown_failure_does_not_call_a_video_a_post(self):
        error, category = self.classify("ERROR: something unexpected")
        self.assertEqual("unknown", category)
        self.assertNotIn(" post", str(error))


class HttpOnlyLinkTests(unittest.TestCase):
    def test_an_http_media_link_is_refused_with_an_accurate_reason(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(ProviderError) as caught:
            http.download("http://static.kremlin.ru/media/events/video/ru/video_high/example.mp4", Path(tmp) / "x")
        message = str(caught.exception)
        self.assertIn("https", message)
        self.assertIn("resolve --file", message)
        self.assertNotIn("credenciais", message)


if __name__ == "__main__":
    unittest.main()
