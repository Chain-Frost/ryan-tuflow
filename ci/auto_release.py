"""Stamp the tracked project version for an exact main CI run."""

import argparse
import json
import os
import re
import subprocess
import sys
import tomllib
from datetime import UTC, datetime
from pathlib import Path
from shutil import which
from typing import cast
from urllib.request import urlopen
from zoneinfo import ZoneInfo

_VERSION = re.compile(rb'(?m)^(version[ \t]*=[ \t]*)"[^"\r\n]+"([ \t]*(?:#[^\r\n]*)?)(\r?)$')
_PROJECT = re.compile(rb"(?m)^\[project\][ \t]*\r?$")
_SECTION = re.compile(rb"(?m)^\[")


def calendar_version(current: str, releases: list[str], tags: list[str], now: datetime) -> str:
    """Use the same allocator as the Ryan Tools publisher, including its history checks."""
    request = {
        "current": current,
        "versions": [*releases, *(tag[1:] for tag in tags if re.match(r"^v[0-9]", tag))],
        "today": now.astimezone(ZoneInfo("Australia/Perth")).date().isoformat(),
    }
    command = [sys.executable, "-I", ".release-tools/repo-scripts/auto_release_version.py", "next"]
    return subprocess.check_output(  # noqa: S603 - pinned Ryan Tools checkout, JSON on stdin
        command, input=json.dumps(request), text=True, timeout=30
    ).strip()


def published_versions(name: str) -> list[str]:
    """Fail closed on missing or unreadable history for these existing projects."""
    if name != os.environ["GITHUB_REPOSITORY"].split("/")[-1]:
        message = "unexpected distribution"
        raise ValueError(message)
    with urlopen(f"https://pypi.org/pypi/{name}/json", timeout=30) as response:
        releases = json.load(response)["releases"]
    if not isinstance(releases, dict) or not releases:
        message = "expected existing PyPI releases"
        raise ValueError(message)
    return list(cast("dict[str, object]", releases))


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
    # The shared build action still supplies its run number for older specialist checkouts.
    parser.add_argument("run_number", type=int, nargs="?")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--ci", action="store_true")
    mode.add_argument("--restore")
    args = parser.parse_args()
    path = Path("pyproject.toml")
    if args.restore:
        stamp(path, args.restore)
        return
    project = tomllib.loads(path.read_text(encoding="utf-8"))["project"]
    git = which("git")
    if git is None:
        message = "Git CLI is required"
        raise FileNotFoundError(message)

    def query(*parts: str) -> str:
        return subprocess.check_output([git, *parts], text=True, timeout=30).strip()  # noqa: S603 - fixed Git queries

    timestamp = int(query("show", "-s", "--format=%ct", "HEAD"))
    tags = query("tag", "--list", "v*").splitlines()
    existing = [
        tag[1:]
        for tag in query("tag", "--points-at", "HEAD").splitlines()
        if re.fullmatch(r"v[0-9]{2}\.\d+\.\d+\.\d+", tag)
    ]
    if len(existing) > 1:
        message = "multiple releases for the same source commit"
        raise ValueError(message)
    version = (
        existing[0]
        if existing
        else calendar_version(project["version"], published_versions(project["name"]), tags, datetime.now(UTC))
    )
    stamp(path, version)
    with Path(os.environ["GITHUB_ENV"]).open("a", encoding="utf-8") as env:
        print(f"SOURCE_DATE_EPOCH={timestamp}", file=env)


if __name__ == "__main__":
    main()
