# Find guides that still recommend retired API calls

Your API docs are up to date. A developer who copies the first request from an older tutorial can still get a 410 Gone response.

Find the examples worth updating while keeping useful migration warnings intact.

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

[Exa retired the Research API](https://exa.ai/docs/reference/deprecations). The first two examples
mention the same endpoint. Only the first tells the reader to use it.

## Check a guide

Try the sample above by checking this README. Then replace `README.md` with the path to your guide.

```sh
python3 -m api_check check --provider exa README.md
```

The JSON output gives each match a character offset and a clue such as `POST`.
Search this file for `/research/v1`. The first match gets `review`, even though the demo
shows it deliberately. Read the surrounding paragraph before proposing an edit.

By default the checker reads explicit URLs. For a guide about a single provider, add `--context`
to include relative paths and selected SDK calls. Built-in rules cover Exa Research and
[Slack file uploads](https://docs.slack.dev/changelog/2024-04-a-better-way-to-upload-files-is-here-to-stay/).

For another API, save a rule such as `{"host":"api.example.org","path":"/v1/shipments"}`
and use `python3 -m api_check check --rule rule.json guide.md`. A trailing `/*` matches descendants.

| Result | Meaning |
| --- | --- |
| `review` | The text appears to recommend a retired call. |
| `history` | The text warns against the call or explains its retirement. |
| `unclear` | Read the surrounding material before deciding. |
| `clear` | No configured retired call was found in the text checked. |
| `unavailable` | The search result lacked a usable URL or readable text. |

## Find examples with Exa

Preview the search offline. Add `--live` to send one potentially billable request to
[Exa Search](https://exa.ai/docs/search/quickstart) using `EXA_API_KEY` from your environment.

```sh
python3 -m api_check discover --provider slack --language es
```

Search uses preset English or Spanish questions. It checks up to 10,000 characters per result
for explicit URLs and returns up to five ranked links with labels. Local files stay on your machine.
The checker reads text. It never runs sample code or tests the endpoint.

## Tests

```sh
python3 -m unittest discover -s tests
```
