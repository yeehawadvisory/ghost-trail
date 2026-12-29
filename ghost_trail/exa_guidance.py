"""Evidence that a guide describes current use of Exa Research, outside code."""
import re


# A method in a sentence need not have parentheses. Leave calls to the SDK rule.
REFERENCE = (
    r"(?<![\w.])(?P<reference>(?P<qualified>exa\.)?research\."
    r"(?:create_task|createTask|create))(?!\w|\.\w|\s*\()"
)
PROVIDER = re.compile(r"\bExa (?:Research\b|(?:HTTP )?(?:API|resource|endpoints?)\b)", re.I)
HEADING = re.compile(r"^(#{1,6})[ \t]+(.+)$", re.M)
USE = re.compile(
    r"\b(?:uses?|using|calls?|invokes?|usa|utiliza)"
    r"(?: (?:only|the|latest|current))*"
    r"(?: SDK(?: methods?)?)?[\s:*_'`(]*$"
    r"|\b(?:live|active|new) Exa (?:Deep )?Research (?:integration|workflow|client)[\s:*_'`(]*$",
    re.I,
)
REQUEST = re.compile(
    r"\b(?:curl|HTTP) (?:requests?|calls?|tests?|examples?|conformance)"
    r" (?:stay on|remain on|uses?|go to|to|targets?|hits?)[ \t`*'\"]*$", re.I
)
NEGATIVE = re.compile(
    r"\b(?:removed|migrated? from|replaced?|old|formerly|used to|no longer|"
    r"retired|deprecated|obsolete|avoid|never|not|no|don['’]t|shouldn['’]t|"
    r"stop(?:ped)?|remove|switch(?:ed)? from|instead of|deja de|evita)\b", re.I
)


def _provider_nearby(before):
    # Stop a provider heading from spilling into a section on another API.
    headings = list(HEADING.finditer(before))
    body = before[headings[-1].end():] if headings else before
    if PROVIDER.search(re.split(r"[.?!]\s+|\n\s*\n", body)[-1]):
        return True
    depth = 7
    for heading in reversed(headings):
        if len(heading[1]) >= depth:
            continue
        depth = len(heading[1])
        if PROVIDER.search(heading[2]):
            return True
        if not re.fullmatch(r"(?:HTTP )?API|Requests?|Examples?", heading[2].strip(), re.I):
            break
    return False


def describes_use(match, *, route=False, qualified=False):
    """Require a positive action and provider evidence for an indirect reference."""
    before = match.string[max(0, match.start()-900):match.start()]
    line = before.rsplit("\n", 1)[-1]
    if not (REQUEST if route else USE).search(line) or NEGATIVE.search(line):
        return False
    if match.lastgroup == "reference":
        after = match.string[match.end():match.end()+90]
        if line.count("~~") % 2 and "~~" in after.split("\n", 1)[0]:
            return False
        if re.match(r"[`*' ]*,? (?:which )?(?:was|is|has been) (?:retired|deprecated)\b", after, re.I):
            return False
    return qualified or _provider_nearby(before)
