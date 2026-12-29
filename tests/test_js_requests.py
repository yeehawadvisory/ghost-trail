import unittest

from ghost_trail.js_requests import resolve


HOST = "https://api.example.org"
SETUP = f'const origin = "{HOST}";\n'
PATH = "/v1/jobs"


class JavaScriptRequests(unittest.TestCase):
    def test_assembled_target_offsets(self):
        for target in ('`${origin}/v1/jobs`', 'origin + "/v1/jobs"', 'origin + route', 'url'):
            with self.subTest(target=target):
                setup = SETUP + 'const route: string = "/v1/jobs";\nconst url = origin + route;\n'
                text = setup + f'// niño\nawait fetch({target}, {{ body: JSON.stringify(data) }});'
                item, = resolve(text)
                call = text.index("fetch(")
                self.assertEqual(item, (call, text.index(target, call), HOST + PATH, len(text) - 1))

    def test_clients_and_dynamic_suffixes(self):
        for method in ("axios", "axios.post", "axios.get", "fetch"):
            with self.subTest(method=method):
                source = SETUP + f'async function poll(id: string) {{ return {method}(`${{origin}}/v1/jobs/${{id}}`); }}'
                self.assertEqual([hit[2] for hit in resolve(source)], [HOST + PATH + "/{}"])

    def test_readonly_field_stays_inside_its_class(self):
        field = f'private readonly host: string = "{HOST}";'
        method = 'run() { return fetch(`${this.host}/v1/jobs`); }'
        text = f'class A {{ {field} {method} }}\nclass B {{ {method} }}'
        item, = resolve(text)
        self.assertEqual((item[0], item[2]), (text.index("fetch"), HOST + PATH))

    def test_constructor_field_is_written_once(self):
        setup = f'class Client {{ constructor() {{ this.root = "{HOST}"; }}'
        run = 'run() { return fetch(this.root + "/v1/jobs"); }'
        self.assertEqual([hit[2] for hit in resolve(setup + run + "}")], [HOST + PATH])
        changed = setup + run + 'setRoot(root) { this.root = root; }}'
        self.assertEqual(list(resolve(changed)), [])

    def test_uses_helper_argument_at_call_site(self):
        setup = SETUP + 'async function send(body, path: string) { return fetch(origin + path, {body}); }\n'
        call = 'send(data, "/v1/jobs");'
        text = setup + call
        self.assertEqual(list(resolve(text)), [
            (len(setup), text.index('"/v1/jobs"'), HOST + PATH, len(text) - 1)
        ])
        self.assertEqual(list(resolve(setup + 'send("/v1/jobs", other);')), [])
        self.assertEqual(list(resolve(setup + 'send = mock; ' + call)), [])

    def test_typed_helpers(self):
        for signature, call in (
            ("async function send<T>(path: string): Promise<T>", 'send<Job>("/v1/jobs")'),
            ("const send = async (path: string) =>", 'send("/v1/jobs")'),
        ):
            with self.subTest(signature=signature):
                source = SETUP + signature + ' { return axios.get<Job>(origin + path); }; ' + call
                self.assertEqual([hit[2] for hit in resolve(source)], [HOST + PATH])

    def test_later_arrow_parameter_cannot_mask_an_earlier_target(self):
        text = SETUP + 'fetch(origin + "/v1/jobs"); names.map(origin => origin.name);'
        self.assertEqual([hit[2] for hit in resolve(text)], [HOST + PATH])

    def test_url_constructor_with_literal_origin(self):
        target = 'new URL("/v1/jobs", origin)'
        for request in (f"fetch({target})", f"const u = {target}; axios.post(u)"):
            self.assertEqual([item[2] for item in resolve(SETUP + request)], [HOST + PATH])
        for snippet in ('fetch(new URL("//other.example/v1/jobs", origin))',
                        'fetch(new URL("/v1/jobs", other))',
                        'const URL = fake; fetch(new URL("/v1/jobs", origin))'):
            self.assertEqual(list(resolve(SETUP + snippet)), [])

    def test_unknown_or_mutable_origin(self):
        for source in ('let entry = origin;', 'const entry = custom || origin;', 'const entry = lookup();'):
            with self.subTest(source=source):
                helper = 'function send(path) { return fetch(entry + path); }'
                self.assertEqual(list(resolve(SETUP + source + helper + 'send("/v1/jobs");')), [])

    def test_unsupported_or_ambiguous_calls(self):
        for snippet in (
            'origin = other; fetch(origin + "/v1/jobs")',
            'const fetch = mock; fetch(origin + "/v1/jobs")',
            'function run(origin) { return fetch(origin + "/v1/jobs"); }',
            'const run = (origin) => fetch(origin + "/v1/jobs");',
            'const run = origin => { return fetch(origin + "/v1/jobs"); };',
            'function run({origin}) { return fetch(origin + "/v1/jobs"); }',
            'function run(origin: string): Promise<void> { fetch(origin + "/v1/jobs"); }',
            'const path = "/v1/jobs"; const re = /fetch(origin + path)/;',
            'if (ready) { const origin = other; fetch(origin + "/v1/jobs"); }',
            'mock.fetch(origin + "/v1/jobs")',
            'mock.axios.get(origin + "/v1/jobs")',
            'fetch(url, {body: origin + "/v1/jobs"})',
            'fetch(origin + "/v1/jobs".replace("v1", "v2"))',
            'fetch(`${other || origin}/v1/jobs`)',
            'fetch(`${origin}.example/v1/jobs` + suffix())',
            'const link = `fetch(origin + "/v1/jobs")`',
            '/* fetch(origin + "/v1/jobs") */',
            '// fetch(origin + "/v1/jobs")',
            f'fetch("{HOST}/v1/jobs")',
            f'const url = "{HOST}/v1/jobs"; fetch(url)',
        ):
            with self.subTest(snippet=snippet):
                self.assertEqual(list(resolve(SETUP + snippet)), [])
