"""Resolve the sparse test-data checkout supplied only to runtime CI."""

import os
from collections.abc import Callable
from pathlib import Path

import pytest


@pytest.fixture
def project_test_data() -> Callable[[str], Path]:
    root = Path(__file__).resolve().parents[1] / ".fixtures"
    if not root.exists() and not os.environ.get("GITHUB_ACTIONS"):
        pytest.skip("Requires the pinned tutorial checkout in .fixtures")

    def resolve(relative: str) -> Path:
        path = root / relative
        if not path.is_file():
            raise FileNotFoundError(path)
        return path

    return resolve
