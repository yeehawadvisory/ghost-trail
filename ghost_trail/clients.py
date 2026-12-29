"""Find additional Exa requests within individual code examples."""
from bisect import bisect_right
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import textwrap

from . import python_clients
from .targets import _blocks, _PYTHON, _JS, _MAX_SOURCE


# Only apply a continuation to a commented request, never to executable code.
_GONE = re.compile(
    r"^[ \t]*(?://|#)[ \t]*[*':\x60 ]*"
    r"(?:(?:answers?|returns?|responds? with|received|devuelve|responde con)[ \t]+"
    r"[*':\x60 ]*(?:HTTP/?[\d.]*[ \t]+)?410\b(?![*\x60 ]*(?:requests?|bytes?|calls?)\b)"
    r"|HTTP/?[\d.]*[ \t]+410\b)", re.I
)
_WARNING = re.compile(
    r"^\s*[#>*_-]*\s*(?:(?:warning|note|aviso):\s*)?"
    r"(?:(?:do not|don['’]t|never)\s+(?:use|send|run|call|copy)\s+"
    r"(?:this|the following)\s+(?:request|code|example|endpoint)"
    r"|(?:this\s+|(?:(?:the|exa)\s+)?research\s+)(?:endpoint|api|method|request)\s+"
    r"(?:has been|is|was)\s+(?:retired|deprecated|removed)"
    r"|no (?:uses|utilices|envíes|ejecutes) (?:este|esta|el siguiente|la siguiente)"
    r"\s+(?:ejemplo|solicitud|código|petición|llamada))"
    r"[\s*_.:!]*(?:(?:it uses|this uses) (?:the )?retired (?:API|endpoint)[.!:]*)?$", re.I
)


def validate_compiler(compiler):
    """Check local prerequisites before a search can incur charges."""
    file = Path(compiler)
    if not file.is_absolute() or file.name != "typescript.js" or not file.is_file():
        raise ValueError("Pass the absolute path to a trusted typescript/lib/typescript.js.")
    node = shutil.which("node")
    if not node:
        raise ValueError("JavaScript analysis requires Node.js on PATH.")
    return str(Path(node).resolve()), str(file)


def _js(blocks, compiler):
    """Read all snippets in one Node process. Resolve no imports from snippets."""
    node, file = validate_compiler(compiler)
    directory = Path(__file__).resolve().parent
    env = {"GHOST_TRAIL_TYPESCRIPT": str(file)}
    if os.name == "nt":
        env["SystemRoot"] = os.environ["SystemRoot"]
    try:
        proc = subprocess.run(
            [node, "--max-old-space-size=256", "read_js.cjs"],
            input=json.dumps(blocks).encode("ascii"), env=env, cwd=directory,
            capture_output=True, check=True, timeout=15,
        )
        data = json.loads(proc.stdout)
    except (subprocess.SubprocessError, OSError, ValueError) as exc:
        raise ValueError("JavaScript analysis failed. Check Node.js and the TypeScript path.") from exc
    if not isinstance(data, list) or len(data) != len(blocks):
        raise ValueError("Incomplete JavaScript analysis.")
    return data


def _warning_before(text, start):
    if not start:
        return False
    # Ignore the fence itself and look only at the last nonblank line above it.
    prefix = text[max(0, start - 400):start].rstrip("\n").rpartition("\n")[0]
    return bool(_WARNING.search(prefix.rstrip().rsplit("\n", 1)[-1]))


def _additional(text, examples, compiler):
    typescript = []
    for start, end, language, warned in examples:
        if warned or end - start > _MAX_SOURCE:
            continue
        source = text[start:end]
        if "research" not in source.lower():
            continue
        if not language or language in _PYTHON:
            for hit in python_clients.detect(textwrap.dedent(source)):
                yield start, hit
        if compiler is not None and (not language or language in _JS):
            typescript.append((start, source))
    if typescript:
        results = _js([s for _, s in typescript], compiler)
        for (start, _), hits in zip(typescript, results):
            for hit in hits:
                yield start, hit


def add_clients(text, hits, compiler):
    """Merge inferred sites with direct matches, preserving retirement context."""
    if "research" not in text.lower():
        return
    examples = [(a, b, lang, _warning_before(text, a)) for a, b, lang in _blocks(text)]
    starts = [a for a, _, _, _ in examples]
    for hit in hits:
        if hit["decision"] != "review":
            continue
        pos = hit["offset"]
        i = bisect_right(starts, pos) - 1
        if i >= 0 and pos < examples[i][1] and examples[i][3]:
            hit.update(decision="history", cue="warning before example")
            continue
        begin = text.rfind("\n", 0, pos) + 1
        if re.match(r"^[ \t]*(?://|#(?!#))", text[begin:pos]):
            end = text.find("\n", pos)
            if end != -1 and _GONE.match(text[end + 1:end + 150]):
                hit.update(decision="history", cue="retirement response")
    if any(h["decision"] == "review" for h in hits):
        return
    lines = [0] + [m.end() for m in re.finditer("\n", text)]
    protected = {bisect_right(lines, h["offset"]) for h in hits if h["decision"] == "history"}
    extra = {}
    for start, match in _additional(text, examples, compiler):
        line = bisect_right(lines, start) + match["line"] - 1
        if line in protected or line in extra or not 1 <= line <= len(lines):
            continue
        offset = lines[line - 1]
        while offset < len(text) and text[offset] in " \t":
            offset += 1
        extra[line] = {
            "path": "/research/*", "offset": offset, "decision": "review",
            "cue": "Exa SDK client" if match["kind"] == "sdk" else "Exa HTTP client",
        }
    if extra:
        hits[:] = [h for h in hits if bisect_right(lines, h["offset"]) not in extra]
        hits.extend(extra.values())
        hits.sort(key=lambda h: h["offset"])
