"""Connect the customer's environment to the Playback app and run its jobs.

The app never runs your agent. A connector sits next to your code (laptop, CI machine, a container), connects OUT to
the app over HTTPS with a project API key (scope write), picks up jobs people start from the UI (replay a run, replay
or record a dataset, run an experiment against a baseline), runs them with the same `playback-eval` commands you would
type, streams the output back, and reports the result. Nothing connects in to your machine.

    playback-connector --server https://your-app --key pb_... --config refund-desk=eval_config.py
    playback-connector --config refund-desk=eval_config.py --name ci-box-1 --no-output --log-wire

Server and key: --server / --key, or PLAYBACK_INGEST_URL / PLAYBACK_API_KEY (and .env, like every command).
Only the eval configs named with --config can be run: a job names a config, never a file path or code.
Each job runs as its own process (`python -m playback.cli ...`) in the folder you start the connector from.

What is sent to the app is listed in DATA_WE_RECEIVE.md. Two switches control it:
  --no-output   do not send the job's console output (the app shows "output not shared"); results are still reported
  --log-wire    print every request this connector makes, with its body, to stderr before it is sent
Console output that IS sent has obvious secrets (API keys, bearer tokens, passwords in URLs) masked first.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import queue
import socket
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any

from playback.evals.client import ServerClient, ServerError

from .scrub import scrub

VERSION = "1"
LABEL_OK = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-:/+@")


def _clean(value: Any, what: str, limit: int = 200) -> str:
    s = str(value or "")
    if not s or len(s) > limit or s.startswith("-") or any(c not in LABEL_OK for c in s):  # no option injection
        raise ValueError(f"invalid {what}: {s[:60]!r}")
    return s


def build_argv(job: dict, configs: dict[str, str]) -> list[str]:
    """Translate an approved job into safe Playback CLI arguments.

    The connector accepts only configured eval files because jobs originate outside
    the user's machine and must not choose arbitrary code or paths.

    Args:
        job: Job definition returned by the Playback app.
        configs: Registered config names and their local file paths.

    Returns:
        Playback CLI arguments without the executable or server credentials.

    Raises:
        ValueError: If the job kind, config name, or any argument is invalid.

    Example:
        ```python
        argv = build_argv(
            {"kind": "replay-trace", "config": "smoke", "params": {"traceId": "trace-1"}},
            {"smoke": "eval_config.py"},
        )
        print(argv[0])
        ```
    """
    kind, p = job["kind"], job.get("params") or {}
    cfg_name = job.get("config") or ""
    if cfg_name not in configs:
        raise ValueError(f'this connector has no eval config named "{cfg_name}" (it has: {", ".join(configs) or "none"})')
    cfg = configs[cfg_name]
    sets: list[str] = []
    for k, v in (p.get("set") or {}).items():
        sets += ["--set", f"{_clean(k, 'setting name', 60)}={_clean(v, 'setting value')}"]
    only = [_clean(i, "item id") for i in (p.get("only") or [])]
    if kind == "replay-trace":
        argv = ["replay", _clean(p.get("traceId"), "trace id", 64), cfg]
        if p.get("label"):
            argv += ["--label", _clean(p["label"], "label")]
        if p.get("item"):
            argv += ["--item", _clean(p["item"], "dataset item", 500)]
        return argv + sets
    if kind == "run-experiment":
        argv = ["run", cfg, "--label", _clean(p.get("label"), "label")]
        if p.get("baseline"):
            argv += ["--baseline", _clean(p["baseline"], "baseline")]
        if p.get("failOnRegression"):
            argv.append("--fail-on-regression")
        if p.get("live"):
            argv.append("--live")
        if p.get("trials"):
            argv += ["--trials", str(int(p["trials"]))]
        if only:
            argv += ["--only", ",".join(only)]
        return argv + sets
    if kind == "record-dataset":
        argv = ["dataset", "record", _clean(p.get("dataset"), "dataset name"), cfg]
        if only:
            argv += ["--only", ",".join(only)]
        return argv
    raise ValueError(f"unknown job kind {kind!r}")


class Connector:
    """Claim app jobs, run registered eval configs, and report their progress.

    Args:
        client: Client that sends heartbeats, claims jobs, and posts job events.
        configs: Map from each accepted config label to its eval config file path.
        name: Label shown for this machine in the app's connector inventory.
        cwd: Directory used by each job process and for paths reported in heartbeats.
        poll: Initial seconds to wait between claims; heartbeat may update this value.
        share_output: If false, omit console lines while still sending status and progress.

    Attributes:
        connector_id: Identifier assigned by the app after the first heartbeat.
        stop: Event used to request graceful shutdown of the polling loop.

    Example:
        ```python
        from pathlib import Path

        from playback.evals.client import ServerClient
        from playback_connector.connector import Connector

        work_dir = Path.cwd()
        client = ServerClient("http://localhost:4318", "pb_demo_key")
        connector = Connector(
            client=client,
            configs={"smoke": str(work_dir / "eval_config.py")},
            name="ci-worker",
            cwd=str(work_dir),
        )
        print(connector.name)
        ```
    """

    def __init__(self, client: ServerClient, configs: dict[str, str], name: str, cwd: str, poll: float = 2.0,
                 share_output: bool = True):
        self.client, self.configs, self.name, self.cwd, self.poll = client, configs, name, cwd, poll
        self.share_output = share_output
        self.connector_id: str | None = None
        self.stop = threading.Event()

    def heartbeat(self) -> None:
        """Register this connector and refresh its polling interval.

        Sending config paths relative to the working directory keeps the app's
        connector inventory useful without exposing unrelated local paths.
        """
        r = self.client.post("/api/connector/heartbeat", {
            "connectorId": self.connector_id, "name": self.name, "hostname": socket.gethostname(),
            "version": VERSION, "python": platform.python_version(),
            "configs": [{"name": n, "path": os.path.relpath(p, self.cwd)} for n, p in self.configs.items()]})
        self.connector_id = r["connectorId"]
        self.poll = float(r.get("pollSeconds") or self.poll)

    def run_job(self, job: dict) -> None:
        """Run one configured job and report its output and result.

        Jobs are launched as argument lists instead of shell strings so validated
        config and job values cannot become shell syntax.

        Args:
            job: Job claim returned by the Playback app.
        """
        jid = job["id"]
        try:
            argv = build_argv(job, self.configs)
        except ValueError as e:
            self._finish(jid, "failed", 2, {"error": str(e)}, [f"connector: {e}"])
            return
        fd, result_path = tempfile.mkstemp(prefix="pb-job-", suffix=".json")
        os.close(fd)
        cmd = [sys.executable, "-m", "playback.cli", "--server", self.client.base, "--key", self.client.key,
               "--result-file", result_path, *argv]
        shown = " ".join(["playback-eval", *argv])
        print(f"[connector] job {jid}: {shown}", flush=True)
        env = {**os.environ, "PYTHONUNBUFFERED": "1", "PLAYBACK_INGEST_URL": self.client.base,
               "PLAYBACK_API_KEY": self.client.key}
        proc = subprocess.Popen(cmd, cwd=self.cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, bufsize=1)
        lines: "queue.Queue[str | None]" = queue.Queue()

        def pump():
            assert proc.stdout is not None
            for line in proc.stdout:
                lines.put(line.rstrip("\n"))
            lines.put(None)
        threading.Thread(target=pump, daemon=True).start()
        batch, done, cancelled = [f"$ {shown}"], False, False
        if not self.share_output:
            batch.append("[output not shared: this connector runs with --no-output]")
        progress: dict | None = None
        last = 0.0
        while not done:
            try:
                item = lines.get(timeout=0.5)
                if item is None:
                    done = True
                else:
                    if item.startswith("[progress] "):
                        d, _, t = item[11:].partition("/")
                        try:
                            progress = {"done": int(d), "total": int(t)}
                        except ValueError:
                            pass
                    else:
                        if self.share_output:
                            batch.append(scrub(item)[:2000])
            except queue.Empty:
                pass
            if batch or progress is not None or time.time() - last > 5 or done:
                try:
                    r = self.client.post(f"/api/connector/jobs/{jid}/events", {"lines": batch, "progress": progress})
                    if r.get("cancel") and not cancelled:
                        cancelled = True
                        proc.terminate()
                except ServerError as e:
                    print(f"[connector] could not send output: {e}", file=sys.stderr)
                batch, progress, last = [], None, time.time()
        code = proc.wait()
        if proc.stdout is not None:
            proc.stdout.close()
        try:
            with open(result_path, encoding="utf-8") as f:
                result = json.load(f)
        except (OSError, ValueError):
            result = {}
        finally:
            try:
                os.unlink(result_path)
            except OSError:
                pass
        status = "cancelled" if cancelled else "succeeded" if code in (0, 1) else "failed"
        self._finish(jid, status, code, result, [])

    def _finish(self, jid: str, status: str, code: int, result: dict, lines: list[str]) -> None:
        try:
            self.client.post(f"/api/connector/jobs/{jid}/finish", {"status": status, "exitCode": code,
                                                               "result": _scrub_tree(result), "lines": lines})
        except ServerError as e:
            print(f"[connector] could not report job {jid}: {e}", file=sys.stderr)
        print(f"[connector] job {jid}: {status} (exit {code})", flush=True)

    def serve(self, once: bool = False) -> int:
        """Poll for jobs until stopped or one job has been handled.

        Args:
            once: Return after the first claim attempt for short-lived workers.

        Returns:
            Zero after normal shutdown or a completed one-shot poll.
        """
        self.heartbeat()
        print(f"[connector] {self.name} connected to {self.client.base} with configs: {', '.join(self.configs)}. "
              f"Waiting for jobs (Ctrl-C to stop).", flush=True)
        last_beat = time.time()
        while not self.stop.is_set():
            try:
                if time.time() - last_beat > 15:
                    self.heartbeat()
                    last_beat = time.time()
                job = self.client.post("/api/connector/claim", {"connectorId": self.connector_id}).get("job")
                if job:
                    self.run_job(job)
                    if once:
                        return 0
                    continue
            except ServerError as e:
                print(f"[connector] {e}; retrying", file=sys.stderr, flush=True)
            if once:
                return 0
            self.stop.wait(self.poll)
        return 0


def _scrub_tree(x):
    """Mask obvious secrets in every string of a JSON-like value (the result summary sent when a job ends)."""
    if isinstance(x, str):
        return scrub(x)
    if isinstance(x, list):
        return [_scrub_tree(v) for v in x]
    if isinstance(x, dict):
        return {k: _scrub_tree(v) for k, v in x.items()}
    return x


def _log_wire(client: ServerClient) -> ServerClient:
    """Print every request this connector sends (method, path, JSON body with secrets masked) to stderr."""
    real = client.call

    def call(method: str, path: str, body=None):
        shown = json.dumps(body, default=str)[:4000] if body is not None else ""
        print(f"[wire] {method} {client.base}{path} {scrub(shown)}", file=sys.stderr, flush=True)
        return real(method, path, body)
    client.call = call  # type: ignore[method-assign]
    return client


def build_parser() -> argparse.ArgumentParser:
    """Build the playback-connector argument parser without side effects.

    Returns:
        Parser for the playback-connector command.
    """
    ap = argparse.ArgumentParser(prog="playback-connector", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--server", default=None)
    ap.add_argument("--key", default=None)
    ap.add_argument("--config", action="append", default=[], metavar="NAME=PATH", required=True,
                    help="an eval config this connector may run, e.g. refund-desk=eval_config.py (repeatable)")
    ap.add_argument("--name", default=None)
    ap.add_argument("--no-output", action="store_true", help="do not send the job's console output to the app")
    ap.add_argument("--log-wire", action="store_true", help="print every request to the app (with its body) to stderr")
    ap.add_argument("--once", action="store_true", help="run at most one job, then exit (for CI and tests)")
    return ap


def main(argv: list[str] | None = None) -> int:
    """Validate connector options and start polling the Playback app.

    Args:
        argv: Complete option tokens to parse; `None` reads the process command line.

    Returns:
        The connector exit code after normal shutdown.

    Example:
        ```text
        playback-connector --server https://playback.example --key pb_project_key \
          --config refund-desk=eval_config.py --once
        ```
    """
    from playback.env import load_env
    load_env()
    ap = build_parser()
    a = ap.parse_args(argv)
    if a.server is None:
        a.server = os.environ.get("PLAYBACK_INGEST_URL", "http://localhost:4318")
    if a.key is None:
        a.key = os.environ.get("PLAYBACK_API_KEY")
    if a.name is None:
        a.name = socket.gethostname()
    if not a.key:
        ap.error("an API key with scope write is required (--key or PLAYBACK_API_KEY)")
    configs: dict[str, str] = {}
    for c in a.config:
        name, sep, path = c.partition("=")
        if not sep or not name or not path:
            ap.error(f"--config must be NAME=PATH, got {c!r}")
        if not os.path.exists(path):
            ap.error(f"--config {name}: {path} does not exist")
        configs[_clean(name, "config name", 60)] = os.path.abspath(path)
    client = ServerClient(a.server, a.key)
    if a.log_wire:
        client = _log_wire(client)
    connector = Connector(client, configs, a.name, os.getcwd(), share_output=not a.no_output)
    try:
        return connector.serve(once=a.once)
    except KeyboardInterrupt:
        return 0


def entrypoint() -> None:
    """Exit the process with the connector's command-line result."""
    sys.exit(main())


if __name__ == "__main__":
    entrypoint()
