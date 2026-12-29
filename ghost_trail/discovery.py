"""Optional Exa Search integration. Each live invocation sends one request."""
import json
import math
import os
from urllib.parse import urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .clients import validate_compiler
from .rules import RULES, inspect_document


SEARCH = "https://api.exa.ai/search"
MAX_CHARACTERS = {"exa": 150_000, "slack": 25_000}
QUERIES = {
    "exa": {
        "en": "How do I start a background research task with Exa and retrieve the report?",
        "es": "¿Cómo inicio una investigación en segundo plano con Exa y recupero el informe?",
    },
    "slack": {
        "en": "How can I send a PDF to a Slack channel using curl and a bot token?",
        "es": "¿Cómo envío un PDF a un canal de Slack con curl y el token de un bot?",
    },
}


class NoRedirect(HTTPRedirectHandler):
    """Do not forward requests carrying credentials to another URL."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request_body(provider, language, mode):
    if mode not in ("lite", "auto"):
        raise ValueError("Choose lite or auto.")
    return {
        "query": QUERIES[provider][language],
        "type": mode,
        "numResults": 5,
        "contents": {"text": {"maxCharacters": MAX_CHARACTERS[provider]}},
    }


def public_url(value):
    """Keep only the origin and path of an HTTPS result."""
    if not isinstance(value, str) or any(ord(c) < 33 for c in value):
        return None
    try:
        url = urlsplit(value)
        if url.scheme != "https" or not url.hostname or "@" in url.netloc or "\\" in url.netloc:
            return None
        return urlunsplit(("https", url.netloc, url.path, "", ""))
    except ValueError:
        return None


def review_results(data, provider, *, typescript=None):
    if not isinstance(data, dict) or not isinstance(data.get("results"), list):
        raise ValueError("Invalid search response.")
    rows = []
    for rank, item in enumerate(data["results"][:5], 1):
        item = item if isinstance(item, dict) else {}
        url = public_url(item.get("url"))
        text = item.get("text")
        if isinstance(text, str):
            text = text[:MAX_CHARACTERS[provider]]
        status = "unavailable"
        if url and isinstance(text, str) and text.strip():
            result = inspect_document(text, rule=RULES[provider], typescript=typescript)
            status = result["status"]
        row = {"rank": rank, "url": url, "status": status}
        if isinstance(text, str) and len(text) == MAX_CHARACTERS[provider]:
            row["at_limit"] = True
        rows.append(row)

    cost = data.get("costDollars")
    total = cost.get("total") if isinstance(cost, dict) else None
    if type(total) not in (int, float) or not 0 <= total < math.inf:
        total = None
    return {"provider": provider, "results": rows, "reported_usd": total}


def discover(provider, language, mode, *, opener=None, typescript=None):
    if typescript is not None:
        validate_compiler(typescript)
    payload = request_body(provider, language, mode)
    key = os.environ.get("EXA_API_KEY", "").strip()
    if not key:
        raise ValueError("Set EXA_API_KEY in your environment or omit --live.")
    request = Request(
        SEARCH,
        data=json.dumps(payload).encode(),
        headers={"x-api-key": key, "Content-Type": "application/json"},
        method="POST",
    )
    client = opener or build_opener(NoRedirect)
    with client.open(request, timeout=30) as response:
        content = response.read(10_000_001)
    if len(content) > 10_000_000:
        raise ValueError("Search response exceeds the 10 MB limit.")
    return review_results(json.loads(content), provider, typescript=typescript)
