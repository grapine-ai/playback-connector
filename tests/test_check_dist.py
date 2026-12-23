"""Tests for the connector distribution content gate."""
from __future__ import annotations

import contextlib
import io
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from scripts import check_dist

MAX_FILE_BYTES = 1_048_576


def _metadata(
    *,
    name: str = "playback-connector",
    version: str = "0.2.0",
    license_expression: str = "Apache-2.0",
    requires_python: str = ">=3.10",
    requires_dist: tuple[str, ...] = ("playback>=0.2.0",),
) -> str:
    fields = [
        "Metadata-Version: 2.4",
        f"Name: {name}",
        f"Version: {version}",
        f"License-Expression: {license_expression}",
        f"Requires-Python: {requires_python}",
        *(f"Requires-Dist: {dependency}" for dependency in requires_dist),
    ]
    return "\n".join(fields) + "\n"


def _wheel(
    directory: Path,
    *,
    metadata: str | None = None,
    extra_files: dict[str, bytes] | None = None,
) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    filename = directory / "playback_connector-0.2.0-py3-none-any.whl"
    with zipfile.ZipFile(filename, "w") as archive:
        archive.writestr("playback_connector/__init__.py", b"\n")
        archive.writestr(
            "playback_connector-0.2.0.dist-info/METADATA",
            (metadata or _metadata()).encode("utf-8"),
        )
        archive.writestr("playback_connector-0.2.0.dist-info/WHEEL", b"Wheel-Version: 1.0\n")
        archive.writestr("playback_connector-0.2.0.dist-info/RECORD", b"")
        for name, contents in (extra_files or {}).items():
            archive.writestr(name, contents)
    return filename


def _sdist(
    directory: Path,
    *,
    extra_files: dict[str, bytes] | None = None,
    include_license: bool = True,
    include_notice: bool = True,
    second_root: bool = False,
) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    filename = directory / "playback-connector-0.2.0.tar.gz"
    root = "playback-connector-0.2.0"
    entries = {
        f"{root}/pyproject.toml": b'[project]\nname="playback-connector"\nversion="0.2.0"\n',
        f"{root}/playback_connector/__init__.py": b"\n",
        **{f"{root}/{name}": contents for name, contents in (extra_files or {}).items()},
    }
    if include_license:
        entries[f"{root}/LICENSE"] = b"Apache License 2.0\n"
    if include_notice:
        entries[f"{root}/NOTICE"] = b"Playback Connector\n"
    if second_root:
        entries["unexpected/extra.txt"] = b"invalid root\n"
    with tarfile.open(filename, "w:gz") as archive:
        for name, contents in entries.items():
            member = tarfile.TarInfo(name)
            member.size = len(contents)
            archive.addfile(member, io.BytesIO(contents))
    return filename


class CheckDistTest(unittest.TestCase):
    def test_valid_dist_passes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.assertEqual(check_dist.check(str(_wheel(root)), str(_sdist(root)), "playback-connector"), [])

    def test_env_file_fails(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            wheel = _wheel(root, extra_files={"playback_connector/.env": b"SECRET=1\n"})
            problems = check_dist.check(str(wheel), str(_sdist(root)), "playback-connector")
            self.assertTrue(any(".env" in problem for problem in problems), problems)

    def test_python_upper_cap_fails(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            metadata = _metadata(requires_python=">=3.10,<3.14")
            problems = check_dist.check(str(_wheel(root, metadata=metadata)), str(_sdist(root)), "playback-connector")
            self.assertTrue(any("Requires-Python" in problem for problem in problems), problems)

    def test_wrong_license_expression_fails(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            metadata = _metadata(license_expression="MIT")
            problems = check_dist.check(str(_wheel(root, metadata=metadata)), str(_sdist(root)), "playback-connector")
            self.assertTrue(any("License-Expression" in problem for problem in problems), problems)

    def test_wrong_python_floor_fails(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            metadata = _metadata(requires_python=">=3.11")
            problems = check_dist.check(str(_wheel(root, metadata=metadata)), str(_sdist(root)), "playback-connector")
            self.assertTrue(any("Requires-Python" in problem for problem in problems), problems)

    def test_playback_dependency_is_required(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            metadata = _metadata(requires_dist=())
            problems = check_dist.check(str(_wheel(root, metadata=metadata)), str(_sdist(root)), "playback-connector")
            self.assertTrue(any("Requires-Dist" in problem or "playback" in problem for problem in problems), problems)

    def test_unexpected_wheel_top_level_fails(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            wheel = _wheel(root, extra_files={"surprise/module.py": b"\n"})
            problems = check_dist.check(str(wheel), str(_sdist(root)), "playback-connector")
            self.assertTrue(any("surprise" in problem for problem in problems), problems)

    def test_sdist_forbidden_file_fails(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            problems = check_dist.check(
                str(_wheel(root)), str(_sdist(root, extra_files={"local.db": b"sqlite"})), "playback-connector"
            )
            self.assertTrue(any("local.db" in problem for problem in problems), problems)

    def test_sdist_requires_license_and_notice(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sdist = _sdist(root, include_license=False, include_notice=False)
            problems = check_dist.check(str(_wheel(root)), str(sdist), "playback-connector")
            self.assertTrue(any("LICENSE" in problem for problem in problems), problems)
            self.assertTrue(any("NOTICE" in problem for problem in problems), problems)

    def test_multiple_sdist_roots_fail(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            problems = check_dist.check(
                str(_wheel(root)), str(_sdist(root, second_root=True)), "playback-connector"
            )
            self.assertTrue(any("root" in problem.lower() for problem in problems), problems)

    def test_file_size_boundary(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            small_wheel = _wheel(root / "small", extra_files={"playback_connector/blob.bin": b"a" * (MAX_FILE_BYTES - 1)})
            small_sdist = _sdist(root / "small", extra_files={"blob.bin": b"a" * (MAX_FILE_BYTES - 1)})
            self.assertEqual(check_dist.check(str(small_wheel), str(small_sdist), "playback-connector"), [])

            (root / "wheel").mkdir()
            (root / "sdist").mkdir()
            big_wheel = _wheel(root / "wheel", extra_files={"playback_connector/blob.bin": b"a" * MAX_FILE_BYTES})
            big_sdist = _sdist(root / "sdist", extra_files={"blob.bin": b"a" * MAX_FILE_BYTES})
            wheel_problems = check_dist.check(str(big_wheel), str(_sdist(root / "wheel")), "playback-connector")
            sdist_problems = check_dist.check(str(_wheel(root / "sdist")), str(big_sdist), "playback-connector")
            self.assertTrue(any("blob.bin" in problem for problem in wheel_problems), wheel_problems)
            self.assertTrue(any("blob.bin" in problem for problem in sdist_problems), sdist_problems)

    def test_cli_reports_twine_skip_and_success(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            wheel, sdist = _wheel(root), _sdist(root)
            output = io.StringIO()
            with mock.patch("shutil.which", return_value=None), contextlib.redirect_stdout(output):
                result = check_dist.main(["--wheel", str(wheel), "--sdist", str(sdist), "--package", "playback-connector"])
            self.assertEqual(result, 0)
            self.assertIn("twine check skipped", output.getvalue())
            self.assertIn("OK", output.getvalue())


if __name__ == "__main__":
    unittest.main()
