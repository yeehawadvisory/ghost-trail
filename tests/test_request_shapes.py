import unittest

from ghost_trail import SLACK, inspect_document


URL = "https://slack.com/api/files.upload"


class HttpRequestShapes(unittest.TestCase):
    def test_client_targets(self):
        for call in (f'curl_setopt($handle, CURLOPT_URL, "{URL}");',
                     f"curl_setopt(\n    $h, CURLOPT_URL, '{URL}'\n);",
                     f'restTemplate.postForEntity("{URL}", body, Result.class);',
                     f'restTemplate.postForObject("{URL}", body, String.class);'):
            with self.subTest(call=call):
                result = inspect_document(call, rule=SLACK)
                self.assertEqual(result["status"], "review")
                self.assertEqual(result["matches"][0]["offset"], call.index(URL))
                self.assertEqual(inspect_document("// Deprecated\n" + call, rule=SLACK)["status"], "history")
                self.assertEqual(inspect_document("Never use " + call, rule=SLACK)["status"], "history")

    def test_paired_method_and_url(self):
        for request in (f"  url: {URL}\n  method: POST",
                        f"  method: GET\n  url: {URL}",
                        f'  method: :post,\n  url: "{URL}",',
                        f'  "url": "{URL}",\n  "method": "POST",',
                        f"axios({{ method: 'post', url: '{URL}' }})",
                        f'axios({{url: "{URL}", method: "POST", data: file}})'):
            with self.subTest(request=request):
                result = inspect_document(request, rule=SLACK)
                self.assertEqual(result["status"], "review")
                self.assertEqual(result["matches"][0]["offset"], request.index(URL))
                self.assertEqual(inspect_document("# Deprecated\n" + request, rule=SLACK)["status"], "history")

    def test_non_targets_and_unrelated_fields(self):
        for sample in (f'curl_setopt($h, CURLOPT_REFERER, "{URL}");',
                       f'curl_setopt($h, CURLOPT_POSTFIELDS, "{URL}");',
                       f'mock.curl_setopt($h, CURLOPT_URL, "{URL}");',
                       f'restTemplate.postForEntity("https://example.org", "{URL}", Result.class)',
                       f'mock.restTemplate.postForEntity("{URL}", body, Result.class)',
                       f"url: {URL}",
                       f"method: POST\n  url: {URL}",
                       f"method: POST\n\nurl: {URL}",
                       f"method: POST\ncallback_url: {URL}",
                       f"url: {URL}\n  method: POST",
                       f"url: {URL}\nmethod: POSTPONE",
                       f"axios({{url: '{URL}', params: {{method: 'POST'}}}})",
                       f"axios({{method: 'POST', referer: '{URL}'}})"):
            with self.subTest(sample=sample):
                self.assertEqual(inspect_document(sample, rule=SLACK)["status"], "unclear")

    def test_relative_path_with_explicit_provider(self):
        for text in ("Exa Research API (POST /research/v1)", "API de Exa: GET /research/v1/jobs"):
            self.assertEqual(inspect_document(text)["status"], "review")
        for text in ("POST /research/v1", "Other API: GET /research/v1",
                     "Exa API: POST https://example.org/research/v1"):
            self.assertEqual(inspect_document(text)["status"], "clear")
        self.assertEqual(inspect_document("Never use Exa API: POST /research/v1")["status"], "history")
        row = "| Start | POST | /research/v1 |"
        self.assertEqual(inspect_document(row)["status"], "clear")
        self.assertEqual(inspect_document(row, provider_context=True)["status"], "review")
