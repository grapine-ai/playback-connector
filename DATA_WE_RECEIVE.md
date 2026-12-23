# What the connector sends to the Playback app

This page lists every request `playback-connector` makes, and what each carries. The source is
`playback_connector/connector.py` (about 250 lines, standard library plus the `playback` SDK).
Run it with `--log-wire` to print every request, with its body, to your terminal before it is sent.

The connector only makes **outbound HTTPS requests** to the `--server` you give it, authenticated with a project API
key (scope `write`). Nothing connects in to your machine.

| Request | When | What it carries |
|---|---|---|
| `POST /api/connector/heartbeat` | on start and every 15 seconds | connector id (returned by the server), the name you gave it (`--name`, default the host name), host name, connector version, Python version, and the names of the eval configs you allowed with their paths relative to the folder you started it in |
| `POST /api/connector/claim` | about every 2 seconds | the connector id. The reply is either no job or one job: kind, config name, validated parameters |
| `POST /api/connector/jobs/{id}/events` | while a job runs | **console output lines** of the job (each at most 2,000 characters, with obvious secrets masked), a progress count, nothing else. The reply can ask the connector to cancel |
| `POST /api/connector/jobs/{id}/finish` | when a job ends | status, exit code, and a result summary: experiment id, scores, replay statistics, links, error text |

## Console output

Console output is what the job's `playback-eval` command prints: progress, pass rates, comparison tables, error
messages. It can include text produced by your agent or your scorers.

- Obvious secrets are masked before sending: common API-key shapes, `Authorization` and bearer values, `password=`,
  `token=` style assignments, and `user:password@` in URLs. This is a safety net, not a guarantee.
- Start with **`--no-output`** to send no console output at all. The app then shows "output not shared". Everything
  else (status, exit code, result summary, and the traces your agent already exports) is unaffected.

## What the connector does not send

- Your source code, files, or environment variables.
- Anything other than the four requests above.

## Traces are separate

The job runs `playback-eval` as a child process. That process, like your own agent, exports traces to the server you
configured through the `playback` SDK, which is open source as well. Those traces can include recorded request and
response bodies, with sensitive headers and secret body keys redacted at capture. See the SDK README for the
redaction rules and settings.

## Questions

privacy@grapine.ai
