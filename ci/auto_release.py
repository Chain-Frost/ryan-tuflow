"""Stamp the tracked project version for an exact main CI run."""

import argparse
import os
import re
import subprocess
import tomllib
from datetime import UTC, datetime
from pathlib import Path
from shutil import which

_VERSION = re.compile(rb'(?m)^(version[ \t]*=[ \t]*)"[^"\r\n]+"([ \t]*(?:#[^\r\n]*)?)(\r?)$')
_PROJECT = re.compile(rb"(?m)^\[project\][ \t]*\r?$")
_SECTION = re.compile(rb"(?m)^\[")


def calendar_version(timestamp: int, run_number: int) -> str:
    """Use the UTC commit date and stable GitHub workflow run number."""
    if run_number < 1:
        message = "expected a positive workflow run number"
        raise ValueError(message)
    date = datetime.fromtimestamp(timestamp, UTC)
    return f"{date.year % 100}.{date.month}.{date.day}.{run_number}"


def stamp(path: Path, version: str) -> None:
    """Replace the single static project version without rewriting the TOML."""
    original = path.read_bytes()
    project = _PROJECT.search(original)
    if project is None:
        message = "missing [project] section"
        raise ValueError(message)
    following = _SECTION.search(original, project.end())
    end = following.start() if following else len(original)
    block = original[project.end() : end]
    updated, count = _VERSION.subn(
        lambda match: match[1] + f'"{version}"'.encode() + match[2] + match[3],
        block,
    )
    stamped = original[: project.end()] + updated + original[end:]
    if count != 1 or tomllib.loads(stamped.decode())["project"]["version"] != version:
        message = "expected exactly one static project version"
        raise ValueError(message)
    path.write_bytes(stamped)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_number", type=int)
    parser.add_argument("--ci", action="store_true")
    args = parser.parse_args()
    git = which("git")
    if git is None:
        message = "Git CLI is required"
        raise FileNotFoundError(message)
    git_command = [git, "show", "-s", "--format=%ct", "HEAD"]
    timestamp = int(subprocess.check_output(git_command, timeout=30))  # noqa: S603 - Git executable and arguments above
    stamp(Path("pyproject.toml"), calendar_version(timestamp, args.run_number))
    if args.ci:
        with Path(os.environ["GITHUB_ENV"]).open("a", encoding="utf-8") as env:
            print(f"SOURCE_DATE_EPOCH={timestamp}", file=env)


if __name__ == "__main__":
    main()
