# Ghost Trail

**Catch retired API calls before your coding agent copies them.**

[Exa’s March 2026 Python example](https://github.com/exa-labs/exa-py/blob/ffcab908c5d756ea4218d5fa637411b109f280e4/examples/research/simple_example.py) asks **“What is the capital of France?”** You expect **Paris**. If your tutorial still contains that example, your coding agent can spend tokens debugging a retired call.

Exa [announced the retirement of its Research API](https://exa.ai/docs/changelog) on April 1, 2026. The example was still in [`exa-py` 2.16.0](https://github.com/exa-labs/exa-py/blob/v2.16.0/examples/research/simple_example.py#L13-L16). Exa [removed the file on July 8](https://github.com/exa-labs/exa-py/commit/3d0514bb6c5ef8d23d854511784657bb7929fad3).

With `exa-py` 2.10.2 and its default settings, the call goes to a retired endpoint that now returns [`410 Gone`](https://exa.ai/docs/reference/deprecations#research). [Version 2.26.0](https://github.com/exa-labs/exa-py/blob/v2.26.0/exa_py/research/base.py#L22-L68) rejects the call before sending a request.

Searching the file for `/research` finds nothing. The SDK builds the URL. **Ghost Trail points you to the Python call on line 13.**

[![Searching the original file for /research finds zero matches. Ghost Trail flags research.create on line 13 for review.](docs/images/line-13.svg)](https://github.com/exa-labs/exa-py/blob/ffcab908c5d756ea4218d5fa637411b109f280e4/examples/research/simple_example.py#L13-L16)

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

## Check a guide with your coding agent

Replace `guide.md` with the path to your Exa guide or code sample.

```sh
python3 -m ghost_trail check --provider exa guide.md
```

The first two lines of the demo mention the same endpoint. **Fix the instruction and keep the warning.** In the [notebook](Exa.ipynb), a search for `/research/v1` still finds the warning after the edit. Ghost Trail marks it `history`, and no `review` findings remain.

[See how to handle both results in one file](docs/usage.md#review-changes-with-a-coding-agent)

## What should the reader get back?

**[Walk through the Exa example](Exa.ipynb)** to see the same question rewritten for [Exa Answer](https://exa.ai/docs/reference/answer). Read the saved results on GitHub or open `Exa.ipynb` in Jupyter and choose **Run All**. The notebook checks the code as text, so it needs no Exa SDK or key.

A `clear` result means the checker found no supported match. It can miss calls built dynamically or spread across files. Before publishing, run the revised example separately and verify that it returns **Paris** with a source that backs it up.

<details>
<summary>Reproduce the finding in Exa’s original file</summary>

On [line 13](https://github.com/exa-labs/exa-py/blob/ffcab908c5d756ea4218d5fa637411b109f280e4/examples/research/simple_example.py#L13-L16), `client.research.create(` starts the request. You can trace it through the [POST method](https://github.com/exa-labs/exa-py/blob/ffcab908c5d756ea4218d5fa637411b109f280e4/exa_py/research/sync_client.py#L140) to [`/research/v1`](https://github.com/exa-labs/exa-py/blob/ffcab908c5d756ea4218d5fa637411b109f280e4/exa_py/research/base.py#L24) in `exa-py` 2.10.2.

Save [the March 2026 file](https://raw.githubusercontent.com/exa-labs/exa-py/ffcab908c5d756ea4218d5fa637411b109f280e4/examples/research/simple_example.py) as `simple_example.py` in the extracted Ghost Trail folder. Run the checker there.

```sh
python3 -m ghost_trail check --provider exa simple_example.py
```

The report contains one `review` finding on line 13 with the cue `research.create`. The shorter notebook excerpt puts that call on line 3.

</details>

---

[Check Slack file uploads](docs/usage.md#built-in-rules) · [Define a rule](docs/usage.md#define-a-rule) · [Usage guide](docs/usage.md) · [Report a missed call](https://github.com/yeehawadvisory/ghost-trail/issues/new) · [MIT](LICENSE)

Created by Federico Rubiano · [Yeehaw Advisory LLC](https://github.com/yeehawadvisory)<br>
Diagram colors from [PlumaPlot](https://github.com/yeehawadvisory/plumaplot) · Turquoise-browed Motmot (FP067)
