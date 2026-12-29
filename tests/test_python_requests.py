import unittest

from ghost_trail.python_requests import resolve


BASE = "https://api.example.org"
SETUP = f'HOST = "{BASE}"\n'
PATH = "/retired/v1"


class PythonRequests(unittest.TestCase):
    def test_target_and_offsets(self):
        for expr in ('HOST + "/retired/v1"', 'f"{HOST}/retired/v1"', "HOST + path"):
            for start in ("requests.post(", 'httpx.request("POST", ', "requests.get(url="):
                with self.subTest(expr=expr, start=start):
                    call = start + expr + ", headers=opts)"
                    text = SETUP + 'path = "/retired/v1"\r\nréponse = ' + call + "  # Note"
                    hit, = resolve(text)
                    self.assertEqual(hit, (text.index(call), text.index(expr), BASE + PATH, text.index("  #")))

    def test_local_and_module_bindings(self):
        text = SETUP + (
            "import httpx as http\n"
            "async def lookup(name):\n"
            "    route = f'/retired/v1/{name}'\n"
            "    uri = HOST.rstrip('/') + route\n"
            "    return await http.get(\n        uri,\n        timeout=5)\n"
        )
        hit, = resolve(text)
        self.assertEqual(hit, (text.index("http.get"), text.rindex("uri"), BASE + PATH + "/{}", len(text) - 1))

    def test_helper_uses_only_the_path_argument(self):
        text = SETUP + (
            "def send(data, route):\n"
            "    target = f'{HOST}{route}'\n"
            "    try:\n"
            "        return requests.post(target, json=data)\n"
            "    except Exception:\n"
            "        return None\n"
            "def job(key):\n"
            "    send(body, f'/retired/v1/{key}')\n"
            "    send(data='/retired/v1', route='/current')\n"
        )
        first, second = resolve(text)
        self.assertEqual(first[:3], (text.index("send(body"), text.index("f'/retired"), BASE + PATH + "/{}"))
        self.assertEqual(second[:3], (text.index("send(data="), text.index("'/current'"), BASE + "/current"))

    def test_class_binding(self):
        text = SETUP + (
            "class Api:\n"
            "    def __init__(self):\n"
            f"        self.root = '{BASE}'\n"
            "    def execute(self):\n"
            "        return requests.get(self.root + '/retired/v1')\n"
        )
        self.assertEqual([r[2] for r in resolve(text)], [BASE + PATH])
        self.assertEqual([r[2] for r in resolve(text.replace("self.root +", "HOST +"))], [BASE + PATH])
        self.assertFalse(list(resolve(text + "    def reset(self, url): self.root = url\n")))

    def test_uncertain_and_unrelated_inputs(self):
        for example in (
            'requests.post(current, json=HOST + "/retired/v1")',
            'other.post(HOST + "/retired/v1")',
            'requests = Mock()\nrequests.post(HOST + "/retired/v1")',
            'requests.post = stub\nrequests.post(HOST + "/retired/v1")',
            'with mock() as requests:\n    requests.get(HOST + "/retired/v1")',
            'if mode: HOST = another\nrequests.post(HOST + "/retired/v1")',
            'def run(HOST): return requests.post(HOST + "/retired/v1")',
            'def run(requests): return requests.post(HOST + "/retired/v1")',
            'def run(): return httpx.get(unknown + "/retired/v1")',
            'def send(path): return requests.post(HOST + path)\nsend = other\nsend("/retired/v1")',
            'requests.get(f"{HOST}/{unknown}/retired/v1")',
            'requests.get(f"".rstrip("/") + "/retired/v1")',
            'requests.get("https://api.example.org/retired/v1")',
            'requests.post(HOST + "/retired/v1"',
            'requests.get(HOST' + ' + path' * 10000 + ')',
        ):
            with self.subTest(example=example[:80]):
                self.assertFalse(list(resolve(SETUP + example)))

    def test_imported_verbs_and_root_relative_joins(self):
        for setup, call in (
            ("from requests import post", "post(HOST + '/retired/v1')"),
            ("from requests import post as send\nfrom urllib.parse import urljoin",
             "send(urljoin(HOST, '/retired/v1'))"),
            ("from httpx import request as send\nimport urllib.parse",
             "send('GET', urllib.parse.urljoin(HOST, '/retired/v1'))"),
            ("import urllib.parse as link", "httpx.get(link.urljoin(HOST, '/retired/v1'))"),
        ):
            with self.subTest(call=call):
                hit, = resolve(SETUP + setup + "\n" + call)
                self.assertEqual(hit[2], BASE + PATH)

    def test_shadowed_names_and_ambiguous_joins(self):
        setup = SETUP + "from requests import post as send\nfrom urllib.parse import urljoin as join\n"
        call = "send(join(HOST, '/retired/v1'))"
        for example in ("send = mock\n" + call, "join = other\n" + call,
                        "def run(send): return " + call, "def run(join): return " + call,
                        call.replace("/retired", "//other.example/retired"),
                        call.replace("/retired", "https://other.example/retired"),
                        call.replace("HOST", "unknown")):
            with self.subTest(example=example):
                self.assertFalse(list(resolve(setup + example)))
        for name in ("other", ".requests"):
            self.assertFalse(list(resolve(setup.replace("from requests", "from " + name) + call)))
        changed = "import urllib.parse\nurllib.parse.urljoin = mock\n"
        self.assertFalse(list(resolve(setup + changed + call.replace("join(", "urllib.parse.urljoin("))))
        hit, = resolve(setup + call.replace("HOST", "'https://other.example/path'"))
        self.assertEqual(hit[2], "https://other.example" + PATH)

    def test_query_is_not_part_of_target(self):
        hit, = resolve(SETUP + 'requests.get(HOST + "/current?redirect=/retired/v1")')
        self.assertEqual(hit[2], BASE + "/current")
