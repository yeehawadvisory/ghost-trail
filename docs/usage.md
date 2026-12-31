# Using Ghost Trail

Run the examples from the [repository root](../README.md) with Python 3.9 or later.

## Install the command

Activate a virtual environment and run the following commands.

```sh
python3 -m pip install .
yeehaw-ghosttrail demo
```

Once installed, `yeehaw-ghosttrail` works from any directory. It accepts the same arguments as `python3 -m ghost_trail`.

## Built-in rules

Run the offline demo with `python3 -m ghost_trail demo`. To check your own UTF-8 file, replace `guide.md` with its path and choose the relevant command.

```sh
python3 -m ghost_trail check --provider exa guide.md
python3 -m ghost_trail check --provider slack guide.md
```

## Read the results

By default, `check` exits with code 0 after printing its JSON report, even when it finds a match. Read `status` for the document and inspect `matches` for individual findings.

| Status | Meaning |
| --- | --- |
| `review` | The example appears to recommend a retired call. |
| `history` | The text warns against the call or describes its retirement. |
| `unclear` | The context is ambiguous. |
| `clear` | The checker found no supported match in the supplied text. |

The local checker never runs the examples or contacts the endpoints in them. A guide can still contain outdated instructions when the result is `clear`. For instance, the checker can miss URLs built dynamically or assembled across files.

## Stop a documentation build

Use `--fail-on review` in a build step to stop when a guide appears to recommend a retired call. Try it with the included example.

```sh
python3 -m ghost_trail check --fail-on review --rule examples/sky/rule.json examples/sky/before.md
```

The example exits with code 3 because the instruction on line 6 needs review. Change `before.md` to `after.md` and run the command again. The migration warning on line 9 remains, and the command exits with code 0.

| Option | Document statuses that cause exit code 3 |
| --- | --- |
| `--fail-on review` | `review` |
| `--fail-on unclear` | `review` or `unclear` |

Both options keep the JSON report unchanged and exit with code 0 for `history` and `clear`. Code 1 means the check could not run. Code 2 indicates invalid command-line arguments.

## Review changes with a coding agent

Run `check` on each changed file. A single guide can contain both an obsolete instruction and a useful warning. Read the `decision` on each match before proposing an edit.

The following offline example shows the lines an agent should inspect. Run it from the repository root.

```python
from ghost_trail import EXA, inspect_document

guide = '''POST https://api.exa.ai/research/v1

Do not use POST https://api.exa.ai/research/v1'''
report = inspect_document(guide, rule=EXA)
for match in report["matches"]:
    print(match["line"], match["decision"], match["cue"])
```

```text
1 review POST
3 history Do not use POST
```

Read the lines around each `review` finding. Confirm the intended behavior against the provider’s current documentation. Change only obsolete instructions, preserve accurate warnings and leave `unclear` cases for a maintainer. Run the check again and test the revised example separately.

## Define a rule

The built-in rules cover [Exa Research](https://exa.ai/docs/reference/deprecations) and [Slack file uploads](https://docs.slack.dev/changelog/2024-04-a-better-way-to-upload-files-is-here-to-stay/). For another API, copy [rule.json](../examples/sky/rule.json). Use a lowercase hostname without a scheme or port and a path beginning with `/`. A trailing `/*` matches descendants.

```json
{
  "host": "api.example.org",
  "path": "/v1/constellations"
}
```

```sh
python3 -m ghost_trail check --rule examples/sky/rule.json examples/sky/before.md
```

The result includes the document status and a list of matches. Lines start at 1 and character offsets start at 0. Each match includes the rule path, a decision and the clue in `cue`. For inferred calls, the location can point to the argument that supplies the route. Read the surrounding code before editing.

## Check text from Python

```python
from ghost_trail import Rule, inspect_document

rule = Rule(host="api.example.org", path="/v1/constellations")
report = inspect_document("GET https://api.example.org/v1/constellations", rule=rule)
for match in report["matches"]:
    print(match["decision"], match["line"])
```

This prints `review 1`. The checker reads the string offline. It cannot verify that a replacement endpoint works.

## Check requests across lines

Save this example as `guide.py` and run `python3 -m ghost_trail check guide.py`. The default provider is Exa.

```python
import requests

HOST = "https://api.exa.ai"

def submit(path):
    return requests.post(HOST + path)

submit("/research/v1")
```

The report points to line 8 with the clue `resolved request target`. The helper defined on line 5 combines the path with the host on line 3.

Ghost Trail checks complete URLs in prose, curl commands and selected HTTP clients. It follows some simple assignments, string concatenations, Python f-strings and JavaScript template strings. It checks each fenced code block separately. A warning in an earlier paragraph can be missed. The checker recognizes retirement warnings in English and Spanish.

## Check SDK calls

Include imports and client setup where possible. Save this example as `client.py` and run `python3 -m ghost_trail check client.py`.

```python
from exa_py import Exa as Search

def run(client: Search):
    return client.research.create_task(instructions="Compare sources")
```

The report points to line 4 with the clue `Exa SDK client`. A client name, type or fallback URL can suggest a provider even when runtime settings select a different host. Ghost Trail does not open imported modules or load runtime settings.

- The **Exa rule** recognizes selected calls through `Exa` and `AsyncExa` from `exa_py`, `new Exa(...)` from `exa-js` and `Exa::Client.new` in Ruby. It can also recognize some Go requests and Axios configurations. For `Exa SDK description` and `Exa request description` matches, check the implementation before reporting a broken integration.
- The **Slack rule** recognizes selected Python and JavaScript uses of `files_upload`, `api_call("files.upload", ...)` and `files.upload`. Nearby Slack API or Slack Bolt wording can help identify a call when the import is missing.

For a file about a single provider, add `--context` to include relative paths and selected SDK calls without visible client setup.

```sh
python3 -m ghost_trail check --provider exa --context guide.md
```

## Optional TypeScript analysis

For additional Exa checks in JavaScript and TypeScript, install Node.js and a trusted copy of the TypeScript compiler. Keep the compiler separate from the code you inspect.

```sh
npm install --prefix "$HOME/.ghost-trail" --ignore-scripts typescript@5.9.3
TS="$HOME/.ghost-trail/node_modules/typescript/lib/typescript.js"
python3 -m ghost_trail check guide.ts --typescript "$TS"
```

Node runs the compiler file you supply. It parses examples in memory without loading their imports. The optional analysis looks for additional evidence when the built-in checks find no direct review flag. The built-in checks also work without Node.js.

## Find guides with Exa Search

Preview a search for instructions on uploading a PDF to Slack in Spanish.

```sh
python3 -m ghost_trail discover --provider slack --language es
```

The preview prints the request without sending it. To search, set `EXA_API_KEY` in your environment and add `--live`. This sends one potentially billable request to [Exa Search](https://exa.ai/docs/search/quickstart). Local files stay on your machine.

Choose `--provider exa` or `--provider slack`, `--language en` or `--language es`, and `--mode lite` (default) or `--mode auto`. Live Exa provider searches also accept `--typescript "$TS"`.

Search returns up to five ranked links with a status for each. An unusable link or missing text produces `unavailable`. The checker reads up to 150,000 characters per Exa result and 25,000 per Slack result. The field `at_limit` is true when the text reaches the limit. Shorter excerpts can also omit a call. Use `check` on the full guide for line numbers.

## Run the tests

```sh
python3 -m unittest discover -s tests
```

To include the compiler integration test and the JavaScript suite, set `TS` as shown above and run both commands.

```sh
export GHOST_TRAIL_TYPESCRIPT="$TS"
node --test tests/test_js_clients.cjs
python3 -m unittest discover -s tests
```
