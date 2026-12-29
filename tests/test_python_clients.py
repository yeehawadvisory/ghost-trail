import ast
import textwrap
import unittest

from ghost_trail.python_clients import detect


class PythonEvidence(unittest.TestCase):
    def check(self, text, expected):
        results = detect(textwrap.dedent(text).strip())
        self.assertEqual(results, [{"line": line, "kind": kind} for line, kind in expected])

    def test_typed_argument_and_callback(self):
        self.check("""
            from exa_py import Exa as Search
            def submit(fn, question):
                return fn(question)
            def example(api: Search):
                submit(api.research.create, topic)
        """, [(5, "sdk")])

    def test_qualified_sdk_and_async_callback(self):
        self.check("""
            import exa_py as search
            import asyncio as event_loop
            def make():
                return search.AsyncExa(api_key=key)
            async def run():
                jobs = make().research
                await event_loop.to_thread(jobs.get, job_id)
        """, [(7, "sdk")])

    def test_factory_and_class(self):
        self.check("""
            from exa_py import Exa
            class Gateway:
                def __init__(self):
                    self.api = Exa(key)
                def submit(self):
                    return self.api.research.create_task(params)
        """, [(6, "sdk")])

    def test_injected_class(self):
        self.check("""
            from exa_py import Exa
            class Gateway:
                def __init__(self, api):
                    self.api = api
                def submit(self):
                    return self.api.research.create_task(params)
            Gateway(Exa(key)).submit()
        """, [(6, "sdk")])

    def test_cached_client_and_nested_callback(self):
        self.check("""
            class Reporter:
                def __init__(self):
                    self._client = None
                def get_client(self):
                    if self._client is None:
                        from exa_py import Exa
                        self._client = Exa(token)
                    return self._client
                def start(self):
                    client = self.get_client()
                    retry(lambda: client.research.create(topic))
        """, [(11, "sdk")])

    def test_http_client_and_constant(self):
        self.check("""
            import httpx
            ORIGIN = "https://api.exa.ai"
            class Reporter:
                ENDPOINT = "/research/v1"
                async def start(self):
                    async with httpx.AsyncClient(base_url=ORIGIN) as conn:
                        await conn.post(self.ENDPOINT, json={})
        """, [(7, "http")])

    def test_caller_target_and_multiline_url(self):
        self.check("""
            from requests import post as send
            def start(route):
                return send("https://api.exa.ai" + route, json=body)
            start(
                "/research/v1"
            )
        """, [(5, "http")])

    def test_prepared_requests(self):
        self.check("""
            from urllib.parse import urljoin
            from urllib.request import Request, urlopen
            base = "https://api.exa.ai/"
            req = Request(urljoin(base, "/research/v1"), method="POST")
            urlopen(req)
            urlopen(urljoin(base, "//other.org/research/v1"))
            print(Request(urljoin(base, "/research/v1")))
        """, [(5, "http")])

    def test_default_and_configured_origin(self):
        self.check("""
            import httpx
            def fetch(base='https://api.exa.ai'):
                return httpx.get(base + '/research/v1')
            fetch()
        """, [(3, "http")])
        self.check("""
            import httpx
            def fetch(base='https://api.exa.ai'):
                return httpx.get(base + '/research/v1')
            fetch('https://other.example')
        """, [])

    def test_explicit_provider(self):
        self.check("""
            transport.request_json(client, "POST", "research/v1", provider="exa")
            transport.request_json(client, "POST", "research/v1", provider="other")
            transport.request_json(client, "POST", "https://wrong.example/research/v1", provider="exa")
        """, [(1, "http")])

    def test_partial_file(self):
        self.check("""
            from exa_py import Exa
            def search():
                Exa(key).research.get(job)
            def truncated():
                item = (
        """, [(3, "sdk")])

    def test_imported_local_client_with_provider_evidence(self):
        self.check("""
            from ..client import ExaClient as Jobs
            client = Jobs(os.getenv('EXA_API_KEY'))
            client.post('/research/v0/tasks', json=payload)
            client.get(f"/research/v0/tasks/{task}")
        """, [(3, "http"), (4, "http")])
        for setup in (
            "from .client import ExaClient\nclient = ExaClient(key)",
            "client = ExaClient(os.getenv('EXA_API_KEY'))",
            "from other.client import ExaClient\nclient = ExaClient(os.getenv('EXA_API_KEY'))",
            "from .client import ExaClient\nclient = ExaClient('EXA_API_KEY', base_url=host)",
            "from .client import ExaClient\nclient = ExaClient('EXA_API_KEY')\nclient = local",
        ):
            with self.subTest(setup=setup):
                self.check(setup + "\nclient.post('/research/v0/tasks')", [])

    def test_credentials_and_unrelated_guidance(self):
        setup = "from exa_py import Exa as Search\ns = Search(api_key=key)\n"
        call = "s.research.create_task(instructions='topic')"
        for note in ("Avoid duplicate jobs.", "Pass JSON instead of plain text.",
                     "Deprecated: use an API key instead of a token",
                     "Deprecated, use API keys not tokens",
                     "Retired; switch to bearer keys for auth"):
            with self.subTest(note=note):
                self.check(setup + "# " + note + "\n" + call, [(4, "sdk")])
        self.check('"""Use async instead of threads."""\n' + setup + call, [(4, "sdk")])

    def test_calls_inside_expressions_and_exception_handlers(self):
        self.check("""
            from exa_py import AsyncExa as Jobs
            async def run():
                client = Jobs(token)
                try:
                    return await query()
                except TimeoutError:
                    await client.research.create(topic)
                    ready and client.research.get(task)
                    tasks = [await client.research.get(item) for item in items]
                    if (other := await client.research.create(topic)):
                        return other
        """, [(7, "sdk"), (8, "sdk"), (9, "sdk"), (10, "sdk")])

    def test_match_case(self):
        self.check("""
            from exa_py import Exa
            match mode:
                case "job":
                    Exa(key).research.get(task)
        """, [(4, "sdk")] if hasattr(ast, "Match") else [])

    def test_shadowed_receivers(self):
        setup = "from exa_py import Exa\ns = Exa(api_key=key)\n"
        for code in (
            "[s.research.create(q) for s in services]",
            "s.research.cancel(job)",
            "s.research.createTask(topic)",
            "jobs = s.research or other\njobs.create(topic)",
            "for s in services:\n    s.research.get(q)",
            "def run(s): return s.research.get(q)",
            "def run(*s): return s.research.get(q)",
            "try: start()\nexcept Exception as s: s.research.create(q)",
            "s._base_url = other\ns.research.create(q)",
            "other = s\nother.base_url = new_host\ns.research.create(q)",
            "s = Exa(key, http_client=other)\ns.research.create(q)",
            "s = Exa(key, base_url=new_host)\ns.research.create(q)",
            "s = Exa(key, 'https://local.example')\ns.research.create(q)",
            "def test_client(): s.research.get(q)",
            "if False: s.research.get(q)",
            "False and s.research.get(q)",
            "s.research.get(q) if False else fallback()",
            "from unittest.mock import patch as replace\nwith replace('s'): s.research.get(q)",
        ):
            with self.subTest(code=code):
                self.check(setup + code, [])
        self.check("""
            import httpx
            conn = httpx.Client(base_url='https://api.exa.ai')
            send = conn.post
            conn.base_url = 'https://local.example'
            send('/research/v1')
        """, [])

    def test_host_mutation_in_called_helper(self):
        setup = """
            import httpx
            client = httpx.Client(base_url="https://api.exa.ai")
            def use_proxy(c):
                c.base_url = "https://internal.example.org"
        """
        self.check(setup + """
            use_proxy(client)
            client.post("/research/v1", json={})
        """, [])
        self.check(setup + """
            client.post("/research/v1")
            send = client.post
            use_proxy(c=client)
            client.post("/research/v1")
            send("/research/v1")
        """, [(6, "http")])
        self.check(setup + """
            other = httpx.Client(base_url="https://api.exa.ai")
            use_proxy(other)
            client.post("/research/v1")
        """, [(8, "http")])

    def test_bounded_input(self):
        for text in ('"research"\n :\n\x00x', 'research' + 'x' * 256000,
                     'research = ' + '1 + ' * 2000 + '2',
                     'research = "unterminated', 'research = "\ud800"'):
            self.assertEqual(detect(text), [])

    def test_negative_evidence(self):
        for sample in (
            "from another_provider import Exa\nExa(api_key=key).research.create(q)",
            "from other import Exa as Exa\nExa().research.create(q)",
            "import research\nresearch.create(q)",
            "from exa_py import Exa\nclient = Exa(key)\nclient = Other()\nclient.research.create(q)",
            "from exa_py import Exa\nclient = Exa(key)\nif flag: client = Other()\nclient.research.create(q)",
            "from exa_py import Exa\nclient = Exa(base_url='https://other.example')\nclient.research.create(q)",
            "import httpx\nhttpx.Client(base_url='https://other.example').get('/research/v1')",
            "requests.get('https://api.exa.ai.bad.example/research/v1')",
            "requests.post('https://api.exa.ai/other', json={'route': '/research/v1'})",
            "requests.post('https://api.exa.ai/other?url=/research/v1')",
            "requests.get('https://api.exa.ai/research/../current')",
            "requests.get('https://api.exa.ai@other.example/research/v1')",
            "requests.get('https://api.exa.ai/research/v1')  # historical example",
            "# Deprecated. Use the agent API instead.\nrequests.get('https://api.exa.ai/research/v1')",
            "# Exa(api_key=x).research.create(q)",
            "from exa_py import Exa\nprint(Exa(key).research.create)",
            "from exa_py import Exa\nExa(key).agent.create('research/v1')",
            "requests.post = Mock()\nrequests.post('https://api.exa.ai/research/v1')",
            "with patch('requests.post'):\n    requests.post('https://api.exa.ai/research/v1')",
            "from exa_py import Exa\n@patch('exa_py.Exa')\ndef test(): Exa(key).research.create(q)",
            "from exa_py import Exa\nclient = Mock(spec=Exa)\nclient.research.create(q)",
            "def recur(): return recur()\nrecur().research.create(q)",
            "class FakeService:\n    def run(self): requests.get('https://api.exa.ai/research/v1')",
            "@deprecated('old')\ndef prev(): requests.get('https://api.exa.ai/research/v1')",
            "from exa_py import Exa\n# Do not call this example.\nExa(key).research.create(q)",
            "def run():\n    'Migration guide'\n    requests.get('https://api.exa.ai/research/v1')",
            "from exa_py import Exa\nclient=Exa(key)\ndel client\nclient.research.get(item)",
            "print('requests.post(https://api.exa.ai/research/v1)')",
            "requests.get(" + "BASE + " * 2000 + "'/research/v1')",
        ):
            with self.subTest(sample=sample[:80]):
                self.check(sample, [])
