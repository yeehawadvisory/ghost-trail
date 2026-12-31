import io
import json
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from ghost_trail.__main__ import main
from ghost_trail.discovery import SEARCH, discover, review_results


def run_cli(*args):
    out = io.StringIO()
    with patch.object(sys, "argv", ["ghost_trail", *args]), redirect_stdout(out):
        with patch("ghost_trail.discovery.build_opener", side_effect=AssertionError):
            status = main()
    return status, out.getvalue()


class CLI(unittest.TestCase):
    def test_demo_matches_readme(self):
        code, demo = run_cli("demo")
        readme = Path(__file__).resolve().parents[1] / "README.md"
        self.assertEqual(code, 0)
        self.assertIn(demo, readme.read_text(encoding="utf8"))
        self.assertIn("files.upload", run_cli("demo", "--provider", "slack")[1])

    def test_local_check(self):
        with TemporaryDirectory() as directory:
            file = Path(directory) / "guide.md"
            file.write_text("POST https://api.example.org/v1/shipments")
            rule = Path(directory) / "rule.json"
            payload = '{"host":"api.example.org","path":"/v1/shipments"}'
            for encoding in ("utf-8", "utf-8-sig"):
                with self.subTest(encoding=encoding):
                    rule.write_text(payload, encoding=encoding)
                    code, report = run_cli("check", "--rule", str(rule), str(file))
                    self.assertEqual(code, 0)
                    self.assertEqual(json.loads(report)["status"], "review")

    def test_deeply_nested_rule_returns_one_error_line(self):
        with TemporaryDirectory() as directory:
            rule = Path(directory) / "rule.json"
            file = Path(directory) / "guide.md"
            file.write_text("example", encoding="utf-8")
            for payload in ("[" * 4000, "[" * 1950 + "]" * 1950):
                with self.subTest(length=len(payload)), redirect_stderr(io.StringIO()) as errors:
                    rule.write_text(payload, encoding="utf-8")
                    code, report = run_cli("check", "--rule", str(rule), str(file))
                    self.assertEqual(code, 1)
                    self.assertEqual(report, "")
                    lines = errors.getvalue().splitlines()
                    self.assertEqual(len(lines), 1)
                    self.assertTrue(lines[0].startswith("Could not complete check."))

    def test_no_request_by_default(self):
        code, preview = run_cli("discover", "--provider", "slack", "--language", "es")
        self.assertEqual(code, 0)
        self.assertIn("Slack", json.loads(preview)["query"])

    def test_live_requires_full_flag(self):
        with patch("ghost_trail.__main__.discover", return_value={}) as send, redirect_stderr(io.StringIO()):
            for flag in ("--li", "--liv"):
                with self.subTest(flag=flag), self.assertRaises(SystemExit) as error:
                    run_cli("discover", flag)
                self.assertEqual(error.exception.code, 2)
            send.assert_not_called()
            self.assertEqual(run_cli("discover", "--live")[0], 0)
            send.assert_called_once_with("exa", "en", "lite")

    def test_no_key(self):
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(ValueError):
            discover("exa", "en", "lite")

    def test_one_request(self):
        results = [
            {"url": "https://example.org/a?x=1", "text": "POST https://api.exa.ai/research/v1"},
            {"url": "https://example.org/b", "text": "Do not use POST https://api.exa.ai/research/v1"},
            {"url": "https://example.org/c", "text": "POST https://api.exa.ai/agent/runs"},
        ]
        fake = Mock()
        data = {"results": results, "costDollars": {"total": 0.0}}
        fake.open.return_value = io.BytesIO(json.dumps(data).encode())
        with patch.dict(os.environ, {"EXA_API_KEY": "unit-test-only"}):
            report = discover("exa", "en", "lite", opener=fake)
        fake.open.assert_called_once()
        request = fake.open.call_args.args[0]
        self.assertEqual(request.full_url, SEARCH)
        self.assertEqual(json.loads(request.data)["numResults"], 5)
        self.assertEqual(report["reported_usd"], 0.0)
        self.assertEqual([r["status"] for r in report["results"]], ["review", "history", "clear"])
        self.assertEqual(report["results"][0]["url"], "https://example.org/a")
        self.assertNotIn("unit-test-only", json.dumps(report))

    def test_missing_content_and_invalid_links(self):
        items = [{"url": x, "text": "sample"} for x in
                 ["file:///tmp/file", "https://user@example.org/x", ""]] + [{"url": "https://example.org"}]
        report = review_results({"results": items}, "slack")
        self.assertEqual([r["rank"] for r in report["results"]], [1, 2, 3, 4])
        self.assertTrue(all(r["status"] == "unavailable" for r in report["results"]))
        self.assertIsNone(report["reported_usd"])

    def test_search_checks_exa_client_identity(self):
        basic = "from exa_py import Exa\nclient = Exa()\n"
        async_setup = "from exa_py import AsyncExa\nclient = AsyncExa()\n"
        call = "client.research.create()"
        examples = [basic + call, async_setup + "await " + call, basic + "Do not use " + call,
                    "from other import Other\nclient = Other()\n" + call, "POST /research/v1"]
        items = [{"url": f"https://example.org/{n}", "text": text}
                 for n, text in enumerate(examples)]
        report = review_results({"results": items}, "exa")
        self.assertEqual([r["status"] for r in report["results"]],
                         ["review", "review", "history", "clear", "clear"])

    def test_search_checks_slack_uploads(self):
        url = "https://slack.com/api/files.upload"
        samples = [f"curl --location '{url}'", f"Never use curl --location '{url}'",
                   "Use files.getUploadURLExternal instead of the deprecated files.upload."]
        items = [{"url": f"https://example.org/{n}", "text": text}
                 for n, text in enumerate(samples)]
        report = review_results({"results": items}, "slack")
        self.assertEqual([r["status"] for r in report["results"]], ["review", "history", "clear"])

    def test_bad_response(self):
        for data in [None, [], {"results": "invalid"}]:
            with self.assertRaises(ValueError):
                review_results(data, "exa")

    def test_fail_on_changes_only_the_exit_code(self):
        url = "https://slack.com/api/files.upload"
        warning = "Do not use POST " + url
        with TemporaryDirectory() as directory:
            guide = Path(directory) / "guide.md"
            args = ("check", "--provider", "slack", str(guide))
            for text, status, review, unclear in (
                ("POST " + url, "review", 3, 3),
                (url, "unclear", 0, 3),
                (warning, "history", 0, 0),
                ("POST " + url + "V2", "clear", 0, 0),
                (warning + "\n\nPOST " + url, "review", 3, 3),
            ):
                with self.subTest(text=text):
                    guide.write_text(text, encoding="utf8")
                    code, report = run_cli(*args)
                    self.assertEqual(code, 0)
                    self.assertEqual(json.loads(report)["status"], status)
                    self.assertEqual(run_cli(*args, "--fail-on", "review"), (review, report))
                    self.assertEqual(run_cli(*args, "--fail-on", "unclear"), (unclear, report))

    def test_fail_on_distinguishes_check_and_argument_errors(self):
        with TemporaryDirectory() as directory, redirect_stderr(io.StringIO()):
            missing = str(Path(directory) / "missing.md")
            self.assertEqual(run_cli("check", "--fail-on", "review", missing), (1, ""))
            with self.assertRaises(SystemExit) as error:
                run_cli("check", "--fail-on", "history", missing)
            self.assertEqual(error.exception.code, 2)
