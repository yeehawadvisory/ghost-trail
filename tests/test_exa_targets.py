import unittest

from ghost_trail import SLACK, inspect_document


GO = "package exa\n"
REQUEST = 'c.newRequest(ctx, http.MethodPost, "research/v1", payload)'
CONFIG = (
    "import { Settings } from './settings';\n"
    "const api = axios.create({\n"
    "  baseURL: Settings.BASE_URL,\n"
    "  headers: {'x-api-key': process.env.EXA_API_KEY}\n"
    "});\n"
)
POST = "api.post<Job>(\n    Settings.ENDPOINTS.RESEARCH_TASKS, data)"
GET = 'api.get(`${Settings.ENDPOINTS.RESEARCH_TASKS}/${id}`)'


class ExaTargets(unittest.TestCase):
    def test_research_requests(self):
        for setup, call in (
            (GO, REQUEST),
            (GO, 'service.c.newRequest(ctx, http.MethodGet, "/research/v0/tasks", nil)'),
            (CONFIG, POST),
            (CONFIG, GET),
        ):
            with self.subTest(call=call):
                text = setup + call
                hit, = inspect_document(text)["matches"]
                self.assertEqual((hit["decision"], hit["offset"]), ("review", len(setup)))
                self.assertEqual(inspect_document(text, rule=SLACK)["status"], "clear")
                for example in ("Never use " + call, call + " // Deprecated", "// Deprecated\n" + call):
                    self.assertEqual(inspect_document(setup + example)["status"], "history")

    def test_go_requires_package_and_request_target(self):
        for text in (
            REQUEST,
            "package other\n" + REQUEST,
            GO + "```\n```go\n" + REQUEST,
            GO + REQUEST.replace("research/v1", "agent/runs"),
            GO + REQUEST.replace("research/v1", "https://example.org/research/v1"),
            GO + REQUEST.replace("c.", "mock."),
            GO + 'c.newRequest(ctx, http.MethodPost, "search", "research/v1")',
        ):
            with self.subTest(text=text):
                self.assertEqual(inspect_document(text)["status"], "clear")

    def test_go_path_without_a_package_in_context(self):
        call = REQUEST.replace("research/v1", "/research/v1")
        self.assertEqual(inspect_document(call)["status"], "clear")
        get = 's.client.newRequest(ctx, http.MethodGet, "/research/v1/tasks", nil)'
        for source in (call, "package main\n" + call, "package client\nreq, err := " + call,
                       get, "package other\n" + get):
            hit, = inspect_document(source, provider_context=True)["matches"]
            self.assertEqual((hit["decision"], hit["offset"]), ("unclear", source.index("/research")))
        self.assertEqual(inspect_document(GO + call, provider_context=True)["status"], "review")

    def test_axios_requires_matching_client_and_config(self):
        for text in (
            POST,
            CONFIG.replace("EXA_API_KEY", "OTHER_API_KEY") + POST,
            CONFIG.replace("Settings.BASE_URL", "'https://example.org'") + POST,
            CONFIG + POST.replace("Settings", "Other"),
            CONFIG + POST.replace("api.post", "other.post"),
            CONFIG + "api = other;\n" + POST,
            CONFIG + "api.post('/search', Settings.ENDPOINTS.RESEARCH_TASKS)",
            CONFIG + "api.post(Settings.ENDPOINTS.RESEARCH_TASKS_V2, data)",
            CONFIG + "const path = Settings.ENDPOINTS.RESEARCH_TASKS;",
        ):
            with self.subTest(text=text):
                self.assertEqual(inspect_document(text)["status"], "clear")
