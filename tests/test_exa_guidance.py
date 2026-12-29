import unittest

from ghost_trail import SLACK, inspect_document


class ExaGuidance(unittest.TestCase):
    def test_inline_fence_preserves_the_receiver(self):
        for setup, call, context in (
            ("from exa_py import Exa\nexa = Exa(key)\n", "exa.research.create(q)", False),
            ("import Exa from 'exa-js'\nconst api = new Exa(key)\n", "api.research.createTask(q)", False),
            ("require 'exa'\nr = Exa::Client.new()\n", "r.research.get(id)", False),
            ("", "client.research.create(query)", True),
        ):
            for fence in ("```", "~~~", "    ```"):
                with self.subTest(call=call, fence=fence):
                    text = setup + fence + call + fence.strip()
                    hit, = inspect_document(text, provider_context=context)["matches"]
                    self.assertEqual((hit["decision"], hit["offset"]), ("review", text.index(call)))

    def test_method_used_in_prose(self):
        for text in ("Use `exa.research.create` to submit a question.",
                     "Call exa.research.createTask(input) to start.",
                     "Start here. Use exa.research.create.",
                     "Active Exa Research workflow (exa.research.create then poll)",
                     "# Exa Research\nNow use the SDK method: `research.create`",
                     "Usa `exa.research.create_task` para iniciar la tarea."):
            with self.subTest(text=text):
                hit, = inspect_document(text)["matches"]
                self.assertEqual(hit["decision"], "review")
                self.assertEqual(hit["path"], "/research/*")
                self.assertEqual(inspect_document(text, rule=SLACK)["status"], "clear")

    def test_relative_request_description(self):
        heading = "# Exa HTTP API\n## Requests\n"
        example = "curl requests stay on `/research/v0/tasks`."
        hit, = inspect_document(heading + example)["matches"]
        self.assertEqual((hit["line"], hit["decision"]), (3, "review"))
        self.assertEqual(hit["offset"], len(heading) + example.index("/research"))
        self.assertEqual(hit["cue"], "Exa request description")
        for text in (example, heading + "See `/research/v0/tasks`",
                     heading + "## Another service\n### Examples\n" + example,
                     heading + "curl requests go to https://example.org/research/v0/tasks",
                     heading + "HTTP requests no longer use `/research/v0/tasks`",
                     heading + "HTTP requests use `/agent/runs`"):
            with self.subTest(text=text):
                self.assertNotEqual(inspect_document(text)["status"], "review")

    def test_retired_or_unrelated_references(self):
        for text in ("Index: `exa.research.create`",
                     "Stop using `exa.research.create`.",
                     "You should not use `exa.research.create`.",
                     "The app used `exa.research.create` before migration.",
                     "Never call `exa.research.create`",
                     "The Exa API is documented here. A separate provider uses research.create today.",
                     "~~Use `exa.research.create`~~",
                     "We advised readers to use `exa.research.create`, which was retired in July.",
                     "Removed the live Exa Research integration (exa.research.create)",
                     "Use `research.create` to start your task.",
                     "Use `exa.research.create_v2` instead.",
                     "Use `exa.agent.create`",
                     "exa = Other()\nUse `exa.research.create` here.",
                     "exa = Other()\nCall exa.research.create(query)",
                     "No uses `exa.research.create` para tareas nuevas."):
            with self.subTest(text=text):
                self.assertNotEqual(inspect_document(text)["status"], "review")

    def test_queries_and_unrelated_comments_are_not_retirement_notices(self):
        for setup, comment, method in (("from exa_py import Exa\nc = Exa()", "#", "create_task"),
                                       ("import Exa from 'exa-js'\nconst c = new Exa(key)", "//", "createTask"),
                                       ("require 'exa'\nc = Exa::Client.new()", "#", "create")):
            call = f'c.research.{method}("Explain HTTP 410")'
            with self.subTest(method=method):
                for note in ("", "Deprecated: token authentication. Use an API key", "Remove old tokens"):
                    text = f"{setup}\n{comment} {note}\n{call}"
                    self.assertEqual(inspect_document(text)["status"], "review")
                self.assertEqual(inspect_document(f"{setup}\n{comment} Deprecated\n{call}")["status"], "history")
