import io
import json
import os
from pathlib import Path
import subprocess
import unittest
from unittest.mock import Mock, patch

from ghost_trail import SLACK, inspect_document
from ghost_trail.discovery import discover, request_body, review_results

PY = ('from exa_py import Exa as Search\n'
      'def start(c: Search):\n'
      '    return c.research.create_task(instructions="compare")')
TS = ('import Exa from "exa-js";\n'
      'class Reader { constructor(private c: Exa) {}\n'
      '  run() { return this.c.research.get(id); } }')
OLD = 'POST https://api.exa.ai/research/v1'
FENCE = "\x60\x60\x60"


class Clients(unittest.TestCase):
    def test_python_and_offsets(self):
        doc = "Guía\n" + FENCE + "python\n" + PY + "\n" + FENCE
        hit, = inspect_document(doc)["matches"]
        self.assertEqual((hit["decision"], hit["line"], hit["offset"]),
                         ("review", 5, doc.index("return")))
        self.assertEqual(hit["cue"], "Exa SDK client")
        self.assertEqual(inspect_document(doc, rule=SLACK)["status"], "clear")

    def test_fences_are_independent(self):
        blocks = PY.split("\n", 1)
        doc = "\n".join([FENCE + "py", blocks[0], FENCE, FENCE + "python", blocks[1], FENCE])
        self.assertEqual(inspect_document(doc)["status"], "clear")
        warned = "Do not use this example.\n" + FENCE + "python\n" + PY + "\n" + FENCE
        self.assertNotEqual(inspect_document(warned)["status"], "review")
        self.assertEqual(inspect_document(warned + "\n" + OLD)["status"], "review")

    def test_notice_above_direct_request(self):
        doc = "Do not send this request.\n" + FENCE + "sh\n" + OLD + "\n" + FENCE
        self.assertEqual(inspect_document(doc)["status"], "history")
        active = doc.replace("Do not send this request.", "Do not share your password.")
        self.assertEqual(inspect_document(active)["status"], "review")

    def test_warnings_about_secrets_do_not_hide_a_call(self):
        for note in ("Do not use this API key in production. Replace it with your own.",
                     "Do not copy this example token.",
                     "No uses esta clave de ejemplo. Pon la tuya.",
                     "This method is retired. Use the following instead."):
            sample = note + "\n" + FENCE + "sh\n" + OLD + "\n" + FENCE
            self.assertEqual(inspect_document(sample)["status"], "review", note)
        for note in ("Do not send this request. It uses the retired API.",
                     "No uses este ejemplo."):
            sample = note + "\n" + FENCE + "sh\n" + OLD + "\n" + FENCE
            self.assertEqual(inspect_document(sample)["status"], "history", note)

    def test_active_examples_after_unrelated_notice_or_prerequisite(self):
        for note in ("The /search endpoint is deprecated. Use the Research API instead:",
                     "Do not run this code without setting EXA_API_KEY first.",
                     "Do not use this request until your key is ready.",
                     "The API is retired. This example replaces it."):
            for language, code in (("bash", "curl -X " + OLD), ("python", PY),
                                   ("py", 'requests.post("https://api.exa.ai/research/v1")')):
                doc = "\n".join([note, "", FENCE + language, code, FENCE])
                self.assertEqual(inspect_document(doc)["status"], "review", doc)

    def test_wrapped_condition_and_other_subjects(self):
        for lead in ("Unless configured,\ndon't run this example.",
                     "The previous header still works.\nThis method is deprecated.",
                     "Use your own token and\nnever run this code."):
            for lang, body in (("bash", "curl -X " + OLD), ("python", PY)):
                doc = "\n".join([lead, "", FENCE + lang, body, FENCE])
                self.assertEqual(inspect_document(doc)["status"], "review", doc)
        warning = "The Research API was retired. Do not use this example:"
        for lead in (warning, "Setup\n\n" + warning, "Setup\n \nNever use this example."):
            doc = "\n".join([lead, "", FENCE + "sh", OLD, FENCE])
            self.assertEqual(inspect_document(doc)["status"], "history")

    def test_conditional_response_is_not_retirement(self):
        for message in ("returns 410 if the task expired", "returns 410 results per page",
                        "HTTP 410 was a bug, fixed", "returns 410 Gone for deleted tasks"):
            doc = "# " + OLD + "\n# " + message
            self.assertEqual(inspect_document(doc)["status"], "review", doc)
        for message in ("returns HTTP 410 Gone.", "answers **410** — Exa Research API is retired.",
                        'returns 410 — {"error":"The Exa Research API has been retired"}'):
            doc = "// " + OLD + "\n// " + message
            self.assertEqual(inspect_document(doc)["status"], "history", doc)

    def test_heading_followed_by_error_documentation(self):
        for second in ("# 410 Gone is returned for missing tasks", "# Returns HTTP 410"):
            doc = "## " + OLD + "\n" + second
            self.assertEqual(inspect_document(doc)["status"], "review")

    def test_count_in_comment_is_not_a_status(self):
        for second in ("410 requests per minute", "returns 410 bytes", "410 calls"):
            self.assertEqual(inspect_document("# " + OLD + "\n# " + second)["status"], "review")

    def test_response_comment_must_continue_a_comment(self):
        for leader in ["//", "#"]:
            doc = leader + " Example: " + OLD + "\n" + leader + " returns **410** Gone"
            self.assertEqual(inspect_document(doc)["status"], "history")
            self.assertEqual(inspect_document(doc.replace("410", "200"))["status"], "review")
        self.assertEqual(inspect_document(OLD + "\n// returns 410")["status"], "review")
        self.assertEqual(inspect_document(doc + "\n" + OLD)["status"], "review")

    def test_150k_preview_and_live(self):
        preview = request_body("exa", "en", "lite")
        self.assertEqual(preview["contents"]["text"]["maxCharacters"], 150_000)
        short = {"url": "https://example.org", "text": "# Notes\n" * 6000 + PY}
        long = {"url": "https://example.org", "text": "a" * 150_000 + "\n" + OLD}
        opener = Mock()
        data = json.dumps({"results": [short, long]}).encode()
        opener.open.return_value = io.BytesIO(data)
        with patch.dict(os.environ, {"EXA_API_KEY": "unit-test-only"}):
            report = discover("exa", "en", "lite", opener=opener)
        opener.open.assert_called_once()
        self.assertEqual(json.loads(opener.open.call_args.args[0].data), preview)
        first, second = report["results"]
        self.assertEqual((first["status"], second["status"]), ("review", "clear"))
        self.assertNotIn("at_limit", first)
        self.assertTrue(second["at_limit"])

    def test_compiler_opt_in(self):
        with patch("subprocess.run", side_effect=AssertionError):
            inspect_document(TS)
            inspect_document(TS, rule=SLACK, typescript="unused")
        with self.assertRaises(ValueError):
            discover("exa", "en", "lite", typescript="relative/typescript.js")

    def test_compiler_environment_and_timeout(self):
        with patch("ghost_trail.clients.validate_compiler", return_value=("node", "trusted")), \
             patch.dict(os.environ, {"EXA_API_KEY": "never-pass-this"}), \
             patch("subprocess.run", side_effect=subprocess.TimeoutExpired("node", 1)) as start:
            with self.assertRaisesRegex(ValueError, "JavaScript analysis failed"):
                inspect_document(TS, typescript="trusted")
        self.assertNotIn("EXA_API_KEY", start.call_args.kwargs["env"])
        self.assertNotIn(TS, str(start.call_args.args))
        self.assertGreater(start.call_args.kwargs["timeout"], 0)

    @unittest.skipUnless(os.environ.get("GHOST_TRAIL_TYPESCRIPT"), "Set GHOST_TRAIL_TYPESCRIPT")
    def test_typescript_integration(self):
        compiler = Path(os.environ["GHOST_TRAIL_TYPESCRIPT"])
        doc = "Manual\n" + FENCE + "ts\n" + TS + "\n" + FENCE
        hit, = inspect_document(doc, typescript=compiler)["matches"]
        self.assertEqual((hit["line"], hit["cue"]), (5, "Exa SDK client"))
        data = {"results": [{"url": "https://example.org", "text": doc}]}
        result = review_results(data, "exa", typescript=compiler)
        self.assertEqual(result["results"][0]["status"], "review")
