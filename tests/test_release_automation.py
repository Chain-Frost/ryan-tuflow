"""Exercise calendar stamping and automatic publication gates."""

import hashlib
import json
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest

from ci import release_candidate
from ci.auto_release import stamp
from ci.release_candidate import Candidate

_CANDIDATE = Candidate("ryan-tuflow", "a" * 40, 123, 2)


def test_stamp_uses_calendar_date_and_only_rewrites_project_version(tmp_path: Path) -> None:
    project = tmp_path / "pyproject.toml"
    original = (
        b'[project]\r\nname = "ryan-tuflow"\r\nversion = "26.1.1.1" # comment\r\n[tool.test]\r\nversion = "1"\r\n'
    )
    project.write_bytes(original)
    version = "26.12.30.47"
    stamp(project, version)
    assert project.read_bytes() == original.replace(b"26.1.1.1", version.encode())


@pytest.mark.parametrize(
    ("labels", "message", "expected"),
    [
        ([], "Merge normal update", True),
        ([{"name": "Skip-Release"}], "Merge normal update", False),
        ([], "Merge maintenance update [SKIP RELEASE]", False),
        ([], "Merge maintenance update [skip-release]", False),
    ],
)
def test_merged_pr_release_opt_out(
    monkeypatch: pytest.MonkeyPatch, labels: list[dict[str, str]], message: str, expected: bool
) -> None:
    repo = f"repos/{_CANDIDATE.repository}"
    commit = f"{repo}/commits/{_CANDIDATE.sha}"
    pr = {
        "number": 1,
        "merged_at": "2026-12-29T00:00:00Z",
        "merge_commit_sha": _CANDIDATE.sha,
        "base": {"ref": "main", "repo": {"full_name": _CANDIDATE.repository}},
    }
    api = {
        f"{commit}/pulls?per_page=100": [pr],
        f"{repo}/pulls/1": {**pr, "merged": True, "labels": labels},
        commit: {"sha": _CANDIDATE.sha, "commit": {"message": message}},
    }

    def github(endpoint: str) -> bytes:
        return json.dumps(api[endpoint]).encode()

    monkeypatch.setattr(release_candidate, "github", github)
    assert release_candidate.is_eligible_merge(_CANDIDATE) is expected


def test_automatic_artifact_uses_run_id_even_on_rerun(monkeypatch: pytest.MonkeyPatch) -> None:
    endpoint = _CANDIDATE.run_endpoint
    artifact = f"{_CANDIDATE.name}-{_CANDIDATE.sha}-{_CANDIDATE.run_id}"
    api = {
        f"{endpoint}/attempts/2/jobs?per_page=100": {
            "total_count": 1,
            "jobs": [{"name": "Hosted tests", "status": "completed", "conclusion": "success"}],
        },
        f"{endpoint}/artifacts?name={artifact}": {
            "total_count": 1,
            "artifacts": [{"name": artifact, "id": 443, "digest": "sha256:" + "b" * 64, "expired": False}],
        },
    }

    def github(name: str) -> bytes:
        return json.dumps(api[name]).encode()

    monkeypatch.setattr(release_candidate, "github", github)
    assert release_candidate.select_artifact(_CANDIDATE, auto=True) == (443, "b" * 64, True)


def test_stage_rejects_wrong_artifact_digest(tmp_path: Path) -> None:
    project = tmp_path / "pyproject.toml"
    project.write_text('[project]\nversion = "26.12.29.47"\n', encoding="utf-8")
    filename = "ryan_tuflow-26.12.29.47-py3-none-any.whl"
    payload = BytesIO()
    with ZipFile(payload, "w") as archive:
        archive.writestr(filename, b"wheel bytes")
    zip_bytes = payload.getvalue()
    with pytest.raises(ValueError, match="ZIP digest mismatch"):
        release_candidate.stage_wheel(tmp_path, _CANDIDATE, zip_bytes, "0" * 64)
    wheel_digest = hashlib.sha256(b"wheel bytes").hexdigest()
    assert release_candidate.stage_wheel(tmp_path, _CANDIDATE, zip_bytes, hashlib.sha256(zip_bytes).hexdigest()) == (
        "26.12.29.47",
        filename,
        wheel_digest,
    )


def test_automatic_rerun_requires_identical_published_wheel(monkeypatch: pytest.MonkeyPatch) -> None:
    filename = "ryan_tuflow-26.12.29.47-py3-none-any.whl"
    registry = {"releases": {"26.12.29.47": [{"filename": filename, "digests": {"sha256": "validated"}}]}}

    def urlopen(*_args: object, **_kwargs: object) -> BytesIO:
        return BytesIO(json.dumps(registry).encode())

    monkeypatch.setattr(release_candidate, "urlopen", urlopen)
    assert not release_candidate.needs_upload("ryan-tuflow", "26.12.29.47", filename, "validated")
    with pytest.raises(ValueError, match="different wheel"):
        release_candidate.needs_upload("ryan-tuflow", "26.12.29.47", filename, "other")


@pytest.mark.parametrize("version", ["26.12.30.72", "26.2.30.1", "26.12.30.0", "26.1.1.1", "26.12.30.72.post1"])
def test_restore_ci_calendar_wheel(tmp_path: Path, version: str) -> None:
    project = tmp_path / "pyproject.toml"
    project.write_text('[project]\nversion = "26.1.1.1"\n', encoding="utf-8")
    (tmp_path / "ci").mkdir()
    (tmp_path / "ci/auto_release.py").write_bytes(Path("ci/auto_release.py").read_bytes())
    filename = f"{_CANDIDATE.name.replace('-', '_')}-{version}-py3-none-any.whl"
    payload = BytesIO()
    with ZipFile(payload, "w") as archive:
        archive.writestr(filename, b"verified")
    data = payload.getvalue()
    digest = hashlib.sha256(data).hexdigest()
    if version == "26.12.30.72":
        assert release_candidate.stage_wheel(tmp_path, _CANDIDATE, data, digest, stamped=True)[0] == version
        assert version in project.read_text(encoding="utf-8")
    else:
        with pytest.raises(ValueError, match=r"invalid CI calendar wheel|day is out of range|must advance source"):
            release_candidate.stage_wheel(tmp_path, _CANDIDATE, data, digest, stamped=True)
        assert not (tmp_path / "dist").exists()


def test_release_tag_must_match_commit(monkeypatch: pytest.MonkeyPatch) -> None:
    tags = [{"ref": "refs/tags/v26.12.30.11", "object": {"sha": "b" * 40}}]

    def github(_endpoint: str) -> bytes:
        return json.dumps(tags).encode()

    monkeypatch.setattr(release_candidate, "github", github)
    release_candidate.check_tag(_CANDIDATE, "26.12.30.1")
    with pytest.raises(ValueError, match="tag conflict"):
        release_candidate.check_tag(_CANDIDATE, "26.12.30.11")
