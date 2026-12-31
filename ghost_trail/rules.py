"""Review visible text with a literal vendor rule. Never follow or execute a match."""
from dataclasses import dataclass
import re

from . import clients, exa_guidance
from .targets import resolve_targets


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
OPEN_EMPHASIS = re.compile(r"(?<![\w*\\])(\*{1,3})(?![\s*])[^*]*$")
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
    r"(?:\s+(?:the\s+)?(?:deprecated|retired))?"
    r"|(?:no|nunca)\s+(?:(?:se\s+)?deb(?:es?|en)\s+)?"
    r"(?:us(?:es?|en|ar)|utilic(?:es?|en)|utilizar|llam(?:es?|en|ar)\s+a)"
    r"|previously\b[,:]?|(?:removed|eliminad[oa])\b)\s*"
    r"[`'\"*]*\s*(?:" + VERBS + r"\s+)?[`'\"*]*\s*$", re.I
)
# A retirement label can introduce a request or describe the endpoint.
# A word inside a request argument is data, even when it looks like a label.
DEPRECATION = re.compile(
    r"^\W*(?:(?:warning|note|todo|aviso|nota):\s*|legacy\s*\(\s*)?"
    r"(?:(?:this|the|este|esta|el|la)\s+)?(?:old,?\s+)?"
    r"(?:(?:endpoint|method|api|route|call|método|ruta|llamada)s?\s+)?"
    r"(?:(?:is|was|are|were|has been|have been|will be|(?:ya )?(?:est[áa]n?|fue|fueron|"
    r"es|son|qued[óo]|quedaron|se encuentran?|han? quedado|ser[áa]n?|(?:se )?han? sido|"
    r"se han?|se consideran?))\s+)?"
    r"(?:(?:now|being|officially|a|ya)\s+)?"
    r"(?P<cue>deprecated|retired|obsolet[oa]s?|deprecad[oa]s?|en desuso|"
    r"retirad[oa]s?|(?:des|dis)continuad[oa]s?)\b(?!-\w)"
    # A conjunction, comma or closing parenthesis can introduce a different noun.
    r"(?=(?:\s+(?:endpoint|method|api|route|call)s?(?:\s+was)?)?\s*"
    r"(?:$|[;|:.!(\]*–—-]|\)(?=\s*(?:$|[:;.!–—-]))|"
    r",\s*(?:use|switch|replace|migrate|see|please|try|instead|usa|utiliza)\b|"
    r"(?:and|y)\s+(?:will|is|was|has|must|should|se|ser[áa])\b|"
    r"(?:in|on|since|as of|desde|en|el|pronto)\b|" + VERBS + r"\b))", re.I
)
# Require a known subject and a direct object to distinguish "Slack retired POST"
# from "use retired POST" or "Slack retired a token, then POST".
RETIREMENT = re.compile(
    r"^\W*(?P<actor>[\w-]+)(?:\s+(?:has|have))?\s+(?P<cue>deprecated|retired)\s+"
    r"[`'\"*]*(?:" + VERBS + r"\s+)?[`'\"*]*\s*$", re.I
)
OTHER_ROUTE = re.compile(r"https?://|(?<![\w/])/[a-zA-Z0-9_~-]", re.I)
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
# Some guides use unquoted form placeholders such as file=@### file name ###.
CURL_PLACEHOLDER = re.compile(
    r"(?<=[=@])(?:###[ \t]+[\w. -]{1,80}###|"
    r"<[A-Z][A-Z0-9_]{0,63}>(?:,[ \t]*<[A-Z][A-Z0-9_]{0,63}>){0,7})(?=[ \t])"
)
# Read curl options and their values, so the URL must be an argument of the command.
WORD = r"""(?:"(?:\\.|[^"\\])*"|'[^']*'|\\.|[^\s;|&<>"'\\])+"""
CURL = re.compile(
    r"\bcurl(?:[ \t]+-" + WORD + r"(?:[ \t]+(?!-)" + WORD + r")?)*[ \t]+(?:--url=)?[\"']?$", re.S
)
# A continued line may start another option or carry on spelling the URL.
CURL_CONTINUATION = re.compile(r"\r?\n(?:$|\s|[|&;)]|-(?:[A-Za-z]|-[a-z][\w-]*)(?:\s|=|$))")
# A URL after one of these options is a referrer, proxy or payload, not the request target.
CURL_VALUE = re.compile(
    r"[ \t](?:-[aBfgGiIjJkLlMnNOpqRsSvZ0-9#]*[AbcdDeEFHKmoPQrtTuUwxXyYzC]"
    r"|--(?:referer|proxy|preproxy|doh-url|data(?:-\w+)?|json|form(?:-string)?|header|user-agent"
    r"|cookie|output|user|request))[ \t]+[\"']?$"
)
# The URL must be the first argument, or follow the HTTP method in a request() call.
HTTP_CALL = re.compile(
    r"(?:\b(?:await|new)\s+)*\b(?:\w+\s*\.\s*(?:\w+\s*\.\s*)*(?:get|post|put|patch|delete)\s*\("
    r"|(?:\w+\s*\.\s*)*restTemplate\s*\.\s*postFor(?:Entity|Object)\s*\("
    r"|(?:\w+\s*\.\s*)*curl_setopt\s*\(\s*\$\w+\s*,\s*CURLOPT_URL\s*,"
    r"|(?:\w+\s*\.\s*)*(?:fetch|axios|urlopen|Request)\s*\("
    r"|(?:\w+\s*\.\s*)*(?:request|NewRequest)\s*\(\s*[\"']" + VERBS + r"[\"']\s*,)"
    r"\s*(?:url\s*=\s*)?[rbf]?[\"'`]$", re.I
)
# Require adjacent sibling fields. A standalone URL can be a link or a callback.
METHOD_FIELD = r"""["']?method["']?[ \t]*:[ \t]*["':]?""" + VERBS + r"""\b["']?"""
URL_FIELD = r"""["']?url["']?[ \t]*:[ \t]*["']?$"""
REQUEST_FIELDS = re.compile(
    r"^(?P<indent>[ \t]*)(?:(?P<method>" + METHOD_FIELD + r"),?[ \t]*\r?\n(?P=indent))?"
    + URL_FIELD, re.M | re.I
)
AXIOS_FIELDS = re.compile(
    r"(?<![\w.])axios\(\s*\{\s*(?:(?P<method>" + METHOD_FIELD + r")\s*,\s*)?" + URL_FIELD, re.I
)
FORM_SUBMIT = re.compile(r"""(?<![\w.])form\.submit\(\s*['"]$""")
FORM_IMPORT = re.compile(r"""\b(?:require\(\s*|from\s+)['"]form-data['"]""")
URL_ASSIGN = re.compile(
    r"""^[ \t]*(?:(?:const|let|var)[ \t]+)?(\$?[a-zA-Z_]\w*)[ \t]*:?=[ \t]*"""
    r"""(new URL\(\s*)?(['"`])$""", re.M
)
# Limit variable references to known clients. For instance, a dictionary can also call get().
URL_TARGET = re.compile(
    r"^[ \t]*(?:(?:(?:const|let|var)\s+)?\w+(?:,\s*\w+)?\s*:?=\s*|return\s+)?(?:await\s+)?"
    r"(?P<client>(?:(?:requests|session|httpx|client|axios)\.(?:get|post|put|patch|delete|PostAsync)"
    r"|fetch|UrlFetchApp\.fetch|axios|urlopen)\(\s*(?:url\s*=\s*)?"
    r"""|(?:requests\.request|http\.NewRequest)\(\s*['"]""" + VERBS + r"""['"]\s*,\s*)$"""
)
POWERSHELL_TARGET = re.compile(r"^\s*Invoke-(?:WebRequest|RestMethod)\s+-Uri\s+$", re.I)
PHP_TARGET = re.compile(
    r"^\s*(?:\$\w+\s*=\s*|return\s+)?(?:\$client->(?:post|get|put|patch|delete)\(\s*"
    r"|curl_setopt\(\s*\$\w+\s*,\s*CURLOPT_URL\s*,\s*)$"
)
# Identify a direct handoff from a request options object to its HTTP client.
URL_OPTIONS = re.compile(r"^[ \t]*const\s+(\w+)\s*=\s*\{\s*url\s*:\s*$", re.M)
# Permit three nested option objects, such as a file's multipart metadata.
OPTION_FIELDS = r"[^{};]*"
for _ in range(3):
    OPTION_FIELDS = r"(?:[^{};]|\{" + OPTION_FIELDS + r"\})*"
OPTIONS_CALL = re.compile(
    r"\s*(?:,(?P<body>" + OPTION_FIELDS + r"))?\}\s*;?\s*"
    r"(?:await\s+)?(?:request(?:\.(?:post|get|put|patch|delete))?|axios)\(\s*(\w+)\s*[,)]"
)
# Mock registrations and route definitions look like requests but send nothing.
NOT_SENT = re.compile(
    r"\b(?:\w*mock\w*|responses|respx|httpretty)\s*\."
    r"|\b(?:app|router|server|fastify)\s*\.\s*\w+\s*\(", re.I
)
MOCKER = r"\bMocker\([^)\n]*\)\s+as\s+"
EXA_ROUTE = re.compile(
    r"\b(?:Exa(?: Research)? API|API de Exa(?: Research)?)\s*[:(–—-]\s*[`*]*"
    + VERBS + r"[ \t]+$", re.I
)
TABLE_VERB = re.compile(r"\|[ \t]*(" + VERBS + r")[ \t]*\|[ \t]*`*$", re.I)
EXA_IMPORT = (
    r"^[ \t]*(?P<imports>from[ \t]+(?P<package>[\w.]+)[ \t]+import[ \t]+"
    r"(?P<names>\([\w,\s]*\)|[\w, \t]+)|import[ \t]+exa_py(?![\w.]|[ \t]+as\b)"
    r"""|import\s+Exa(?:\s*,\s*\{[^}\n]*\})?\s+from\s+['"](?P<js>[^'"\n]+)['"])"""
)
CLIENT = r"(?:(?:self|cls|this)\.)?[a-zA-Z_]\w*"
ASSIGNMENT = (r"^[ \t]*(?:(?:const|let|var)[ \t]+)?(?P<variable>" + CLIENT + r"(?:\.client)?)"
              r"[ \t]*(?::[ \t]*[\w.]+[ \t]*)?=(?!=)[ \t]*")
RUBY_REQUIRE = r"""^[ \t]*(?P<ruby>require[ \t]+(?:'exa'|"exa"))(?=[ \t]*(?:#|\r?$))"""
RUBY_CLIENT = "Exa::Client.new"
EXA_CLASS = r"(?:new Exa|(?:exa_py\.)?(?:Async)?Exa|Exa::Client\.new)"
# Allow a single nested call, such as os.getenv("EXA_API_KEY"), inside a client setup.
CLIENT_ARGS = r"\((?:[^()\n]|\([^()\n]*\))*\)"
# Ruby helpers may be defined after their first use. Require a returned client.
RUBY_FACTORY = re.compile(
    r"^([ \t]*)def[ \t]+(\w+)(?:\(\))?[ \t]*\r?\n[ \t]*(?:@\w+[ \t]*\|\|=[ \t]*)?"
    r"(?:(begin)[ \t]*\r?\n(?:[ \t]*\w+[ \t]*=[^\n]{1,240}\r?\n){0,3}[ \t]*)?"
    r"Exa::Client\.new" + CLIENT_ARGS + r"[ \t]*\r?\n(?(3)[ \t]*end[ \t]*\r?\n)\1end\b", re.M
)
RUBY_MODULE = re.compile(r"^[ \t]*module[ \t]+Exa[ \t]*\r?$", re.M)
RUBY_SEARCH = re.compile(r"(?<![\w.])client\.search\.(?:contents|find_similar|answer)\(")
# A chained call assigns its result to the variable.
CONSTRUCTOR = re.compile("(" + EXA_CLASS + r")\s*(?!" + CLIENT_ARGS + r"\s*\.)\(")
# Only bind a direct reference to a known client's research namespace.
RESEARCH_ALIAS = re.compile(
    r"(?:(?P<direct>" + CLIENT + r")|\((?P<cast>" + CLIENT + r")\s+as\s+\w+\))"
    r"[ \t]*\.[ \t]*research[ \t]*(?=;|#|//|$)", re.M
)
RESEARCH = (
    r"(?<![\w.])(?P<research>(?:(?:(?P<inline>" + EXA_CLASS + r")\s*" + CLIENT_ARGS + r"|"
    r"(?P<client>" + CLIENT + r"))\s*\.\s*research|(?P<alias>" + CLIENT + r"))\s*\.\s*"
    r"(?P<method>create|create_task|get_task|poll_task|list_tasks|createTask|getTask|pollTask|listTasks|"
    r"get|list|cancel)\s*\()"
)


# Relative paths and imported endpoint names need additional provider evidence.
EXAMPLE_BOUNDARY = (
    r"^[ \t]*(?P<boundary>package[ \t]+(?P<pkg>\w+)[ \t]*\r?$|"
    r"(?:`{3,}|~{3,})(?:[ \t]*(?P<language>[\w+-]+)[ \t]*\r?$)?)"
)
GO_REQUEST = (
    r'(?<![\w.])(?P<go_request>(?:\w+\.){1,3}newRequest\(\s*\w+\s*,\s*'
    r'http\.Method(?:Get|Post|Delete)\s*,\s*"/?research/v\d+(?:/tasks)?")(?=\s*[,)])'
)
AXIOS_EXA = re.compile(
    r"axios\.create\(\s*\{\s*baseURL\s*:\s*(\w+)\.BASE_URL\s*,\s*headers\s*:\s*\{"
    r"""[^{};]{0,512}["']x-api-key["']\s*:\s*process\.env\.EXA_API_KEY(?=\s*(?:[,}]|\|\||\?\?))"""
)
AXIOS_RESEARCH = (
    r"(?<![\w.])(?P<axios_request>(?P<instance>\w+)\.(?:post|get|delete)(?:<[\w.]+>)?\(\s*"
    r"(?P<template>`\$\{)?(?P<config>\w+)\.ENDPOINTS\.RESEARCH_TASKS"
    r"(?(template)\}(?:/\$\{\w+\})?`))(?=\s*[,)])"
)


# Keep the receiver tied to an SDK. Other libraries also expose files.upload().
SLACK_IMPORT = (
    r"^[ \t]*(?P<slack_import>from[ \t]+(?P<source>[\w.]+)[ \t]+import[ \t]+"
    r"(?P<names>\([\w,\s]*\)|[\w, \t]+)|import[ \t]+(?P<module>slack(?:_sdk)?)(?![\w.]|[ \t]+as\b)"
    r"|(?:import|const|let|var)\s+\{(?P<members>[\w,\s]+)\}\s*(?:from\s+|=\s*require\s*\(\s*)"
    r"""['"](?P<package>[@\w./-]+)['"])"""
)
SLACK_CLASS = re.compile(
    r"((?:(?:slack_sdk|slack)\.)?(?:Async)?WebClient|SlackClient|Slacker|new (?:WebClient|App))"
    r"\s*(?!" + CLIENT_ARGS + r"\s*\.)\("
)
SLACK_UPLOAD = (
    r"(?<![\w.])(?P<upload>(?P<receiver>" + CLIENT + r"(?:\.client)?)\s*\.\s*"
    r"(?:(?P<python>files_upload)\s*\(|(?P<javascript>files\s*\.\s*upload)\s*\("
    r"""|api_call\s*\(\s*(?:api_method\s*=\s*)?["']files\.upload["'](?=\s*(?:[,)]|$))))"""
)
SLACK_API = re.compile(r"\b(?:Slack (?:API|SDK|Web API)|slackclient)\b", re.I)
SLACK_BOLT = re.compile(r"\b(?:Slack Bolt|Bolt for Slack)\b", re.I)
SLACK_MIGRATION = re.compile(
    r"\b(?:migrat(?:e|ing)|switch(?:ing)?) from [`']?(?:\w+\.)?files_upload(?:\(\))?[`']?"
    r" to [`']?(?:\w+\.)?files_upload_v2\b", re.I
)


def _slack_import(match, classes):
    if match["module"]:
        for name in ("WebClient", "AsyncWebClient"):
            classes[match["module"] + "." + name] = "python"
    elif match["members"]:
        members = {name.strip() for name in match["members"].split(",")}
        if "WebClient" in members:
            known = match["package"] in ("@slack/web-api", "@slack/client")
            classes["new WebClient"] = "javascript" if known else None
        if "App" in members:
            classes["new App"] = "bolt" if match["package"] == "@slack/bolt" else None
    else:
        names = {name.strip() for name in match["names"].strip("()").split(",")}
        if "Slacker" in names:
            classes["Slacker"] = "slacker" if match["source"] == "slacker" else "other"
        known = match["source"] in {
            "slack", "slack.web", "slack.web.client", "slackclient",
            "slack_sdk", "slack_sdk.web", "slack_sdk.web.client", "slack_sdk.web.async_client",
        }
        for name in names & {"WebClient", "AsyncWebClient", "SlackClient"}:
            classes[name] = "python" if known else "other"


def _slack_client(text, start, classes):
    init = SLACK_CLASS.match(text, start)
    if not init:
        return None
    if init[1] in classes:
        return classes[init[1]]
    # A Slack API tutorial may show a token-based client setup but omit the import.
    if SLACK_API.search(text, max(0, start-1000), start):
        if init[1] == "SlackClient":
            return "python"
        if init[1] in ("WebClient", "AsyncWebClient") and re.match(r"\s*token\s*=", text[init.end():init.end()+80]):
            return "python"


def _slack_upload(match, clients, context):
    name = match["receiver"]
    if match["javascript"]:
        if name in clients:
            return "files.upload" if clients[name] in ("javascript", "slacker") else None
        # Bolt exposes its WebClient as app.client.
        app = name.removesuffix(".client")
        if name != app and clients.get(app) == "bolt":
            return "files.upload"
        if name == "app.client" and app not in clients:
            if SLACK_BOLT.search(match.string, max(0, match.start()-1000), match.start()):
                return "files.upload"
    else:
        # A known provider can re-export clients through a local module.
        contextual = context and (name.rsplit(".", 1)[-1] == "client" or not match["python"])
        if clients.get(name) == "python" or contextual:
            return "client.files_upload" if match["python"] else "api_call files.upload"


def _command_prefix(match):
    # Long headers can put the start of a curl command far from its URL.
    start = match.start()
    command = match.string[max(0, start-1000):start].replace("\\\n", " ")
    if "###" in command or "<" in command:
        command = CURL_PLACEHOLDER.sub("placeholder", command)
    return command


def _strip_url_punctuation(token):
    return token.rstrip(".,);:]").removesuffix("**").rstrip(".,);:]")


def _exact_boundary(match, tail):
    """Recognize separators only after the entire configured path."""
    # A bold span can start on an earlier line or beyond the local window.
    # Strip punctuation from the suffix so a dot in the configured path survives.
    if _strip_url_punctuation(tail) in ("", "/") or TRAILING_PROSE.fullmatch(tail):
        return True
    start = match.start()
    before = match.string[max(0, start-110):start].split("\n")[-1]
    if before.endswith(('"', "'", "`")) or "?" in match[0] or "#" in match[0]:
        return False
    tail = tail.removeprefix("/")
    # Emphasis can enclose a whole instruction, including a curl command.
    marker = tail.rstrip(".,);:!")
    if marker in ("*", "**", "***"):
        opening = OPEN_EMPHASIS.search(before)
        return opening is not None and opening[1] == marker
    if CURL.search(_command_prefix(match)):
        # Unquoted shell operators end the argument. A bang is part of the path.
        if tail == "\\":
            return CURL_CONTINUATION.match(match.string, match.end()) is not None
        return tail.startswith(("|", "&", ";", ")"))
    if tail.startswith("]("):
        return before.endswith("[") and tail.rstrip(".,;:!").endswith(")")
    if marker in ("_", "__", "~~"):
        return before.endswith(marker)
    if marker == "}":
        return before.endswith("{")
    return (marker in ("", "]") or tail.startswith("&nbsp;")
            or (tail.startswith("|") and "|" in before)
            or re.fullmatch(r"\[\^[\w-]+\]", marker) is not None)


def _mentions(text, rule, context):
    patterns = [URL]
    constructors = set()
    research_aliases = {}
    clients = {}
    if rule == EXA:
        ruby_search = None
        patterns.extend((EXA_IMPORT, RUBY_REQUIRE, ASSIGNMENT, EXAMPLE_BOUNDARY, GO_REQUEST,
                         AXIOS_RESEARCH, RESEARCH, exa_guidance.REFERENCE))
        go_exa = False
        axios_configs = {}
    if rule == SLACK:
        patterns.extend((SLACK_IMPORT, ASSIGNMENT, SLACK_UPLOAD))
        classes = {}
    if context or rule == EXA:
        patterns.append(RELATIVE)
    if context:
        if rule.python_method:
            patterns.append(r"(?P<sdk>\bclient\s*\.\s*" +
                            re.escape(rule.python_method) + r"\s*\()")
        if rule.rpc_method:
            patterns.append(r"""(?P<rpc>\b\w+\s*\.\s*api_call\s*\(\s*["']""" +
                            re.escape(rule.rpc_method) + r"""["'])""")
    for match in re.finditer("|".join(patterns), text, re.MULTILINE):
        # A method name alone cannot identify the provider in a search result.
        if match.lastgroup == "slack_import":
            _slack_import(match, classes)
            continue
        if rule == SLACK and match.lastgroup == "variable":
            clients[match["variable"]] = _slack_client(text, match.end(), classes)
            continue
        if match.lastgroup == "upload":
            cue = _slack_upload(match, clients, context)
            if cue:
                yield match, rule.path, cue
            continue
        if match.lastgroup == "ruby":
            if RUBY_CLIENT in constructors:
                continue
            constructors.add(RUBY_CLIENT)
            if "```" not in text and "~~~" not in text:
                for factory in RUBY_FACTORY.finditer(text, match.end()):
                    clients.setdefault(factory[2], RUBY_CLIENT)
                # A truncated module may omit its client helper.
                module = RUBY_MODULE.search(text, match.end())
                if module and not re.search(r"(?m)^[ \t]*def[ \t]+client\b", text):
                    ruby_search = RUBY_SEARCH.search(text, module.end())
            continue
        if match.lastgroup == "boundary":
            go_exa = match["pkg"] == "exa"
            axios_configs.clear()
            # Ruby setup and use can span snippets, but not a change of language.
            language = (match["language"] or "").lower()
            if RUBY_CLIENT in constructors and (match["pkg"] or language not in ("", "ruby", "rb")):
                constructors.remove(RUBY_CLIENT)
                clients = {key: val for key, val in clients.items() if val != RUBY_CLIENT}
                research_aliases = {key: val for key, val in research_aliases.items() if val != RUBY_CLIENT}
                ruby_search = None
            continue
        if match.lastgroup == "go_request":
            if go_exa and not NOT_SENT.search(match.group()):
                yield match, rule.path, "newRequest"
            elif context:
                # Preserve the literal path when the package cannot identify the client.
                route = re.compile(RELATIVE).search(text, match.start(), match.end())
                if route:
                    yield route, route.group(), None
            continue
        if match.lastgroup == "axios_request":
            if axios_configs.get(match["instance"]) == match["config"]:
                yield match, rule.path, "RESEARCH_TASKS"
            continue
        if match.lastgroup == "reference":
            qualified = bool(match["qualified"])
            target = "exa" if qualified else "research"
            if target in clients and not clients[target] and target not in research_aliases:
                continue
            if exa_guidance.describes_use(match, qualified=qualified):
                yield match, rule.path, "Exa SDK description"
            continue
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
            alias = RESEARCH_ALIAS.match(text, match.end())
            target = match["variable"]
            config = AXIOS_EXA.match(text, match.end())
            axios_configs[target] = config[1] if config else None
            research_aliases.pop(target, None)
            if alias:
                source = clients.get(alias["direct"] or alias["cast"])
                if source:
                    research_aliases[target] = source
            clients[target] = init[1] if init and init[1] in constructors else None
            continue
        if match.lastgroup == "research":
            name = match["client"]
            if match["inline"]:
                known = match["inline"] if match["inline"] in constructors else None
            elif match["alias"]:
                known = research_aliases.get(match["alias"])
            elif name == "client" and name not in clients and ruby_search and ruby_search.end() <= match.start():
                known = RUBY_CLIENT
            else:
                known = clients.get(name, context and name in ("client", "exa"))
            if match["method"] in ("get", "list", "cancel") and known != RUBY_CLIENT:
                continue
            if not known and name == "exa" and name not in clients:
                known = exa_guidance.describes_use(match, qualified=True)
            if known:
                yield match, rule.path, "research." + match["method"]
            continue
        if match.lastgroup == "sdk":
            yield match, rule.path, "client." + rule.python_method
            continue
        if match.lastgroup == "rpc":
            yield match, rule.path, "api_call " + rule.rpc_method
            continue
        token = re.split(r"[?#]", match.group(), maxsplit=1)[0]
        relative = token.startswith("/") and not token.startswith("//")
        if relative or rule.path.endswith("/*"):
            token = _strip_url_punctuation(token)
        if relative:
            if rule == EXA and re.fullmatch(r"/research/v[0-9]+(?:/tasks)?", token):
                if exa_guidance.describes_use(match, route=True):
                    yield match, token, "Exa request description"
                    continue
            if not context and not EXA_ROUTE.search(text[max(0, match.start()-80):match.start()]):
                continue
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
                    and not rule.matches_path(path) and _exact_boundary(match, path[len(rule.path):])):
                path = rule.path
        if rule.matches_path(path):
            yield match, _public_path(rule, path), None


def _public_path(rule, path):
    # Only emit the configured path or a short public Exa path template.
    if rule == EXA and re.fullmatch(r"/research/v[0-9]+(?:/tasks)?", path):
        return path
    return rule.path


def _assigned_target(text, match, before):
    """Follow the first nearby use of a complete URL literal in the same code block."""
    binding = URL_ASSIGN.search(before)
    if not binding:
        return None, None
    name, wrapper, quote = binding.groups()
    end = re.escape(quote) + (r"\s*\)" if wrapper else "") + r"[ \t]*(?=;|#|//|\r?\n)"
    tail = text[match.end():match.end()+2048]
    literal = re.match(end, tail)
    if not literal:
        return None, None
    block = re.split(r"```|~~~", tail[literal.end():], maxsplit=1)[0]
    # Any earlier use, including assigning a different URL, breaks the association.
    target = r"url\b(?:\s*=\s*url)?" if name == "url" else re.escape(name)
    ref = re.search(r"(?<!\w)" + target + r"\b", block, re.I if name.startswith("$") else 0)
    if not ref:
        return None, None
    prefix, rest = block[:ref.start()], block[ref.end():]
    line = prefix.removeprefix(";").rsplit("\n", 1)[-1]
    if name.startswith("$"):
        powershell = POWERSHELL_TARGET.match(line) and re.match(r"(?:\s|$)", rest)
        php = ref[0] == name and PHP_TARGET.match(line) and re.match(r"\s*[,)]", rest)
        if not (powershell or php):
            return None, None
    elif prefix.endswith(("$", "${")):
        marker = "${" if prefix.endswith("${") else "$"
        cmd = prefix[:-len(marker)].replace("\\\n", " ").rsplit("\n", 1)[-1].lstrip()
        closing = ("}" if marker == "${" else "") + ('"' if cmd.endswith('"') else "")
        if (not cmd.startswith("curl") or cmd.endswith("'") or not CURL.fullmatch(cmd)
                or CURL_VALUE.search(cmd) or not re.match(re.escape(closing) + r"(?:\s|[;|&]|$)", rest)):
            return None, None
    elif (options := URL_OPTIONS.search(prefix)):
        call = OPTIONS_CALL.match(rest)
        if (not call or options[1] != call[2]
                or re.search(r"\burl\b|\.\.\.|\[", call["body"] or "")):
            return None, None
    else:
        site = URL_TARGET.match(line)
        if not site or not re.match(r"\s*[,)]", rest):
            return None, None
        receiver = re.match(r"\w+", site["client"])[0]
        if re.search(MOCKER + re.escape(receiver) + r"\b", before + prefix):
            return None, None
    comment = COMMENT.search(prefix)
    warning = comment and _comment_warning(comment[1])
    note = re.search(r"\)[ \t]*;?[ \t]*(?:#|//)([^)]*)$", rest.split("\n", 1)[0])
    return binding, warning or (note and _comment_warning(note[1]))


def _request_fields(before, after):
    fields = REQUEST_FIELDS.search(before) or AXIOS_FIELDS.search(before)
    if not fields or fields["method"]:
        return fields
    if fields.re is REQUEST_FIELDS:
        join = r",?[ \t]*\r?\n" + re.escape(fields["indent"])
    else:
        join = r"\s*,\s*"
    if re.match(r"""["']?""" + join + METHOD_FIELD + r"(?=\s|,|}|$)", after, re.I):
        return fields


def _sends_nothing(call, before, context):
    """Recognize mocks, including "with requests_mock.Mocker() as m", and route decorators."""
    receiver = re.match(r"\w+", call.group())[0]
    return bool(NOT_SENT.search(call.group()) or before[:call.start()].endswith("@")
                or re.search(MOCKER + re.escape(receiver) + r"\b", context))


def _deprecation_before(text):
    """An earlier request can be deprecated while the next one is recommended."""
    return None if OTHER_ROUTE.search(text) else DEPRECATION.search(text)


def _comment_warning(text):
    """A comment may describe an expired token or a different endpoint."""
    text = text.strip()
    if OTHER_ROUTE.search(text):
        return None
    subject = re.sub(r"^(?:this|the) ", "", text, flags=re.I)
    predicate = re.sub(r"^(?:endpoint|method|call|api) (?:is )?", "", subject, flags=re.I)
    return (DEPRECATION.search(text) or AVOID_THIS.search(text)
            or HISTORY.match(subject) or HISTORY.match(predicate))


def _request_notice(comment):
    # "Deprecated: password authentication" is not a warning about the call.
    note = comment.strip().rstrip(".!")
    # Only split off advice naming a replacement route. Authentication
    # and other unrelated migration instructions can use the same verbs.
    notice = re.split(r"[,;:.–—]\s*(?:use|switch to|migrate to|usa|utiliza)\s+[`']?/"
                      r"(?=[a-z])", note, maxsplit=1, flags=re.I)[0]
    return (DEPRECATION.fullmatch(notice) or AVOID_THIS.search(note)
            or re.fullmatch(r"no longer works|(?:deprecated|retired) in v[0-9.]+", note, re.I))


def _add_resolved(text, rule, hits):
    """Check comments outside the call. Never classify payload text as a notice."""
    existing = {hit["offset"]: hit["decision"] for hit in hits}
    covered = set()
    additions = []
    for request in resolve_targets(text, rule):
        # Prefer an existing decision for the same literal in a template.
        argument = text[request.argument:min(request.end, request.argument+256)].split(",", 1)[0]
        literal = re.search(URL, argument)
        if literal:
            offset = request.argument + literal.start()
            if offset in existing:
                if existing[offset] != "unclear":
                    continue
                covered.add(offset)
        prefix = text[max(0, request.start-240):request.start]
        comment = COMMENT.search("\n" + prefix)
        warning = comment and _request_notice(comment[1])
        if request.end > request.argument:
            suffix = text[request.end:request.end+240]
            note = re.match(r"[ \t]*;?[ \t]*(?:#|//)([^\n]*)", suffix)
            warning = warning or (note and _request_notice(note[1]))
        path = _public_path(rule, request.path)
        # A relative path inside the target can already be present in context
        # mode. Keep the call-site decision, leaving other arguments alone.
        relative = re.search(RELATIVE, argument)
        if relative and rule.matches_path(relative[0]):
            covered.add(request.argument + relative.start())
        additions.append({
            "path": path, "offset": request.argument,
            "decision": "history" if warning else "review",
            "cue": "retirement notice" if warning else "resolved request target",
        })
    if additions:
        hits[:] = [h for h in hits if h["offset"] not in covered]
        hits.extend(additions)
        hits.sort(key=lambda hit: hit["offset"])


def inspect_document(text, *, rule=EXA, provider_context=False, typescript=None):
    """Provider context also admits relative paths and selected unbound calls."""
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
        left = SENTENCE_BREAK.split(before[-110:])[-1].rstrip("「『《〈【“‘（")
        # A bare URL can absorb the period that ends its sentence.
        right = "" if match.group().endswith((".", "?", "!")) else SENTENCE_BREAK.split(
            text[match.end():match.end()+90]
        )[0]
        verb = ACTION.search(left)
        if rule == EXA and match.group().startswith("/"):
            # A provider label between a warning and the verb belongs to the route.
            route = EXA_ROUTE.search(left)
            if route:
                left = left[:route.start()]
        if not verb and provider_context:
            verb = TABLE_VERB.search(left)
        command = _command_prefix(match)
        call = CURL.search(command)
        assigned_warning = None
        name = "curl"
        if call and CURL_VALUE.search(call.group()):
            call = None
        elif not call:
            call = HTTP_CALL.search(before)
            if not call and "form.submit" in before and FORM_IMPORT.search(command):
                call = FORM_SUBMIT.search(before)
            if call and _sends_nothing(call, before, command):
                call = None
            command = before
            name = "HTTP call"
        if not call and not sdk:
            call = _request_fields(before, text[match.end():match.end()+120])
            name = "request fields"
        comment = None
        if not call and not sdk:
            call, assigned_warning = _assigned_target(text, match, before)
            command, name = before, "URL variable"
        if call:
            # Arguments are data. Look for warnings before the call instead.
            prefix = command[:call.start()]
            left = re.split(r"[;|&\n。！？]|[.?!]\s+", prefix[-110:])[-1]
            if name == "URL variable":
                left = ""
                # A request on the same line can contain arbitrary data.
                right = re.split(r";(?![ \t]*(?:#|//))", right, maxsplit=1)[0]
            elif ASSIGN.match(left):
                left = ""
            comment = COMMENT.search("\n" + prefix)
        elif sdk and rule in (EXA, SLACK):
            left = re.sub(r"\bawait\s*$", "", left)
            if ASSIGN.match(left):
                left = ""
            comment = COMMENT.search("\n" + before)
        # A label counts only at the true start of a line or sentence.
        pieces = SENTENCE_BREAK.split(before)
        label = (len(pieces) > 1 or match.start() <= 240) and LABEL.match(pieces[-1])
        suffix = right
        # Descriptions and relative routes have no argument list to strip.
        sdk_call = sdk and match.lastgroup not in (None, "reference")
        if sdk_call or (call and name == "HTTP call"):
            # Take the final closing parenthesis, unless a comment follows it.
            tail = re.search(r"\)\s*;?\s*((?:#|//).*|[^)]*)$", right)
            suffix = tail[1] if tail else ""
        if sdk_call and rule in (EXA, SLACK):
            # A file title or research query can contain retirement words.
            right = suffix
        if not sdk and not call and not rule.path.endswith("/*"):
            # A wrapper can separate a warning from the URL.
            left = re.sub(r"(?<=\s)(?:_{1,2}|~~|\[|\{)$", "", left)
        hist = (assigned_warning or WARNING.search(left) or HISTORY.search(left) or HISTORY.search(right)
                or REMOVED_AFTER.search(right) or label)
        if not hist:
            hist = (_deprecation_before(left) or DEPRECATION.search(suffix)
                    or NAMED_NOTICE.search(left))
        if not hist:
            notice = RETIREMENT.match(left)
            if notice and notice["actor"].lower() in ("we", "they", *rule.host.split(".")[:-1]):
                hist = notice
        if comment and not hist:
            if sdk and rule == EXA:
                # A longer comment may concern the token or another API.
                note = comment[1].strip().rstrip(".!")
                hist = DEPRECATION.fullmatch(note) or AVOID_THIS.search(note)
            else:
                hist = _comment_warning(comment[1])
        if hist:
            cue = (LABEL_WORD.search(hist.group()).group() if hist is label
                   else hist.groupdict().get("cue") or hist.group().strip(" `*"))
            decision = "history"
        elif verb or call or sdk:
            section = text[max(0, match.start()-750):match.start()]
            migration = sdk and rule == SLACK and SLACK_MIGRATION.search(section)
            if banner or migration or (heading and heading.search(section)):
                decision, cue = "unclear", "deprecation notice and example"
            elif rule.path.endswith("/*") and match.group().rstrip(".,);:]").endswith("/*"):
                decision, cue = "unclear", "wildcard"
            else:
                decision = "review"
                cue = (sdk if sdk else
                       verb[0].strip("| `:'\"*") if verb else name)
        else:
            decision, cue = "unclear", "context missing"
        hits.append({"path": path, "offset": match.start(), "decision": decision, "cue": cue})
    _add_resolved(text, rule, hits)
    if rule == EXA:
        clients.add_clients(text, hits, typescript)
    line, previous = 1, 0
    for hit in hits:
        line += text.count("\n", previous, hit["offset"])
        previous = hit["offset"]
        hit["line"] = line
    labels = {h["decision"] for h in hits}
    status = next((k for k in ("review", "unclear", "history") if k in labels), "clear")
    return {"status": status, "matches": hits}
