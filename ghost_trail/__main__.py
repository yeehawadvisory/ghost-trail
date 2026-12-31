"""Run the offline demo, inspect a local file, or search with Exa."""
import argparse
import json
import sys
from pathlib import Path

from .clients import validate_compiler
from .discovery import discover, request_body
from .rules import RULES, Rule, inspect_document


FAIL_ON = {
    "review": ("review",),
    "unclear": ("review", "unclear"),
}
GUIDES = {
    "exa": "https://exa.ai/docs/agent/quickstart",
    "slack": "https://docs.slack.dev/messaging/working-with-files/",
}
EXAMPLES = {
    "exa": (
        "POST https://api.exa.ai/research/v1",
        "Do not use POST https://api.exa.ai/research/v1",
        "POST https://api.exa.ai/agent/runs",
    ),
    "slack": (
        "POST https://slack.com/api/files.upload",
        "POST https://slack.com/api/files.upload is retired.",
        "POST https://slack.com/api/files.getUploadURLExternal",
    ),
}


def demo(provider):
    for example in EXAMPLES[provider]:
        status = inspect_document(example, rule=RULES[provider])["status"]
        print(f"{status:<9}{example}")
    print(f"Guide    {GUIDES[provider]}")


def read_rule(path):
    if path.stat().st_size > 4096:
        raise ValueError("A local rule must be at most 4096 bytes.")
    text = path.read_text(encoding="utf-8-sig")
    try:
        value = json.loads(text)
    except RecursionError:
        raise ValueError("The local rule JSON is nested too deeply.") from None
    if not isinstance(value, dict) or not {"host", "path"} <= value.keys() or (
        value.keys() - {"host", "path", "python_method", "rpc_method"}
    ):
        raise ValueError("Expected host and path, plus optional python_method and rpc_method.")
    return Rule(**value)


def main():
    parser = argparse.ArgumentParser(description="Ghost Trail checks guides for retired API calls.")
    commands = parser.add_subparsers(dest="action", required=True)
    show = commands.add_parser("demo", help="Run three offline examples.")
    check = commands.add_parser("check", help="Read one local UTF-8 file offline.")
    search = commands.add_parser("discover", allow_abbrev=False,
                                 help="Preview a search or opt in to Exa Search.")
    profiles = check.add_mutually_exclusive_group()
    for group in (show, profiles, search):
        group.add_argument("--provider", default="exa", choices=sorted(RULES))
    profiles.add_argument("--rule", type=Path, help="Use a local JSON rule.")
    check.add_argument("file", type=Path)
    check.add_argument("--context", action="store_true",
                       help="Include relative paths and unbound SDK calls for a known provider.")
    check.add_argument("--fail-on", choices=tuple(FAIL_ON),
                       help="Exit 3 for review findings. Choose unclear to include ambiguous findings too.")
    search.add_argument("--language", default="en", choices=("en", "es"))
    search.add_argument("--mode", default="lite", choices=("lite", "auto"))
    search.add_argument("--live", action="store_true",
                        help="Send one potentially billable search using EXA_API_KEY.")
    for command in (check, search):
        command.add_argument("--typescript", type=Path, metavar="FILE",
                             help="Analyze Exa JS/TS clients with a trusted typescript.js file.")
    args = parser.parse_args()
    compiler = getattr(args, "typescript", None)
    if compiler and (args.provider != "exa" or getattr(args, "rule", None)):
        parser.error("--typescript is available for the built-in Exa rule only.")
    try:
        if args.action == "demo":
            demo(args.provider)
            return 0
        if args.action == "check":
            if compiler:
                validate_compiler(compiler)
            rule = read_rule(args.rule) if args.rule else RULES[args.provider]
            result = inspect_document(args.file.read_text(encoding="utf8"), rule=rule,
                                      provider_context=args.context, typescript=compiler)
        else:
            run = discover if args.live else request_body
            opts = {"typescript": compiler} if compiler and args.live else {}
            result = run(args.provider, args.language, args.mode, **opts)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        if args.action == "check" and result["status"] in FAIL_ON.get(args.fail_on, ()):
            return 3
        return 0
    except (ValueError, OSError) as error:
        print(f"Could not complete {args.action}. {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
