"""Check the offline Exa walkthrough against its saved results."""
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch


class Notebook(unittest.TestCase):
    def test_exa_offline(self):
        path = Path(__file__).resolve().parents[1] / "Exa.ipynb"
        notebook = json.loads(path.read_text(encoding="utf-8"))
        cells = [cell for cell in notebook["cells"] if cell["cell_type"] == "code"]
        self.assertEqual([cell["id"] for cell in cells], [
            "excerpt", "evidence", "revise", "compare", "recheck-guide", "try-check", "full-file",
        ])
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(directory.name)
        scope = {}
        offline = patch("socket.socket.connect", side_effect=AssertionError("Unexpected network request"))
        with patch.dict(os.environ, {}, clear=True), offline:
            for cell in cells:
                output = io.StringIO()
                with redirect_stdout(output):
                    exec(compile("".join(cell["source"]), cell["id"], "exec"), scope)
                if cell["id"] == "full-file":
                    # The upstream file is optional and is absent from a clean install.
                    self.assertTrue(output.getvalue().startswith("Optional check skipped."))
                else:
                    saved, = cell["outputs"]
                    self.assertEqual(saved["name"], "stdout")
                    self.assertEqual(output.getvalue(), "".join(saved["text"]), cell["id"])
