# Find guides that still recommend retired API calls

Your API docs are up to date. A developer who copies the first request from an older tutorial can still get a 410 Gone response.

Check a guide for retired API calls. See which examples still tell readers to make the call
and which ones warn them to stop.

## Try it offline

Run this from the project root with Python 3.9 or newer. The demo needs no installation or API key.

```sh
python3 -m api_check demo
```

```text
review   POST https://api.exa.ai/research/v1
history  Do not use POST https://api.exa.ai/research/v1
clear    POST https://api.exa.ai/agent/runs
Guide    https://exa.ai/docs/agent/quickstart
```

[Exa retired the Research API](https://exa.ai/docs/reference/deprecations). The first two
examples mention the same endpoint. Only the first tells the reader to use it.

## Check a guide

Start with this README, then replace `README.md` with the path to your own UTF-8 file.

```sh
python3 -m api_check check --provider exa README.md
```

The JSON output gives each match a character offset and a clue such as `POST`.
The first example above gets `review` even though it illustrates a mistake.
Read the surrounding paragraph before proposing an edit.

By default the checker reads explicit URLs. For a guide about a single provider, add `--context`
to include relative paths and selected SDK calls. Built-in rules cover Exa Research and
[Slack file uploads](https://docs.slack.dev/changelog/2024-04-a-better-way-to-upload-files-is-here-to-stay/).

For another API, save `{"host":"api.example.org","path":"/v1/shipments"}` in `rule.json`
and run `python3 -m api_check check --rule rule.json guide.md`. A trailing `/*` matches descendants.

## Read the results

| Result | Meaning |
| --- | --- |
| `review` | The text appears to recommend a retired call. |
| `history` | The text warns against the call or explains its retirement. |
| `unclear` | Read the surrounding material before deciding. |
| `clear` | No configured retired call was found in the text checked. |
| `unavailable` | The search result lacked a usable URL or readable text. |

The checker matches literal text and uses nearby words to suggest a label. It can miss
URLs assembled from variables or misread a warning. A wrapper that calls another script
can return `clear` while the script it calls returns `review`. Check both files separately.
The checker never runs examples or sends requests to the endpoints it finds.

## Find examples with Exa

Preview a search offline.

```sh
python3 -m api_check discover --provider slack --language es
```

Choose a preset question with `--provider exa|slack` and `--language en|es`.
Search defaults to Lite. Use `--mode auto` for Auto.

Adding `--live` sends one potentially billable request to [Exa Search](https://exa.ai/docs/search/quickstart)
using `EXA_API_KEY` from your environment. Local files stay on your machine. The checker
reviews up to 10,000 characters of returned text per result for explicit URLs. It displays
up to five ranked links with labels. Review link paths before sharing the output.

## Install locally

To use the command outside the project folder, run these commands in a virtual environment
from the project root.

```sh
python3 -m pip install .
yeehaw-api-check demo
```

## Tests

```sh
python3 -m unittest discover -s tests
```
