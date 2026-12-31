# Ghost Trail

Ghost Trail flags lines in guides and code examples that still recommend retired API calls. It distinguishes instructions from migration warnings.

## Try it offline

From the repository root, run the demo with Python 3.9 or later. No installation or API key is required.

```sh
python3 -m ghost_trail demo
```

```text
review   POST https://api.exa.ai/research/v1
history  Do not use POST https://api.exa.ai/research/v1
clear    POST https://api.exa.ai/agent/runs
Guide    https://exa.ai/docs/agent/quickstart
```

## Check a guide

Run either built-in rule on a local UTF-8 file. Replace `guide.md` with your file path.

```sh
python3 -m ghost_trail check --provider exa guide.md
python3 -m ghost_trail check --provider slack guide.md
```

Read the JSON `status` and inspect the line numbers in `matches`. A successful check exits with code 0 even when it finds a match.

| Status | Meaning |
| --- | --- |
| `review` | The example appears to recommend a retired call. |
| `history` | The text warns against the call or describes its retirement. |
| `unclear` | The context is ambiguous. |
| `clear` | The checker found no supported match in the supplied text. |

A guide can still contain outdated instructions when the result is `clear`. Ghost Trail can miss calls built dynamically or spread across files. It never runs the examples or contacts the endpoints in them.

## Check your own API

Compare two versions of a fictional guide using the same [rule](examples/sky/rule.json).

```sh
python3 -m ghost_trail check --rule examples/sky/rule.json examples/sky/before.md
python3 -m ghost_trail check --rule examples/sky/rule.json examples/sky/after.md
```

[Before](examples/sky/before.md), line 6 recommends the retired URL (`review`). [After](examples/sky/after.md), line 9 mentions it only as a warning (`history`).

See the [usage guide](docs/usage.md) for installation, Python examples, optional TypeScript analysis, Exa Search and tests.

## License

[MIT](LICENSE) © 2026 Yeehaw Advisory LLC. Created by Federico Rubiano.
