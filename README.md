<p align="center">
  <img src="https://raw.githubusercontent.com/grapine-ai/playback-connector/main/.github/assets/banner.png" alt="Playback playback-connector" width="100%">
</p>

<div align="center">

[![Tests](https://github.com/grapine-ai/playback-connector/actions/workflows/tests.yml/badge.svg)](https://github.com/grapine-ai/playback-connector/actions/workflows/tests.yml) [![Release](https://img.shields.io/github/v/release/grapine-ai/playback-connector)](https://github.com/grapine-ai/playback-connector/releases) [![PyPI](https://img.shields.io/pypi/v/playback-connector)](https://pypi.org/project/playback-connector/) [![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/downloads/) [![License](https://img.shields.io/badge/license-Apache--2.0-green)](https://github.com/grapine-ai/playback-connector/blob/main/LICENSE)

<p><a href="#getting-started">Getting started</a> · <a href="https://github.com/grapine-ai/playback-connector/blob/main/DATA_WE_RECEIVE.md">What we receive</a> · <a href="https://docs.getplayback.dev">Documentation</a> · <a href="https://github.com/grapine-ai/playback">SDK</a> · <a href="https://github.com/grapine-ai/playback-connector/blob/main/CHANGELOG.md">Changelog</a></p>

</div>

The connector links **your environment** to a hosted [Playback](https://github.com/grapine-ai/playback) app.
When someone clicks "Replay" or "Run experiment" in the app, the connector, running next to your code, picks the job
up and runs it with the same `playback-eval` commands you would type yourself. Your agent, your files and your
credentials never leave your environment.

You do not need it to use the open-source SDK, its local server or its dashboard. You need it only if you use a
hosted Playback app and want to start replays and experiments from its UI.

Documentation lives in the playback repository (docs.getplayback.dev).

## Getting started

You need Python 3.10 or newer, an agent that already uses the [Playback SDK](https://github.com/grapine-ai/playback), an
[eval config](https://github.com/grapine-ai/playback#5-run-experiments-replay) for it, and a project API key with scope
`write` from your Playback app.

1. Install it next to your agent. This also installs `playback`.

   ```bash
   pip install playback-connector
   ```

2. Start it from the folder that holds your eval config.

   ```bash
   playback-connector --server https://your-app --key pb_... --config my-agent=eval_config.py
   ```

3. In the app, start a replay or an experiment. The connector picks up the job, runs it and reports back.

`--config NAME=PATH` is repeatable and is an allow-list: a job can only run a config you named here.

## Why it is open source

A process that runs inside your environment should be readable. This is about 250 lines of Python, standard library
plus the SDK.

- **Outbound only.** It makes HTTPS requests to the server you give it. Nothing connects in to your machine.
- **No code from the server.** A job names a config you allowed and carries validated labels and settings. Values are
  checked so they cannot become command-line options, and no shell is ever used.
- **You choose what leaves.** [DATA_WE_RECEIVE.md](https://github.com/grapine-ai/playback-connector/blob/main/DATA_WE_RECEIVE.md) lists every request and what it carries.
  `--log-wire` prints each request, with its body, before it is sent. `--no-output` stops console output from being
  sent at all. Output that is sent has obvious secrets (API keys, bearer tokens, passwords in URLs) masked first.

## Options

| Option | Meaning |
| --- | --- |
| `--server URL` | the app (default `$PLAYBACK_INGEST_URL`, else `http://localhost:4318`) |
| `--key KEY` | project API key, scope `write` (default `$PLAYBACK_API_KEY`) |
| `--config NAME=PATH` | an eval config this connector may run (repeatable, required) |
| `--name NAME` | how this connector appears in the app (default: host name) |
| `--no-output` | do not send the job's console output |
| `--log-wire` | print every request to the app, with its body, to stderr |
| `--once` | run at most one job, then exit (CI and tests) |

## Development

```bash
pip install -e .
python -m unittest discover -s tests -t .
```

## Contributing and security

See [CONTRIBUTING.md](https://github.com/grapine-ai/playback-connector/blob/main/CONTRIBUTING.md). Do not open a public issue for a security problem: email
security@grapine.ai (see [SECURITY.md](https://github.com/grapine-ai/playback-connector/blob/main/SECURITY.md)).

## License

[Apache-2.0](https://github.com/grapine-ai/playback-connector/blob/main/LICENSE). See [NOTICE](https://github.com/grapine-ai/playback-connector/blob/main/NOTICE). Copyright [Grapine Intelligence](https://www.grapine.ai).
