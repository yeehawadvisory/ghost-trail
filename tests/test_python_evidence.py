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
        """)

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
