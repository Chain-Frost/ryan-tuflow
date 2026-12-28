"""Stage the owner-approved wheel from a specific successful main CI run."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from shutil import which
from typing import cast
from zipfile import ZipFile

GITHUB_API_HEADERS = (
    "-H",
    "Accept: application/vnd.github+json",
    "-H",
    "X-GitHub-Api-Version: 2022-11-28",
)


@dataclass(frozen=True)
class Candidate:
    name: str
    sha: str
    run_id: int
    run_attempt: int
    artifact_id: int
    wheel_digest: str

    @property
    def repository(self) -> str:
        return f"Chain-Frost/{self.name}"

    @property
    def run_endpoint(self) -> str:
        return f"repos/{self.repository}/actions/runs/{self.run_id}"


def require(condition: bool, reason: str) -> None:
    if not condition:
        raise ValueError(reason)


def object_data(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        message = "expected an object in GitHub response"
        raise TypeError(message)
    return cast(dict[str, object], value)


def object_list(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        message = "expected an array in GitHub response"
        raise TypeError(message)
    return [object_data(item) for item in cast(list[object], value)]


def github(endpoint: str) -> bytes:
    cli = which("gh")
    if cli is None:
        message = "GitHub CLI is required"
        raise FileNotFoundError(message)
    return subprocess.check_output([str(Path(cli).resolve()), "api", *GITHUB_API_HEADERS, endpoint], timeout=120)


def github_object(endpoint: str) -> dict[str, object]:
    return object_data(json.loads(github(endpoint)))


def positive_id(value: str) -> int:
    require(
        re.fullmatch(r"[1-9][0-9]{0,19}", value) is not None,
        "invalid GitHub ID or attempt",
    )
    return int(value)


def approved_candidate(name: str, env: Mapping[str, str]) -> Candidate:
    require(
        name
        in {
            "ryan-core",
            "ryan-hydrology",
            "ryan-crossings",
            "ryan-spatial",
            "ryan-tuflow",
        },
        "unexpected release project",
    )
    require(env["GITHUB_REPOSITORY"].lower() == f"chain-frost/{name}", "wrong repository")
    require(env["GITHUB_EVENT_NAME"] == "workflow_dispatch", "unexpected release trigger")
    require(env["GITHUB_REF"] == "refs/heads/main", "release must be dispatched from main")
    sha = env["CANDIDATE_SHA"]
    digest = env["CANDIDATE_WHEEL_SHA256"]
    require(re.fullmatch(r"[0-9a-f]{40}", sha) is not None, "invalid commit SHA")
    require(re.fullmatch(r"[0-9a-f]{64}", digest) is not None, "invalid wheel digest")
    require(sha == env["GITHUB_SHA"], "candidate differs from dispatch commit")
    require(sha == env["APPROVED_SHA"], "commit is not approved")
    require(digest == env["APPROVED_WHEEL_SHA256"], "wheel digest is not approved")
    return Candidate(
        name,
        sha,
        positive_id(env["CI_RUN_ID"]),
        positive_id(env["CI_RUN_ATTEMPT"]),
        positive_id(env["CI_ARTIFACT_ID"]),
        digest,
    )


def check_current_main(candidate: Candidate) -> None:
    endpoint = f"repos/{candidate.repository}/git/ref/heads/main"
    ref = github_object(endpoint)
    require(
        ref.get("ref") == "refs/heads/main" and object_data(ref.get("object")).get("sha") == candidate.sha,
        "approved commit is no longer the main head",
    )


def check_run(candidate: Candidate) -> None:
    run = github_object(candidate.run_endpoint)
    require(
        run.get("id") == candidate.run_id
        and run.get("run_attempt") == candidate.run_attempt
        and run.get("path") == f".github/workflows/{candidate.name}-ci.yml"
        and run.get("event") == "push"
        and run.get("status") == "completed"
        and run.get("conclusion") == "success"
        and run.get("head_branch") == "main"
        and run.get("head_sha") == candidate.sha,
        "CI run is not the selected successful main push",
    )
    for key in ("repository", "head_repository"):
        name = object_data(run.get(key)).get("full_name")
        require(
            isinstance(name, str) and name.lower() == candidate.repository.lower(),
            "CI run repository does not match the release repository",
        )


def approved_artifact_digest(candidate: Candidate) -> str:
    jobs = github_object(f"{candidate.run_endpoint}/attempts/{candidate.run_attempt}/jobs?per_page=100")
    records = object_list(jobs.get("jobs"))
    require(jobs.get("total_count") == len(records), "incomplete CI job list")
    hosted = [job for job in records if job.get("name") == "Hosted tests"]
    require(
        len(hosted) == 1 and hosted[0].get("status") == "completed" and hosted[0].get("conclusion") == "success",
        "CI attempt did not pass Hosted tests",
    )
    name = f"{candidate.name}-{candidate.sha}"
    artifacts = github_object(f"{candidate.run_endpoint}/artifacts?name={name}")
    selected = object_list(artifacts.get("artifacts"))
    require(
        artifacts.get("total_count") == 1
        and len(selected) == 1
        and selected[0].get("name") == name
        and selected[0].get("id") == candidate.artifact_id
        and selected[0].get("expired") is False,
        "artifact must uniquely match the selected run, ID and name and be unexpired",
    )
    digest = selected[0].get("digest")
    if not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        message = "missing GitHub artifact ZIP digest"
        raise ValueError(message)
    return digest.removeprefix("sha256:")


def stage_wheel(root: Path, candidate: Candidate, artifact: bytes, artifact_digest: str) -> None:
    require(
        hashlib.sha256(artifact).hexdigest() == artifact_digest,
        "artifact ZIP digest mismatch",
    )
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    package = candidate.name.replace("-", "_")
    version = str(project["version"])
    require(
        re.fullmatch(r"[1-9]\d{1,3}\.\d{1,2}\.\d{1,2}\.[1-9]\d*", version) is not None,
        "not a stable calendar release",
    )
    filename = f"{package}-{version}-py3-none-any.whl"
    with ZipFile(BytesIO(artifact)) as archive:
        require(
            archive.namelist() == [filename],
            "artifact must contain only the expected wheel",
        )
        wheel = archive.read(filename)
    require(
        hashlib.sha256(wheel).hexdigest() == candidate.wheel_digest,
        "downloaded wheel digest does not match approval",
    )
    dist = root / "dist"
    dist.mkdir()
    (dist / filename).write_bytes(wheel)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    candidate = approved_candidate(args.name, os.environ)
    check_current_main(candidate)
    check_run(candidate)
    digest = approved_artifact_digest(candidate)
    payload = github(f"repos/{candidate.repository}/actions/artifacts/{candidate.artifact_id}/zip")
    stage_wheel(Path.cwd(), candidate, payload, digest)
    if args.preflight:
        subprocess.run(
            [sys.executable, "-I", "ci/policy.py", candidate.name, "--release"],
            check=True,
            env={**os.environ, "EXPECTED_SHA256": candidate.wheel_digest},
        )
    check_run(candidate)
    check_current_main(candidate)
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as summary:
        print(
            f"Validated {candidate.repository} at `{candidate.sha}`\n\n"
            f"- CI run {candidate.run_id}, attempt {candidate.run_attempt}\n"
            f"- Artifact {candidate.artifact_id}\n"
            f"- Wheel SHA-256 `{candidate.wheel_digest}`",
            file=summary,
        )


if __name__ == "__main__":
    main()
