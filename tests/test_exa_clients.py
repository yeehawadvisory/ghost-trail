import unittest

from ghost_trail import SLACK, inspect_document


class ExaClients(unittest.TestCase):
    def test_python_client_forms(self):
        cases = (
            ("from exa_py import (\n    Exa,\n)\nc = Exa()\n", "c.research.create()"),
            ("from exa_py import Exa\nc: Exa = Exa()\n", "c.research.create()"),
            ("from exa_py import Exa\nself.c = Exa()\n", "self.c.research.create()"),
            ("from exa_py import Exa\n", "Exa().research.create()"),
            ("from exa_py import Exa\n", 'Exa(api_key=os.getenv("EXA_API_KEY")).research.create()'),
            ("import exa_py\n", "exa_py.Exa(api_key=key).research.create()"),
            ("from exa_py import (Exa, AsyncExa)\nself.c: AsyncExa = AsyncExa()\n",
             "self.c.research.create_task()"),
        )
        for setup, call in cases:
            with self.subTest(setup=setup, call=call):
                result = inspect_document(setup + call)
                self.assertEqual(result["status"], "review")
                hit, = result["matches"]
                self.assertEqual(hit["line"], setup.count("\n") + 1)
                self.assertEqual(hit["offset"], len(setup))
                self.assertEqual(hit["path"], "/research/*")
                self.assertEqual(inspect_document(setup + "Never use " + call)["status"], "history")

    def test_research_methods(self):
        for setup, methods in (
            ("from exa_py import Exa\nc = Exa()\n", ("create_task", "get_task", "poll_task", "list_tasks")),
            ('import Exa, { ResearchModel } from "exa-js";\nconst c = new Exa(key);\n',
             ("create", "createTask", "getTask", "pollTask", "listTasks")),
        ):
            for method in methods:
                with self.subTest(method=method):
                    result = inspect_document(setup + f"c.research.{method}()")
                    self.assertEqual(result["status"], "review")
                    self.assertEqual(result["matches"][0]["cue"], "research." + method)

    def test_js_client(self):
        setup = "import Exa from 'exa-js';\nconst exa = new Exa(key);\n"
        call = "await exa.research.create({})"
        hit, = inspect_document(setup + call)["matches"]
        self.assertEqual(hit["decision"], "review")
        self.assertEqual(hit["offset"], len(setup + "await "))
        self.assertEqual(inspect_document(setup + "Never use exa.research.create({})")["status"], "history")

    def test_research_assignment_targets(self):
        setup = "from exa_py import Exa, AsyncExa\nself.c = AsyncExa()\n"
        for line in ("retired = Exa().research.create()",
                     "deprecated = await self.c.research.create_task()",
                     "removed: Response = Exa().research.get_task(id)"):
            with self.subTest(line=line):
                self.assertEqual(inspect_document(setup + line)["status"], "review")
        warning = "Deprecated: use Exa().research.create()"
        self.assertEqual(inspect_document(setup + warning)["status"], "history")

    def test_client_identity(self):
        setup = "from exa_py import Exa\nself.c = Exa()\n"
        for text in (
            setup + "c.research.create()",
            setup + "other.c.research.create()",
            setup + "self.c = Other()\nself.c.research.create()",
            setup + "self.c.research.create_task_v2()",
            setup + "self.c.research.list_tasks_v2()",
            "from other import Exa\nc = Exa()\nc.research.list_tasks()",
            "from other import Exa\nExa().research.create()",
            "import exa_py as other\nc = exa_py.Exa()\nc.research.create()",
            "from exa_py import Exa\nc = Exa().other()\nc.research.create()",
            "from other import Exa\nc: Exa = Exa()\nc.research.create()",
            "from exa_py import Exa\nc: Exa = Other()\nc.research.create()",
            "from exa_py import Exa\nfrom other import Exa\nc = Exa()\nc.research.create()",
            "import Exa from 'other'\nconst c = new Exa()\nc.research.createTask()",
            "import Exa from 'exa-js'\nconst c = new Exa()\nc = other\nc.research.createTask()",
            "import Exa from 'exa-js'\nawait exa.research.create({})",
        ):
            with self.subTest(text=text):
                self.assertEqual(inspect_document(text)["status"], "clear")
        self.assertEqual(inspect_document(setup + "self.c.research.create()", rule=SLACK)["status"], "clear")
