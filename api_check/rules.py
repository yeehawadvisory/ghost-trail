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
        return candidate == self.path


EXA = Rule("api.exa.ai", "/research/*")
SLACK = Rule("slack.com", "/api/files.upload", "files_upload", "files.upload")
RULES = {"exa": EXA, "slack": SLACK}

# Consume complete URLs first. Never count a path or query on the wrong host.
URL = r"""(?i:https?://|//)[^\s<>`'"]+"""
RELATIVE = r"(?<![\w./:-])/[A-Za-z0-9._~{}$*-]+(?:/[A-Za-z0-9._~{}$*-]+)*(?![\w/])"
HISTORY = re.compile(
    r"\b(deprecated|retired|removed|no longer (?:works|supported|available|valid|accessible)|"
    r"shut (?:down|off)|previously|HTTP\s*410|replaced by|migrate from|used to)\b", re.I
)
WARNING = re.compile(
    r"\b(?:(?:never|do not|don['’]t)\b(?:\s+(?:use|call|invoke|send(?: requests?)? to|submit to))?"
    r"|no\s+(?:uses|utilices|llames a|debes usar))\s*"
    r"[`'\"*]*\s*(?:(?:GET|POST|DELETE|PUT|PATCH)\s+)?[`'\"*]*\s*$", re.I
)
ACTION = re.compile(
    r"(?:\b(?:PUT|GET|POST|DELETE|PATCH)(?:\s+request to|\s+URL)?"
    r"|\b(?:is sent to|send to|call|use|submit to|send a request to|endpoint:))"
    r"[\s`'\":*]*$", re.I
)
CURL = re.compile(r"\bcurl\s+-(?:F\b|X\s*POST\b|-form\b)", re.I)


def _mentions(text, rule, context):
    patterns = [URL]
    if context:
        patterns.append(RELATIVE)
        if rule.python_method:
            patterns.append(r"(?P<sdk>\bclient\s*\.\s*" +
                            re.escape(rule.python_method) + r"\s*\()")
        if rule.rpc_method:
            patterns.append(r"""(?P<rpc>\b\w+\s*\.\s*api_call\s*\(\s*["']""" +
                            re.escape(rule.rpc_method) + r"""["'])""")
    for match in re.finditer("|".join(patterns), text):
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
            authority, sep, suffix = token.split("//", 1)[1].partition("/")
            if authority.lower() != rule.host or not sep:
                continue
            path = "/" + suffix
        if rule.matches_path(path):
            # Only emit the configured path or a short public Exa path template.
            safe_path = rule.path
            if rule == EXA and re.fullmatch(r"/research/v[0-9]+(?:/tasks)?", path):
                safe_path = path
            yield match, safe_path, None


def inspect_document(text, *, rule=EXA, provider_context=False):
    """Enable relative paths and SDK calls only for known vendor material."""
    hits = []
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
        left = re.split(r"[\n]|[.?!]\s+", before[-110:])[-1]
        # A bare URL can absorb the period that ends its sentence.
        right = "" if match.group().endswith((".", "?", "!")) else re.split(
            r"[\n]|[.?!]\s+", text[match.end():match.end()+90]
        )[0]
        hist = WARNING.search(left) or HISTORY.search(left + " " + right)
        verb = ACTION.search(left)
        curl = CURL.search(re.split(r"[;|\n]", before)[-1])
        if hist:
            decision, cue = "history", hist.group().strip(" `*")
        elif verb or curl or sdk:
            if banner or (heading and heading.search(
                text[max(0, match.start()-750):match.start()]
            )):
                decision, cue = "unclear", "deprecation notice and example"
            elif match.group().rstrip(".,);:]").endswith("/*"):
                decision, cue = "unclear", "wildcard"
            else:
                decision = "review"
                cue = (sdk if sdk else
                       verb.group().strip(" `:'\"*") if verb else "curl")
        else:
            decision, cue = "unclear", "context missing"
        hits.append({"path": path, "offset": match.start(), "decision": decision, "cue": cue})
    labels = {h["decision"] for h in hits}
    status = next((k for k in ("review", "unclear", "history") if k in labels), "clear")
    return {"status": status, "matches": hits}
