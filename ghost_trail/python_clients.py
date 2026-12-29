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
    streaming: bool = False


@dataclass(frozen=True)
class Settings:
    module: str


class EnvironmentDefault(str):
    """A possible address, never proof of a runtime condition."""


class InferredHost(str):
    """A provider's assumed origin, without a visible URL in the example."""


@dataclass(frozen=True)
class Prepared:
    url: str


class Route(str):
    """A route passed to a local function, with its argument's source line."""

    def __new__(cls, value, site):
        result = super().__new__(cls, value)
        result.site = site
        return result


@dataclass(eq=False)
class Function:
    node: ast.AST
    scope: dict
    method: bool = False


@dataclass(eq=False)
class Instance:
    attrs: dict


RESEARCH, METHOD = object(), object()
OTHER, NULL = object(), object()
METHODS = {"create", "create_task", "get", "get_task", "poll_task", "poll_until_finished",
           "list", "list_tasks"}
VERBS = {"get", "post", "put", "patch", "delete", "request"}
HTTP_MODULES = {"requests", "httpx"}
SDK_TYPES = {"exa_py.Exa", "exa_py.AsyncExa", "exa_py.api.Exa", "exa_py.api.AsyncExa"}
HOST = "https://api.exa.ai"
ORIGINS = {"base_url", "api_url", "baseURL", "baseUrl", "_base_url", "api_base", "endpoint", "host"}
LOCAL_CLIENT = re.compile(r"\.+(?:client|api|exa_client)\.ExaClient")
LOCAL_SETTINGS = re.compile(r"\.+(?:config|settings)\.(?:ExaSettings|ExaConfig|get_exa_config|get_exa_settings)")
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
    if name.endswith(".patch") and (isinstance(root, Client) or
                                    isinstance(root, Symbol) and root.name in HTTP_MODULES):
        # Only the HTTP verb is exempt. The receiver can still be a mock.
        return MOCK.search(name.rpartition(".")[0])
    return MOCK.search(name) or (isinstance(root, Symbol) and MOCK.search(root.name))


def short_string(value):
    return value if isinstance(value, str) and len(value) <= 4096 else None


def argument(value, node):
    if (isinstance(value, str) and not isinstance(value, Route)
            and "research/" in value and retired(value, HOST)):
        return Route(value, node)
    return value


def compose(parts):
    """Carry a caller's route through a URL prefix, never through a query or payload."""
    value = short_string("".join(parts))
    if value is not None:
        offset = 0
        for part in parts:
            if isinstance(part, Route) and re.fullmatch(r"(?:https?://[^/?#]+)?/?", value[:offset], re.I):
                return Route(value, part.site)
            offset += len(part)
    return value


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
        self.changes = None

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

    def write_field(self, scope, key, value):
        if self.changes is not None:
            self.changes.append((scope, key, key in scope, scope.get(key)))
        scope[key] = value

    def assign(self, node, env, value):
        """Invalidate aliases when client configuration changes."""
        if isinstance(node, (ast.List, ast.Tuple)):
            for item in node.elts:
                self.assign(item, env, None)
            return
        key = name_of(node)
        if not key:
            return
        if isinstance(node, ast.Attribute):
            old = env.get(name_of(node.value))
            if isinstance(old, Instance):
                # Bound methods and aliases share the instance's fields.
                self.write_field(old.attrs, "self." + node.attr, value)
                return
            if node.attr in ORIGINS and isinstance(old, (Client, Settings)):
                # Mutating a passed client also affects its caller's aliases
                # and bound methods. Rebinding a local name does not.
                for scope in [env, *self.callers]:
                    self.budget -= len(scope)
                    self.step()
                    for alias, obj in scope.items():
                        if obj is old or (isinstance(obj, tuple) and obj[0] is old):
                            scope[alias] = None
        env[key] = value

    def attribute(self, value):
        if isinstance(value, Function) and value.method and "property" not in value.scope:
            decorators = value.node.decorator_list
            if len(decorators) == 1 and name_of(decorators[0]) == "property":
                return self.invoke(value, [], {})
        return value

    def expr(self, n, env, origin=None):
        self.step()
        if isinstance(n, ast.Constant):
            return NULL if n.value is None else short_string(n.value)
        if isinstance(n, ast.Name):
            return env.get(n.id)
        if isinstance(n, (ast.Await, ast.FormattedValue, ast.Starred)):
            return self.expr(n.value, env, origin)
        if isinstance(n, ast.Attribute):
            key = name_of(n)
            if key in env:
                return self.attribute(env[key])
            if isinstance(n.value, ast.Name) and n.value.id == "self":
                return None
            root = self.expr(n.value, env, origin)
            if is_sdk(root) and n.attr == "research":
                return RESEARCH
            if root == RESEARCH and n.attr in METHODS:
                return METHOD
            if isinstance(root, Client) and not root.sdk and (
                    n.attr in VERBS or (root.streaming and n.attr == "stream")):
                return (root, n.attr)
            if isinstance(root, Instance):
                return self.attribute(root.attrs.get("self." + n.attr))
            if isinstance(root, Settings) and n.attr in {"base_url", "api_url"}:
                return InferredHost(HOST)
            if isinstance(root, str) and n.attr in {"rstrip", "lstrip"}:
                return (root, n.attr)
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
            return compose(parts)
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
            left, right = self.expr(n.left, env, origin), self.expr(n.right, env, origin)
            if isinstance(left, str) and isinstance(right, str):
                return compose((left, right))
            return None
        if isinstance(n, ast.BoolOp):
            # Support optional settings with a default and skip unreachable operands.
            unknown = False
            for value in n.values:
                result = self.expr(value, env, origin)
                if result is NULL and isinstance(n.op, ast.Or):
                    continue
                if isinstance(n.op, ast.Or) and result and not isinstance(result, Symbol):
                    if unknown and isinstance(result, InferredHost):
                        return None
                    return result if isinstance(result, str) else None
                if isinstance(value, ast.Constant) and bool(value.value) == isinstance(n.op, ast.Or):
                    return result
                if result is None or isinstance(result, Symbol):
                    unknown = True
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
            # Bind HTTP evidence to each value independently. An adapter can take
            # several URL arguments, or use one as data and send a fixed target.
            args = [argument(v, a) for a, v in zip(n.args, args)]
            kwargs = {k.arg: argument(kwargs[k.arg], k.value) for k in n.keywords}
            named = [(k.value, kwargs[k.arg]) for k in n.keywords]
            evidence = origin or next((node for node, val in list(zip(n.args, args)) + named
                                       if val == METHOD), None)
            self.callers.append(env)
            try:
                return self.invoke(target, args, kwargs, evidence)
            finally:
                self.callers.pop()
        if isinstance(target, Instance):
            # Even a no-argument construction needs its own mutable fields.
            attrs = self.fork(target.attrs)
            for key, value in target.attrs.items():
                if isinstance(value, Function) and value.method:
                    attrs[key] = Function(value.node, attrs, True)
            init = target.attrs.get("self.__init__")
            if isinstance(init, Function) and (args or kwargs):
                self.invoke(attrs["self.__init__"], args, kwargs)
            return Instance(attrs)
        symbol = target.name if isinstance(target, Symbol) else ""
        if name == "str" and name not in env and len(args) == 1 and not kwargs:
            return short_string(args[0])
        if isinstance(target, tuple) and isinstance(target[0], str):
            if args != ["/"] or kwargs:
                return None
            source, operation = target
            text = source.lstrip("/") if operation == "lstrip" else source.rstrip("/")
            return Route(text, source.site) if isinstance(source, Route) else text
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
        # Trust only a provider-specific default or a matching local factory.
        # Any explicit setting, untracked unpacking or foreign import is unknown.
        if self.provider and LOCAL_SETTINGS.fullmatch(symbol) and not args:
            module, _, factory = symbol.rpartition(".")
            if not kwargs or (not factory.startswith("get_") and len(n.keywords) == 1
                              and kwargs.get(None) == Settings(module)):
                return Settings(module)
            return OTHER
        if symbol in {"os.getenv", "os.environ.get"} and len(args) >= 2:
            return EnvironmentDefault(args[1]) if isinstance(args[1], str) else None
        if (symbol == "urllib.parse.urljoin" and len(args) == 2
                and all(isinstance(v, str) for v in args)):
            try:
                joined = short_string(urljoin(*args))
                if joined and isinstance(args[1], Route):
                    return Route(joined, args[1].site)
                return joined
            except ValueError:
                return None
        if symbol == "urllib.request.Request":
            return Prepared(args[0] if args else kwargs.get("url"))
        if symbol == "urllib.request.urlopen":
            target_url = args[0] if args else kwargs.get("url")
            address = target_url.url if isinstance(target_url, Prepared) else target_url
            if retired(address):
                self.hit(n, "http", getattr(address, "site", None))
            return None
        executor = name.endswith(".run_in_executor")
        if symbol in {"asyncio.to_thread", "anyio.to_thread.run_sync"} or executor:
            position = int(executor)
            if len(args) > position and args[position] == METHOD:
                self.hit(n.args[position], "sdk", origin)
        if symbol in {"httpx.Client", "httpx.AsyncClient", "requests.Session", "requests.session",
                      "aiohttp.ClientSession"}:
            # A **mapping cannot replace an explicit base_url keyword.
            if "transport" in kwargs:
                return OTHER
            return Client(kwargs.get("base_url", ""), streaming=symbol.startswith("httpx."))
        return self.request(n, target, args, kwargs)

    def request(self, n, target, args, kwargs):
        """Follow the actual address argument, never a URL inside the payload."""
        name = name_of(n.func).rsplit(".", 1)[-1]
        symbol = target.name if isinstance(target, Symbol) else ""
        mod, _, verb = symbol.rpartition(".")
        base = ""
        if isinstance(target, tuple):
            client, verb = target
            base = client.base
        elif symbol != "httpx.stream" and (mod not in HTTP_MODULES or verb not in VERBS):
            # An explicit provider and verb can identify a shared HTTP adapter.
            if name in {"request", "request_json", "send_request"} and kwargs.get("provider") == "exa":
                if any(not retired("/research/v1", kwargs[k]) for k in ORIGINS & kwargs.keys()):
                    return OTHER
                if any(isinstance(v, Client) and v.base and not retired("/research/v1", v.base)
                       for v in args + list(kwargs.values())):
                    return OTHER
                for i, value in enumerate(args[:-1]):
                    if isinstance(value, str) and value.lower() in VERBS and retired(args[i + 1], HOST):
                        self.hit(n, "http", getattr(args[i + 1], "site", n.args[i + 1]))
            if name[:1].isupper():
                return OTHER
            return None
        index = int(verb in {"request", "stream"})
        address = args[index] if len(args) > index else kwargs.get("url")
        if retired(address, base):
            site = (n.args[index] if len(n.args) > index else
                    next(k.value for k in n.keywords if k.arg == "url"))
            self.hit(n, "http", getattr(address, "site", site))
        return None

    def invoke(self, fn, args, kwargs, origin=None):
        """Bind arguments within the function's defining scope and trace local calls."""
        if fn in self.active or len(self.active) >= 5:
            return None
        self.active.add(fn)
        self.visited.add(fn.node)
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
            positional = i < len(args) and i < len(params)
            supplied = positional or param.arg in kwargs
            value = args[i] if positional else kwargs.get(param.arg)
            if not supplied:
                value = self.expr(default_nodes[i], fn.scope)
                # Unpacked options leave defaults and annotations possible, but
                # do not prove an optional field is uninitialized.
                if value is NULL and None in kwargs:
                    value = None
                if param.annotation and default_nodes[i] is None:
                    tag = self.expr(param.annotation, local)
                    if isinstance(tag, str):
                        tag = local.get(tag)
                    if isinstance(tag, Symbol) and tag.name in SDK_TYPES:
                        value = Client(HOST, sdk=True)
            elif value is None and default_nodes[i] is not None and fn.method and fn.node.name == "__init__":
                # A runtime argument leaves the default host possible.
                fallback = self.expr(default_nodes[i], fn.scope)
                if retired("/research/v1", fallback):
                    value = fallback
            local[param.arg] = value
        getter = fn.method and any(name_of(d) == "property" for d in fn.node.decorator_list)
        result = self.block(fn.node.body, local, origin, getter=getter)
        if fn.method and fn.node.name == "__init__":
            fn.scope.update({k: v for k, v in local.items() if k.startswith("self.")})
        elif fn.method and self.callers:
            # Propagate a setter's writes to the instance and its calling method.
            caller = self.callers[-1]
            for key, old in fn.scope.items():
                if key.startswith("self.") and local.get(key) != old:
                    self.write_field(fn.scope, key, local.get(key))
                    if caller.get("self." + fn.node.name) is fn:
                        caller[key] = local.get(key)
        self.active.remove(fn)
        return result

    def condition(self, test, env):
        """Resolve simple guards before merging the possible branches."""
        if isinstance(test, ast.Constant):
            return bool(test.value)
        current = env.get(name_of(test))
        if isinstance(current, EnvironmentDefault):
            return None
        if current is NULL:
            return False
        if isinstance(current, (str, Client, Settings)):
            return bool(current)
        if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
            operand = self.condition(test.operand, env)
            return None if operand is None else not operand
        if (isinstance(test, ast.Compare) and len(test.ops) == 1
                and isinstance(test.ops[0], (ast.Is, ast.IsNot, ast.Eq, ast.NotEq))
                and isinstance(test.comparators[0], ast.Constant)
                and test.comparators[0].value is None):
            current = env.get(name_of(test.left))
            if isinstance(current, EnvironmentDefault):
                return None
            if current is NULL or (isinstance(test.ops[0], (ast.Is, ast.IsNot))
                                   and isinstance(current, (str, Client, Instance, Settings))):
                return (current is NULL) == isinstance(test.ops[0], (ast.Is, ast.Eq))

    def branch(self, n, env, origin):
        left, right = self.fork(env), self.fork(env)
        first = self.block(n.body, left, origin)
        second = self.block(n.orelse, right, origin)
        for key in left.keys() | right.keys():
            lhs, rhs = left.get(key), right.get(key)
            if lhs == rhs:
                env[key] = lhs
            elif key.startswith("self.") and isinstance(env.get(key), (str, Client)) and (
                    (lhs is None and rhs == env[key]) or (rhs is None and lhs == env[key])):
                # An optional runtime update can leave this field unchanged.
                continue
            elif env.get(key) in (None, NULL) and (
                    (lhs in (None, NULL) and is_sdk(rhs)) or (rhs in (None, NULL) and is_sdk(lhs))):
                env[key] = lhs if is_sdk(lhs) else rhs
            else:
                env[key] = None
        if first in (None, NULL, OTHER) and second is not None:
            return second
        if second in (None, NULL, OTHER) and first is not None:
            return first
        if first and second and first != second:
            return OTHER
        return first or second

    def block(self, body, env, origin=None, owner=False, getter=False):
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
                    selected = self.condition(n.test, env)
                    # A supplied alternate client returned directly is a concrete
                    # override. Other unknown predicates can still be false.
                    key = name_of(n.test)
                    if (selected is None and key and len(n.body) == 1
                            and isinstance(n.body[0], ast.Return) and name_of(n.body[0].value) == key
                            and (env.get(key) is OTHER or isinstance(env.get(key), Instance))):
                        selected = True
                    if selected is not None:
                        arm, other = (n.body, n.orelse) if selected else (n.orelse, n.body)
                        test = n.test
                        while isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
                            test = test.operand
                        subject = test.left if isinstance(test, ast.Compare) else test
                        empty = env.get(name_of(subject)) in (NULL, "")
                        exits = arm and isinstance(arm[-1], (ast.Return, ast.Raise))
                        if empty:
                            # Blank inputs in a guide can be supplied by the reader.
                            # Keep a client created on just one path, but never
                            # replace the guard itself or an explicit destination.
                            populated = env if exits else self.fork(env)
                            value = self.block(arm, self.fork(env) if exits else env, origin)
                            alternate = self.block(other, populated, origin)
                            if other and not exits:
                                for field, item in populated.items():
                                    if field == name_of(subject) or env.get(field) not in (None, NULL, ""):
                                        continue
                                    if (is_sdk(item) or retired("/research/v1", item) or retired(item)
                                            or isinstance(item, Client) and retired("/research/v1", item.base)):
                                        env[field] = item
                            if exits and (isinstance(value, Client) or retired("/research/v1", value)):
                                return value
                            value = alternate if exits else value or alternate
                        else:
                            value = self.block(arm, env, origin)
                            if exits:
                                return value
                        result = value or result
                    elif getter and name_of(n.test) in env and env[name_of(n.test)] is None:
                        # An explicit but unresolved property override can mask its default.
                        return None
                    else:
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
            # Trace callers before falling back to a method's default instance.
            # An explicit constructor argument can replace the default host.
            self.queue.sort(key=lambda fn: fn.method)
            for fn in self.queue:
                if fn.node not in self.visited:
                    # An uncalled example can produce evidence, but its writes
                    # must not change the starting state of another example.
                    self.changes = []
                    self.invoke(fn, [], {})
                    for scope, key, existed, old in reversed(self.changes):
                        if existed:
                            scope[key] = old
                        else:
                            scope.pop(key, None)
                    self.changes = None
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
