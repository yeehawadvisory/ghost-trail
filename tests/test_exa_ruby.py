import unittest

from ghost_trail import SLACK, inspect_document


class ExaRuby(unittest.TestCase):
    def test_client_and_inline_calls(self):
        setup = "require 'exa'\nservice = Exa::Client.new(api_key: key)\n"
        for method in ("create", "list", "get", "cancel"):
            with self.subTest(method=method):
                call = f"service.research.{method}(payload)"
                hit, = inspect_document(setup + call)["matches"]
                self.assertEqual((hit["decision"], hit["cue"]), ("review", "research." + method))
                self.assertEqual((hit["line"], hit["offset"]), (3, len(setup)))
                self.assertEqual(inspect_document(setup + "Do not use " + call)["status"], "history")
                self.assertEqual(inspect_document(setup + call, rule=SLACK)["status"], "clear")
        inline = 'require "exa"\nExa::Client.new(api_key: key).research.create(payload)'
        self.assertEqual(inspect_document(inline)["status"], "review")

    def test_client_scope_across_snippets(self):
        setup = "```ruby\nrequire 'exa'\nservice = Exa::Client.new()\njobs = service.research\n```\n"
        for call in ("service.research.get(id)", "jobs.create(query)", "Exa::Client.new().research.create(query)"):
            with self.subTest(call=call):
                self.assertEqual(inspect_document(setup + "```ruby\n" + call)["status"], "review")
                self.assertEqual(inspect_document(setup + "```python\n" + call)["status"], "clear")

    def test_factory_may_follow_use(self):
        call = "require 'exa'\nservice.research.get(id)\n"
        for body in ("  Exa::Client.new(api_key: key)", "  @service ||= Exa::Client.new(api_key: key)",
                     "  @service ||= begin\n    key = fetch_key\n    Exa::Client.new(api_key: key)\n  end"):
            with self.subTest(body=body):
                text = call + "def service\n" + body + "\nend"
                self.assertEqual(inspect_document(text)["status"], "review")
                self.assertEqual(inspect_document(text.replace("def service", "def unrelated"))["status"], "clear")

    def test_module_with_earlier_search_call(self):
        setup = "require 'exa'\nmodule Exa\n  client.search.find_similar(params)\n"
        call = "client.research.create(payload)"
        self.assertEqual(inspect_document(setup + call)["status"], "review")
        for snippet in (setup.replace("module Exa", "module Other") + call,
                        setup.replace("client.search", "other.search") + call,
                        setup + "client = Other.new()\n" + call,
                        setup + call + "\ndef client\n  Other.new()\nend",
                        "require 'exa'\n" + call + "\n" + setup):
            with self.subTest(snippet=snippet):
                self.assertEqual(inspect_document(snippet)["status"], "clear")

    def test_requires_exact_binding(self):
        setup = "require 'exa'\nservice = Exa::Client.new(api_key: key)\n"
        call = "service.research.create(payload)"
        for text in (setup.replace("'exa'", "'exa_tools'") + call,
                     setup.replace("Exa::", "Other::") + call,
                     setup.replace("new(api_key: key)", "new().other()") + call,
                     setup + "service = Other.new()\n" + call,
                     setup + "other." + call,
                     setup + "service.research.create_v2(payload)",
                     setup + "service.get(id)",
                     "from exa_py import Exa\nservice = Exa()\nservice.research.cancel(id)",
                     'import Exa from "exa-js"\nconst service = new Exa(key)\nservice.research.list()'):
            with self.subTest(text=text):
                self.assertEqual(inspect_document(text)["status"], "clear")
