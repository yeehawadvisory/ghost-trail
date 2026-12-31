# ![Ghost Trail. A 410 Gone sign stands at the end of a broken bridge.](docs/images/bridge.webp)

**Catch retired API calls before your coding agent copies them.**

Suppose your guide mentions Exa’s retired Research endpoint twice. One example tells readers to send a request that now returns [`410 Gone`](https://exa.ai/docs/reference/deprecations#research). A migration note warns them to stop using it.

A search finds both. Ghost Trail flags the instruction for review and identifies the warning so you can keep it.

## Try it offline

[Download Ghost Trail](https://github.com/yeehawadvisory/ghost-trail/archive/refs/heads/main.zip) and open the extracted folder in a terminal with Python 3.9 or later. The demo needs no installation or API key.

```sh
python3 -m ghost_trail demo
```

```text
review   POST https://api.exa.ai/research/v1
history  Do not use POST https://api.exa.ai/research/v1
clear    POST https://api.exa.ai/agent/runs
Guide    https://exa.ai/docs/agent/quickstart
```

**Update the instruction marked `review` and keep the warning marked `history`.** The [notebook](Exa.ipynb) checks the guide again after the edit. A search still finds `/research/v1` in the warning, but no `review` findings remain.

## What changed in Ghost Trail

| What a maintainer sees | What the checker does |
| --- | --- |
| A guide uses the same endpoint in an instruction and a warning. | [Distinguishes an active call from a retirement notice.](https://github.com/yeehawadvisory/ghost-trail/pull/1) |
| The guide stores the host and path in separate variables. | [Follows simple assignments to reconstruct the request URL.](https://github.com/yeehawadvisory/ghost-trail/pull/26) |
| A Python helper sends the request. | [Points to the argument that supplies the retired address.](https://github.com/yeehawadvisory/ghost-trail/pull/28) |

[See the offline migration example](https://github.com/yeehawadvisory/ghost-trail/pull/29) to compare the old instruction with its replacement.

## Check a guide with your coding agent

Replace `guide.md` with the path to your Exa guide or code sample.

```sh
python3 -m ghost_trail check --provider exa guide.md
```

To [stop a documentation build](docs/usage.md#stop-a-documentation-build) when a guide appears to recommend a retired call, add `--fail-on review`. The command still prints the JSON report and exits with code 3 for `review`. Use `--fail-on unclear` to stop on ambiguous findings as well.

[Check each finding before editing a guide](docs/usage.md#review-changes-with-a-coding-agent)

## What if the code never mentions the URL?

[Exa’s March 2026 Python example](https://github.com/exa-labs/exa-py/blob/ffcab908c5d756ea4218d5fa637411b109f280e4/examples/research/simple_example.py) asks **“What is the capital of France?”** A reader expects **Paris**. The example uses `client.research.create()`, a method that no longer works with Exa’s retired API.

Searching the file for `/research` finds nothing because the SDK builds the URL. Ghost Trail recognizes the Exa client and flags the method call.

[![The example contains no literal /research path. Ghost Trail flags client.research.create() for review.](docs/images/exa-method.svg)](https://github.com/exa-labs/exa-py/blob/ffcab908c5d756ea4218d5fa637411b109f280e4/examples/research/simple_example.py#L13-L16)

Exa [announced the retirement of its Research API](https://exa.ai/docs/changelog#april-1-2026) on April 1, 2026. The example was still in [`exa-py` 2.16.0](https://github.com/exa-labs/exa-py/blob/v2.16.0/examples/research/simple_example.py#L13-L16). Exa [removed the file on July 8](https://github.com/exa-labs/exa-py/commit/3d0514bb6c5ef8d23d854511784657bb7929fad3).

With `exa-py` 2.10.2 and its default settings, the call goes to a retired endpoint that now returns [`410 Gone`](https://exa.ai/docs/reference/deprecations#research). [Version 2.26.0](https://github.com/exa-labs/exa-py/blob/v2.26.0/exa_py/research/base.py#L22-L68) rejects the call before sending a request.

**[Walk through the Exa example](Exa.ipynb)** to see the same question rewritten for [Exa Answer](https://exa.ai/docs/reference/answer). Read the saved results on GitHub or open `Exa.ipynb` in Jupyter and choose **Run All**. The notebook checks the code as text, so it needs no Exa SDK or key.

A `clear` result means the checker found no supported match. It can miss calls built dynamically or spread across files. Before publishing, run the revised example separately and verify that it returns **Paris** with a source that backs it up.

<details>
<summary>Reproduce the finding in Exa’s original file</summary>

In [the original example](https://github.com/exa-labs/exa-py/blob/ffcab908c5d756ea4218d5fa637411b109f280e4/examples/research/simple_example.py#L13-L16), `client.research.create()` starts the request. You can trace it through the [POST method](https://github.com/exa-labs/exa-py/blob/ffcab908c5d756ea4218d5fa637411b109f280e4/exa_py/research/sync_client.py#L140) to [`/research/v1`](https://github.com/exa-labs/exa-py/blob/ffcab908c5d756ea4218d5fa637411b109f280e4/exa_py/research/base.py#L24) in `exa-py` 2.10.2.

Save [the March 2026 file](https://raw.githubusercontent.com/exa-labs/exa-py/ffcab908c5d756ea4218d5fa637411b109f280e4/examples/research/simple_example.py) as `simple_example.py` in the extracted Ghost Trail folder. Run the checker there.

```sh
python3 -m ghost_trail check --provider exa simple_example.py
```

Look for one `review` finding with the cue `research.create`. The reported line number depends on the file you check.

</details>

---

[Check Slack file uploads](docs/usage.md#built-in-rules) · [Define a rule](docs/usage.md#define-a-rule) · [Usage guide](docs/usage.md) · [Report a missed call](https://github.com/yeehawadvisory/ghost-trail/issues/new) · [MIT](LICENSE)

Created by Federico Rubiano · [Yeehaw Advisory LLC](https://github.com/yeehawadvisory)<br>
Diagram colors from [PlumaPlot](https://github.com/yeehawadvisory/plumaplot) · Turquoise-browed Motmot (FP067)
