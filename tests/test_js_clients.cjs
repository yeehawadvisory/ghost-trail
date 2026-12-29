"use strict";

const { test } = require("node:test");
const assert = require("node:assert/strict");
const { detect } = require("../ghost_trail/js_clients.cjs");

const imported = 'import Exa from "exa-js";\n';
const client = imported + "const c = new Exa(key);\n";
const base = 'const origin = "https://api.exa.ai";\n';

function check(code, kind, line) {
  assert.deepEqual(detect(code), [{line, kind}], code);
}

function clear(...examples) {
  for (const code of examples) assert.deepEqual(detect(code), [], code);
}

test("lexically resolved SDK calls and receiver aliases", () => {
  check('import { Exa as E } from "exa-js";\nnew E(key).research.create(x)', "sdk", 2);
  check('const {Exa} = require("exa-js"); new Exa(key).research.get(id)', "sdk", 1);
  check('const sdk = await import("exa-js");\nconst E = sdk.default ?? sdk.Exa;\nnew E(k).research.listTasks()', "sdk", 3);
  check(client + 'const { research: jobs } = c;\nconst launch = jobs.create.bind(jobs);\nlaunch(input)', "sdk", 5);
  check(client + 'const launch = c.research.create;\nlaunch(payload)', "sdk", 4);
  check(client + 'await withRetry(c.research.pollUntilFinished, id)', "sdk", 3);
  check(client + 'const tmp = c.research as Research;\nawait tmp.get(id)', "sdk", 4);
  check(imported + 'function lookup(c: Exa) {return c.research.get(id)}', "sdk", 2);
  check(imported + 'class Jobs { constructor(private readonly c: Exa) {}\nsubmit(){ return this.c.research.create(q); }}', "sdk", 3);
});

test("field, named factory, cached factory, external provider factory", () => {
  check(imported + 'class Service { private q: Exa; constructor(k) { this.q = new Exa(k); }\n' +
    'run() { return this.q.research.create(q) }}', "sdk", 3);
  check(imported + 'const make = () => new Exa(k);\n(await make()).research.get(id)', "sdk", 3);
  check(imported + 'let cached = null; function get(){ if(!cached) cached = new Exa(k); return cached; }\n' +
    'const c = get();\n(c as any).research.create(input)', "sdk", 4);
  check('import {getExaClient} from "./clients";\ngetExaClient().research.get(id)', "sdk", 2);
});

test("a method mention, wrong client, migration example and mocks are not actionable", () => {
  clear(
    client + 'const submit = c.research.create;',
    client + 'console.log(c.research.create);',
    client + 'const f = (c) => c.research.create(x);',
    imported + 'let c = new Exa(key); c = alternate; c.research.create(data);',
    client + '// Do not use this method\nc.research.create(q)',
    client + 'c.research.create(q); // deprecated',
    client + 'it("exercises the SDK", () => c.research.create(q))',
    imported + 'const mockClient = new Exa(key); mockClient.research.get(id)',
    client + 'const sample = "c.research.create(q)";',
    'import Exa from "other-sdk"; new Exa(key).research.create(x)',
    'const exa = other.client; exa.research.create(input)'
  );
  check(client + 'c.research.create({ instructions: "HTTP 410 retired" })', "sdk", 3);
});

test("HTTP request path linked to an actual origin", () => {
  check(base + 'const route = "/research/v1";\nfetch(origin + route)', "http", 3);
  check(base + 'const routes = {jobs: "/research/v1"} as const;\n' +
    'const send = (p: string) => fetch(`${origin}${p}`);\nsend(routes.jobs)', "http", 4);
  check(base + 'async function send<T>(x: Options){ return fetch(origin + x.path); }\n' +
    'send<Result>({method:"POST", path:"/research/v1"})', "http", 3);
  check(base + 'class Jobs { private root = origin; request(m, p){ return fetch(this.root + p); }\n' +
    'run(id){ return this.request("GET", `/research/v1/${id}`); }}', "http", 3);
  check(base + 'const api = axios.create({baseURL: origin});\napi.post("/research/v1", body)', "http", 3);
  check(base + 'const path = (id) => `${origin}/research/v1/${id}`;\nfetch(path(id))', "http", 3);
  check('requestJson({method: "GET", provider: "exa", path: "/research/v1"})', "http", 1);
});

test("an unrelated host, mock registration, path mention or data argument is ignored", () => {
  clear(
    base + 'const retired = "/research/v1";',
    base + 'fetch("/research/v1")',
    base + 'fetch(origin + "/agent/runs", {body: {path: "/research/v1"}})',
    base + 'function send(origin) { return fetch(origin + "/research/v1") }',
    base + 'mock.get(origin + "/research/v1")',
    base + 'app.post(origin + "/research/v1", handler)',
    base + 'cache.get(origin + "/research/v1")',
    base + 'const exa = axios.create({baseURL:"https://other.example"}); exa.post("/research/v1")',
    base + 'const api = axios.create({baseURL: origin}); api.get("/research/v1", {baseURL:"https://other.example"})',
    base + 'const fetch = fake; fetch(origin + "/research/v1")',
    base + 'fetch("https://api.exa.ai.other.example/research/v1")',
    base + 'fetch(origin + "/research/v1") // removed',
    base + 'fetch(origin + "/agent/runs?details=/research/v1")'
  );
});

test("bounded analysis and no execution", () => {
  clear(null, "", "exa research ".repeat(50000),
    'globalThis.__ghostTrailMarker = true; const loop = () => loop(); fetch(loop() + "/research/v1"); // exa');
  assert.equal(globalThis.__ghostTrailMarker, undefined);
});

test("resource wrapper receives its parent's configured transport", () => {
  const code = 'class Base { constructor(c) { this.client = c; }\n' +
    'start() { return this.client.request("/research/v1"); } }\n' +
    'class Jobs extends Base { constructor(c) { super(c); } }\n' +
    'class Service { constructor(origin = "https://api.exa.ai") { this.baseUrl = origin; this.jobs = new Jobs(this); }}';
  check(code, "http", 2);
  clear(code.replace("api.exa.ai", "other.example"), code.replace("super(c)", "super(other)"),
        code + ' new Jobs(other);');
});

test("provider-specific identifiers cannot override a conflicting host", () => {
  clear(
    'function exaRequest(path) { return fetch("https://other.example" + path); } exaRequest("/research/v1");',
    'const exa = axios.create({baseURL: "https://other.example"}); exa.get("/research/v1");',
    'function run(fetch) { return fetch("https://api.exa.ai/research/v1"); }'
  );
});

test("nullable factories preserve an identifiable SDK client", () => {
  check(imported + 'let cached: Exa | null = null;\n' +
    'function load(){ if(!enabled) return null; if(!cached) cached = new Exa(key); return cached; }\n' +
    'const c = load();\nif(c) c.research.create(query)', "sdk", 5);
  check(imported + 'function run(make?: (k: string) => Exa) {\n' +
    '  const factory = make ?? ((k: string) => new Exa(k) as unknown as Client);\n' +
    '  const load = () => factory(key);\n  return load().research.create(query);\n}', "sdk", 5);
  clear(
    imported + 'function get(){if (a) return other; return new Exa(k);}\nget().research.get(id)',
    imported + 'function run(create = other) {const make = create ?? (() => new Exa(key));\n' +
      'make().research.create(x)}',
    imported + 'const make = thirdParty ?? (() => new Exa(key));\nmake().research.create(x)',
    imported + 'function get() { return null; }\nget()?.research.get(id)'
  );
});

test("local provider modules require an explicit client export", () => {
  check('import { exa as provider } from "../exa";\nprovider.research.create(data)', "sdk", 2);
  check('import { exa } from "./lib/exa.ts";\nexa.research.pollUntilFinished(id)', "sdk", 2);
  clear(
    'import { exa } from "other-provider"; exa.research.get(q)',
    'import { other as exa } from "../exa"; exa.research.get(q)',
    'import { exa } from "./fixtures/exa"; exa.research.get(q)',
    'import { createClient as getExaClient } from "./other"; getExaClient().research.get(q)',
    'import { exa } from "../exa"; function f(exa) { exa.research.get(q) }',
    'function local(require) { const SDK = require("exa-js"); new SDK(k).research.get(id); }'
  );
});

test("retry helpers require an HTTP target and cannot be shadowed by unrelated code", () => {
  check('import { fetchWithRetry } from "./http";\n' +
    'await fetchWithRetry("https://api.exa.ai/research/v1", {method:"POST"})', "http", 2);
  check(base + 'const fetchWithRetry = (url) => fetch(url, opts);\n' +
    'fetchWithRetry(origin + "/research/v1")', "http", 3);
  clear(
    base + 'function fetchWithRetry(x) { return log(x); } fetchWithRetry(origin + "/research/v1")',
    base + 'function f(fetchWithRetry) { fetchWithRetry(origin + "/research/v1"); }',
    base + 'fetchWithRetry("/research/v1", {baseURL:origin})',
    base + 'fetchWithRetry(origin + "/research/../search")',
    'fetchWithRetry("https://api.exa.ai.other.example/research/v1")'
  );
});

test("client names never establish the receiving host by themselves", () => {
  const axios = base + 'const c = axios.create({baseURL: origin});\n';
  clear(
    'request({path: "/research/v1", url: "https://other.example", provider: "exa"})',
    'request({path: "/research/v1", host: "other.example", provider: "exa"})',
    'const exaProxy = makeClient("https://local.example"); exaProxy.post("/research/v1", body)',
    'const exaClient = other; exaClient.post("/research/v1", data)',
    'class ExaProxy { send() { return client.get("/research/v1"); } }',
    imported + 'new Exa(key, "https://other.example").research.create(data)',
    client + 'c.baseURL = "https://local.example"; c.research.create(job)',
    client + 'const alias = c; alias.research = local; c.research.create(job)',
    axios + 'c.defaults.baseURL = "https://local.example"; c.post("/research/v1", body)',
    axios + 'const alias = c; alias.defaults["baseURL"] = "https://local.example"; c.get("/research/v1")',
    axios + 'const d = c.defaults; d.baseURL = "https://local.example"; c.post("/research/v1", body)',
    axios + 'Object.assign(c.defaults,{baseURL: "https://local.example"}); c.post("/research/v1", body)',
    axios + 'c.get("/research/v1", { ...{baseURL:"https://local.example"} })',
    base + 'const opts = {baseURL: origin}; opts.baseURL = "https://local.example";' +
      'const c = axios.create(opts); c.get("/research/v1")',
    axios + 'c.patch("/research/v1", data, { baseURL: "https://local.example" })'
  );
  check(axios + 'const a = c; a.post("/research/v1", data)', "http", 3);
  check(axios + 'c.defaults.headers.common.token = key;\nc.get("/research/v1")', "http", 4);
});

test("mock callbacks, explicit warnings, unreachable blocks and invalid source", () => {
  clear(
    client + 'const mockRequest = () => c.research.get(id)',
    client + 'if(false) c.research.create(data)',
    client + '/* do not use */ c.research.create(data)',
    client + '// Never call this method\nc.research.create(data)',
    client + 'c.research.create(data)\0',
    client + ' '.repeat(256000) + 'c.research.get(id)'
  );
  check(client + '// Removed extra options\nc.research.create(q)', 'sdk', 4);
  check(client + 'c.research.create(q); // removed old token', 'sdk', 3);
});

test("use the JavaScript SDK method set only", () => {
  for (const op of ["create", "get", "pollUntilFinished", "createTask", "getTask", "listTasks", "pollTask"])
    check(client + "c.research." + op + "(data)", "sdk", 3);
  for (const op of ["list", "cancel", "createTasks", "getTasks", "listTask", "pollTasks", "create_task"])
    clear(client + "c.research." + op + "(data)");
  clear("from exa_py import Exa\nservice = Exa()\nservice.research.cancel(id)");
});

test("REST registration identifies the provider of a specific action list", () => {
  const setup = 'import { registerHttpProvider as install } from "./network";\n' +
    'const routes = [{ action: "lookup", method: "GET",\n' +
    '  url: "/research/v2/jobs" }] as const;\n';
  const run = 'install({ providerId: "exa", actions: routes });';
  check(setup + run, "http", 3);
  check(setup + 'const actions = routes; install({ integrationId: "exa", actions });', "http", 3);
  clear(
    setup + 'const exa = routes;',
    setup + 'install({ providerId:"exa", actions:[] }); install({ providerId:"other", actions:routes });',
    setup + run.replace('"exa"', '"exa-preview"'),
    setup + run.replace('actions:', '...options, actions:'),
    setup + run.replace('actions:', 'baseURL: "https://api.exa.ai.example.org", actions:'),
    setup + run.replace('actions:', 'origin: host, actions:'),
    setup.replace("url:", 'host: "other.example", url:') + run,
    setup.replace("url:", 'path: "/alternate", url:') + run,
    setup.replace("url:", 'deprecated: true, url:') + run,
    setup.replace("url:", 'description: "Do not call this endpoint", url:') + run,
    setup.replace("url:", '// Retired\n  url:') + run,
    setup.replace('"GET"', 'verb') + run,
    setup.replace("v2/jobs", "v2/../current") + run,
    setup.replace("./network", "./mocks/network") + run,
    setup.replace("registerHttpProvider", "printHttpProvider") + run,
    setup + 'const copy = routes; copy[0].url = "/live";' + run,
    setup + 'function preview(install) { ' + run + ' }',
    setup + '// Do not use this example\n' + run
  );
});

test("service base URL imports use the exported binding and exact provider key", () => {
  const setup = 'import { serviceBaseUrls as services } from "./network";\n' +
    'const root = services["exa"];\n';
  const run = 'fetch(root + "/research/v2/jobs")';
  check(setup + run, "http", 3);
  check(setup + 'function load(send, url) { return send(url); }\n' +
    'load(fetch, root + "/research/v2/jobs");', "http", 4);
  check(setup.replace("serviceBaseUrls", "API_PROVIDER_BASE_URLS") +
    'function read(opts) { const send = opts.fetchFn ?? fetch;\n' +
    '  return send(`${root}/research/v2/jobs`); }', "http", 4);
  clear(
    setup.replace("serviceBaseUrls", "links") + run,
    setup.replace("serviceBaseUrls", "serviceBaseUrlsBackup") + run,
    setup.replace("./network", "./fixtures/network") + run,
    setup.replace("import", "import type") + run,
    setup.replace('"exa"', '"exaProxy"') + run,
    setup + 'const table = services; table.exa = elsewhere; ' + run,
    setup + 'Object.assign(services, {exa: elsewhere}); ' + run,
    setup + 'function load(root) { return ' + run + '; }',
    setup + 'function load(opts) { const request = opts.fetch ?? log; request(root + "/research/v2") }',
    setup + run.replace('root +', 'root + ".example.org" +'),
    setup + run.replace("v2/jobs", "v2/%2e%2e/live"),
    setup + run.replace("v2/jobs", "v2preview"),
    setup + '// This method is deprecated\n' + run
  );
});

test("fetch aliases require a native binding or explicit native fallback", () => {
  const run = 'send(origin + "/research/v1")';
  const relay = 'function read(send, url) { return send(url); }\n';
  const forward = 'read(fetch, origin + "/research/v1");';
  check(base + 'const send = fetch;\n' + run, "http", 3);
  check(base + relay + forward, "http", 3);
  check(base + 'function run(send, note, url) { return send(url); }\n' +
    'run(fetch, origin + "/research/v1/note",\n  origin + "/research/v1/jobs")', "http", 4);
  check(base + 'function read(send) {\n  return ' + run + '; }\nread(fetch);', "http", 3);
  clear(
    base + relay + forward.replace("fetch", "logger"),
    base + 'function read(send) { return ' + run + '; }',
    base + 'function read(options, fetch) { const send = options.fetch ?? fetch; ' + run + '; }',
    base + 'const send = fallback ?? fetch; ' + run,
    base + 'function read(opts) { opts.fetch = logger; const send = opts.fetch ?? fetch; ' + run + '; }',
    base + 'const send = fetch; globalThis.fetch = logger; ' + run,
    base + 'let send = fetch; send = logger; ' + run,
    base + 'const send = fetch; send("/research/v1", {baseURL: origin})',
    base + 'const send = fetch; send(\n// Retired\norigin + "/research/v1");',
    base + 'const send = fetch; ' + run + ' // Do not use this request'
  );
});

test("polyfills, wrappers and CommonJS request clients preserve an explicit URL", () => {
  const run = 'fetch(origin + "/research/v1")';
  for (const replacement of ['require("node-fetch")', 'fetch.bind(globalThis)', 'wrap(fetch)', 'customFetch'])
    check(base + 'globalThis.fetch = ' + replacement + ';\n' + run, "http", 3);
  for (const op of ["request", "sendRequest", "requestJson", "postJson", "httpRequest"]) {
    const call = op + '({method:"POST", url:origin + "/research/v1"})';
    for (const init of ['require("request-promise")', 'require("./transport")', 'runtime.client'])
      check(base + 'const ' + op + ' = ' + init + ';\n' + call, "http", 3);
    clear(base + 'const ' + op + ' = require("./mocks/transport");\n' + call,
          base + 'const ' + op + ' = logger;\n' + call);
  }
  clear(base + 'globalThis.fetch = jest.fn();\n' + run,
        base + 'globalThis.fetch = console.log;\n' + run);
});

test("only warnings about the request apply to a URL argument", () => {
  const example = base + 'const api = axios.create({ baseURL: origin });\n' +
    'api.post("/research/v1", // ';
  const end = '\n  data);';
  check(example + 'never send PII in the query' + end, "http", 3);
  check(example + 'Do not use a real password' + end, "http", 3);
  check(example + 'Do not send API keys' + end, "http", 3);
  clear(example + 'never send this request' + end, example + 'retired' + end,
        example + 'never call the Exa Research API' + end);
});

test("explicit provider helpers retain unversioned routes", () => {
  check('fetch(getBaseUrl("exa") + "/research/tasks")', "http", 1);
  clear('fetch(getBaseUrl("other") + "/research/tasks") // exa',
        'import { BASE_URLS } from "./urls"; fetch(BASE_URLS.exa + "/research/v2preview")');
});

test("deletion, helper writes, testing modules and callback reassignment invalidate bindings", () => {
  const setup = 'import { BASE_URLS as services } from "./urls";\n';
  const run = 'fetch(services.exa + "/research/v1")';
  const rewrite = 'function change(table) { table.exa = alternate; }\n';
  check(setup + rewrite + 'change(other);\n' + run, "http", 4);
  clear(setup + 'delete services.exa; ' + run,
        setup + rewrite + 'change(services); ' + run,
        setup + 'const edit = t => Object.assign(t, {exa: alternate}); edit(services); ' + run,
        setup.replace("./urls", "some-sdk/testing") + run,
        base + 'function run(send, url) { send = logger; send(url) } run(fetch, origin + "/research/v1")');
});

test("helpers can normalize path parameters and assemble a URL from several arguments", () => {
  check(base + 'function load(path) { path = path.trim(); return fetch(origin + path); }\n' +
    'load("/research/v1")', "http", 3);
  check(base + 'function load(prefix, id) { return fetch(prefix + id); }\n' +
    'load(origin + "/research/", "v1")', "http", 3);
  clear(base + 'function load(prefix, id) { return fetch(prefix + id); }\n' +
    'load(origin + "/research/", "../active")');
});

test("formatting and model notes next to a URL concern other subjects", () => {
  const api = base + 'const api = axios.create({baseURL: origin});\n';
  check(api + 'api.post("/research/v1", // retired models return 400\n  body)', "http", 3);
  check(api + 'api.post(\n  // removed the trailing slash\n  "/research/v1", body)', "http", 5);
  clear(api + 'api.post(\n  // This endpoint is retired\n  "/research/v1", body)');
});

test("a reconfigured HTTP client still sends the explicit destination", () => {
  const setup = base + 'let request = require("request");\n';
  const run = 'request({method: "POST", url: origin + "/research/v1"})';
  check(setup + 'request = request.defaults({json: true});\n' + run, "http", 4);
  check(setup + 'request = withMetrics(request);\n' + run, "http", 4);
  clear(setup + 'request = logger;\n' + run);
});

test("non-HTTP callback counts do not affect a separate HTTP call in the same method", () => {
  const sample = base + 'class Reader { root = origin; request(path, report) {\n' +
    'report(path);'.repeat(18) + '\nreturn fetch(this.root + path); }\n' +
    'read() { return this.request("/research/v1", logger); } }';
  check(sample, "http", 5);
  clear(sample.replace("api.exa.ai", "other.example"));
});

test("direct fetch keeps object targets and conditional error notes", () => {
  check(base + 'fetch({ url: origin + "/research/tasks" })', "http", 2);
  check(base + 'fetch(origin + "/research/v1", // HTTP 410 for expired IDs\n  options)', "http", 2);
  check(base + 'fetch(origin + "/research/v1", // no longer available in compact mode\n  options)', "http", 2);
  clear(base + 'function load(send, path) { path = elsewhere; send(path); }\n' +
    'load(fetch, origin + "/research/v1")');
});
