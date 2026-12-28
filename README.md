# Check guides for retired API calls

Find tutorials and code examples that still recommend an API after it has been retired.
Separate instructions worth reviewing from migration notes that explain what changed.

## Try it offline

From the project root, run with Python 3.9 or newer. No installation or API key required.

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

## Check a file

```sh
python3 -m api_check check --provider slack --context guide.md
```

Use `--context` when a file is known to cover one provider. This includes relative paths and
selected SDK calls. The default checks explicit URLs. Built-in rules cover Exa Research and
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
The checker never runs sample code. Review the full source before suggesting an edit.

## Tests

```sh
python3 -m unittest discover -s tests
```
