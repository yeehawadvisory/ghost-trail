"""Resolve request targets within one source file or Markdown example at a time."""
import re
from typing import NamedTuple

from . import js_requests, python_requests


class Target(NamedTuple):
    start: int
    argument: int
    end: int
    path: str


_FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,})([^\n]*)$", re.M)
_PYTHON = {"python", "py", "python3"}
_JS = {"js", "javascript", "jsx", "ts", "typescript", "tsx", "mjs"}
_MAX_SOURCE = 256_000


def _blocks(text):
    opening = None
    for marker in _FENCE.finditer(text):
        if opening is None:
            # A single-line span is not the start of a new snippet.
            if marker[1] not in marker[2]:
                opening = marker
                language = marker[2].strip().split(" ", 1)[0].lower()
        elif marker[1].startswith(opening[1]) and not marker[2].strip():
            yield opening.end() + 1, marker.start(), language
            opening = None
    if opening is not None:
        yield opening.end() + 1, len(text), language
    elif not _FENCE.search(text):
        yield 0, len(text), ""


def _path(url, host):
    """Match the authority exactly. Never expose a reconstructed URL in the report."""
    match = re.fullmatch(r"(https?)://([^/?#]+)(/[^?#]*)(?:[?#].*)?", url, re.I)
    if not match:
        return None
    port = ":443" if match[1].lower() == "https" else ":80"
    if match[2].lower() not in (host, host + port):
        return None
    if "\\" in match[3] or ".." in match[3].split("/"):
        return None
    return match[3]


def resolve_targets(text, rule):
    """Yield each proven request once, with offsets into the original document."""
    if rule.host not in text.lower():
        return
    for offset, stop, language in _blocks(text):
        if stop - offset > _MAX_SOURCE:
            continue
        source = text[offset:stop]
        if rule.host not in source.lower():
            continue
        seen = set()
        for languages, reader in ((_PYTHON, python_requests), (_JS, js_requests)):
            if language and language not in languages:
                continue
            for call, arg, url, end in reader.resolve(source):
                path = _path(url, rule.host)
                if path and rule.matches_path(path) and (call, arg) not in seen:
                    seen.add((call, arg))
                    yield Target(offset + call, offset + arg, offset + (end or arg), path)
