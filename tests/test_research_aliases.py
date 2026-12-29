import unittest

from ghost_trail import inspect_document


class ResearchAliases(unittest.TestCase):
    def test_direct_binding(self):
        for setup, call in (
            ("from exa_py import Exa\nservice = Exa()\njobs = service.research\n",
             "jobs.create_task(query)"),
            ("import Exa from 'exa-js';\nconst service = new Exa(key);\n"
             "const jobs: any = (service as any).research;\n", "jobs.create(options)"),
        ):
            with self.subTest(call=call):
                hit, = inspect_document(setup + call)["matches"]
                self.assertEqual((hit["offset"], hit["decision"]), (len(setup), "review"))
                self.assertEqual(inspect_document(setup + "Never use " + call)["status"], "history")
                replaced = setup + "jobs = other\n" + call
                self.assertEqual(inspect_document(replaced)["status"], "clear")

    def test_requires_a_known_client_and_exact_namespace(self):
        setup = "from exa_py import Exa\nc = Exa()\n"
        for expression in ("other.research", "c.research.extra", "c.research()",
                           "c.research or other", "c.research_v2", "c"):
            with self.subTest(expression=expression):
                text = setup + "jobs = " + expression + "\njobs.create()"
                self.assertEqual(inspect_document(text, provider_context=True)["status"], "clear")
