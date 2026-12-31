import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from ghost_trail import Rule, inspect_document
from ghost_trail.__main__ import main


SKY = Path(__file__).resolve().parents[1] / "examples" / "sky"


class Quickstart(unittest.TestCase):
    def test_guide_and_migration_note(self):
        rule_file = SKY / "rule.json"
        rule = Rule(**json.loads(rule_file.read_text(encoding="utf8")))
        for file, status, line, cue in (
            ("before.md", "review", 6, "GET"),
            ("after.md", "history", 9, "Do not use GET"),
        ):
            with self.subTest(file=file):
                guide = SKY / file
                text = guide.read_text(encoding="utf8")
                argv = ["ghost_trail", "check", "--rule", str(rule_file), str(guide)]
                output = io.StringIO()
                with patch.object(sys, "argv", argv), redirect_stdout(output):
                    with patch("socket.socket.connect", side_effect=AssertionError):
                        self.assertEqual(main(), 0)
                        report = inspect_document(text, rule=rule)
                self.assertEqual(json.loads(output.getvalue()), report)
                self.assertEqual(report["status"], status)
                self.assertEqual(report["matches"], [{
                    "path": rule.path,
                    "offset": text.index("https://api.example.org/v1/constellations"),
                    "line": line,
                    "decision": status,
                    "cue": cue,
                }])

    def test_replacement_alone_is_clear(self):
        rule = Rule(host="api.example.org", path="/v1/constellations")
        self.assertEqual(
            inspect_document("GET https://api.example.org/v2/constellations", rule=rule),
            {"status": "clear", "matches": []},
        )
