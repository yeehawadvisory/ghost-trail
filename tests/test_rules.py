import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from ghost_trail import EXA, SLACK, Rule, inspect_document
from ghost_trail.__main__ import read_rule


def status(text, rule=EXA, context=False):
    return inspect_document(text, rule=rule, provider_context=context)["status"]


class Rules(unittest.TestCase):
    def test_action(self):
        self.assertEqual(status("POST https://api.exa.ai/research/v1"), "review")
        self.assertEqual(status("A schema is sent to https://api.exa.ai/research/v1"), "review")

    def test_current(self):
        self.assertEqual(status("POST https://api.exa.ai/agent/runs"), "clear")
        self.assertEqual(status("client.files_upload_v2(file=f)", SLACK, True), "clear")

    def test_different_host(self):
        for host in ("example.org", "api.exa.ai.example.org", "api.exa.ai@other.org"):
            self.assertEqual(status("POST https://" + host + "/research/v1", context=True), "clear")

    def test_nested_url(self):
        self.assertEqual(status("GET https://example.org/?x=https://api.exa.ai/research/v1"), "clear")

    def test_exact_path(self):
        for suffix in ("2", "/other", "V2"):
            self.assertEqual(status("POST https://slack.com/api/files.upload" + suffix, SLACK), "clear")

    def test_single_trailing_slash(self):
        url = "https://slack.com/api/files.upload"
        for example in (f"POST {url}/", f"curl -F file=@a.pdf {url}/", f"POST {url}/?file=sample"):
            with self.subTest(example=example):
                self.assertEqual(status(example, SLACK), "review")
        self.assertEqual(status("POST /api/files.upload/", SLACK, True), "review")
        for suffix in ("2", "/other", "//", "/%20", "/:id"):
            for host in ("", "https://slack.com", "https://slack.com:443"):
                with self.subTest(host=host, suffix=suffix):
                    self.assertEqual(status(f"POST {host}/api/files.upload{suffix}", SLACK, True), "clear")

    def test_default_ports(self):
        for prefix in ("https://slack.com:443", "http://slack.com:80", "HTTPS://SLACK.COM:443"):
            with self.subTest(prefix=prefix):
                self.assertEqual(status(f"POST {prefix}/api/files.upload", SLACK), "review")
        self.assertEqual(status("POST https://api.exa.ai:443/research/v1"), "review")
        for prefix in ("http://slack.com:443", "https://slack.com:80", "https://slack.com:8443",
                       "//slack.com:443", "https://slack.com.example.org", "https://slack.com:443@other.org",
                       "https://other.org@slack.com:443", "https://other.org/?url=https://slack.com:443"):
            with self.subTest(prefix=prefix):
                self.assertEqual(status(f"POST {prefix}/api/files.upload", SLACK, True), "clear")

    def test_cjk_url_boundaries(self):
        url = "https://slack.com/api/files.upload"
        self.assertEqual(status(f"URLは「{url}」を選択する。", SLACK), "unclear")
        self.assertEqual(status(f"请求地址为“{url}”，方法为 POST。", SLACK), "unclear")
        for opening, closing in zip("「『《〈【“‘（", "」』》〉】”’）"):
            with self.subTest(opening=opening):
                text = f"POST {opening}{url}{closing}"
                result = inspect_document(text, rule=SLACK)
                self.assertEqual(result["status"], "review")
                self.assertEqual(result["matches"][0]["offset"], text.index(url))
                self.assertEqual(result["matches"][0]["cue"], "POST")
                self.assertEqual(status("Do not use " + text, SLACK), "history")
        for ending in ("。", "，然后", "、", "；", "：", "！", "？", "。Another API is deprecated."):
            with self.subTest(ending=ending):
                self.assertEqual(status(f"POST {url}{ending}", SLACK), "review")

    def test_private_path_data_with_port_and_punctuation(self):
        result = inspect_document("POST 《https://api.exa.ai:443/research/v1/private-id?token=secret》")
        self.assertEqual(result["status"], "review")
        self.assertEqual(result["matches"][0]["path"], "/research/*")
        self.assertNotIn("private-id", json.dumps(result))
        self.assertNotIn("secret", json.dumps(result))

    def test_warning(self):
        for example in ("Do not use POST /research/v1", "POST /research/v1 is deprecated.",
                        "Deprecated: POST /research/v1", "No utilices POST /research/v1"):
            self.assertEqual(status(example, context=True), "history")

    def test_independent_sentences(self):
        self.assertEqual(status("Another API is deprecated. POST /research/v1", context=True), "review")

    def test_warning_before_http_method(self):
        for warning in ("Never", "Do not", "No debes usar"):
            self.assertEqual(status(warning + " POST https://api.exa.ai/research/v1"), "history")

    def test_period_after_absolute_url(self):
        line = "POST https://slack.com/api/files.upload. Another endpoint is deprecated."
        self.assertEqual(status(line, SLACK), "review")

    def test_bold_markdown_request(self):
        self.assertEqual(status("**POST https://slack.com/api/files.upload**", SLACK), "review")

    def test_migration_heading(self):
        call = "curl -F file=@sample.pdf https://slack.com/api/files.upload"
        body = "Notes. " * 250 + "Deprecated API - files.upload. " + "An example. " * 20
        self.assertEqual(status(body + call, SLACK), "unclear")
        self.assertEqual(status(body.replace("files.upload", "another.call") + call, SLACK), "review")

    def test_relative_paths(self):
        self.assertEqual(status("GET /research/v0/tasks"), "clear")
        self.assertEqual(status("GET /research/v0/tasks", context=True), "review")

    def test_sdk(self):
        for call in ("client.files_upload(file=f)", 'api.api_call("files.upload", file=f)'):
            self.assertEqual(status(call, SLACK), "clear")
            self.assertEqual(status(call, SLACK, True), "review")
            self.assertEqual(status("Never use " + call, SLACK, True), "history")

    def test_context(self):
        self.assertEqual(status("Reference https://api.exa.ai/research/v1"), "unclear")

    def test_research_client(self):
        for kind, prefix in (("Exa", ""), ("AsyncExa", "await ")):
            setup = f"from exa_py import {kind}\nreader = {kind}()\n"
            call = f"job = {prefix}reader.research.create()"
            result = inspect_document(setup + call)
            self.assertEqual(result["status"], "review")
            hit, = result["matches"]
            self.assertEqual(hit["line"], 3)
            self.assertEqual(hit["offset"], len(setup) + call.index("reader"))
            self.assertEqual(hit["path"], "/research/*")
            self.assertEqual(status(setup + "Never use reader.research.create()"), "history")

    def test_research_requires_provider_evidence(self):
        call = "client.research.create()"
        self.assertEqual(status(call), "clear")
        self.assertEqual(status("await " + call, context=True), "review")
        self.assertEqual(status("Do not use " + call, context=True), "history")
        self.assertEqual(status(call, SLACK, True), "clear")
        setup = "from exa_py import Exa\nclient = Exa()\n"
        for example in ("other.research.create()", "other." + call, "client = Other()\n" + call,
                        "client.agent.runs.create()", "client.research.create_v2()",
                        "https://example.org/" + call, "client.research.create"):
            with self.subTest(example=example):
                self.assertEqual(status(setup + example), "clear")
        self.assertEqual(status("from other import Exa\nclient = Exa()\n" + call), "clear")
        self.assertEqual(status("import exa_py\nclient = exa_py.Exa()\n" + call), "review")

    def test_curl_uploads(self):
        url = "https://slack.com/api/files.upload"
        for command in ("curl --location", "curl -L", "curl --location --globoff",
                        "curl " + chr(92) + "\n  -F file=@sample.txt"):
            example = f"{command} '{url}'"
            with self.subTest(command=command):
                self.assertEqual(status(example, SLACK), "review")
                self.assertEqual(status("Never use " + example, SLACK), "history")
                self.assertEqual(status("Do not run " + example, SLACK), "history")
        for prefix in ("curl --location https://example.org; ", "Reference ", "curl --help\n",
                       "curl -L https://example.org. See ", "curl --location && echo "):
            self.assertEqual(status(prefix + url, SLACK), "unclear")
        self.assertEqual(status("curl --location " + url + "V2", SLACK), "clear")

    def test_working_instructions_are_not_history(self):
        url = "https://slack.com/api/files.upload"
        for example in ("This endpoint is used to upload files: POST " + url,
                        "curl is used to call " + url,
                        "The token can be used to work with files. POST " + url,
                        "With the token you previously created, POST " + url,
                        "POST " + url + " with the quotes removed",
                        "With the quotes removed, POST " + url,
                        "With the token you previously used, POST " + url,
                        "Con las comillas eliminadas, POST " + url):
            with self.subTest(example=example):
                self.assertEqual(status(example, SLACK), "review")

    def test_retirement_still_reads_as_history(self):
        url = "https://slack.com/api/files.upload"
        for example in ("You used to POST " + url, "POST " + url + " used to work.",
                        "Previously, POST " + url, "Previously you called " + url,
                        "POST " + url + " was previously the way to upload.",
                        "Removed: POST " + url, "Slack removed POST " + url,
                        "POST " + url + " was removed in 2025.", "POST " + url + " (removed)",
                        "This method has been removed: POST " + url,
                        "POST " + url + " has since been removed.",
                        "We previously sent files with POST " + url,
                        "The old method used to accept files at " + url):
            with self.subTest(example=example):
                self.assertEqual(status(example, SLACK), "history")

    def test_removal_labels(self):
        spotify = Rule("api.spotify.com", "/me/tracks")
        entry = ("[REMOVED] Remove Tracks for Current User (`DELETE /me/tracks`) – Removes tracks "
                 "from the user's library.\nUse `DELETE /me/library` instead")
        self.assertEqual(status(entry, spotify, True), "history")
        url = "https://slack.com/api/files.upload"
        for example in (f"| Removed | POST {url} |", f"| POST {url} | Removed |", f"POST {url} [removed]",
                        f"- Removed endpoint POST {url}", f"Removed the POST {url} endpoint",
                        f"- Removed support for POST {url}", f"**Removed** POST {url}",
                        f"(Removed) Upload a file: POST {url}", f"[ELIMINADO] Subir archivo: POST {url}",
                        f"_Removed_ POST {url}", f"**Removed:** POST {url}", f"> [REMOVED] POST {url}",
                        f"### Removed: POST {url}", f"1. (Removed) POST {url}",
                        f"Removed: curl -F file=@a.pdf {url}",
                        f"The files.upload API is being removed: POST {url}",
                        f"This endpoint will be removed: POST {url}",
                        f"POST {url} and POST https://slack.com/api/other were removed",
                        f"- `POST {url}`, `GET https://slack.com/api/other`: removed",
                        f"GET {url}, GET https://slack.com/api/a and POST https://slack.com/api/b (removed)",
                        f"| POST {url} | Eliminado |"):
            with self.subTest(example=example):
                self.assertEqual(status(example, SLACK), "history")
        for example in (f"Removed files stay in the trash. POST {url}",
                        f"Removed files can be restored with POST {url}",
                        f"After you have removed the quotes, POST {url}",
                        f"Removed the quotes? Good, now POST {url}",
                        f"Removed post-processing step, then POST {url}",
                        f"Once the API call is finished and the file is removed, POST {url}",
                        f"POST {url} and GET https://slack.com/api/other with the BOM removed",
                        "Check that every earlier upload you made has been " * 5 + f"removed the POST {url}",
                        f"POST {url}, then check that the removed file is gone"):
            with self.subTest(example=example):
                self.assertEqual(status(example, SLACK), "review")

    def test_shared_removal_marker(self):
        heading = "2.6 GET /preexecutionprocesses and GET /postexecutionprocesses (Removed)"
        for path in ("/preexecutionprocesses", "/postexecutionprocesses"):
            result = inspect_document(heading, rule=Rule("tdm.example", path), provider_context=True)
            self.assertEqual(result["status"], "history")
            self.assertEqual(result["matches"][0]["cue"], "Removed")
        notice = ("A bitbucket API that renovate uses is being removed: "
                  "`GET https://api.bitbucket.org/2.0/repositories?role=contributor&pagelen=100`.")
        self.assertEqual(status(notice, Rule("api.bitbucket.org", "/2.0/repositories")), "history")

    def test_variable_names_are_not_warnings(self):
        url = "https://slack.com/api/files.upload"
        call = f'requests.post("{url}", params=payload, files=my_file)'
        for name in ("r", "removed_files", "removed", "removed: Response", "removed_ok", "self.removed",
                     "retired", "deprecated", "let retired", "retired: dict[str, Any]", "obsoleto"):
            with self.subTest(name=name):
                self.assertEqual(status(f"{name} = {call}", SLACK), "review")
        for line in (f"const deprecated = await fetch('{url}')", f"retired=$(curl -s -F file=@a.pdf {url})",
                     f"removed, err := http.Post(\"{url}\", kind, body)"):
            with self.subTest(line=line):
                self.assertEqual(status(line, SLACK), "review")
        self.assertEqual(status(f"# Deprecated\nremoved_files = {call}", SLACK), "history")

    def test_curl_option_values_are_not_targets(self):
        url, other = "https://slack.com/api/files.upload", "https://example.org/"
        for option in ("-e", "--referer", "-x", "--proxy", "-sSe", "-d", "--data-raw", "-o out --proxy"):
            with self.subTest(option=option):
                self.assertEqual(status(f"curl {option} '{url}' {other}", SLACK), "unclear")
                self.assertEqual(status(f"curl {option} '{other}' {url}", SLACK), "review")
        for command in ("curl --url", "curl -sSL", "curl -Xdelete", "curl -d a=b -O", "curl --compressed"):
            with self.subTest(command=command):
                self.assertEqual(status(f"{command} {url}", SLACK), "review")

    def test_mocks_and_routes_are_not_requests(self):
        url = "https://slack.com/api/files.upload"
        for name in ("mock", "m"):
            block = f"with requests_mock.Mocker() as {name}:\n    {name}.get('{url}', status_code=404)"
            self.assertEqual(status(block, SLACK), "unclear")
        for call in ("requests_mock.post", "responses.post", "respx.post", "fetchMock.post", "self.mock_api.get"):
            with self.subTest(call=call):
                self.assertEqual(status(f"{call}('{url}')", SLACK), "unclear")
        for route in ("@app.post", "@api.post", "app.post", "self.app.post", "router.post", "server.post"):
            with self.subTest(route=route):
                self.assertEqual(status(f"{route}('/api/files.upload')", SLACK, True), "unclear")
        for call in ("self.session.post", "m.post", "client.post", "with requests.Session() as m:\n    m.post"):
            with self.subTest(call=call):
                self.assertEqual(status(f"{call}('{url}')", SLACK), "review")

    def test_http_client_calls(self):
        url = "https://api.exa.ai/research/v1"
        for call in (f'requests.post("{url}", json=body)', f'requests.post(\n    "{url}",\n    json=body)',
                     f'session.get(url="{url}")', f'requests.request("POST", "{url}")',
                     f'urllib.request.Request("{url}", data=body)', f"await fetch('{url}', options)",
                     f"fetch(`{url}`)", f"axios.post('{url}', body)", f'http.NewRequest("POST", "{url}", nil)'):
            with self.subTest(call=call):
                self.assertEqual(status(call), "review")
                self.assertEqual(status("Never use " + call), "history")
                self.assertEqual(status("# Deprecated\nresult = " + call), "history")
                self.assertEqual(status("// Do not use this.\n" + call), "history")
                self.assertEqual(status("# Do not use this token\n" + call), "review")
        for example in (f'url = "{url}"', f'print("{url}")', f'app.post("{url}", handler)',
                        f'requests.post(other, "{url}")'):
            with self.subTest(example=example):
                self.assertEqual(status(example), "unclear")

    def test_curl_options_in_any_order(self):
        url = "https://slack.com/api/files.upload"
        header = '-H "Authorization: Bearer xoxb; token"'
        for command in ("curl", "curl -s", "curl -d a=b", f"curl {header} -F file=@a.pdf",
                        f"curl {header} \\\n  -d '{{\"text\": \"Hi. A & B\"}}' \\\n ",
                        "curl --request PATCH --url", "curl -F title=" + "x" * 400,
                        "curl -d 'note=deprecated'"):
            with self.subTest(command=command):
                self.assertEqual(status(f"{command} '{url}'", SLACK), "review")
                self.assertEqual(status(f"Never use {command} '{url}'", SLACK), "history")
        for prefix in ("curl -L is one option, see ", "Read the curl manual at ", "curl -s; "):
            with self.subTest(prefix=prefix):
                self.assertEqual(status(prefix + url, SLACK), "unclear")

    def test_spanish_warnings(self):
        url = "https://slack.com/api/files.upload"
        for example in (f"POST {url} está obsoleto.", f"POST {url} está en desuso.",
                        f"POST {url} fue retirado.", f"POST {url} ya no funciona.",
                        f"POST {url} ya no está disponible.", f"POST {url} dejó de funcionar.",
                        f"POST {url} fue eliminado.", f"POST {url} se eliminó en 2025.", f"POST {url} fue reemplazado por otro método.",
                        f"Método deprecado: POST {url}", f"No use POST {url}", f"No utilice POST {url}",
                        f"Nunca uses POST {url}", f"No se debe usar POST {url}", f"No llame a {url}",
                        f"# No uses esto.\nrequests.post('{url}')"):
            with self.subTest(example=example):
                self.assertEqual(status(example, SLACK), "history")
        for example in (f"Para subir el PDF, envía un POST {url}", f"Otro método está obsoleto. POST {url}"):
            with self.subTest(example=example):
                self.assertEqual(status(example, SLACK), "review")

    def test_incomplete_import_and_line_numbers(self):
        url = "https://api.exa.ai/research/v1"
        text = f"from exa_py import   \nPOST {url}\n\nDo not use POST {url}"
        report = inspect_document(text)
        self.assertEqual([(m["line"], m["decision"]) for m in report["matches"]],
                         [(2, "review"), (4, "history")])

    def test_matches(self):
        text = "POST /research/v1 is retired. GET /research/v0/tasks"
        result = inspect_document(text, provider_context=True)
        self.assertEqual(result["status"], "review")
        self.assertEqual(len(result["matches"]), 2)

    def test_private_path_data(self):
        result = inspect_document("POST https://api.exa.ai/research/v1/private-id?token=secret")
        self.assertNotIn("private-id", json.dumps(result))
        self.assertNotIn("secret", json.dumps(result))

    def test_custom_rule(self):
        rule = Rule("api.example.org", "/v1/*")
        self.assertEqual(status("GET https://api.example.org/v1/orders", rule), "review")
        self.assertEqual(status("GET https://api.example.org/v10/orders", rule), "clear")

    def test_reject_malformed_rule(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "rule.json"
            for value in ("[]", '{"host":"bad@host","path":"/x"}', " " * 5000):
                path.write_text(value)
                with self.assertRaises(ValueError):
                    read_rule(path)
