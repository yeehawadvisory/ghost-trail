import textwrap
import unittest

from ghost_trail import inspect_document
from ghost_trail.python_clients import detect


class PythonHttpEvidence(unittest.TestCase):
    def check(self, code, *lines):
        self.assertEqual(detect(textwrap.dedent(code).strip()),
                         [{"line": n, "kind": "http"} for n in lines])

    def test_route_follows_the_address_not_another_argument(self):
        self.check("""
            def transfer(note, *, destination):
                return requests.post(url=destination, data=note)
            transfer(
                "https://api.exa.ai/research/note",
                destination="https://api.exa.ai/research/run",
            )
            transfer("/research/run", destination="https://example.org/research/run")
            transfer("/research/run", destination="https://api.exa.ai/agent")
        """, 5)

    def test_prepared_address_survives_multiple_helpers(self):
        code = textwrap.dedent("""
            from urllib.request import urlopen, Request
            def prepare(uri):
                return Request(url=uri)
            def read(target):
                return urlopen(prepare(target))
            root = "https://api.exa.ai"
            read(f"{root}/research/items/{item}")
            read(target="https://api.exa.ai/research/items")
            read("https://api.exa.ai.example.org/research/items")
        """).strip()
        self.check(code, 7, 8)
        doc = "Guide\n```py\n" + code + "\n```"
        hits = [m for m in inspect_document(doc)["matches"] if m["decision"] == "review"]
        self.assertEqual([m["offset"] for m in hits], [doc.index("read(f"), doc.index("read(target=")])

    def test_fixed_address_does_not_inherit_caller_evidence(self):
        self.check("""
            def send(data):
                a = "https://api.exa.ai/research/run"
                requests.post(a, json=data)
                requests.get(a + "?from=" + data)
            send("https://api.exa.ai/research/input")
        """, 3, 4)

    def test_client_created_only_in_populated_branch(self):
        factory = "from exa_py import Exa\ndef open_feed(value):\n    return Exa(value)\n"
        for code in (
            """
            def submit(value=None):
                if value:
                    conn = open_feed(value)
                return conn.research.create_task(topic)
            """,
            """
            class Search:
                def __init__(self, value=None):
                    self.conn = None
                    if value:
                        self.conn = open_feed(value)
                def submit(self):
                    return self.conn.research.create(topic)
            """,
            """
            value = ""
            conn = None
            if value:
                conn = open_feed(value)
            def submit():
                return conn.research.create(topic)
            """,
        ):
            doc = factory + textwrap.dedent(code).strip()
            self.assertEqual(detect(doc), [{"line": len(doc.splitlines()), "kind": "sdk"}])
            self.assertEqual(inspect_document(doc)["status"], "review")

    def test_conditional_origin_does_not_replace_a_different_host(self):
        code = """
            def read(value=None):
                host = None
                if value:
                    host = "https://api.exa.ai"
                httpx.get(host + "/research/items")
        """
        self.check(code, 5)
        self.check(code.replace("host = None", 'host = "https://other.example"'))

    def test_required_value_can_guard_either_branch(self):
        for default in ("None", '""'):
            for guard in ("if token:", "if token is not None:", "if not token: return 'Missing'\nelse:",
                          "if not token: return Failure(400)", "if not token: return 'Set a token'"):
                with self.subTest(guard=guard, default=default):
                    call = 'return conn.post("/research/items")'
                    indent = "    " if guard.endswith(":") else ""
                    doc = ("import httpx\n"
                           "conn = httpx.Client(base_url='https://api.exa.ai')\n"
                           f"def send(token={default}):\n" + textwrap.indent(guard, "    ")
                           + "\n    " + indent + call)
                    self.assertEqual(detect(doc), [{"line": len(doc.splitlines()), "kind": "http"}])
                    self.assertEqual(inspect_document(doc)["status"], "review")
        self.check("""
            class Feed:
                def __init__(self, value=None):
                    self.value = value
                def load(self):
                    if self.value:
                        httpx.Client(base_url="https://api.exa.ai").get("/research/items")
        """, 6)

    def test_guarded_examples_with_required_input(self):
        for guard in ("if token is None: raise ValueError()", "if not token: return None",
                      "if token is None: return"):
            with self.subTest(guard=guard):
                self.check(f"""
                    def load(token=None):
                        {guard}
                        root = "https://api.exa.ai"
                        return httpx.get(root + "/research/items")
                """, 4)
        self.check("""
            token = ""
            if not token:
                raise SystemExit()
            client = httpx.Client(base_url="https://api.exa.ai")
            client.post("/research/items")
        """, 5)
        self.check("""
            class Orders:
                def __init__(self, token=None):
                    self.token = token
                    self.conn = httpx.Client(base_url="https://api.exa.ai")
                def load(self):
                    if self.token is None:
                        raise ValueError()
                    return self.conn.post("/research/items")
        """, 8)
        self.check("""
            def load():
                preview = "1"
                if preview:
                    return None
                httpx.Client(base_url="https://api.exa.ai").get("/research/items")
        """)

    def test_guard_with_an_sdk_return_in_the_other_branch(self):
        code = textwrap.dedent("""
            from exa_py import Exa
            def connect(token=None):
                if token is None:
                    raise ValueError()
                else:
                    return Exa(token)
            connect().research.create(topic)
        """).strip()
        self.assertEqual(detect(code), [{"line": 7, "kind": "sdk"}])

    def test_environment_default_does_not_decide_a_guard(self):
        for getter in ("os.getenv", "os.environ.get"):
            for default in ('""', 'None'):
                with self.subTest(getter=getter, default=default):
                    self.check(f"""
                        import os
                        enabled = {getter}("FEATURE", {default})
                        def stream():
                            if not enabled:
                                raise RuntimeError()
                            root = "https://api.exa.ai"
                            httpx.get(root + "/research/items")
                    """, 7)

    def test_unknown_predicate_can_select_sdk(self):
        code = textwrap.dedent("""
            from exa_py import Exa
            def session():
                ready = IsReady()
                if not ready:
                    return Exa(token)
            session().research.create(topic)
        """).strip()
        self.assertEqual(inspect_document(code)["status"], "review")

    def test_lazy_sdk_binding(self):
        code = textwrap.dedent("""
            from exa_py import Exa
            client = None
            def session():
                global client
                if CONDITION:
                    client = Exa(api_key=key)
                return client
            session().research.create_task(instructions="Summarize")
        """).strip()
        for condition in ("not client", "client is None", "client == None", "not hasattr(client, 'search')"):
            with self.subTest(condition=condition):
                doc = code.replace("CONDITION", condition)
                self.assertEqual(detect(doc), [{"line": 8, "kind": "sdk"}])
                self.assertEqual(inspect_document(doc)["status"], "review")
        self.check(code.replace("CONDITION", "client is not None"))

    def test_lazy_connection(self):
        code = """
            class Shelf:
                def __init__(self, connection=None):
                    self.channel = connection
                def open(self):
                    if self.channel is None:
                        self.channel = httpx.Client(base_url="https://api.exa.ai")
                    return self.channel
                def browse(self):
                    return self.open().get("research/pages")
        """
        self.check(code, 9)
        for injected in ('httpx.Client(base_url="https://example.org")', "unknown", "**options"):
            with self.subTest(injected=injected):
                self.check(textwrap.dedent(code) + f"Shelf({injected}).browse()")
        self.check(code.replace("self.channel is None", "unresolved"))

    def test_stream_uses_second_argument_and_httpx_only(self):
        self.check("""
            async def subscribe():
                async with httpx.AsyncClient(base_url="https://api.exa.ai") as bus:
                    async with bus.stream("GET", "/research/events") as events:
                        await consume(events)
            requests.stream("GET", "https://api.exa.ai/research/events")
            httpx.stream("https://api.exa.ai/research/events", "https://example.org")
        """, 3)

    def test_wrapper_host_change_is_local_to_one_instance(self):
        code = textwrap.dedent("""
            class Relay:
                def __init__(self):
                    self.host = "https://api.exa.ai"
                def move(self, destination):
                    self.host = destination
                def fetch(self, path):
                    return requests.get(self.host + path)
            a = Relay()
            b = Relay()
            alias = a
            fetch = a.fetch
            CHANGE
            fetch("/research/one")
            a.fetch("/research/two")
            b.fetch("/research/three")
        """)
        for change in ('a.host = "https://example.org"', 'alias.host = runtime',
                       'alias.move("https://example.org")'):
            with self.subTest(change=change):
                self.check(code.replace("CHANGE", change), 15)

    def test_unknown_host_before_literal_default(self):
        self.check("""
            origin = runtime or "https://api.exa.ai"
            httpx.Client(base_url=origin).get("/research/items")
        """, 2)
        self.check("""
            import os
            origin = os.environ.get("EXA_BASE_URL") or "https://api.exa.ai"
            httpx.Client(base_url=origin).get("/research/items")
            mirror = "https://example.org" or "https://api.exa.ai"
            httpx.Client(base_url=mirror).get("/research/items")
        """, 3)

    def test_explicit_base_and_unpacked_options(self):
        self.check("""
            from httpx import Client
            Client(base_url="https://api.exa.ai", **extra).post("/research/items")
            Client(**extra, base_url="https://example.org").post("/research/items")
            Client(base_url="https://api.exa.ai", transport=custom, **extra).post("/research/items")
        """, 2)

    def test_helper_default_remains_possible_with_unpacked_options(self):
        self.check("""
            def fetch(route, *, root="https://api.exa.ai", **options):
                return requests.get(root + route, **options)
            fetch("/research/items", **options)
            fetch("/research/items", root="https://example.org", **options)
        """, 3)

    def test_runtime_constructor_argument_and_explicit_override(self):
        code = textwrap.dedent("""
            import os
            class Archive:
                def __init__(self, root="https://api.exa.ai"):
                    self.root = root
                def read(self):
                    return requests.get(self.root + "/research/items")
            Archive(SOURCE).read()
        """)
        self.check(code.replace("SOURCE", 'os.environ["ROOT"]'), 6)
        self.check(code.replace("SOURCE", '"https://api.exa.ai.example.org"'))

    def test_instance_fields_assigned_after_construction(self):
        code = textwrap.dedent("""
            from exa_py import Exa
            class Shelf:
                def __init__(self):
                    self.api = None
                    self.base = None
            shelf = Shelf()
            shelf.api = Exa(key)
            shelf.api.research.create_task(topic)
            shelf.base = "https://api.exa.ai"
            requests.get(shelf.base + "/research/items")
        """).strip()
        self.assertEqual(detect(code), [{"line": 8, "kind": "sdk"}, {"line": 10, "kind": "http"}])

    def test_path_updated_by_method(self):
        code = textwrap.dedent("""
            class Index:
                def __init__(self):
                    self.path = "/research/v0"
                def select(self, route):
                    self.path = route
                def update(self, route):
                    self.select(route)
                def sync(self):
                    return httpx.post("https://api.exa.ai" + self.path)
            index = Index()
            index.METHOD("/research/v1")
            index.sync()
        """)
        for method in ("select", "update"):
            with self.subTest(method=method):
                source = code.replace("METHOD", method)
                self.check(source, 11)
                self.check(source.replace("/research/v1", "/agent/runs"))

    def test_optional_sdk_returns(self):
        for body, args in (
            ("if not enabled: return None\nelse: return Exa(key)", ""),
            ("if enabled: return Exa(key)\nelse: return None", ""),
            ("if cached: return cached\nreturn Exa(key)", "runtime"),
        ):
            with self.subTest(body=body):
                code = ("from exa_py import Exa\ndef choose(cached=None):\n"
                        + textwrap.indent(body, "    ") + f"\nchoose({args}).research.create(q)")
                self.assertEqual(detect(code), [{"line": 5, "kind": "sdk"}])
                if args:
                    self.check(code.replace("choose(runtime)", "choose(Other())"))

    def test_http_patch_does_not_exempt_mock_receiver(self):
        for name, expected in (("mock_client", ()), ("fake", ()), ("stub", ()), ("session", (2,))):
            with self.subTest(name=name):
                code = (f'{name} = httpx.Client(base_url="https://api.exa.ai")\n'
                        f'{name}.patch("/research/items")')
                self.check(code, *expected)

    def test_property_and_host_override(self):
        code = textwrap.dedent("""
            import os
            class Options:
                DEFAULT = "https://api.exa.ai/"
                def __init__(self, mirror=None):
                    self.mirror = mirror
                @property
                def endpoint(self):
                    if self.mirror:
                        return self.mirror
                    return os.getenv("ORIGIN", self.DEFAULT).rstrip("/")
            def send(options, path):
                return requests.put(f"{options.endpoint}/{path.lstrip('/')}")
            send(Options(), "/research/pages")
        """)
        self.check(code, 13)
        for mirror in ('"https://api.exa.ai.attacker.example"', 'runtime', '**settings'):
            with self.subTest(mirror=mirror):
                self.check(code.replace("Options()", f"Options({mirror})"))

    def test_relative_settings_require_provider_and_consistent_defaults(self):
        code = """
            from .settings import ExaConfig as Options, get_exa_settings as defaults
            model = "exa-research"
            opts = Options(**defaults())
            client = httpx.Client(base_url=str(opts.api_url))
            client.patch("/research/items")
        """
        self.check(code, 5)
        for source, replacement in (
            (".settings", "vendor.settings"),
            ("ExaConfig", "MyExaConfig"),
            ("exa-research", "some-model"),
            ("**defaults()", "api_url=other"),
            ("**defaults()", "**dynamic"),
            ("defaults()", "defaults(proxy=other)"),
            ("str(opts.api_url)", "runtime or str(opts.api_url)"),
        ):
            with self.subTest(replacement=replacement):
                self.check(code.replace(source, replacement))

    def test_no_evidence_from_unused_or_warned_route(self):
        self.check("""
            def probe(endpoint):
                return requests.get(endpoint)
            probe("https://api.exa.ai/research/run")  # Deprecated.
            probe("https://example.org/?to=https://api.exa.ai/research/run")
            probe("https://api.exa.ai@other.example/research/run")
            probe("https://api.exa.ai/research/../agent")
        """)

    def test_unpacked_options_retain_defaults_and_annotations(self):
        for param in ("source: Exa", "source=Exa(key)"):
            with self.subTest(param=param):
                code = (f"from exa_py import Exa\ndef start({param}, **options):\n"
                        "    return source.research.create(**options)\nstart(**values)")
                self.assertEqual(detect(code), [{"line": 3, "kind": "sdk"}])
                self.check(code.replace("start(**values)", "start(source=other, **values)"))
        self.check("""
            def read(source=httpx.Client(base_url="https://api.exa.ai"), **options):
                return source.get("/research/items", **options)
            def save(item, route="/research/items", **options):
                return requests.put("https://api.exa.ai" + route, json=item, **options)
            read(**values)
            save(item, **values)
        """, 2, 4)

    def test_resolved_string_fallbacks(self):
        for fallback in ("ORIGIN", "self.DEFAULT", 'f"{ORIGIN}/"', 'os.getenv("BACKUP", ORIGIN)'):
            with self.subTest(fallback=fallback):
                self.check(f"""
                    import os
                    ORIGIN = "https://api.exa.ai"
                    class Feed:
                        DEFAULT = ORIGIN
                        def read(self):
                            host = os.environ.get("ORIGIN") or {fallback}
                            return httpx.Client(base_url=host).get("/research/items")
                """, 7)

    def test_uncalled_setup_does_not_change_other_examples(self):
        for update in ("opts.origin = mirror", "opts.move(mirror)"):
            with self.subTest(update=update):
                code = textwrap.dedent(f"""
                    class Options:
                        origin = "https://api.exa.ai"
                        def move(self, host):
                            self.origin = host
                    opts = Options()
                    mirror = "https://mirror.example.org"
                    def switch():
                        {update}
                    def read():
                        requests.get(opts.origin + "/research/items")
                """)
                self.check(code, 10)
                self.check(code + "switch()\nread()")

    def test_alternative_returns_leave_sdk_default_reachable(self):
        for guard in ("if cached: return cached.session", "if testing: return FakeService()",
                      "if root: return Exa(key, base_url=root)",
                      "if service == 'other': return OtherService()"):
            with self.subTest(guard=guard):
                code = (f"from exa_py import Exa\ndef select(cached):\n    {guard}\n"
                        "    return Exa(key)\nselect(value).research.get(task)")
                self.assertEqual(detect(code), [{"line": 5, "kind": "sdk"}])
        code = textwrap.dedent("""
            from exa_py import Exa
            class Shelf:
                def __init__(self, source):
                    self.source = source
                def select(self):
                    if self.source: return self.source
                    return Exa(key)
                def read(self):
                    self.select().research.get(task)
            Shelf(injected).read()
        """).strip()
        self.assertEqual(detect(code), [{"line": 9, "kind": "sdk"}])
        self.check(code.replace("injected", "OtherService()"))

    def test_guarded_http_client_and_string_returns(self):
        self.check("""
            def open_feed():
                if disabled: return None
                else: return httpx.Client(base_url="https://api.exa.ai")
            def origin(mirror):
                if mirror: return mirror.rstrip("/")
                return "https://api.exa.ai"
            open_feed().get("/research/items")
            requests.get(origin(option) + "/research/items")
            requests.get(origin("https://example.org") + "/research/items")
        """, 7, 8)

    def test_optional_and_unconditional_host_changes(self):
        code = textwrap.dedent("""
            import os
            class Feed:
                def __init__(self):
                    self.origin = "https://api.exa.ai"
                def configure(self, host):
                    if host: self.origin = host
                def read(self):
                    requests.get(self.origin + "/research/items")
            feed = Feed()
            feed.configure(os.getenv("ORIGIN"))
            feed.read()
        """)
        self.check(code, 8)
        self.check(code.replace("if host: ", ""))
        self.check(code.replace('os.getenv("ORIGIN")', '"https://example.org"'))
