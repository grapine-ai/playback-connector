# Changelog

## 0.2.1

- New README banner that matches the website.
- Releases are now published to PyPI by a separate workflow, started by hand.

## 0.2.0

First public release. Start replays and experiments from a hosted Playback app and run them inside your own environment.

- **Your code stays with you.** The app never runs your agent.
- **Outbound HTTPS only.** Nothing connects in to your machine.
- **An allow-list, not remote code.** A job can only run an eval config you named with `--config`.
- **You choose what leaves.** `--log-wire` prints each request before it is sent, `--no-output` keeps console output local, and obvious secrets are masked. `DATA_WE_RECEIVE.md` lists every request.
