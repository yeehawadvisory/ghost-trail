import unittest

from ghost_trail import SLACK, inspect_document


class DeprecationScope(unittest.TestCase):
    def test_unrelated_subjects(self):
        url = "https://slack.com/api/files.upload"
        for text in (f"Replace your deprecated token, then POST {url}",
                     f"After the retired employee is offboarded, POST {url}",
                     f"Replace the deprecated API key before you POST {url}",
                     f"POST {url} with the retired employee's ID",
                     f"# Replace your deprecated token\nrequests.post('{url}')"):
            with self.subTest(text=text):
                self.assertEqual(inspect_document(text, rule=SLACK)["status"], "review")

    def test_request_data(self):
        url = "https://slack.com/api/files.upload"
        for text in (f'requests.post("{url}", data={{"comment": "retired"}})',
                     f'axios.post("{url}", {{message: "Deprecated: old format"}})',
                     f'requests.post("{url}", data={{"status": "API is deprecated."}})',
                     f'requests.post("{url}", json={{"memo": "(2012) retired."}})',
                     f'curl {url} -d "API is deprecated."',
                     f'curl {url} -d "status=retired"'):
            with self.subTest(text=text):
                self.assertEqual(inspect_document(text, rule=SLACK)["status"], "review")

    def test_explicit_retirement_notices(self):
        url = "https://slack.com/api/files.upload"
        for text in (f"POST {url} is deprecated.",
                     f"Deprecated: POST {url}",
                     f'requests.post("{url}")  # deprecated',
                     f'requests.post("{url}", data=payload)  # deprecated',
                     f'fetch("{url}", options) // retired',
                     f'requests.post("{url}")  # deprecated (use replacement)',
                     f"POST {url} was retired in 2025.",
                     f"Warning: this endpoint is deprecated — `requests.post(\"{url}\")`",
                     f"# Retired endpoint\nrequests.post('{url}')"):
            with self.subTest(text=text):
                self.assertEqual(inspect_document(text, rule=SLACK)["status"], "history")

    def test_replacement_guidance(self):
        text = "Use files.getUploadURLExternal instead of the deprecated files.upload."
        self.assertEqual(inspect_document(text, rule=SLACK)["status"], "clear")

    def test_notice_punctuation(self):
        url = "https://slack.com/api/files.upload"
        for text in (f"POST {url} is deprecated, use files.getUploadURLExternal instead.",
                     f"| POST {url} | Deprecated |",
                     f'requests.post("{url}")  # deprecated, use files_upload_v2',
                     f"POST {url} is deprecated; use the new upload method.",
                     f"POST {url} is deprecated and will be disabled.",
                     f"POST {url} was retired on November 12.",
                     f"POST {url} was retired in June.",
                     f"POST {url} is now deprecated (see migration guide)."):
            with self.subTest(text=text):
                self.assertEqual(inspect_document(text, rule=SLACK)["status"], "history")

    def test_named_api_notice(self):
        for text in ("The retired Example Lookup API (`/research/v1`, returns 410) is disabled.",
                     "Use the current API instead of the deprecated research endpoint (`/research/v1`)."):
            with self.subTest(text=text):
                self.assertEqual(inspect_document(text, provider_context=True)["status"], "history")
        for text in ("Replace your deprecated token, then POST https://api.exa.ai/research/v1",
                     "Update the deprecated API key and POST https://api.exa.ai/research/v1",
                     "POST https://api.exa.ai/research/v1 with the retired employee's name."):
            with self.subTest(text=text):
                self.assertEqual(inspect_document(text, provider_context=True)["status"], "review")
