"""Resolve a bounded subset of JavaScript and TypeScript request expressions."""
import re
from collections import Counter
from typing import NamedTuple


# Keep strings intact so comments, examples in strings and ordinary property
# accesses cannot register as calls. Unknown expressions are never evaluated.
TOKEN = re.compile(
    r"""//[^\n]*|/\*[\s\S]*?(?:\*/|\Z)|"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*'|"""
    r"""`(?:[^`\\]|\\[\s\S])*`|/(?:[^/\\\n]|\\.)+/[gimsyu]*|[\w$]+|=>|===?|[+*/?-]=|\S"""
)
NAME = re.compile(r"[a-zA-Z_$][\w$]*")
INTERPOLATION = re.compile(r"\$\{((?:this\.)?[\w$]+)\}")
PARAMETER = re.compile(r"\0(\d+)\0")
ORIGIN = re.compile(r"https?://[^/{}\x00?#]+", re.I)
METHODS = {"get", "post", "put", "patch", "delete", "head"}


class _Value(NamedTuple):
    text: str
    joined: bool = False


def _expression(words, i, lookup):
    """Read a string, variable, template or a sum of those terms."""
    parts = []
    joined = False
    while len(parts) < 16:
        word = words[i]
        i += 1
        if word[0] in "'\"`":
            if word[-1] != word[0] or len(word) < 2 or "\\" in word or len(word) > 2048:
                return None, i
            value = word[1:-1]
            if word[0] == "`" and "${" in value:
                if value.count("${") > 16:
                    return None, i

                def replace(match):
                    known = lookup(match[1])
                    return known.text if known else "{}"

                value = INTERPOLATION.sub(replace, value)
                if "${" in value:
                    return None, i
                joined = True
        elif NAME.fullmatch(word):
            if word == "this" and words[i] == ".":
                word += "." + words[i + 1]
                i += 2
            bound = lookup(word)
            value = bound.text if bound else "{}"
            joined |= bool(bound and bound.joined)
        else:
            return None, i
        if len(value) > 2048:
            return None, i
        parts.append(value)
        if words[i] != "+":
            value = "".join(parts)
            if len(value) <= 2048:
                return _Value(value, joined or len(parts) > 1), i
            break
        i += 1
    return None, i


def _parameters(words, i):
    """Describe a simple function header ending immediately before a block."""
    arrow = i and words[i - 1] == "=>"
    if arrow:
        i -= 1
        if i and NAME.fullmatch(words[i - 1]) and words[i - 2] != ":":
            return None, [words[i - 1]]
    # Simple TS return types, including Promise<T>.
    if i >= 3 and words[i - 3:i - 1] == [")", ":"]:
        i -= 2
    elif i >= 6 and words[i - 6:i - 4] == [")", ":"] and words[i - 1] == ">":
        i -= 5
    if not i or words[i - 1] != ")":
        return None, ()
    depth = 1
    for start in range(i - 2, max(-1, i - 64), -1):
        depth += (words[start] == ")") - (words[start] == "(")
        if not depth:
            break
    else:
        return None, ()
    if words[start - 1] in ("if", "for", "while", "switch"):
        return None, ()
    args = words[start + 1:i - 1]
    if any(token in ("{", "[", "(", "=") for token in args):
        return None, [token for token in args if NAME.fullmatch(token)]
    params = [words[j] for j in range(start + 1, i - 1) if words[j - 1] in (",", "(")]
    if start >= 3 and words[start - 3] == "<" and words[start - 1] == ">":
        start -= 3
    name = words[start - 1] if start >= 2 and words[start - 2] == "function" else None
    if words[start - 1] == "constructor":
        name = "constructor"
    if arrow:
        start -= int(words[start - 1] == "async")
        if start >= 3 and words[start - 3] == "const" and words[start - 1] == "=":
            name = words[start - 2]
    return name, params


class _Scope:
    def __init__(self, function=None, params=(), class_body=False):
        self.function = function
        self.class_body = class_body
        self.helpers = {}
        # NUL cannot occur in the accepted source. Mark direct parameter reads
        # to distinguish forwarding a path from passing unrelated request data.
        self.bindings = {p: _Value("\0" + str(k) + "\0") if function else None
                         for k, p in enumerate(params)}

    def bind(self, name, value):
        self.bindings[name] = value
        self.helpers.pop(name, None)


def resolve(text):
    """Yield (call offset, target offset, URL, exclusive call end) for joined targets."""
    if not ("fetch" in text or "axios" in text) or "://" not in text or "\0" in text:
        return
    words, offsets, ends, opened = [], [], {}, []
    for token in TOKEN.finditer(text):
        word = token[0]
        if word.startswith(("//", "/*")):
            continue
        if word in ("'", '"', "`") or len(words) >= 50000:
            return
        if word == "(":
            opened.append(len(words))
        elif word == ")" and opened:
            ends[opened.pop()] = token.end()
        words.append(word)
        offsets.append(token.start())
    size = len(words)
    words.extend([";"] * 8)
    offsets.extend([len(text)] * 8)

    scopes = [_Scope()]
    # Expression-bodied arrows have no block to delimit their shadowing.
    shadowed = set()
    writes = Counter()
    for i in range(size):
        if words[i] in ("globalThis", "global", "window") and words[i+1:i+4] == [".", "fetch", "="]:
            shadowed.add("fetch")
        if words[i] == "this" and words[i + 1] == "." and words[i + 3] in ("=", "+="):
            writes["this." + words[i + 2]] += 1

    def owner(name):
        for scope in reversed(scopes):
            if name in scope.bindings:
                return scope
            if name.startswith("this.") and scope.class_body:
                break
        return None

    def lookup(name):
        scope = owner(name)
        if scope and name not in shadowed:
            return scope.bindings[name]
        return None

    def read(i):
        if words[i:i + 3] != ["new", "URL", "("]:
            return _expression(words, i, lookup)
        # Only a root-relative route and a bare origin have unambiguous
        # semantics here. A leading // can select a different provider.
        route, comma = _expression(words, i + 3, lookup)
        if (owner("URL") or "URL" in shadowed or not route or not route.text.startswith("/")
                or route.text.startswith("//") or words[comma] != ","):
            return None, comma
        base, end = _expression(words, comma + 1, lookup)
        if not base or words[end] != ")" or not ORIGIN.fullmatch(base.text.rstrip("/")):
            return None, end
        return _Value(base.text.rstrip("/") + route.text, True), end + 1

    for i in range(size):
        word = words[i]
        current = scopes[-1]
        if word == "=>" and words[i + 1] != "{":
            shadowed.update(_parameters(words, i + 1)[1])
        if word == "{":
            if len(scopes) >= 64:
                return
            name, params = _parameters(words, i)
            if name:
                current.bind(name, None)
            scopes.append(_Scope(name, params, i >= 2 and words[i - 2] == "class"))
            continue
        if word == "}":
            if len(scopes) == 1:
                return
            scopes.pop()
            continue

        field = (word == "this" and words[i + 1] == "." and current.function == "constructor"
                 and scopes[-2].class_body and words[i + 3] == "=")
        if field or word in ("const", "let", "var") or (word == "readonly" and current.class_body):
            name = words[i + (2 if field else 1)]
            if not NAME.fullmatch(name):
                continue
            if field or word == "readonly":
                name = "this." + name
            start = i + (3 if field else 2)
            if words[start:start + 2] == [":", "string"]:
                start += 2
            value = None
            if word not in ("let", "var") and words[start] == "=" and writes[name] <= int(field):
                value, end = read(start + 1)
                gap = text[offsets[end - 1] + len(words[end - 1]):offsets[end]]
                if words[end] not in (";", "}") and ("\n" not in gap or words[end] in (".", "?", "[", "(")):
                    value = None
            (scopes[-2] if field else current).bind(name, value)
            continue

        if not NAME.fullmatch(word) or words[i - 1] in (".", "function", "new"):
            continue
        if words[i - 1] not in ("const", "let", "var", "readonly") and words[i + 1] in ("=", "+="):
            (owner(word) or current).bind(word, None)
            continue

        pos = i + 1
        helper = None
        if word in shadowed:
            continue
        if word in ("fetch", "axios"):
            if owner(word):
                continue
            if word == "axios" and words[pos] == "." and words[pos + 1] in METHODS:
                pos += 2
        if words[pos] == "<" and NAME.fullmatch(words[pos + 1]) and words[pos + 2] == ">":
            pos += 3
        if word not in ("fetch", "axios"):
            if words[pos] != "(":
                continue
            scope = owner(word)
            helper = scope.helpers.get(word) if scope else None
            if not helper:
                continue
        if words[pos] != "(":
            continue
        call_end = ends.get(pos)
        pos += 1
        if helper:
            index, template = helper
            for _ in range(index):
                _, pos = read(pos)
                if words[pos] != ",":
                    break
                pos += 1
            else:
                value, end = read(pos)
                if value and words[end] in (",", ")") and value.text.startswith("/"):
                    url = template.replace("\0" + str(index) + "\0", value.text)
                    yield offsets[i], offsets[pos], PARAMETER.sub("{}", url), call_end
            continue
        value, end = read(pos)
        if not value or not value.joined or words[end] not in (",", ")"):
            continue
        url = value.text
        origin = ORIGIN.match(url)
        if not origin:
            continue
        path = url[origin.end():]
        param = PARAMETER.fullmatch(path)
        if param and current.function:
            # Only a direct path parameter may make a function into a known sink.
            scopes[-2].helpers[current.function] = int(param[1]), url
        elif path.startswith("/"):
            yield offsets[i], offsets[pos], PARAMETER.sub("{}", url), call_end
