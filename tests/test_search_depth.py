import io
import json
import os
import unittest
from unittest.mock import Mock, patch

from ghost_trail.discovery import discover, request_body, review_results


class SearchDepth(unittest.TestCase):
    def test_preview_and_live_request_use_the_same_limit(self):
        preview = request_body("slack", "es", "auto")
        self.assertEqual(preview["contents"]["text"]["maxCharacters"], 25_000)
        opener = Mock()
        item = {"url": "https://example.org/guide?tracking=1",
                "text": "intro\n" * 2000 + "POST https://slack.com/api/files.upload"}
        opener.open.return_value = io.BytesIO(json.dumps({"results": [item]}).encode())
        with patch.dict(os.environ, {"EXA_API_KEY": "unit-test-only"}):
            report = discover("slack", "es", "auto", opener=opener)
        opener.open.assert_called_once()
        self.assertEqual(json.loads(opener.open.call_args.args[0].data), preview)
        self.assertEqual(report["results"], [
            {"rank": 1, "url": "https://example.org/guide", "status": "review"}
        ])

    def test_local_limit_even_if_more_text_is_returned(self):
        call = "POST https://api.exa.ai/research/v1"
        texts = ["é\n" * 6000 + call, "é\n" * 12500 + call, " " * 25000 + call,
                 "é\n" * 75000 + call, " " * 150000 + call]
        items = [{"url": "https://example.org", "text": t} for t in texts]
        result = review_results({"results": items}, "exa")
        self.assertEqual([r["status"] for r in result["results"]],
                         ["review", "review", "review", "clear", "unavailable"])
