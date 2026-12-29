"""Review visible text with a literal vendor rule. Never follow or execute a match."""
from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Rule:
    """An exact hostname and a path, optionally ending in /*. No executable rules."""
    host: str
    path: str
    python_method: str = ""
    rpc_method: str = ""

    def __post_init__(self):
        if not isinstance(self.host, str) or len(self.host) > 253 or not all(
            re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
            for part in self.host.split(".")
        ):
            raise ValueError("Expected a lowercase hostname, without a scheme or port.")
        if not isinstance(self.path, str) or len(self.path) > 256 or not re.fullmatch(
            r"(?:/[a-zA-Z0-9_~-][a-zA-Z0-9._~-]*)+(?:/\*)?", self.path
        ):
            raise ValueError("Expected a literal /path or /prefix/*.")
        if not isinstance(self.python_method, str) or (self.python_method and not self.python_method.isidentifier()):
            raise ValueError("Expected one Python method name.")
        if not isinstance(self.rpc_method, str) or (self.rpc_method and not all(
            label.isidentifier() for label in self.rpc_method.split(".")
        )):
            raise ValueError("Expected a dotted method name.")

    def matches_path(self, candidate):
        if self.path.endswith("/*"):
            return candidate.startswith(self.path[:-1]) and len(candidate) >= len(self.path)
        return candidate.removesuffix("/") == self.path


EXA = Rule("api.exa.ai", "/research/*")
SLACK = Rule("slack.com", "/api/files.upload", "files_upload", "files.upload")
RULES = {"exa": EXA, "slack": SLACK}

# Consume complete URLs first. Never count a path or query on the wrong host.
URL = r"""(?i:https?://|//)[^\s<>`'"「」『』《》〈〉【】“”‘’。，、；：！？（）]+"""
DEFAULT_PORT = {"https:": ":443", "http:": ":80"}
# Kana, Han or Hangul can immediately follow a URL in prose.
TRAILING_PROSE = re.compile(r"[…—\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7a3][^/]*")
RELATIVE = (r"(?<![\w./:-])/[A-Za-z0-9._~{}$*-]+(?:/[A-Za-z0-9._~{}$*-]+)*"
            r"""(?:/(?=$|[\s?#<>`'"\])」』》〉】”’。，、；：！？）]))?(?![\w/])""")
SENTENCE_BREAK = re.compile(r"[\n。！？]|[.?!]\s+")
VERBS = r"(?:GET|POST|DELETE|PUT|PATCH)"
# "Used to", "previously" and "removed" also appear in working instructions, such as
# "is used to upload". Accept them only where they describe a retirement.
HISTORY = re.compile(
    r"\b(?:no longer (?:works|supported|available|valid|accessible)|"
    r"shut (?:down|off)|HTTP\s*410|replaced by|migrate from|"
    r"(?:you|we|they|it|this|that) used to|"
    r"(?<!be )(?<!is )(?<!are )used to (?:be|exist|accept|work(?!\s+with))|"
    r"previously,? (?:you|we|developers|apps) (?:used|called|sent)|"
    r"^\W*(?:you|we) previously (?:used|called|sent)|"
    r"previously (?:available|supported|called|known as)|(?:was|were) previously (?:the|used)|"
    r"(?:endpoints?|methods?|apis?|calls?|routes?)\s+"
    r"(?:(?:that|which) [\w-]+ (?:uses?|calls?)\s+)?"
    r"\b(?:is|are|was|were|will be|(?:is|are) being|(?:has|have) (?:since )?been) removed|"
    # Spanish
    r"obsolet[oa]s?|deprecad[oa]s?|en desuso|retirad[oa]s?|(?:des|dis)continuad[oa]s?|"
    r"ya no (?:funcionan?|existen?|est[áa]n? disponibles?|se admiten?|es compatible|son compatibles)|"
    r"dej(?:ó|aron) de (?:funcionar|existir|estar disponibles?)|"
    r"(?:reemplazad|sustituid)[oa]s? por|migrar? desde|"
    r"(?:endpoint|método|api|llamada|ruta) (?:fue|ha sido|está) eliminad[oa])\b", re.I
)
# A label or changelog entry, such as "[REMOVED] Upload a file" or "Removed support for".
# The mark must be complete, so an identifier such as removed_files is not a label.
MARK = r"(?:removed|eliminad[oa])"
LABEL = re.compile(
    r"[\s>#+•\d.*-]{0,12}?(?:\[" + MARK + r"\]|\(" + MARK + r"\)"
    r"|(\*{1,2}|_{1,2})" + MARK + r":?\1"
    r"|\|\s*" + MARK + r"\s*\|"
    r"|" + MARK + r":(?!\s*[\w\[\]<>., '\"|]*=)"
    r"|removed\s+(?:the\s+)?(?:support|endpoint|method|api|(?-i:" + VERBS + r"))\b)", re.I
)
LABEL_WORD = re.compile(MARK, re.I)
# Another call in the same list, such as "and GET /other" before a shared "(Removed)".
ITEM = (r"\s*(?:(?:,|&|\b(?:and|or|y|o)\b)\s*)*[`'\"*]*(?:" + VERBS + r"\s+)?[`'\"*]*"
        r"(?:https?://[^\s`'\"]+|/(?!/)[^\s`'\",]+)[`'\"*]*")
# A singular verb describes only the last route. A list can share a label or plural verb.
SINGLE_REMOVAL = (
    r"(?:(?:endpoint|method|api|call)\s+)?"
    r"(?:(?:is|are|was|were|(?:has|have) (?:since )?been|fue|fueron|ha sido|han sido|está)\s+)?"
    r"(?:removed|eliminad[oa]s?|se eliminó)"
)
SHARED_REMOVAL = (
    r"(?:(?:are|were|have (?:since )?been)\s+)?removed|"
    r"(?:(?:fueron|han sido|están)\s+)?eliminad[oa]s"
)
REMOVED_AFTER = re.compile(
    r"^[`'\"*)]*(?P<others>(?:" + ITEM + r"){1,8})?[\s`'\"*)(:,|\[–—-]*"
    r"(?P<cue>(?(others)(?:" + SHARED_REMOVAL + r")|" + SINGLE_REMOVAL + r"))\b", re.I
)
# The target of an assignment is a name, so "retired = requests.post(" is not a warning.
ASSIGN = re.compile(
    r"^\s*(?:(?:const|let|var|export|final|local)\s+)?[\w.\[\]\"']+(?:\s*,\s*[\w.\[\]\"']+)*"
    r"(?:\s*:\s*[\"']?[\w.]+(?:\[[\w.\[\], '\"|]+\]|<[\w.<>\[\], '\"|]+>)?"
    r"(?:\s*\|\s*[\w.]+)*[\"']?)?"
    r"\s*(?::=|[|+]?=)\s*(?:\$\(|`)?\s*$"
)
WARNING = re.compile(
    r"\b(?:(?:never|do not|don['’]t)\b(?:\s+(?:use|run|call|invoke|send(?: requests?)? to|submit to))?"
    r"|(?:no|nunca)\s+(?:(?:se\s+)?deb(?:es?|en)\s+)?"
    r"(?:us(?:es?|en|ar)|utilic(?:es?|en)|utilizar|llam(?:es?|en|ar)\s+a)"
    r"|previously\b[,:]?|(?:removed|eliminad[oa])\b)\s*"
    r"[`'\"*]*\s*(?:" + VERBS + r"\s+)?[`'\"*]*\s*$", re.I
)
# A retirement label can introduce a request or describe the endpoint.
# A word inside a request argument is data, even when it looks like a label.
DEPRECATION = re.compile(
    r"^\W*(?:warning:\s*)?(?:(?:this|the)\s+)?(?:(?:endpoint|method|api|route|call)s?\s+)?"
    r"(?:(?:is|was|are|were|has been|have been)\s+)?(?:now\s+)?"
    r"(?P<cue>deprecated|retired)\b"
    r"(?=(?:\s+(?:endpoint|method|api|route|call)s?)?\s*(?:$|[,;|:.!()\]*–—-]|"
    r"(?:and|in|on|since|as of)\b|" + VERBS + r"\b))", re.I
)
# A relative path in parentheses can identify the API named in a warning.
NAMED_NOTICE = re.compile(
    r"\b(?:the|this)\s+(?P<cue>deprecated|retired)\s+(?:[\w.-]+\s+){0,4}"
    r"(?:api|endpoint|method|route)\s*\(\s*[`'\"*]*$", re.I
)
# A comment on the line above a call, such as "# Do not use this."
COMMENT = re.compile(r"\n[ \t]*(?:#|//)([^\n]*)\n[^\n]*$")
AVOID_THIS = re.compile(
    r"\b(?:(?:never|do not|don['’]t) use (?:this|it)|(?:no|nunca) us(?:es?|en) est[aeo])"
    r"(?: (?:endpoint|method|call|api|método|llamada))?(?: any ?more)?\s*(?:[.,:;!(—–-]|$)", re.I
)
ACTION = re.compile(
    r"(?:\b(?:PUT|GET|POST|DELETE|PATCH)(?:\s+request to|\s+URL)?"
    r"|\b(?:is sent to|send to|call|use|submit to|send a request to|endpoint:))"
    r"[\s`'\":*]*$", re.I
)
# Read curl options and their values, so the URL must be an argument of the command.
WORD = r"""(?:"(?:\\.|[^"\\])*"|'[^']*'|\\.|[^\s;|&<>"'\\])+"""
CURL = re.compile(
    r"\bcurl(?:[ \t]+-" + WORD + r"(?:[ \t]+(?!-)" + WORD + r")?)*[ \t]+(?:--url=)?[\"']?$", re.S
)
# A URL after one of these options is a referrer, proxy or payload, not the request target.
CURL_VALUE = re.compile(
    r"[ \t](?:-[aBfgGiIjJkLlMnNOpqRsSvZ0-9#]*[AbcdDeEFHKmoPQrtTuUwxXyYzC]"
    r"|--(?:referer|proxy|preproxy|doh-url|data(?:-\w+)?|json|form(?:-string)?|header|user-agent"
    r"|cookie|output|user|request))[ \t]+[\"']?$"
)
# The URL must be the first argument, or follow the HTTP method in a request() call.
HTTP_CALL = re.compile(
    r"(?:\b(?:await|new)\s+)*\b(?:\w+\s*\.\s*(?:\w+\s*\.\s*)*(?:get|post|put|patch|delete)\s*\("
    r"|(?:\w+\s*\.\s*)*(?:fetch|axios|urlopen|Request)\s*\("
    r"|(?:\w+\s*\.\s*)*(?:request|NewRequest)\s*\(\s*[\"']" + VERBS + r"[\"']\s*,)"
    r"\s*(?:url\s*=\s*)?[rbf]?[\"'`]$", re.I
)
# Mock registrations and route definitions look like requests but send nothing.
NOT_SENT = re.compile(
    r"\b(?:\w*mock\w*|responses|respx|httpretty)\s*\."
    r"|\b(?:app|router|server|fastify)\s*\.\s*\w+\s*\(", re.I
)
MOCKER = r"\bMocker\([^)\n]*\)\s+as\s+"
EXA_IMPORT = (
    r"^[ \t]*(?P<imports>from[ \t]+(?P<package>[\w.]+)[ \t]+import[ \t]+"
    r"(?P<names>\([\w,\s]*\)|[\w, \t]+)|import[ \t]+exa_py(?![\w.]|[ \t]+as\b)"
    r"""|import\s+Exa(?:\s*,\s*\{[^}\n]*\})?\s+from\s+['"](?P<js>[^'"\n]+)['"])"""
)
CLIENT = r"(?:(?:self|cls|this)\.)?[a-zA-Z_]\w*"
ASSIGNMENT = (r"^[ \t]*(?:(?:const|let|var)[ \t]+)?(?P<variable>" + CLIENT + r")"
              r"[ \t]*(?::[ \t]*[\w.]+[ \t]*)?=(?!=)[ \t]*")
EXA_CLASS = r"(?:new Exa|(?:exa_py\.)?(?:Async)?Exa)"
# Allow a single nested call, such as os.getenv("EXA_API_KEY"), inside a client setup.
CLIENT_ARGS = r"\((?:[^()\n]|\([^()\n]*\))*\)"
# A chained call assigns its result to the variable.
CONSTRUCTOR = re.compile("(" + EXA_CLASS + r")\s*(?!" + CLIENT_ARGS + r"\s*\.)\(")
RESEARCH = (
    r"(?<![\w.])(?P<research>(?:(?P<inline>" + EXA_CLASS + r")\s*" + CLIENT_ARGS + r"|"
    r"(?P<client>" + CLIENT + r"))\s*\.\s*research\s*\.\s*"
    r"(?P<method>create|create_task|get_task|poll_task|list_tasks|createTask|getTask|pollTask|listTasks)\s*\()"
)


def _mentions(text, rule, context):
    patterns = [URL]
    constructors = set()
    clients = {}
    if rule == EXA:
        patterns.extend((EXA_IMPORT, ASSIGNMENT, RESEARCH))
    if context:
        patterns.append(RELATIVE)
        if rule.python_method:
            patterns.append(r"(?P<sdk>\bclient\s*\.\s*" +
                            re.escape(rule.python_method) + r"\s*\()")
        if rule.rpc_method:
            patterns.append(r"""(?P<rpc>\b\w+\s*\.\s*api_call\s*\(\s*["']""" +
                            re.escape(rule.rpc_method) + r"""["'])""")
    for match in re.finditer("|".join(patterns), text, re.MULTILINE):
        # A method name alone cannot identify the provider in a search result.
        if match.lastgroup == "imports":
            if match["package"]:
                names = {name.strip() for name in match["names"].strip("()").split(",")}
                bound = names & {"Exa", "AsyncExa"}
                constructors.difference_update(bound)
                if match["package"] == "exa_py":
                    constructors.update(bound)
            elif match["js"]:
                constructors.discard("new Exa")
                if match["js"] == "exa-js":
                    constructors.add("new Exa")
            else:
                constructors.update(("exa_py.Exa", "exa_py.AsyncExa"))
            continue
        if match.lastgroup == "variable":
            init = CONSTRUCTOR.match(text, match.end())
            clients[match["variable"]] = bool(init and init[1] in constructors)
            continue
        if match.lastgroup == "research":
            name = match["client"]
            if match["inline"]:
                known = match["inline"] in constructors
            else:
                known = clients.get(name, context and name in ("client", "exa"))
            if known:
                yield match, rule.path, "research." + match["method"]
            continue
        if match.lastgroup == "sdk":
            yield match, rule.path, "client." + rule.python_method
            continue
        if match.lastgroup == "rpc":
            yield match, rule.path, "api_call " + rule.rpc_method
            continue
        token = re.split(r"[?#]", match.group(), maxsplit=1)[0].rstrip(".,);:]")
        token = token.removesuffix("**").rstrip(".,);:]")
        if token.startswith("/") and not token.startswith("//"):
            path = token
        else:
            scheme, location = token.split("//", 1)
            authority, sep, suffix = location.partition("/")
            port = DEFAULT_PORT.get(scheme.lower(), "")
            if not sep or authority.lower().removesuffix(port) != rule.host:
                continue
            path = "/" + suffix
            # Only split after an exact endpoint, never inside a host or a child path.
            if (not rule.path.endswith("/*") and path.startswith(rule.path)
                    and TRAILING_PROSE.fullmatch(path, len(rule.path))):
                path = rule.path
        if rule.matches_path(path):
            # Only emit the configured path or a short public Exa path template.
            safe_path = rule.path
            if rule == EXA and re.fullmatch(r"/research/v[0-9]+(?:/tasks)?", path):
                safe_path = path
            yield match, safe_path, None


def _sends_nothing(call, before, context):
    """Recognize mocks, including "with requests_mock.Mocker() as m", and route decorators."""
    receiver = re.match(r"\w+", call.group())[0]
    return bool(NOT_SENT.search(call.group()) or before[:call.start()].endswith("@")
                or re.search(MOCKER + re.escape(receiver) + r"\b", context))


def inspect_document(text, *, rule=EXA, provider_context=False):
    """Provider context also admits relative paths and selected unbound calls."""
    hits = []
    line, previous = 1, 0
    method = rule.path.rsplit("/", 1)[1]
    # Legacy reference pages may include a warning far above their examples.
    banner = method != "*" and re.search(
        r"\b" + re.escape(method) + r"\s+(?:method\s+)?(?:deprecated|retired)\b",
        text[:1600], re.I
    )
    # A method-specific warning can apply to an entire section.
    heading = None if method == "*" else re.compile(
        r"\b(?:deprecated|retired)\s+(?:api|method)\s*[-–—:]\s*[`'\"]?"
        + re.escape(method) + r"\b", re.I
    )
    for match, path, sdk in _mentions(text, rule, provider_context):
        before = text[max(0, match.start()-240):match.start()]
        left = SENTENCE_BREAK.split(before[-110:])[-1].rstrip("「『《〈【“‘（")
        # A bare URL can absorb the period that ends its sentence.
        right = "" if match.group().endswith((".", "?", "!")) else SENTENCE_BREAK.split(
            text[match.end():match.end()+90]
        )[0]
        verb = ACTION.search(left)
        # Long headers can put the start of a curl command far from its URL.
        command = text[max(0, match.start()-1000):match.start()].replace("\\\n", " ")
        call = CURL.search(command)
        name = "curl"
        if call and CURL_VALUE.search(call.group()):
            call = None
        elif not call:
            call = HTTP_CALL.search(before)
            if call and _sends_nothing(call, before, command):
                call = None
            command = before
            name = "HTTP call"
        if call:
            # Arguments are data. Look for warnings before the call instead.
            prefix = command[:call.start()]
            left = re.split(r"[;|&\n。！？]|[.?!]\s+", prefix[-110:])[-1]
            if ASSIGN.match(left):
                left = ""
            comment = COMMENT.search("\n" + prefix)
        elif sdk and rule == EXA and ASSIGN.match(re.sub(r"\bawait\s*$", "", left)):
            left = ""
        # A label counts only at the true start of a line or sentence.
        pieces = SENTENCE_BREAK.split(before)
        label = (len(pieces) > 1 or match.start() <= 240) and LABEL.match(pieces[-1])
        hist = (WARNING.search(left) or HISTORY.search(left) or HISTORY.search(right)
                or REMOVED_AFTER.search(right) or label)
        if not hist:
            suffix = right
            if sdk or (call and name == "HTTP call"):
                # Take the final closing parenthesis, unless a comment follows it.
                tail = re.search(r"\)\s*;?\s*((?:#|//).*|[^)]*)$", right)
                suffix = tail[1] if tail else ""
            hist = (DEPRECATION.search(left) or DEPRECATION.search(suffix)
                    or NAMED_NOTICE.search(left))
        if call and comment and not hist:
            hist = (HISTORY.search(comment[1]) or DEPRECATION.search(comment[1])
                    or AVOID_THIS.search(comment[1]))
        if hist:
            cue = (LABEL_WORD.search(hist.group()).group() if hist is label
                   else hist.groupdict().get("cue") or hist.group().strip(" `*"))
            decision = "history"
        elif verb or call or sdk:
            if banner or (heading and heading.search(
                text[max(0, match.start()-750):match.start()]
            )):
                decision, cue = "unclear", "deprecation notice and example"
            elif match.group().rstrip(".,);:]").endswith("/*"):
                decision, cue = "unclear", "wildcard"
            else:
                decision = "review"
                cue = (sdk if sdk else
                       verb.group().strip(" `:'\"*") if verb else name)
        else:
            decision, cue = "unclear", "context missing"
        line += text.count("\n", previous, match.start())
        previous = match.start()
        hits.append({"path": path, "line": line, "offset": previous, "decision": decision, "cue": cue})
    labels = {h["decision"] for h in hits}
    status = next((k for k in ("review", "unclear", "history") if k in labels), "clear")
    return {"status": status, "matches": hits}
