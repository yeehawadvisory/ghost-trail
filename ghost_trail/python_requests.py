"""Resolve composed Python request targets without importing or running a guide."""
import ast
from collections import ChainMap, Counter
from io import StringIO
import re
import tokenize
import warnings


FUNCTION = (ast.FunctionDef, ast.AsyncFunctionDef)
SCOPES = FUNCTION + (ast.ClassDef, ast.Lambda, ast.ListComp, ast.DictComp, ast.SetComp, ast.GeneratorExp)
VERBS = {"get", "post", "put", "patch", "delete", "request"}


def _symbol(node, env):
    """Resolve an imported name, including an alias or a qualified module."""
    suffix = ""
    while isinstance(node, ast.Attribute):
        suffix = "." + node.attr + suffix
        node = node.value
    root = env.get(node.id) if isinstance(node, ast.Name) else None
    return root + suffix if isinstance(root, str) else ""


def _parts(node, env, depth=0):
    """Keep helper parameters symbolic until the call supplies their values."""
    if depth > 16:
        return (None,)
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return (node.value,)
    if isinstance(node, ast.Name):
        value = env.get(node.id)
        if isinstance(value, tuple):
            return value
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "self":
        return env.get(("self", node.attr), (None,))
    if isinstance(node, ast.FormattedValue) and node.conversion == -1 and not node.format_spec:
        return _parts(node.value, env, depth + 1)
    if (isinstance(node, ast.Call) and _symbol(node.func, env) == "urllib.parse.urljoin"
            and len(node.args) == 2 and not node.keywords):
        base, path = (_parts(arg, env, depth + 1) for arg in node.args)
        if len(base) == len(path) == 1 and isinstance(base[0], str) and isinstance(path[0], str):
            # A root-relative path replaces any base path. A leading // can change the host.
            root = re.fullmatch(r"(https?://[\w.-]+(?::\d+)?)(?:/[^\s]*)?", base[0], re.I)
            if (root and re.fullmatch(r"/(?!/)[^\\\s]*", path[0])
                    and not re.search(r"/\.{1,2}(?:/|$)", path[0])):
                return root[1], path[0]
        return (None,)
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == "rstrip" and len(node.args) == 1 and not node.keywords
            and isinstance(node.args[0], ast.Constant) and node.args[0].value == "/"):
        parts = _parts(node.func.value, env, depth + 1)
        if parts and isinstance(parts[-1], str):
            return parts[:-1] + (parts[-1].rstrip("/"),)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        children = (node.left, node.right)
    elif isinstance(node, ast.JoinedStr):
        children = node.values
    else:
        return (None,)
    result = []
    for child in children:
        result.extend(_parts(child, env, depth + 1))
        if len(result) > 32:
            return (None,)
    return tuple(result)


def _url(parts):
    # Literal URLs are handled by the text scanner. An unknown host or path
    # prefix is never filled in from an unrelated constant in the same file.
    if len(parts) < 2:
        return None
    url = ""
    for part in parts:
        if not isinstance(part, str):
            if not url.endswith("/"):
                return None
            url += "{}"
            break
        if len(url) + len(part) > 4096:
            return None
        url += part
        if "?" in url or "#" in url:
            url = re.split(r"[?#]", url, maxsplit=1)[0]
            break
    if re.match(r"^https?://[\w.-]+(?::\d+)?/[^/{]", url, re.I):
        return url


def _argument(call, pos, name):
    if pos < len(call.args):
        return call.args[pos]
    return next((kw.value for kw in call.keywords if kw.arg == name), None)


def _target(call, env):
    receiver, _, method = _symbol(call.func, env).rpartition(".")
    if receiver in ("requests", "httpx") and method in VERBS:
        return _argument(call, int(method == "request"), "url")


def _patched(node):
    if not isinstance(node, ast.Call) or not node.args:
        return False
    name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
    target = node.args[0]
    return (name == "patch" and isinstance(target, ast.Constant) and isinstance(target.value, str)
            and target.value.partition(".")[0] in ("requests", "httpx"))


def _nodes(body):
    pending = list(reversed(body))
    while pending:
        node = pending.pop()
        yield node
        if isinstance(node, (ast.With, ast.AsyncWith)) and any(_patched(i.context_expr) for i in node.items):
            continue
        if not isinstance(node, SCOPES):
            pending.extend(reversed(list(ast.iter_child_nodes(node))))


def _scope(body, outer, params=()):
    """Trust only unique, unconditional bindings. A local write shadows a global."""
    nodes = list(_nodes(body))
    writes = Counter(arg.arg for arg in params)
    for node in nodes:
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            writes[node.id] += 1
        elif (isinstance(node, ast.Attribute) and isinstance(node.ctx, (ast.Store, ast.Del))
              and (node.attr in VERBS or node.attr in ("parse", "urljoin"))):
            receiver = node.value
            while isinstance(receiver, ast.Attribute):
                receiver = receiver.value
            if isinstance(receiver, ast.Name):
                writes[receiver.id] += 1
        elif isinstance(node, ast.alias):
            writes[node.asname or node.name.split(".")[0]] += 1
        elif isinstance(node, FUNCTION + (ast.ClassDef, ast.ExceptHandler)) and node.name:
            writes[node.name] += 1
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            writes.update(node.names)
    env = ChainMap(dict.fromkeys(writes), outer)
    for arg in params:
        if writes[arg.arg] == 1:
            env[arg.arg] = (arg,)

    direct = set(body)
    sites = []
    for node in nodes:
        if node in direct and isinstance(node, (ast.Import, ast.ImportFrom)):
            if isinstance(node, ast.ImportFrom) and node.level:
                continue
            for item in node.names:
                name = item.asname or item.name.split(".")[0]
                if writes[name] == 1:
                    if isinstance(node, ast.ImportFrom):
                        env[name] = node.module + "." + item.name
                    elif item.name in ("requests", "httpx", "urllib", "urllib.parse"):
                        env[name] = item.name if item.asname else name
        elif node in direct and isinstance(node, FUNCTION) and not node.decorator_list:
            if writes[node.name] == 1:
                env[node.name] = node
        elif node in direct and isinstance(node, (ast.Assign, ast.AnnAssign)):
            target = node.targets[0] if isinstance(node, ast.Assign) else node.target
            if isinstance(target, ast.Name) and writes[target.id] == 1:
                env[target.id] = _parts(node.value, env)
        elif isinstance(node, ast.Call):
            target = _target(node, env)
            if target:
                sites.append((node, target, _parts(target, env)))
            elif isinstance(node.func, ast.Name) and isinstance(env.get(node.func.id), FUNCTION):
                values = {i: (arg, _parts(arg, env)) for i, arg in enumerate(node.args)}
                values.update({kw.arg: (kw.value, _parts(kw.value, env)) for kw in node.keywords})
                sites.append((node, env[node.func.id], values))
    return env, sites


def _methods(cls, env):
    """Carry only literal fields assigned once in the constructor into methods."""
    writes = Counter(node.attr for node in ast.walk(cls)
                     if isinstance(node, ast.Attribute) and isinstance(node.ctx, (ast.Store, ast.Del)))
    fields = {}
    for func in cls.body:
        if not isinstance(func, FUNCTION) or func.name != "__init__":
            continue
        for stmt in func.body:
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
                target = stmt.targets[0]
                if (isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name)
                        and target.value.id == "self" and writes[target.attr] == 1
                        and isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str)):
                    fields["self", target.attr] = (stmt.value.value,)
    for func in cls.body:
        if isinstance(func, FUNCTION):
            use_fields = (not func.decorator_list and func.args.args and func.args.args[0].arg == "self"
                          and not any(isinstance(n, ast.Name) and n.id == "self"
                                      and not isinstance(n.ctx, ast.Load) for n in _nodes(func.body)))
            yield func, ChainMap(fields, env) if use_fields else env


def _requests(tree):
    env, sites = _scope(tree.body, {"requests": "requests", "httpx": "httpx"})
    helpers = {}
    functions = [(f, env) for f in tree.body if isinstance(f, FUNCTION)]
    for cls in tree.body:
        if isinstance(cls, ast.ClassDef):
            functions.extend(_methods(cls, env))
    for function, namespace in functions:
        if any(_patched(d) for d in function.decorator_list):
            continue
        args = function.args
        params = args.posonlyargs + args.args + args.kwonlyargs
        extra = [arg for arg in (args.vararg, args.kwarg) if arg]
        _, calls = _scope(function.body, namespace, params + extra)
        sites.extend(calls)
        # Summarize a helper only when a single forwarded argument determines
        # the path passed to a single HTTP call.
        sinks = [parts for _, target, parts in calls if not isinstance(target, FUNCTION)]
        if len(sinks) != 1 or _url(sinks[0]):
            continue
        fields = [item for item in sinks[0] if isinstance(item, ast.arg)]
        if len(fields) == 1 and fields[0] in params:
            param = fields[0]
            helpers[function] = (params.index(param), param, sinks[0])

    for call, target, parts in sites:
        if isinstance(target, FUNCTION):
            if target not in helpers:
                continue
            pos, param, template = helpers[target]
            target, value = parts.get(pos, parts.get(param.arg, (None, None)))
            if target is None:
                continue
            parts = tuple(part for item in template for part in (value if item is param else (item,)))
        url = _url(parts)
        if url:
            yield call, target, url


def resolve(text):
    """Yield call start, target start, composed URL and exclusive call end."""
    if len(text) > 250_000 or "\0" in text or not ("requests" in text or "httpx" in text):
        return
    try:
        # Bound long operator chains before the AST compiler uses its C stack.
        size = 0
        for token in tokenize.generate_tokens(StringIO(text).readline):
            size = 0 if token.type == tokenize.NEWLINE else size + 1
            if size > 512 or len(token.string) > 8192:
                return
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            warnings.simplefilter("ignore", DeprecationWarning)
            tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, UnicodeError, tokenize.TokenError, SystemError):
        return
    starts = [0] + [m.end() for m in re.finditer(r"\r\n?|\n", text)]
    ascii_only = text.isascii()

    def offset(line, column):
        # AST columns count UTF-8 bytes. Report character offsets.
        start = starts[line - 1]
        if not ascii_only:
            column = len(text[start:start + column].encode()[:column].decode())
        return start + column

    for call, target, url in _requests(tree):
        yield (offset(call.lineno, call.col_offset), offset(target.lineno, target.col_offset),
               url, offset(call.end_lineno, call.end_col_offset))
