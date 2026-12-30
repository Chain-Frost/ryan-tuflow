"""Stage a wheel from a successful main CI run for manual or automatic publication."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date
from io import BytesIO
from pathlib import Path
from shutil import which
from typing import cast
from urllib.error import HTTPError
from urllib.request import urlopen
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
    artifact_id: int | None = None
    wheel_digest: str | None = None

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
    command = [str(Path(cli).resolve()), "api", *GITHUB_API_HEADERS, endpoint]
    return subprocess.check_output(command, timeout=120)  # noqa: S603 - resolved GitHub CLI and API argument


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


def current_main(candidate: Candidate) -> bool:
    endpoint = f"repos/{candidate.repository}/git/ref/heads/main"
    ref = github_object(endpoint)
    return ref.get("ref") == "refs/heads/main" and object_data(ref.get("object")).get("sha") == candidate.sha


def check_current_main(candidate: Candidate) -> None:
    require(current_main(candidate), "candidate commit is no longer the main head")


def check_run(candidate: Candidate) -> dict[str, object]:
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
    return run


def automatic_candidate(name: str, env: Mapping[str, str]) -> Candidate:
    require(env["GITHUB_REPOSITORY"].lower() == f"chain-frost/{name}", "wrong repository")
    require(env["GITHUB_EVENT_NAME"] == "workflow_run", "unexpected release trigger")
    require(env["GITHUB_REF"] == "refs/heads/main", "publisher must run on main")
    event = github_run_event(env)
    sha = event.get("head_sha")
    if not isinstance(sha, str) or re.fullmatch(r"[0-9a-f]{40}", sha) is None:
        message = "invalid CI commit SHA"
        raise ValueError(message)
    return Candidate(name, sha, positive_id(str(event.get("id"))), positive_id(str(event.get("run_attempt"))))


def github_run_event(env: Mapping[str, str]) -> dict[str, object]:
    event = object_data(json.loads(Path(env["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8")))
    return object_data(event.get("workflow_run"))


def is_eligible_merge(candidate: Candidate) -> bool:
    base = f"repos/{candidate.repository}"
    prs = object_list(json.loads(github(f"{base}/commits/{candidate.sha}/pulls?per_page=100")))
    require(len(prs) < 100, "incomplete associated pull request list")
    merged: list[dict[str, object]] = []
    for pr in prs:
        ref = object_data(pr.get("base"))
        repository = object_data(ref.get("repo")).get("full_name")
        if (
            pr.get("merged_at")
            and pr.get("merge_commit_sha") == candidate.sha
            and ref.get("ref") == "main"
            and isinstance(repository, str)
            and repository.lower() == candidate.repository.lower()
        ):
            merged.append(pr)
    if not merged:
        return False
    require(len(merged) == 1, "ambiguous merged PR for release candidate")
    number = positive_id(str(merged[0].get("number")))
    pr = github_object(f"{base}/pulls/{number}")
    require(
        pr.get("merged") is True and pr.get("merge_commit_sha") == candidate.sha,
        "candidate no longer matches the merged pull request",
    )
    labels = object_list(pr.get("labels"))
    commit = github_object(f"{base}/commits/{candidate.sha}")
    require(commit.get("sha") == candidate.sha, "wrong merge commit")
    message = object_data(commit.get("commit")).get("message")
    if not isinstance(message, str):
        msg = "missing commit message"
        raise ValueError(msg)
    return not (
        any(str(label.get("name")).casefold() == "skip-release" for label in labels)
        or re.search(r"\[skip[- ]release\]", message, re.IGNORECASE)
    )


def select_artifact(candidate: Candidate, *, auto: bool) -> tuple[int, str, bool]:
    jobs = github_object(f"{candidate.run_endpoint}/attempts/{candidate.run_attempt}/jobs?per_page=100")
    records = object_list(jobs.get("jobs"))
    require(jobs.get("total_count") == len(records), "incomplete CI job list")
    hosted = [job for job in records if job.get("name") == "Hosted tests"]
    require(
        len(hosted) == 1 and hosted[0].get("status") == "completed" and hosted[0].get("conclusion") == "success",
        "CI attempt did not pass Hosted tests",
    )
    legacy_name = f"{candidate.name}-{candidate.sha}"
    stamped_name = f"{legacy_name}-{candidate.run_id}"
    name = stamped_name
    artifacts = github_object(f"{candidate.run_endpoint}/artifacts?name={name}")
    if not auto and artifacts.get("total_count") == 0:
        name = legacy_name
        artifacts = github_object(f"{candidate.run_endpoint}/artifacts?name={name}")
    selected = object_list(artifacts.get("artifacts"))
    require(
        artifacts.get("total_count") == 1
        and len(selected) == 1
        and selected[0].get("name") == name
        and (candidate.artifact_id is None or selected[0].get("id") == candidate.artifact_id)
        and selected[0].get("expired") is False,
        "artifact must uniquely match the selected run, ID and name and be unexpired",
    )
    digest = selected[0].get("digest")
    if not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        message = "missing GitHub artifact ZIP digest"
        raise ValueError(message)
    return positive_id(str(selected[0].get("id"))), digest.removeprefix("sha256:"), name == stamped_name


def stage_wheel(
    root: Path, candidate: Candidate, artifact: bytes, artifact_digest: str, *, stamped: bool = False
) -> tuple[str, str, str]:
    require(
        hashlib.sha256(artifact).hexdigest() == artifact_digest,
        "artifact ZIP digest mismatch",
    )
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    package = candidate.name.replace("-", "_")
    if stamped:
        with ZipFile(BytesIO(artifact)) as archive:
            members = archive.namelist()
        require(len(members) == 1, "expected one CI wheel")
        match = re.fullmatch(
            rf"{package}-([1-9][0-9]\.[1-9][0-9]?\.[1-9][0-9]?\.[1-9][0-9]*)-py3-none-any\.whl", members[0]
        )
        if match is None:
            message = "invalid CI calendar wheel"
            raise ValueError(message)
        version = match[1]
        year, month, day, _ = calendar_parts(version)
        try:
            date(year, month, day)
        except ValueError as exc:
            message = "invalid CI calendar wheel date"
            raise ValueError(message) from exc
        require(calendar_parts(version) > calendar_parts(str(project["version"])), "CI version must advance source")
        command = [sys.executable, "-I", "ci/auto_release.py", "--restore", version]
        subprocess.run(command, cwd=root, check=True)  # noqa: S603 - fixed script and validated calendar version
    else:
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
    wheel_digest = hashlib.sha256(wheel).hexdigest()
    if candidate.wheel_digest is not None:
        require(wheel_digest == candidate.wheel_digest, "downloaded wheel digest does not match approval")
    dist = root / "dist"
    dist.mkdir()
    (dist / filename).write_bytes(wheel)
    return version, filename, wheel_digest


def calendar_parts(version: str) -> tuple[int, int, int, int]:
    require(re.fullmatch(r"(?:[0-9]{2}|[0-9]{4})\.[0-9]+\.[0-9]+\.[0-9]+", version) is not None, "bad PyPI version")
    year, month, day, number = map(int, version.split("."))
    return (year + 2000 if year < 100 else year, month, day, number)


def needs_upload(name: str, version: str, filename: str, wheel_digest: str) -> bool | None:
    """Require an increasing release or recognize an identical prior upload."""
    try:
        with urlopen(f"https://pypi.org/pypi/{name}/json", timeout=30) as response:
            releases = object_data(object_data(json.load(response)).get("releases"))
    except HTTPError as exc:
        if exc.code == 404:
            return True
        raise
    expected = calendar_parts(version)
    if any(calendar_parts(published) > expected for published in releases):
        return None
    if version not in releases:
        return True
    files = object_list(releases[version])
    require(
        len(files) == 1
        and files[0].get("filename") == filename
        and object_data(files[0].get("digests")).get("sha256") == wheel_digest,
        "version already exists with a different wheel",
    )
    return False


def set_publish(enabled: bool) -> None:
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        print(f"publish={str(enabled).lower()}", file=output)


def check_tag(candidate: Candidate, version: str) -> None:
    refs = object_list(json.loads(github(f"repos/{candidate.repository}/git/matching-refs/tags/v{version}")))
    for ref in refs:
        if ref.get("ref") == f"refs/tags/v{version}":
            require(object_data(ref.get("object")).get("sha") == candidate.sha, "release tag conflict")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    auto = os.environ["GITHUB_EVENT_NAME"] == "workflow_run"
    candidate = automatic_candidate(args.name, os.environ) if auto else approved_candidate(args.name, os.environ)
    if auto and (not current_main(candidate) or not is_eligible_merge(candidate)):
        print("Automatic publication skipped: no eligible current main merge.")
        set_publish(False)
        return
    check_current_main(candidate)
    check_run(candidate)
    artifact_id, digest, stamped = select_artifact(candidate, auto=auto)
    candidate = replace(candidate, artifact_id=artifact_id)
    payload = github(f"repos/{candidate.repository}/actions/artifacts/{candidate.artifact_id}/zip")
    version, filename, wheel_digest = stage_wheel(Path.cwd(), candidate, payload, digest, stamped=stamped)
    if args.preflight or auto:
        subprocess.run(  # noqa: S603 - current interpreter and repository policy script
            [sys.executable, "-I", "ci/policy.py", candidate.name, "--release"],
            check=True,
            env={**os.environ, "EXPECTED_SHA256": wheel_digest},
        )
    check_tag(candidate, version)
    upload = needs_upload(candidate.name, version, filename, wheel_digest)
    if upload is None or (not upload and not args.preflight):
        print("Automatic publication skipped: PyPI already has this release or a newer one.")
        set_publish(False)
        return
    check_run(candidate)
    if auto and not is_eligible_merge(candidate):
        set_publish(False)
        return
    check_current_main(candidate)
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as summary:
        print(
            f"Validated {candidate.repository} at `{candidate.sha}`\n\n"
            f"- CI run {candidate.run_id}, attempt {candidate.run_attempt}\n"
            f"- Artifact {candidate.artifact_id}\n"
            f"- Wheel SHA-256 `{wheel_digest}`",
            file=summary,
        )
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        print(f"version={version}", file=output)
        print(f"digest={wheel_digest}", file=output)
    set_publish(upload)


if __name__ == "__main__":
    main()
