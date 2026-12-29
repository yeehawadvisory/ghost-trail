import json
import unittest

from ghost_trail import SLACK, inspect_document


URL = "https://slack.com/api/files.upload"


class HttpTargets(unittest.TestCase):
    def test_url_literal_used_as_the_request_target(self):
        for example in (
            f'endpoint = "{URL}"\nrequests.post(endpoint, files=files)',
            f'endpoint = "{URL}"\nresponse = session.post(url=endpoint, data=payload)',
            f'url = "{URL}"\nwith httpx.Client() as client:\n    response = client.post(url, data=data)',
            f'const endpoint = new URL("{URL}");\nconst result = await fetch(endpoint, options);',
            f"let endpoint = '{URL}';\naxios.post(endpoint, form);",
            f'var endpoint = "{URL}";\nvar r = UrlFetchApp.fetch(endpoint, options);',
            f'url = "{URL}"\nrequests.post(url=url, data=data)',
            f'url = "{URL}"; fetch(url)',
            f'url = "{URL}"; fetch(url, {{data: "no longer works"}})',
            f'url = "{URL}"\nrequests.post(url, data={{"note": ") # deprecated, note"}})',
            f'endpoint := "{URL}"\nreq, err := http.NewRequest("POST", endpoint, body)',
            f'$endpoint = "{URL}"\nInvoke-WebRequest -Uri $endpoint -Method Post -Body $data',
        ):
            with self.subTest(example=example):
                text = "Upload\n" + example
                result = inspect_document(text, rule=SLACK)
                hit, = result["matches"]
                self.assertEqual(result["status"], "review")
                self.assertEqual((hit["line"], hit["offset"]), (2, text.index(URL)))
                self.assertEqual(hit["cue"], "URL variable")

    def test_ambiguous_or_indirect_uses(self):
        setup = f'endpoint = "{URL}"\n'
        for example in (
            setup,
            setup + 'endpoint = safe_url\nrequests.post(endpoint)',
            setup + 'endpoint += "/other"\nrequests.post(endpoint)',
            setup + 'fetch(other, endpoint)',
            setup + 'requests.post(url=other, data=endpoint)',
            f'$url = "{URL}"\n$URL = $other\nInvoke-WebRequest -Uri $url -Method Post',
            setup + 'requests.post(endpoint + "/other")',
            setup + 'requests.post(endpoint_v2)',
            setup + 'requests.post(other, data=endpoint)',
            setup + 'requests.post(other, headers={"Referer": endpoint})',
            setup + 'metadata.get(endpoint)',
            setup + 'mock.post(endpoint)',
            setup + 'with requests_mock.Mocker() as client:\n    client.post(endpoint)',
            setup + 'app.post(endpoint, handle)',
            setup + '# requests.post(endpoint)',
            setup + 'print("fetch(endpoint)")',
            setup + '```\nMore examples\n```\nfetch(endpoint)',
            f'endpoint = "{URL}" + "/other"\nrequests.post(endpoint)',
            f'$endpoint = "{URL}"\nInvoke-WebRequest -Uri $other -Body $endpoint',
        ):
            with self.subTest(example=example):
                self.assertEqual(inspect_document(example, rule=SLACK)["status"], "unclear")

    def test_warnings_at_assignment_or_request(self):
        assignment = f'endpoint = "{URL}"'
        for example in (
            f'# Deprecated\n{assignment}\nrequests.post(endpoint)',
            f'{assignment}  # retired\nrequests.post(endpoint)',
            f'{assignment}\n# Do not use this\nrequests.post(endpoint)',
            f'{assignment}\nrequests.post(endpoint)  # deprecated',
            f'{assignment}; // deprecated\nfetch(endpoint)',
            f'{assignment}\nrequests.post(endpoint)  # endpoint is removed',
        ):
            with self.subTest(example=example):
                self.assertEqual(inspect_document(example, rule=SLACK)["status"], "history")

    def test_variable_output_redacts_private_data(self):
        text = 'endpoint = "https://api.exa.ai/research/v1/private-name?token=secret"\nfetch(endpoint)'
        result = inspect_document(text)
        self.assertEqual(result["status"], "review")
        self.assertNotIn("private-name", json.dumps(result))
        self.assertNotIn("secret", json.dumps(result))

    def test_curl_form_placeholders(self):
        prefix = "curl -X POST -F token=### api token ### " + chr(92) + "\n  -F file=@### input file ### "
        for text, expected in (
            (prefix + f'"{URL}"', "review"),
            (f"curl -F rooms=<FIRST>, <SECOND> -F file=@sample {URL}", "review"),
            (f"curl -F rooms=<FIRST>, <SECOND> -H {URL} https://example.org", "unclear"),
            (f"curl -F rooms=demo <input> echo {URL}", "unclear"),
            (prefix + f'--referer "{URL}" https://example.org', "unclear"),
            (prefix + f'-d "{URL}" https://example.org', "unclear"),
            ("Never use " + prefix + URL, "history"),
            ("curl -F file=@### input file ###; echo " + URL, "unclear"),
            ("curl -F file=@### input file ### && echo " + URL, "unclear"),
        ):
            with self.subTest(text=text):
                self.assertEqual(inspect_document(text, rule=SLACK)["status"], expected)

    def test_form_submission(self):
        setup = 'const FormData = require("form-data");\nconst form = new FormData();\n'
        call = f'form.submit("{URL}", done);'
        self.assertEqual(inspect_document(setup + call, rule=SLACK)["status"], "review")
        self.assertEqual(inspect_document(setup + "// Deprecated\n" + call, rule=SLACK)["status"], "history")
        self.assertEqual(inspect_document(call, rule=SLACK)["status"], "unclear")
        self.assertEqual(inspect_document(setup + "mock." + call, rule=SLACK)["status"], "unclear")
