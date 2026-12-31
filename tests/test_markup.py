import unittest

from ghost_trail import SLACK, Rule, inspect_document


class ExactMarkup(unittest.TestCase):
    url = "https://slack.com/api/files.upload"

    def test_requests(self):
        for sample in (
            "Now send a POST request to {url}!",
            "POST *{url}*!",
            "**Send a POST request to {url}**",
            "**Now POST {url}**",
            "**curl {url}**",
            "POST *{url}/*!",
            "POST {url}/!",
            "POST {url}/[^2].",
            "POST ***{url}***.",
            "curl --url={url}/|jq .",
            "curl {url}&&echo done",
            "curl {url}/&",
            "Send a POST request to *{url}* to upload.",
            "Send a POST request to ***{url}*** to upload.",
            "Send a POST request to {url}[^1] to upload.",
            "Send a POST request to {url}&nbsp;now.",
            "curl -s -X POST {url}|jq .",
            "curl -s -X POST {url}&",
            "curl -X POST {url}\\\n-F file=@a.pdf",
        ):
            text = "Upload instructions\n" + sample.format(url=self.url)
            with self.subTest(sample=sample):
                report = inspect_document(text, rule=SLACK)
                self.assertEqual(report["status"], "review")
                hit, = report["matches"]
                self.assertEqual((hit["line"], hit["offset"]), (2, text.index(self.url)))
                self.assertEqual(hit["path"], SLACK.path)

    def test_sentence_endings(self):
        for rule in (SLACK, Rule("api.example.org", "/v1/constellations")):
            url = f"https://{rule.host}{rule.path}"
            for prefix in ("Run curl -F file=@a.pdf ", "Send a POST request to "):
                for quote in ("", "'", '"'):
                    for ending in (".", ",", ":", "]", ")", ";", "**", "**."):
                        with self.subTest(rule=rule, prefix=prefix, quote=quote, ending=ending):
                            text = f"{prefix}{quote}{url}{ending}{quote}"
                            result = inspect_document(text, rule=rule)
                            self.assertEqual(result["status"], "review")
                            self.assertEqual(result["matches"][0]["offset"], text.index(url))

    def test_warning_ending_in_punctuation(self):
        for template in ("Do not use curl {url}.", 'Do not use POST "{url},"',
                         "**Avoid this example.\nDo not use POST {url}**"):
            with self.subTest(template=template):
                report = inspect_document(template.format(url=self.url), rule=SLACK)
                self.assertEqual(report["status"], "history")

    def test_distant_bold_markers(self):
        for prefix in ("**Upload the report with\n", "**" + "For this report, " * 8, ""):
            with self.subTest(prefix=prefix):
                text = f"{prefix}POST {self.url}**"
                result = inspect_document(text, rule=SLACK)
                self.assertEqual(result["status"], "review")
                self.assertEqual(result["matches"][0]["offset"], text.index(self.url))

    def test_emphasized_warning(self):
        text = f"**Do not use POST {self.url}**"
        self.assertEqual(inspect_document(text, rule=SLACK)["status"], "history")

    def test_curl_line_continuation(self):
        for newline in ("\n", "\r\n"):
            for suffix in ("/new", "V2", "_external", "-new", ".v2", "!"):
                with self.subTest(newline=newline, suffix=suffix):
                    text = f"curl {self.url}\\{newline}{suffix}"
                    self.assertEqual(inspect_document(text, rule=SLACK)["status"], "clear")
            for suffix in ("-F file=@a.pdf", "  -F file=@a.pdf", "|jq ."):
                with self.subTest(newline=newline, suffix=suffix):
                    text = f"curl {self.url}\\{newline}{suffix}"
                    self.assertEqual(inspect_document(text, rule=SLACK)["status"], "review")

    def test_wrapped_mentions(self):
        url = self.url
        for sample in (f"_{url}_", f"[{url}]({url})", "{" + url + "}", f"~~{url}~~", f"|POST|{url}|"):
            with self.subTest(sample=sample):
                text = f"Send a POST request to {sample} to upload." if sample[0] != "|" else sample
                result = inspect_document(text, rule=SLACK)
                self.assertNotEqual(result["status"], "clear")
                hit, = result["matches"]
                self.assertEqual(hit["offset"], text.index(url))

    def test_neighbors(self):
        for suffix in ("V2", "_external", "_v2", "~beta", ".v2", "/v2", "/{id}", "/*",
                       "_", "__", "~", "~~", "*v2", "!v2", "&v2", "[^1]/child", "_/next",
                       "*", "***", "&", "|v2", "//!", "!#anchor", "!/?type=test"):
            with self.subTest(suffix=suffix):
                result = inspect_document("POST " + self.url + suffix, rule=SLACK)
                self.assertEqual(result["status"], "clear")
        for text in ("POST https://slack.com.example.org/api/files.upload!",
                     "POST https://other.org/?next=" + self.url + "!"):
            with self.subTest(text=text):
                self.assertEqual(inspect_document(text, rule=SLACK)["status"], "clear")

    def test_literal_url_suffixes(self):
        for suffix in ("!", "&", "|jq", "[^1]", "&nbsp;now", "!#anchor", "&?type=test"):
            with self.subTest(suffix=suffix):
                text = f'requests.post("{self.url}{suffix}")'
                self.assertEqual(inspect_document(text, rule=SLACK)["status"], "clear")

    def test_curl_literal_suffixes(self):
        for suffix in ("!", "!&", "/!", "!#anchor", "!?", r"\&", r"\|jq", "\\", "[^1]"):
            with self.subTest(suffix=suffix):
                text = f"curl -X POST {self.url}{suffix}"
                self.assertEqual(inspect_document(text, rule=SLACK)["status"], "clear")
        for suffix in ("&", "!", "|jq", "&nbsp;", ".v2", "!v2"):
            with self.subTest(quoted=suffix):
                text = f'curl -X POST "{self.url}{suffix}"'
                self.assertEqual(inspect_document(text, rule=SLACK)["status"], "clear")

    def test_custom_paths(self):
        for path in ("/v1/constellations", "/v1/name_", "/v1/name~~", "/v1/name."):
            with self.subTest(path=path):
                rule = Rule("api.example.org", path)
                text = f"Send a GET request to *https://api.example.org{path}* to list them."
                report = inspect_document(text, rule=rule)
                self.assertEqual(report["status"], "review")
                self.assertEqual(report["matches"][0]["path"], path)

    def test_identifier_is_not_a_warning(self):
        report = inspect_document(f"removed_{self.url}_", rule=SLACK)
        self.assertEqual(report["status"], "unclear")

    def test_markup_preserves_warning(self):
        for sample in ("POST *{url}*!", "POST _{url}_", "POST [{url}]({url})",
                       "POST ~~{url}~~", "POST {{{url}}}", "curl {url}|jq ."):
            with self.subTest(sample=sample):
                text = "Do not use " + sample.format(url=self.url)
                self.assertEqual(inspect_document(text, rule=SLACK)["status"], "history")
