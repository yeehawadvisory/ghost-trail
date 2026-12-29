import unittest

from ghost_trail import SLACK, inspect_document


class SlackClients(unittest.TestCase):
    def test_python_clients_and_rpc(self):
        for setup, call in (
            ("from slack_sdk import WebClient\nwork = WebClient(token=token)",
             "work.files_upload(file=path)"),
            ("from slack_sdk.web.async_client import AsyncWebClient\nself.chat = AsyncWebClient()",
             "self.chat.files_upload(file=path)"),
            ("import slack\nchat = slack.WebClient(token=token)", "chat.files_upload(file=path)"),
            ("from slackclient import SlackClient\nteam = SlackClient(token)",
             "team.api_call(\n    'files.upload', file=data)"),
            ("from slack_sdk import (\n    WebClient,\n)\nbot: WebClient = WebClient(token=token)",
             'bot.api_call(api_method="files.upload", files=files)'),
        ):
            with self.subTest(call=call):
                text = setup + "\nresult = " + call
                hit, = inspect_document(text, rule=SLACK)["matches"]
                self.assertEqual((hit["decision"], hit["path"]), ("review", SLACK.path))
                self.assertEqual(hit["offset"], text.index(call))
                self.assertEqual(hit["line"], setup.count("\n") + 2)
                self.assertEqual(inspect_document(text)["status"], "clear")

    def test_javascript_clients(self):
        for setup, call in (
            ("import { WebClient } from '@slack/web-api';\nconst web = new WebClient(token);",
             "web.files.upload({file})"),
            ("const { WebClient } = require('@slack/client');\nlet api = new WebClient(token);",
             "api.files.upload({file})"),
            ("import { App } from '@slack/bolt';\nconst bot = new App(config);",
             "bot.client.files.upload({file})"),
        ):
            with self.subTest(setup=setup):
                text = setup + "\nawait " + call
                hit, = inspect_document(text, rule=SLACK)["matches"]
                self.assertEqual(hit["decision"], "review")
                self.assertEqual((hit["offset"], hit["cue"]), (text.index(call), "files.upload"))
                self.assertEqual(inspect_document(text.replace("upload(", "uploadV2("), rule=SLACK)["status"], "clear")

    def test_snippets_with_specific_slack_context(self):
        for snippet in ("web = WebClient(token=token)\nweb.files_upload(file=path)",
                        "app.client.files.upload({file})"):
            with self.subTest(snippet=snippet):
                heading = "Slack API" if "WebClient" in snippet else "Slack Bolt"
                self.assertEqual(inspect_document(heading + "\n" + snippet, rule=SLACK)["status"], "review")
                self.assertEqual(inspect_document(snippet, rule=SLACK)["status"], "clear")

    def test_client_and_method_identity(self):
        setup = "from slack_sdk import WebClient\nclient = WebClient(token=token)\n"
        call = "client.files_upload(file=data)"
        for text in (
            "Slack API\nfrom other import WebClient\nclient = WebClient(token=token)\n" + call,
            "from slack_sdk import WebClient\n" + call,
            "from slack_sdk_other import WebClient\nclient = WebClient()\n" + call,
            setup + "client = Mock()\n" + call,
            setup + "client = archive\n" + call,
            setup + "another." + call,
            setup + "client.files_upload_v2(file=data)",
            setup + "client.files_upload",
            setup + "client.api_call('files.uploadV2')",
            setup + "client.api_call('files.upload' + suffix)",
            setup + "https://example.org/" + call,
            "import { WebClient } from 'archive';\nconst bot = new WebClient();\nbot.files.upload({})",
            "Slack Bolt\nconst app = new Other();\napp.client.files.upload({})",
            "import { App } from '@slack/bolt';\nconst app = new App();\n"
            "app.client = mock;\napp.client.files.upload({})",
        ):
            with self.subTest(text=text):
                self.assertEqual(inspect_document(text, rule=SLACK)["status"], "clear")

    def test_retirement_warnings_and_data(self):
        setup = "from slack_sdk import WebClient\nchat = WebClient()\n"
        call = "chat.files_upload(file=path)"
        for line in ("Do not use " + call, "Never use await " + call, "# Deprecated\n" + call,
                     call + "  # deprecated", "Nunca uses " + call):
            with self.subTest(line=line):
                self.assertEqual(inspect_document(setup + line, rule=SLACK)["status"], "history")
        for line in ("obsoleto = " + call, 'chat.files_upload(title="HTTP 410", file=path)'):
            with self.subTest(line=line):
                self.assertEqual(inspect_document(setup + line, rule=SLACK)["status"], "review")
        migration = "Switch from files_upload() to files_upload_v2().\n"
        self.assertEqual(inspect_document(migration + setup + call, rule=SLACK)["status"], "unclear")

    def test_provider_context_preserves_calls_with_unknown_factories(self):
        for setup in ("from slack_sdk import WebClient as SlackWebClient\nclient = SlackWebClient()",
                      "client = get_slack_client()"):
            text = setup + "\nclient.files_upload(file=path)"
            self.assertEqual(inspect_document(text, rule=SLACK)["status"], "clear")
            self.assertEqual(inspect_document(text, rule=SLACK, provider_context=True)["status"], "review")

    def test_previous_comment_describes_a_token(self):
        text = ("from slack_sdk import WebClient\nclient = WebClient()\n"
                "# The old token is no longer valid\nclient.files_upload(file=path)")
        self.assertEqual(inspect_document(text, rule=SLACK)["status"], "review")

    def test_qualified_client_with_provider_context(self):
        for call in ("app.client.files_upload(file=path)", "self.client.files_upload(file=path)",
                     "service.client.files_upload(file=path)", "app.web.client.files_upload(file=path)",
                     'slack.web.client.api_call("files.upload", files=f)'):
            with self.subTest(call=call):
                result = inspect_document(call, rule=SLACK, provider_context=True)
                self.assertEqual(result["status"], "review")
                self.assertEqual(inspect_document(call, rule=SLACK)["status"], "clear")

    def test_slacker_client_identity(self):
        code = "from slacker import Slacker\nteam = Slacker(token)\nteam.files.upload(path)"
        self.assertEqual(inspect_document(code, rule=SLACK)["status"], "review")
        self.assertEqual(inspect_document(code.replace("from slacker", "from other"), rule=SLACK)["status"], "clear")

    def test_provider_context_with_local_imports(self):
        for module, cls, call in (
            ("myapp.slack", "SlackClient", 'client.api_call("files.upload", file=f)'),
            (".slack", "WebClient", "client.files_upload(file=f)"),
            ("project.clients", "AsyncWebClient", "await client.files_upload(file=f)"),
        ):
            with self.subTest(cls=cls):
                text = f"from {module} import {cls}\nclient = {cls}(token)\n{call}"
                self.assertEqual(inspect_document(text, rule=SLACK)["status"], "clear")
                self.assertEqual(inspect_document(text, rule=SLACK, provider_context=True)["status"], "review")
