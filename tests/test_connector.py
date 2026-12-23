"""Connector tests: job -> argv mapping and refusal of unsafe values, secret scrubbing, --no-output, --log-wire, entry point."""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import tempfile
import unittest
from unittest import mock

from playback.evals.client import ServerClient
from playback.server import start_server
from playback_connector import connector as C
from playback_connector.connector import build_argv
from playback_connector.scrub import scrub

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class ArgvTest(unittest.TestCase):
    CFG = {"refund-desk": "/x/eval_config.py"}

    def test_jobs_map_to_cli_arguments(self):
        self.assertEqual(build_argv({"kind": "replay-trace", "config": "refund-desk", "params": {"traceId": "abc123", "label": "v2"}}, self.CFG),
                         ["replay", "abc123", "/x/eval_config.py", "--label", "v2"])
        self.assertEqual(build_argv({"kind": "run-experiment", "config": "refund-desk",
                                     "params": {"label": "v2.4.1", "baseline": "v2.3.0", "failOnRegression": True,
                                                "only": ["a", "b"], "set": {"release": "2.4.1"}}}, self.CFG),
                         ["run", "/x/eval_config.py", "--label", "v2.4.1", "--baseline", "v2.3.0", "--fail-on-regression",
                          "--only", "a,b", "--set", "release=2.4.1"])
        self.assertEqual(build_argv({"kind": "record-dataset", "config": "refund-desk", "params": {"dataset": "golden"}}, self.CFG),
                         ["dataset", "record", "golden", "/x/eval_config.py"])

    def test_unknown_configs_and_unsafe_values_are_refused(self):
        with self.assertRaises(ValueError):
            build_argv({"kind": "replay-trace", "config": "other", "params": {"traceId": "a"}}, self.CFG)
        for bad in ("v1; rm -rf /", "--fail", "a b", ""):
            with self.assertRaises(ValueError):
                build_argv({"kind": "run-experiment", "config": "refund-desk", "params": {"label": bad}}, self.CFG)
        with self.assertRaises(ValueError):
            build_argv({"kind": "shell", "config": "refund-desk", "params": {}}, self.CFG)


class ScrubTest(unittest.TestCase):
    def test_obvious_secrets_are_masked(self):
        cases = [
            "key sk-ant-api03-abcdefghijklmnop1234",
            "OPENAI sk-proj-abcdefghijklmnopqrstuv",
            "pb_dev_abcdefghijklmnopqrstu",
            "aws AKIAABCDEFGHIJKLMNOP",
            "gh ghp_abcdefghijklmnopqrstuvwxyz0123",
            "Authorization: Bearer abcdefghijklmnop12345",
            "postgres://user:hunter2@db.example.com/x",
            "password=hunter2 and api_key: abc123xyz",
        ]
        for text in cases:
            out = scrub(text)
            self.assertIn("[REDACTED]", out, text)
        self.assertNotIn("hunter2", scrub("postgres://user:hunter2@db/x password=hunter2"))
        self.assertNotIn("abcdefghijklmnop12345", scrub("Authorization: Bearer abcdefghijklmnop12345"))

    def test_ordinary_text_is_untouched(self):
        s = "refund-desk 24/24 passed p=1.00 (v2.4.1 vs v2.3.0), 8 regressions"
        self.assertEqual(scrub(s), s)


class FakeClient:
    base, key = "http://x", "pb_dev"

    def __init__(self):
        self.calls = []

    def call(self, method, path, body=None):
        self.calls.append((method, path, body))
        return {}

    def post(self, path, body=None):
        return self.call("POST", path, body)


class WireAndOutputTest(unittest.TestCase):
    def test_log_wire_prints_requests_with_secrets_masked(self):
        c = FakeClient()
        wrapped = C._log_wire(c)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            wrapped.post("/api/connector/heartbeat", {"name": "box", "note": "token=abcdef123456"})
        self.assertIn("[wire] POST http://x/api/connector/heartbeat", err.getvalue())
        self.assertNotIn("abcdef123456", err.getvalue())

    def test_no_output_never_sends_console_lines(self):
        srv = start_server(port=0, data_dir=None, quiet=True, monitor_interval=0)
        self.addCleanup(srv.close)
        with tempfile.TemporaryDirectory() as d:
            cfg = os.path.join(d, "eval_config.py")
            with open(cfg, "w") as f:
                f.write("def agent(i, ctx):\n    print('SECRET-OUTPUT sk-ant-api03-abcdefghijklmnop1234')\n    return i\n"
                        "CONFIG = {'name': 't', 'agent': agent, 'scorers': [], 'items': [{'id': 'a', 'input': 1, 'expected': 1}]}\n")
            for share in (False, True):
                c = RecordingClient(ServerClient(srv.url, "pb_dev"))
                conn = C.Connector(c, {"t": cfg}, "box", d, share_output=share)
                with contextlib.redirect_stdout(io.StringIO()):
                    conn.run_job({"id": "j1", "kind": "run-experiment", "config": "t", "params": {"label": "v1"}})
                events = json.dumps([x for x in c.calls if x[1].endswith("/events")])
                finish = [x for x in c.calls if x[1].endswith("/finish")]
                self.assertTrue(finish, "the job result is always reported")
                self.assertNotIn("sk-ant-api03", events + json.dumps(finish))
                if share:
                    self.assertIn("SECRET-OUTPUT", events)          # ordinary output is sent
                    self.assertIn("[REDACTED]", events)             # the key in it is masked
                else:
                    self.assertNotIn("SECRET-OUTPUT", events)
                    self.assertIn("output not shared", events)


class RecordingClient:
    """Wraps a real ServerClient and keeps a copy of every request. Job endpoints of the app do not exist on the local
    server, so those calls are recorded and answered with an empty reply."""

    def __init__(self, inner):
        self.inner, self.calls = inner, []
        self.base, self.key = inner.base, inner.key

    def call(self, method, path, body=None):
        self.calls.append((method, path, body))
        if path.startswith("/api/connector/"):
            return {}
        return self.inner.call(method, path, body)

    def post(self, path, body=None):
        return self.call("POST", path, body)


class PackagingTest(unittest.TestCase):
    def test_declared_command_resolves(self):
        with open(os.path.join(ROOT, "pyproject.toml"), encoding="utf-8") as f:
            text = f.read()
        block = text.split("[project.scripts]", 1)[1].split("\n[", 1)[0]
        scripts = dict(re.findall(r'^([\w-]+)\s*=\s*"([^"]+)"', block, re.M))
        self.assertEqual(set(scripts), {"playback-connector"})
        mod, _, fn = scripts["playback-connector"].partition(":")
        self.assertTrue(callable(getattr(__import__(mod, fromlist=[fn]), fn)))


class ConnectorTest(unittest.TestCase):
    def test_job_command_uses_new_module(self):
        client = FakeClient()
        connector = C.Connector(client, {"refund-desk": "/x/eval_config.py"}, "box", os.getcwd())
        process = mock.Mock()
        process.stdout = io.StringIO("")
        process.wait.return_value = 0
        with mock.patch("playback_connector.connector.subprocess.Popen", return_value=process) as popen:
            connector.run_job({
                "id": "job-1",
                "kind": "run-experiment",
                "config": "refund-desk",
                "params": {"label": "v1"},
            })
        command = popen.call_args.args[0]
        module_index = command.index("-m")
        self.assertEqual(command[module_index : module_index + 2], ["-m", "playback.cli"])


if __name__ == "__main__":
    unittest.main()
