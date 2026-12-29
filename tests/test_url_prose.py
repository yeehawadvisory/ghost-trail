import json
import unittest

from ghost_trail import SLACK, inspect_document


class URLProse(unittest.TestCase):
    def test_text_after_exact_endpoint(self):
        url = "https://slack.com/api/files.upload"
        for text, expected in (
            (f"POST {url}にファイルを送信します", "review"),
            (f"curl -F file=@a.pdf {url}でアップロードします", "review"),
            (f"POST {url}来上传文件", "review"),
            (f"POST {url}로 파일을 보냅니다", "review"),
            (f"{url}を使用します", "unclear"),
            (f"POST {url}…", "review"),
            (f"POST {url}—then wait", "review"),
            (f"Do not use POST {url}…", "history"),
        ):
            with self.subTest(text=text):
                result = inspect_document(text, rule=SLACK)
                self.assertEqual(result["status"], expected)
                hit, = result["matches"]
                self.assertEqual(hit["offset"], text.index(url))
                self.assertEqual(hit["path"], SLACK.path)

    def test_host_and_path_stay_exact(self):
        for url in (
            "https://slack.com/api/files.upload2を使用します",
            "https://slack.com.example.org/api/files.uploadを使用します",
            "https://slack.com/api/files.upload/子",
            "https://slack.com/api/files.upload資料/子",
            "https://example.org/資料?next=https://slack.com/api/files.uploadを使用します",
        ):
            for context in (False, True):
                with self.subTest(url=url, context=context):
                    result = inspect_document(f"POST {url}", rule=SLACK, provider_context=context)
                    self.assertEqual(result["status"], "clear")

    def test_wildcard_keeps_private_path_data_out_of_results(self):
        text = "手順\nPOST https://api.exa.ai/research/v1資料/private-id?token=secret"
        result = inspect_document(text)
        self.assertEqual(result["status"], "review")
        hit, = result["matches"]
        self.assertEqual((hit["line"], hit["offset"]), (2, text.index("https://")))
        self.assertEqual(hit["path"], "/research/*")
        self.assertNotIn("private-id", json.dumps(result))
        self.assertNotIn("secret", json.dumps(result))
