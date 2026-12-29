import unittest

from ghost_trail import Rule, SLACK, inspect_document


URL = "https://slack.com/api/files.upload"


class WarningPhrases(unittest.TestCase):
    def test_retirement_predicates(self):
        for text in (f"POST {URL} is being retired.",
                     f"POST {URL} will be retired in November.",
                     f"POST {URL} is officially deprecated.",
                     f"POST {URL} is a deprecated endpoint.",
                     f"POST {URL} quedó obsoleto.",
                     f"POST {URL} ya fue retirado.",
                     f"POST {URL} se encuentra en desuso.",
                     f"POST {URL} es obsoleto.",
                     f"POST {URL} ha quedado obsoleto.",
                     f"POST {URL} se ha retirado.",
                     f"POST {URL} fue retirado el día 10.",
                     f"El método está obsoleto y se sustituye por otro — POST {URL}",
                     f"Slack deprecated POST {URL}",
                     f"Slack has retired POST {URL}",
                     f"We deprecated POST {URL}",
                     f"Legacy (deprecated): POST {URL}",
                     f"Don't use the deprecated POST {URL}",
                     f"The old, deprecated call was POST {URL}",
                     f"Note: this endpoint is deprecated: POST {URL}"):
            with self.subTest(text=text):
                self.assertEqual(inspect_document(text, rule=SLACK)["status"], "history")

    def test_warning_comments(self):
        for text in (f'requests.post("{URL}")  # TODO: deprecated',
                     f'requests.post("{URL}", files=f)  # TODO: deprecated',
                     f'// NOTE: deprecated\nrequests.post("{URL}")'):
            with self.subTest(text=text):
                result = inspect_document(text, rule=SLACK)
                self.assertEqual(result["status"], "history")
                self.assertEqual(result["matches"][0]["cue"], "deprecated")

    def test_warning_scope(self):
        for text in (f"Slack deprecated the old token, then POST {URL}",
                     f"Use deprecated POST {URL}",
                     f"We retired the old service. POST {URL}",
                     f"POST {URL} with a deprecated token",
                     f"Note: this API key is deprecated, then POST {URL}",
                     f"Note: deprecated GET /old, now POST {URL}",
                     f"Note: deprecated: https://example.org/old, now POST {URL}",
                     f'// NOTE: deprecated: /v1/old; new call below\nrequests.post("{URL}")',
                     f'// TODO: deprecated-token support\nrequests.post("{URL}")',
                     f"Legacy (deprecated): GET /old, use POST {URL}",
                     f'// NOTE: deprecated GET /old\nrequests.post("{URL}")',
                     f'// NOTE: deprecated token\nrequests.post("{URL}")',
                     f'requests.post("{URL}", data={{"message": "NOTE: retired"}})',
                     f'requests.post("{URL}")  # TODO: deprecated user ID',
                     f"Reemplaza tu token obsoleto y luego POST {URL}",
                     f"POST {URL} con el token deprecado.",
                     f'fetch("{URL}", {{status: "retirado"}})'):
            with self.subTest(text=text):
                self.assertEqual(inspect_document(text, rule=SLACK)["status"], "review")

    def test_provider_matches_the_request(self):
        rule = Rule("api.example.org", "/files")
        notice = "Example deprecated POST https://api.example.org/files"
        self.assertEqual(inspect_document(notice, rule=rule)["status"], "history")
        self.assertEqual(inspect_document(notice.replace("Example", "Use"), rule=rule)["status"], "review")

    def test_deprecation_words_modify_other_nouns(self):
        call = f'requests.post("{URL}", files=f)'
        for phrase in ("Legacy (deprecated) tokens still work here",
                       "NOTE: deprecated and expired tokens are rejected",
                       "TODO: retired, inactive and temporary users",
                       "Warning: deprecated and unsupported flags",
                       "The old, deprecated, insecure tokens must be rotated"):
            for text in (f"{phrase}: POST {URL}", f"# {phrase}\n{call}", f"{call}  # {phrase}"):
                with self.subTest(text=text):
                    self.assertEqual(inspect_document(text, rule=SLACK)["status"], "review")

    def test_token_warning_before_a_request(self):
        for call in (f'requests.post("{URL}")', "requests.post(endpoint)"):
            text = f'endpoint = "{URL}"\n# The old token is no longer valid\n{call}'
            self.assertEqual(inspect_document(text, rule=SLACK)["status"], "review")
