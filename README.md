# Ghost Trail

**Your API changed. The internet didn't.**

You retired an endpoint and updated your docs. A developer finds an older tutorial, copies the first request and gets `410 Gone`.

Ghost Trail shows you which lines still recommend the retired call and which ones warn readers to stop using it.

## Try it offline

Run the demo from the repository root with Python 3.9 or later. No installation or API key is required.

```sh
python3 -m ghost_trail demo
```

```text
review   POST https://api.exa.ai/research/v1
history  Do not use POST https://api.exa.ai/research/v1
clear    POST https://api.exa.ai/agent/runs
Guide    https://exa.ai/docs/agent/quickstart
```

[Exa retired its Research API](https://exa.ai/docs/reference/deprecations). The first two lines mention the same endpoint. Only the first tells a developer to call it.

## Check a guide

Start with this README, then replace `README.md` with the path to a UTF-8 file.

```sh
python3 -m ghost_trail check --provider exa README.md
```

The JSON output includes a line number, character offset and clue for each match. Read the surrounding paragraph before editing. The first line of the demo gets flagged even though it illustrates a mistake.

| Result | What it means |
| --- | --- |
| `review` | The example appears to recommend a retired call. |
| `history` | The text warns against the call or explains its retirement. |
| `unclear` | The surrounding text gives too little or conflicting information. |
| `clear` | No configured match appeared in the text checked. |
| `unavailable` | A search result lacked a usable link or readable text. |

## Find guides with Exa

Preview a search for instructions on uploading a PDF to Slack in Spanish.

```sh
python3 -m ghost_trail discover --provider slack --language es
```

The command prints the request without sending it. To search, set `EXA_API_KEY` in your environment and add `--live`. This sends one potentially billable request to [Exa Search](https://exa.ai/docs/search/quickstart). Local files stay on your machine.

Choose `exa` or `slack`, `en` or `es`, and `--mode lite` (default) or `--mode auto`. Ghost Trail checks up to 150,000 characters per Exa result and 25,000 per Slack result. It returns up to five ranked links with labels. `"at_limit": true` means the text reached the requested limit. Search engines can also return shorter excerpts that omit a call. Use `check` on a local copy to review the full guide. Check link paths before sharing results.

## What the checker recognizes

Built-in rules cover Exa Research and [Slack file uploads](https://docs.slack.dev/changelog/2024-04-a-better-way-to-upload-files-is-here-to-stay/). Ghost Trail checks full URLs, including those passed to curl, `requests`, `fetch` and `axios`. It can follow a complete URL assigned to a variable when the first nearby use passes it to a supported HTTP client. It also checks adjacent method and URL fields in request examples. It reads retirement warnings in English and Spanish.

### Follow a request across lines

A guide can still point to a retired API even when the full URL never appears. Save this example as `guide.py` and run `python3 -m ghost_trail check guide.py`.

```python
import requests

HOST = "https://api.exa.ai"

def submit(path):
    return requests.post(HOST + path)

submit("/research/v1")
```

The report points to line 8 with the clue `resolved request target`. The last line supplies the path and the helper sends it to the host on line 3. Check the helper before updating the example.

Ghost Trail can follow simple assignments, string concatenation, Python f-strings and JavaScript or TypeScript template strings. It recognizes selected calls to `requests`, `httpx`, `fetch` and `axios`, including calls through a single local helper. Each fenced example is checked separately. Runtime configuration, imports from other files, changes to the host and incomplete snippets can prevent a match.

### Check a client built in another function

The Python checker can follow some Exa clients through factories, typed arguments and class methods. For example, save this as `client.py` and run `python3 -m ghost_trail check client.py`.

```python
from exa_py import Exa as Search

def run(client: Search):
    return client.research.create_task(instructions="Compare sources")
```

Look for line 4 and the clue `Exa SDK client`. For inferred calls, the offset points to the first non-space character of the evidence line. If a helper takes a route as an argument, the reported line can point to the caller that supplies it.

Ghost Trail can infer Exa from local Python settings, an imported table of service URLs or a registered HTTP action. It does not open those modules or read runtime settings. For example, a fallback to `https://api.exa.ai` can trigger a flag even when an environment variable selects a different host. Verify the destination before editing the guide.

For deeper JavaScript and TypeScript checks, install Node.js and a trusted copy of the TypeScript compiler. This example keeps the compiler separate from the code you inspect.

```sh
npm install --prefix "$HOME/.ghost-trail" --ignore-scripts typescript@5.9.3
TS="$HOME/.ghost-trail/node_modules/typescript/lib/typescript.js"
python3 -m ghost_trail check guide.ts --typescript "$TS"
```

You can also pass `--typescript "$TS"` to `discover --provider exa --live`. Only supply a compiler you trust. Node runs that file and parses the example in memory without loading the example's imports. Without the flag, the built-in JavaScript checks still run. The optional analysis looks for additional evidence on pages that have no direct review flag.

### Identify SDK calls and relative paths

For Exa SDK calls such as `research.create()`, `research.create_task()` and `research.createTask()`, include the import and client setup. Ghost Trail recognizes `Exa` and `AsyncExa` from `exa_py` and the default `Exa` import from `exa-js` with `new Exa(...)`. It also follows direct assignments such as `jobs = client.research`.

For Ruby, include `require "exa"` and the `Exa::Client.new` setup. Ghost Trail also recognizes Go requests in `package exa` and Axios calls that use an Exa API key and a named research endpoint from the same configuration. It checks the variable name without loading the key or opening a configuration file.

A description of an active integration can also trigger `review`. The clues `Exa SDK description` and `Exa request description` identify prose that describes using a retired method or path. When the client setup or URL is incomplete, check the implementation before reporting a broken integration.

For Slack, include the client setup so Ghost Trail can identify `files_upload`, `api_call("files.upload", ...)` and `files.upload` in Python and JavaScript. Some snippets omit the import. Nearby Slack API or Slack Bolt wording can help identify those calls.

A relative route labeled directly with the Exa API name, such as `Exa API: POST /research/v1`, can identify the provider. For a file about one provider, add `--context` to include relative paths and selected SDK calls without a visible client setup. For another API, save a rule such as `{"host":"api.example.org","path":"/v1/shipments"}` in `rule.json` and run `python3 -m ghost_trail check --rule rule.json guide.md`. A trailing `/*` matches descendants.

Ghost Trail reads text. It never runs example code or calls the endpoints it finds. It can miss indirect aliases, dynamically constructed URLs and calls hidden in another file. It may not connect a warning in an earlier paragraph to the code below it. A wrapper can scan clear while the script it invokes needs review.

## Install locally

To run Ghost Trail from any directory, install it from the repository root in a virtual environment.

```sh
python3 -m pip install .
yeehaw-ghosttrail demo
```

## Run the tests

```sh
python3 -m unittest discover -s tests
```

To include the optional compiler integration test, set `TS` as shown above and run both suites.

```sh
export GHOST_TRAIL_TYPESCRIPT="$TS"
node --test tests/test_js_clients.cjs
python3 -m unittest discover -s tests
```

## License

Created by **Federico Rubiano** · Maintained by **Yeehaw Advisory LLC**

[MIT](LICENSE) © 2026 Yeehaw Advisory LLC.
