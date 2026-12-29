import unittest

from ghost_trail import SLACK, inspect_document


URL = "https://slack.com/api/files.upload"


class RemovalScope(unittest.TestCase):
    def test_subject_of_removal(self):
        for subject in ("API rate limit", "API token", "method restriction", "endpoint quota"):
            with self.subTest(subject=subject):
                text = f"Use POST {URL} after the {subject} is removed."
                hit, = inspect_document(text, rule=SLACK)["matches"]
                self.assertEqual((hit["decision"], hit["cue"]), ("review", "POST"))
        text = f"The files.upload API is being removed: POST {URL}"
        self.assertEqual(inspect_document(text, rule=SLACK)["status"], "history")

    def test_comment_is_not_a_route(self):
        for options in ("", ", options"):
            with self.subTest(options=options):
                text = f'axios.post("{URL}"{options}) // removed extra options'
                self.assertEqual(inspect_document(text, rule=SLACK)["status"], "review")

    def test_shared_and_singular_notices(self):
        for text, expected in (
            (f"Usa POST {URL}, GET /antiguo fue eliminado.", "review"),
            (f"Use POST {URL}, GET /legacy was removed.", "review"),
            (f"POST {URL} y POST /legacy fueron eliminados.", "history"),
            (f"POST {URL} and GET /legacy were removed.", "history"),
            (f"POST {URL} fue eliminado.", "history"),
        ):
            with self.subTest(text=text):
                self.assertEqual(inspect_document(text, rule=SLACK)["status"], expected)

    def test_warning_before_assignment(self):
        call = f'requests.post("{URL}")'
        for prefix in ("response = ", ""):
            with self.subTest(prefix=prefix):
                text = f"Warning: this endpoint is deprecated — `{prefix}{call}`"
                result = inspect_document(text, rule=SLACK)
                self.assertEqual(result["status"], "history")
                self.assertEqual(result["matches"][0]["cue"], "deprecated")
        for name in ("retired", "removed: Response", "retired: Response", 'removed: "Response"',
                     "retired: 'http.Response'", 'removed: dict[str, "Response"]'):
            with self.subTest(name=name):
                self.assertEqual(inspect_document(f"{name} = {call}", rule=SLACK)["status"], "review")

    def test_typescript_response_types(self):
        for name in ("deprecated", "obsoleto", "retired", "removed"):
            for annotation in ("Promise<Response>", "Promise<Result<string, Response>>"):
                with self.subTest(name=name, annotation=annotation):
                    text = f'const {name}: {annotation} = fetch("{URL}", opts)'
                    self.assertEqual(inspect_document(text, rule=SLACK)["status"], "review")
