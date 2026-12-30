"""Validate a trial source tree or the exact wheel selected for publication."""

import argparse
import ast
import hashlib
import os
import re
import tomllib
from email.parser import BytesParser
from pathlib import Path
from zipfile import ZipFile


def require(condition: bool, reason: str) -> None:
    if not condition:
        raise ValueError(reason)


def check_notices(root: Path, payload: ZipFile, info: str) -> None:
    for notice in ("LICENSE", "NOTICES.md"):
        member = f"{info}licenses/{notice}"
        require(member in payload.namelist(), f"missing {notice}")
        require(
            payload.read(member) == (root / notice).read_bytes(),
            f"incorrect {notice}",
        )


def check_literal_ruff_paths(root: Path) -> None:
    """Catch stale explicit Ruff paths after files move or are deleted."""
    config = tomllib.loads((root / "ruff.toml").read_text(encoding="utf-8"))
    lint = config.get("lint", {})
    for table in ("per-file-ignores", "extend-per-file-ignores"):
        for pattern in lint.get(table, {}):
            if pattern.startswith("!") or any(character in pattern for character in "*?[]{}"):
                continue
            require((root / pattern).is_file(), f"stale Ruff exemption path: {pattern}")


def check(root: Path, name: str, *, wheel: bool, release: bool) -> None:
    """Check declarations and payload without importing or executing wheel contents."""
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    package = name.replace("-", "_")
    version = str(project["version"])
    require(project["name"] == name, "unexpected distribution")
    source = root / "src" / package
    require((source / "py.typed").is_file(), "missing typing marker")
    for path in source.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_bytes())):
            if isinstance(node, ast.ImportFrom):
                imports = [node.module or ""]
            elif isinstance(node, ast.Import):
                imports = [item.name for item in node.names]
            else:
                continue
            require(
                all(item.split(".")[0] != "ryan_library" for item in imports),
                "reverse dependency on Ryan Tools",
            )
    if not (wheel or release):
        check_literal_ruff_paths(root)
        return
    files = list((root / "dist").iterdir())
    require(len(files) == 1, "expected one distribution")
    archive = files[0]
    require(
        archive.name == f"{package}-{version}-py3-none-any.whl",
        "unexpected wheel filename",
    )
    require(not archive.is_symlink() and archive.is_file(), "expected a regular wheel")
    info = f"{package}-{version}.dist-info/"
    with ZipFile(archive) as payload:
        paths = payload.namelist()
        require(
            len(paths) == len(set(paths)) and payload.testzip() is None,
            "invalid zip payload",
        )
        for member in paths:
            require(member.startswith((package + "/", info)), "unexpected wheel root")
            require(
                ".." not in member.split("/") and "\\" not in member,
                "unsafe member path",
            )
            require(
                not member.endswith(
                    (
                        ".whl",
                        ".env",
                        "path_mappings.json",
                        "aatoc_workbook_receipt.json",
                    )
                ),
                "unexpected resource",
            )
        require(f"{package}/py.typed" in paths, "missing wheel typing marker")
        check_notices(root, payload, info)
        if name == "ryan-tuflow":
            require(
                f"{package}/classes/tuflow_results_validation_and_datatypes.json" in paths,
                "missing registry",
            )
        meta = BytesParser().parsebytes(payload.read(info + "METADATA"))
        require(
            meta["Name"] == name and meta["Version"] == version,
            "inconsistent package metadata",
        )
        dependencies = meta.get_all("Requires-Dist", [])
        for item in dependencies:
            require(
                not re.match(r"ryan[-_.]tools\b", item, re.IGNORECASE),
                "reverse distribution dependency",
            )
            require("@" not in item, "direct-URL requirement")
        if release:
            require(
                bool(re.fullmatch(r"[1-9]\d{1,3}\.\d{1,2}\.\d{1,2}\.[1-9]\d*", version)),
                "not a stable calendar release",
            )
            require(not any(".dev" in item for item in dependencies), "trial dependency")
            digest = hashlib.sha256(archive.read_bytes()).hexdigest()
            require(digest == os.environ.get("EXPECTED_SHA256"), "unapproved artifact")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("--wheel", action="store_true")
    parser.add_argument("--release", action="store_true")
    args = parser.parse_args()
    check(Path.cwd(), args.name, wheel=args.wheel, release=args.release)
