"""Trace Exa Research clients and request helpers within one Python example.

Reads syntax only. No imports, callbacks or objects from the input are executed.
The only output is a source line and a request category.
"""
import ast
import io
import re
import tokenize
import warnings
from dataclasses import dataclass
from urllib.parse import urljoin


@dataclass(frozen=True)
class Symbol:
    name: str


@dataclass(frozen=True)
class Client:
    base: str = ""
    sdk: bool = False


@dataclass(frozen=True)
class Prepared:
    url: str


@dataclass(eq=False)
class Function:
    node: ast.AST
    scope: dict
    method: bool = False


@dataclass(eq=False)
class Instance:
    attrs: dict


RESEARCH, METHOD = object(), object()
OTHER = object()
METHODS = {"create", "create_task", "get", "get_task", "poll_task", "poll_until_finished",
           "list", "list_tasks"}
VERBS = {"get", "post", "put", "patch", "delete", "request"}
HTTP_MODULES = {"requests", "httpx"}
SDK_TYPES = {"exa_py.Exa", "exa_py.AsyncExa", "exa_py.api.Exa", "exa_py.api.AsyncExa"}
HOST = "https://api.exa.ai"
ORIGINS = {"base_url", "api_url", "baseURL", "baseUrl", "_base_url", "api_base", "endpoint", "host"}
LOCAL_CLIENT = re.compile(r"\.+(?:client|api|exa_client)\.ExaClient")
PROVIDER = re.compile(r"\b(?:EXA_API_KEY|exa-research(?:-pro)?|Exa Research API)\b")
WARNING = re.compile(
    r"\b(?:(?:avoid|do not use|don't use|never use|instead of|stop using)\s+"
    r"(?:this|that|the old|(?:exa[. ])?research|/research)|no longer (?:supported|works?)|"
    r"(?:obsolete|retired|deprecated)(?=\s*(?:$|[.!]|in v\d|endpoint|API\b|example|call|"
    r"[,;:]\s*(?:use|migrate to|switch to)\s+[/\x60]))|"
    r"removed endpoint|migrat(?:ed? from|ion (?:guide|example|note))|"
    r"(?:do not|don't|never) (?:call|run|send)|before migration|no longer call|"
    r"legacy example|disabled example|(?:do not |don't )?copy this old|"
    r"replaced by|historical example|old (?:api|endpoint|example|code)|"
    r"no us(?:e|es|ar)|retirad[oa]|obsolet[oa]|en desuso)\b", re.I
)
MOCK = re.compile(r"(?:^|[._])(?:mock\w*|patch|MagicMock|AsyncMock|responses|respx|fake\w*|stub\w*)\b", re.I)
DEF = (ast.FunctionDef, ast.AsyncFunctionDef)
TRY = (ast.Try, ast.TryStar) if hasattr(ast, "TryStar") else (ast.Try,)
MATCH = (ast.Match,) if hasattr(ast, "Match") else ()
COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)


def retired(url, base=""):
    if not isinstance(url, str) or "\\" in url or any(c.isspace() for c in url):
        return False
    if not re.match(r"^https?://", url, re.I):
        if not isinstance(base, str) or url.startswith("//") or ":" in url:
            return False
        url = base.rstrip("/") + "/" + url.lstrip("/")
    match = re.fullmatch(r"(https?)://([^/?#]+)(/[^?#]*)(?:[?#].*)?", url, re.I)
    if not match:
        return False
    port = ":443" if match[1].lower() == "https" else ":80"
    return (match[2].lower() in ("api.exa.ai", "api.exa.ai" + port)
            and match[3].startswith("/research/") and len(match[3]) > len("/research/")
            and not re.search(r"/(?:\.{1,2}|%2[eE])(?:/|$)", match[3]))


def is_sdk(value):
    return isinstance(value, Client) and value.sdk


def name_of(node):
    fields = []
    while isinstance(node, ast.Attribute):
        fields.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        return ".".join([node.id] + fields[::-1])
    return ""


def mocked(node, env):
    target = getattr(node, "func", node)
    name = name_of(target)
    root = env.get(name.partition(".")[0])
    if name.endswith(".patch") and isinstance(root, Symbol) and root.name in HTTP_MODULES:
        return False
    return MOCK.search(name) or (isinstance(root, Symbol) and MOCK.search(root.name))


def short_string(value):
    return value if isinstance(value, str) and len(value) <= 4096 else None


class Limit(Exception):
    pass


class Analysis:
    """Interpret syntax with a bounded set of symbolic values.

    A binding is a string, a known imported symbol, a client, a local definition
    or a method reference. None means unresolved. Track methods passed to a
    helper, but only emit evidence when a call consumes them.
    """

    def __init__(self, comments, provider):
        self.comments = comments
        self.provider = provider
        self.hits = set()
        self.active = set()
        self.callers = []
        self.budget = 120000
        self.queue = []
        self.visited = set()

    def step(self):
        self.budget -= 1
        if self.budget <= 0:
            raise Limit

    def fork(self, scope):
        # Account for copying scope bindings in addition to traversing nodes.
        self.budget -= len(scope) // 2
        self.step()
        return dict(scope)

    def warned(self, node):
        return any(WARNING.search(self.comments.get(n, "")) for n in
                   (node.lineno - 1, node.lineno, node.end_lineno))

    def hit(self, node, kind, evidence=None):
        if not self.warned(node) and not (evidence and self.warned(evidence)):
            self.hits.add(((evidence or node).lineno, kind))

    def assign(self, node, env, value):
        """Invalidate aliases when client configuration changes."""
        if isinstance(node, (ast.List, ast.Tuple)):
            for item in node.elts:
                self.assign(item, env, None)
            return
        key = name_of(node)
        if not key:
            return
        if isinstance(node, ast.Attribute) and node.attr in ORIGINS:
            old = env.get(name_of(node.value))
            if isinstance(old, Client):
                # Mutating a passed client also affects its caller's aliases
                # and bound methods. Rebinding a local name does not.
                for scope in [env, *self.callers]:
                    self.budget -= len(scope)
                    self.step()
                    for alias, obj in scope.items():
                        if obj is old or (isinstance(obj, tuple) and obj[0] is old):
                            scope[alias] = None
        env[key] = value

    def expr(self, n, env, origin=None):
        self.step()
        if isinstance(n, ast.Constant):
            return short_string(n.value)
        if isinstance(n, ast.Name):
            return env.get(n.id)
        if isinstance(n, (ast.Await, ast.FormattedValue, ast.Starred)):
            return self.expr(n.value, env, origin)
        if isinstance(n, ast.Attribute):
            key = name_of(n)
            if key in env:
                return env[key]
            if isinstance(n.value, ast.Name) and n.value.id == "self":
                return None
            root = self.expr(n.value, env, origin)
            if is_sdk(root) and n.attr == "research":
                return RESEARCH
            if root == RESEARCH and n.attr in METHODS:
                return METHOD
            if isinstance(root, Client) and not root.sdk and n.attr in VERBS:
                return (root, n.attr)
            if isinstance(root, Instance):
                return root.attrs.get("self." + n.attr)
            if isinstance(root, Symbol):
                if len(root.name) + len(n.attr) < 512:
                    return Symbol(root.name + "." + n.attr)
        if isinstance(n, ast.JoinedStr):
            parts = []
            size = 0
            for item in n.values:
                part = self.expr(item, env, origin)
                part = part if isinstance(part, str) else "{}"
                size += len(part)
                if size > 4096:
                    return None
                parts.append(part)
            return "".join(parts)
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
            left, right = self.expr(n.left, env, origin), self.expr(n.right, env, origin)
            if isinstance(left, str) and isinstance(right, str):
                return short_string(left + right)
            return None
        if isinstance(n, ast.BoolOp):
            # Support optional settings with a default and skip unreachable operands.
            for value in n.values:
                result = self.expr(value, env, origin)
                if isinstance(n.op, ast.Or) and result and not isinstance(result, Symbol):
                    return result if isinstance(result, str) else None
                if isinstance(value, ast.Constant) and bool(value.value) == isinstance(n.op, ast.Or):
                    return result
            return None
        if isinstance(n, ast.NamedExpr):
            value = self.expr(n.value, env, origin)
            self.assign(n.target, env, value)
            return value
        if isinstance(n, COMPREHENSIONS):
            local = self.fork(env)
            for generator in n.generators:
                self.expr(generator.iter, local, origin)
                self.assign(generator.target, local, None)
                for test in generator.ifs:
                    self.expr(test, local, origin)
            if isinstance(n, ast.DictComp):
                self.expr(n.key, local, origin)
                self.expr(n.value, local, origin)
            else:
                self.expr(n.elt, local, origin)
            return None
        if isinstance(n, ast.Call):
            return self.call(n, env, origin)
        if isinstance(n, ast.Lambda):
            local = self.fork(env)
            names = (a.arg for a in ast.iter_child_nodes(n.args) if isinstance(a, ast.arg))
            local.update(dict.fromkeys(names))
            self.expr(n.body, local, origin)
            return None
        if isinstance(n, ast.IfExp):
            self.expr(n.test, env, origin)
            if isinstance(n.test, ast.Constant):
                return self.expr(n.body if n.test.value else n.orelse, env, origin)
            yes = self.expr(n.body, env, origin)
            no = self.expr(n.orelse, env, origin)
            return yes if yes == no else None
        if isinstance(n, (ast.List, ast.Tuple, ast.Dict, ast.Set, ast.Yield, ast.YieldFrom,
                          ast.UnaryOp, ast.Compare, ast.Subscript, ast.BinOp)):
            for child in ast.iter_child_nodes(n):
                self.expr(child, env, origin)

    def call(self, n, env, origin):
        name = name_of(n.func)
        if mocked(n, env):
            return OTHER
        target = self.expr(n.func, env, origin)
        args = [self.expr(a, env, origin) for a in n.args]
        kwargs = {kw.arg: self.expr(kw.value, env, origin) for kw in n.keywords}
        if target == METHOD:
            self.hit(n, "sdk", origin)
            return None
        if isinstance(target, Function):
            evidence = origin
            if evidence is None:
                named = [(k.value, kwargs[k.arg]) for k in n.keywords]
                for node, val in list(zip(n.args, args)) + named:
                    if val == METHOD or (isinstance(val, str) and re.match(r"^/?research/", val)):
                        evidence = node
                        break
            self.callers.append(env)
            try:
                return self.invoke(target, args, kwargs, evidence)
            finally:
                self.callers.pop()
        if isinstance(target, Instance):
            init = target.attrs.get("self.__init__")
            if isinstance(init, Function) and (args or kwargs):
                attrs = self.fork(target.attrs)
                for key, value in target.attrs.items():
                    if isinstance(value, Function) and value.method:
                        attrs[key] = Function(value.node, attrs, True)
                self.invoke(attrs["self.__init__"], args, kwargs)
                return Instance(attrs)
            return target
        symbol = target.name if isinstance(target, Symbol) else ""
        if symbol in SDK_TYPES or (name in {"Exa", "AsyncExa"} and name not in env
                                   and "api_key" in kwargs):
            if any(not retired("/research/v1", kwargs[k]) for k in ORIGINS & kwargs.keys()):
                return OTHER
            if len(args) > 1 or {"transport", "http_client", None} & kwargs.keys():
                return OTHER
            return Client(HOST, sdk=True)
        # A relative client import needs independent Exa-specific evidence.
        # Do not infer an origin from a local variable or class name alone.
        if self.provider and LOCAL_CLIENT.fullmatch(symbol):
            if len(args) > 1 or kwargs.keys() - {"api_key", "key", "token"}:
                return OTHER
            if any(isinstance(arg, str) and "://" in arg for arg in args):
                return OTHER
            return Client(HOST)
        if symbol in {"os.getenv", "os.environ.get"} and len(args) >= 2:
            return args[1]
        if (symbol == "urllib.parse.urljoin" and len(args) == 2
                and all(isinstance(v, str) for v in args)):
            try:
                return short_string(urljoin(*args))
            except ValueError:
                return None
        if symbol == "urllib.request.Request":
            return Prepared(args[0] if args else kwargs.get("url"))
        if symbol == "urllib.request.urlopen":
            target_url = args[0] if args else kwargs.get("url")
            if retired(target_url.url if isinstance(target_url, Prepared) else target_url):
                self.hit(n, "http", origin)
            return None
        executor = name.endswith(".run_in_executor")
        if symbol in {"asyncio.to_thread", "anyio.to_thread.run_sync"} or executor:
            position = int(executor)
            if len(args) > position and args[position] == METHOD:
                self.hit(n.args[position], "sdk", origin)
        if isinstance(n.func, ast.Attribute) and n.func.attr == "rstrip" and args == ["/"]:
            source = self.expr(n.func.value, env, origin)
            return source.rstrip("/") if isinstance(source, str) else None
        if symbol in {"httpx.Client", "httpx.AsyncClient", "requests.Session", "requests.session",
                      "aiohttp.ClientSession"}:
            if "transport" in kwargs:
                return OTHER
            return Client(kwargs.get("base_url", ""))
        return self.request(n, target, args, kwargs, origin)

    def request(self, n, target, args, kwargs, origin):
        """Follow the actual address argument, never a URL inside the payload."""
        name = name_of(n.func).rsplit(".", 1)[-1]
        symbol = target.name if isinstance(target, Symbol) else ""
        mod, _, verb = symbol.rpartition(".")
        base = ""
        if isinstance(target, tuple):
            client, verb = target
            base = client.base
        elif mod not in HTTP_MODULES or verb not in VERBS:
            # An explicit provider and verb can identify a shared HTTP adapter.
            if name in {"request", "request_json", "send_request"} and kwargs.get("provider") == "exa":
                if any(not retired("/research/v1", kwargs[k]) for k in ORIGINS & kwargs.keys()):
                    return OTHER
                if any(isinstance(v, Client) and v.base and not retired("/research/v1", v.base)
                       for v in args + list(kwargs.values())):
                    return OTHER
                for i, value in enumerate(args[:-1]):
                    if isinstance(value, str) and value.lower() in VERBS and retired(args[i + 1], HOST):
                        self.hit(n, "http", n.args[i + 1])
            if name[:1].isupper():
                return OTHER
            return None
        index = int(verb == "request")
        address = args[index] if len(args) > index else kwargs.get("url")
        if retired(address, base):
            site = (n.args[index] if len(n.args) > index else
                    next(k.value for k in n.keywords if k.arg == "url"))
            self.hit(n, "http", origin or site)
        return None

    def invoke(self, fn, args, kwargs, origin=None):
        """Bind arguments within the function's defining scope and trace local calls."""
        if fn in self.active or len(self.active) >= 5:
            return None
        self.active.add(fn)
        self.visited.add(fn)
        local = self.fork(fn.scope)
        sig = fn.node.args
        for arg in (sig.vararg, sig.kwarg):
            if arg:
                local[arg.arg] = None
        params = sig.posonlyargs + sig.args
        default_nodes = [None] * (len(params) - len(sig.defaults)) + sig.defaults + sig.kw_defaults
        if fn.method and params:
            params, default_nodes = params[1:], default_nodes[1:]
        for i, param in enumerate(params + sig.kwonlyargs):
            if i < len(args) and i < len(params):
                value = args[i]
            elif param.arg in kwargs:
                value = kwargs[param.arg]
            else:
                value = self.expr(default_nodes[i], fn.scope)
            if (value is None and param.annotation and param.arg not in kwargs and
                    (i >= len(args) or i >= len(params)) and default_nodes[i] is None):
                tag = self.expr(param.annotation, local)
                if isinstance(tag, str):
                    tag = local.get(tag)
                if isinstance(tag, Symbol) and tag.name in SDK_TYPES:
                    value = Client(HOST, sdk=True)
            local[param.arg] = value
        result = self.block(fn.node.body, local, origin)
        if fn.method and fn.node.name == "__init__":
            fn.scope.update({k: v for k, v in local.items() if k.startswith("self.")})
        self.active.remove(fn)
        return result

    def branch(self, n, env, origin):
        """Merge consistent bindings, including a lazily initialized SDK client."""
        if isinstance(n.test, ast.Constant):
            return self.block(n.body if n.test.value else n.orelse, env, origin)
        left, right = self.fork(env), self.fork(env)
        first = self.block(n.body, left, origin)
        second = self.block(n.orelse, right, origin)
        for key in left.keys() | right.keys():
            lhs, rhs = left.get(key), right.get(key)
            if lhs == rhs:
                env[key] = lhs
            elif env.get(key) is None and (lhs is None or rhs is None) and (is_sdk(lhs) or is_sdk(rhs)):
                env[key] = lhs or rhs
            else:
                env[key] = None
        if first and second and first != second:
            return OTHER
        return first or second

    def block(self, body, env, origin=None, owner=False):
        result = None
        for n in body:
            self.step()
            if isinstance(n, (ast.Import, ast.ImportFrom)):
                for item in n.names:
                    if isinstance(n, ast.ImportFrom):
                        full = ("." * n.level) + (n.module or "") + "." + item.name
                    else:
                        full = item.name if item.asname else item.name.split(".")[0]
                    env[item.asname or item.name.split(".")[0]] = Symbol(full)
            elif isinstance(n, DEF):
                fn = Function(n, env, owner)
                doc = ast.get_docstring(n, clean=False) or ""
                if (WARNING.search(doc[:250]) or self.warned(n)
                        or any(mocked(d, env) or WARNING.search(name_of(getattr(d, "func", d)))
                               for d in n.decorator_list)
                        or n.name.startswith(("test_", "mock_", "fake_"))):
                    fn = OTHER
                else:
                    self.queue.append(fn)
                env[("self." if owner else "") + n.name] = fn
            elif isinstance(n, ast.ClassDef):
                if (MOCK.search(n.name) or n.name.startswith("Test") or
                        WARNING.search((ast.get_docstring(n) or "")[:250])):
                    env[n.name] = OTHER
                    continue
                namespace = self.fork(env)
                self.block(n.body, namespace, owner=True)
                init = namespace.get("self.__init__")
                if isinstance(init, Function):
                    self.invoke(init, [], {})
                env[n.name] = Instance(namespace)
            elif isinstance(n, (ast.Assign, ast.AnnAssign)):
                value = self.expr(n.value, env, origin)
                for target in n.targets if isinstance(n, ast.Assign) else [n.target]:
                    self.assign(target, env, value)
                    if owner and name_of(target):
                        env["self." + name_of(target)] = value
            elif isinstance(n, (ast.Delete, ast.AugAssign)):
                for target in n.targets if isinstance(n, ast.Delete) else [n.target]:
                    self.assign(target, env, None)
            elif isinstance(n, (ast.With, ast.AsyncWith)):
                if any(mocked(i.context_expr, env) for i in n.items):
                    continue
                for item in n.items:
                    value = self.expr(item.context_expr, env, origin)
                    if item.optional_vars:
                        env[name_of(item.optional_vars)] = value
                result = self.block(n.body, env, origin) or result
            elif isinstance(n, ast.Return):
                result = self.expr(n.value, env, origin)
                break
            elif isinstance(n, ast.Expr):
                self.expr(n.value, env, origin)
            elif isinstance(n, ast.Raise):
                self.expr(n.exc, env, origin)
                break
            elif isinstance(n, MATCH):
                self.expr(n.subject, env, origin)
                for case in n.cases:
                    local = self.fork(env)
                    for part in ast.walk(case.pattern):
                        if getattr(part, "name", None):
                            local[part.name] = None
                    self.expr(case.guard, local, origin)
                    self.block(case.body, local, origin)
            elif isinstance(n, (ast.For, ast.AsyncFor, ast.While, ast.If) + TRY):
                if isinstance(n, (ast.For, ast.AsyncFor)):
                    self.expr(n.iter, env, origin)
                    self.assign(n.target, env, None)
                if isinstance(n, (ast.If, ast.While)):
                    self.expr(n.test, env, origin)
                if isinstance(n, ast.While) and isinstance(n.test, ast.Constant) and not n.test.value:
                    result = self.block(n.orelse, env, origin) or result
                    continue
                if isinstance(n, ast.If):
                    result = self.branch(n, env, origin) or result
                    continue
                first = self.block(n.body, env, origin)
                second = self.block(n.orelse, env, origin)
                result = first or second or result
                if isinstance(n, TRY):
                    for handler in n.handlers:
                        local = self.fork(env)
                        if handler.name:
                            local[handler.name] = None
                        self.block(handler.body, local, origin)
                    self.block(n.finalbody, env, origin)
        return result

    def run(self, tree):
        init = {"requests": Symbol("requests"), "httpx": Symbol("httpx")}
        if WARNING.search((ast.get_docstring(tree, clean=False) or "")[:250]):
            return []
        try:
            self.block(tree.body, init)
            # Guides often define a function without showing its invocation.
            for fn in self.queue:
                if fn not in self.visited:
                    self.invoke(fn, [], {})
        except Limit:
            pass
        return [{"line": line, "kind": kind} for line, kind in sorted(self.hits)]


def detect(text):
    """Return only the location and kind of observable Exa Research requests."""
    if (not isinstance(text, str) or len(text) > 256_000 or "research" not in text
            or "\x00" in text):
        return []
    return _scan(text, recover=True)


def _scan(text, recover):
    try:
        comments = {}
        count = 0
        for token in tokenize.generate_tokens(io.StringIO(text).readline):
            if token.type == tokenize.NEWLINE:
                count = 0
            elif token.type not in (tokenize.COMMENT, tokenize.NL):
                count += 1
            if count > 1024 or len(token.string) > 32_768:
                return []
            if token.type == tokenize.COMMENT:
                comments[token.start[0]] = token.string
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            warnings.simplefilter("ignore", DeprecationWarning)
            tree = ast.parse(text)
        provider = any(isinstance(node, ast.Constant) and isinstance(node.value, str)
                       and PROVIDER.search(node.value) for node in ast.walk(tree))
        return Analysis(comments, provider).run(tree)
    except (SyntaxError, tokenize.TokenError) as error:
        # A truncated file or a syntax-version mismatch can still have complete
        # earlier definitions. Discard the entire failing declaration and tail.
        if recover:
            row = error.lineno if isinstance(error, SyntaxError) else error.args[1][0]
            lines = text.splitlines(keepends=True)
            for index in range(min(len(lines), row or 0) - 1, 0, -1):
                if re.match(r"^[ \t]*(?:async +)?(?:def|class) +", lines[index]):
                    return _scan("".join(lines[:index]), recover=False)
        return []
    except (ValueError, RecursionError, SystemError, OverflowError):
        return []
