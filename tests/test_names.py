"""Guard the connector rename from regressions in tracked source text."""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OLD_IMPORT = "agent" + "_" + "playback"
EXCLUDED_PREFIXES = ("release/placeholders/agent-playback-connector/",)
EXCLUDED_PATHS = {"scripts/check_dist.py"}


class NamesTest(unittest.TestCase):
    def test_no_old_names(self) -> None:
        result = subprocess.run(
            ["git", "ls-files", "-z"],
            cwd=ROOT,
            check=True,
            capture_output=True,
        )
        matches: list[str] = []
        for raw_path in result.stdout.split(b"\x00"):
            if not raw_path:
                continue
            relative = raw_path.decode("utf-8", errors="replace")
            if relative in EXCLUDED_PATHS or relative.startswith(EXCLUDED_PREFIXES):
                continue
            path = ROOT / relative
            if not path.is_file():
                continue
            content = path.read_bytes()
            if b"\x00" not in content and OLD_IMPORT in content.decode("utf-8", errors="replace"):
                matches.append(relative)
        self.assertEqual(matches, [], "old import spelling remains in tracked files: " + ", ".join(matches))


if __name__ == "__main__":
    unittest.main()
