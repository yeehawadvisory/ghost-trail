import json
import unittest

from ghost_trail import SLACK, Rule, inspect_document
from ghost_trail.discovery import review_results


class ResolvedRequests(unittest.TestCase):
    def test_helper_and_fenced_typescript(self):
        examples = [
            ("python", 'BASE = "https://api.exa.ai"\ndef send(path):\n    return requests.post(BASE + path)\n',
             'send("/research/v1")', '"/research'),
            ('ts title="tasks.ts"', 'const host: string = "https://api.exa.ai";\n',
             'await fetch(`${host}/research/v1/${id}`);', '`${host}'),
        ]
        for lang, setup, call, target in examples:
            with self.subTest(lang=lang):
                doc = "Guía\n\n```" + lang + "\n" + setup + call + "\n```\n"
                for context in (False, True):
                    hit, = inspect_document(doc, provider_context=context)["matches"]
                    self.assertEqual(hit["decision"], "review")
                    self.assertEqual(hit["cue"], "resolved request target")
                    self.assertEqual(hit["offset"], doc.index(target))
                    self.assertEqual(hit["line"], doc[:doc.index(target)].count("\n") + 1)
                item = {"url": "https://example.org/tutorial", "text": doc}
                result = review_results({"results": [item]}, "exa")
                self.assertEqual(result["results"][0]["status"], "review")

    def test_visible_targets_are_not_counted_twice(self):
        for text in ('requests.get(f"https://api.exa.ai/research/v1/{task}")',
                     'fetch(`https://api.exa.ai/research/v1/${id}`);'):
            hit, = inspect_document(text)["matches"]
            self.assertEqual(hit["cue"], "HTTP call")
            self.assertEqual(hit["offset"], text.index("https:"))

    def test_scope_and_exact_authority(self):
        setup = 'BASE = "https://api.exa.ai"\n'
        call = 'requests.post(BASE + "/research/v1")'
        for text in (
            "```python\n" + setup + "```\n```python\n" + call + "\n```",
            "```text\n" + setup + call + "\n```",
            setup + 'requests.post(BASE + "/search", data="/research/v1")',
            setup + 'requests.post(BASE + "/research/../agent/runs")',
        ):
            with self.subTest(text=text):
                self.assertEqual(inspect_document(text)["status"], "clear")
        for ending in ("@example.org", ".example.org", ":8080", "?next=", "#"):
            self.assertEqual(inspect_document(setup.replace(".ai", ".ai" + ending) + call)["status"], "clear")
        self.assertEqual(inspect_document(setup.replace(".ai", ".ai:443") + call)["status"], "review")

    def test_comments_arguments_and_redaction(self):
        for setup, call, marker in (
            ('host = "https://api.exa.ai"\n',
             'requests.post(host + "/research/v1/private?token=hidden", data="HTTP 410")', '#'),
            ('const host = "https://api.exa.ai";\n',
             'fetch(host + "/research/v1/private?token=hidden", {body: "HTTP 410"});', '//'),
        ):
            with self.subTest(call=call):
                for note in ("", "Deprecated: token authentication", "Remove old keys"):
                    result = inspect_document(setup + marker + " " + note + "\n" + call)
                    self.assertEqual(result["status"], "review")
                    self.assertNotIn("hidden", json.dumps(result))
                    self.assertNotIn("private", json.dumps(result))
                for snippet in (marker + " Do not use this endpoint.\n" + call,
                                call + " " + marker + " Deprecated"):
                    self.assertEqual(inspect_document(setup + snippet)["status"], "history")

    def test_migration_and_mocked_clients(self):
        for setup, call, marker, mock in (
            ('host = "https://api.exa.ai"\n', 'requests.post(host + "/research/v1")',
             '#', 'with patch("requests.post"):\n    '),
            ('const host = "https://api.exa.ai";\n', 'fetch(host + "/research/v1");',
             '//', 'globalThis.fetch = vi.fn();\n'),
        ):
            note = marker + " Deprecated, use /agent/runs instead\n"
            self.assertEqual(inspect_document(setup + note + call)["status"], "history")
            self.assertEqual(inspect_document(setup + mock + call)["status"], "clear")

    def test_invalid_source_keeps_literal_scan_available(self):
        text = '"api.exa.ai"\n :\n\x00 requests'
        self.assertEqual(inspect_document(text)["status"], "clear")
        example = text + "\nPOST https://api.exa.ai/research/v1"
        self.assertEqual(inspect_document(example)["status"], "review")

    def test_authentication_notes_do_not_hide_requests(self):
        for note in ("Deprecated: use an API key instead of a token",
                     "Deprecated, use API keys not tokens",
                     "Retired; switch to bearer keys for auth",
                     "deprecated: use v2 keys"):
            for setup, call in (
                ("from exa_py import Exa\nexa = Exa(key)\n", "exa.research.create(q)"),
                ('host = "https://api.exa.ai"\n', 'requests.post(host + "/research/v1")'),
            ):
                with self.subTest(note=note, call=call):
                    self.assertEqual(inspect_document(setup + "# " + note + "\n" + call)["status"], "review")
                    if call.startswith("requests."):
                        self.assertEqual(inspect_document(setup + call + "  # " + note)["status"], "review")

    def test_context_reports_one_notice_per_target(self):
        call = 'host = "https://api.exa.ai"\nrequests.post(host + "/research/v1")'
        for note in ("deprecated in v2", "no longer works"):
            hit, = inspect_document(call + "  # " + note, provider_context=True)["matches"]
            self.assertEqual(hit["decision"], "history")

    def test_other_rules_and_document_order(self):
        for rule in (SLACK, Rule("api.example.org", "/v2/upload")):
            setup = f'const base = "https://{rule.host}";\n'
            call = f'fetch(base + "{rule.path}")'
            snippet = setup + call + f'\nPOST https://{rule.host}{rule.path}'
            first, second = inspect_document(snippet, rule=rule)["matches"]
            self.assertEqual([first["line"], second["line"]], [2, 3])
            self.assertEqual(first["decision"], "review")
            self.assertEqual(inspect_document(snippet)["status"], "clear")
