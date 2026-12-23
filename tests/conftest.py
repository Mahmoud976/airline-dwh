"""Build the warehouse once from the committed two-day sample."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

os.environ.setdefault("AIRLINE_DWH_REPORTS", tempfile.mkdtemp(prefix="airline-dwh-reports-"))

from airline_dwh import load, pipeline  # noqa: E402


@pytest.fixture(scope="session")
def sample_db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    db_path = tmp_path_factory.mktemp("warehouse") / "sample.duckdb"
    report = pipeline.run(source="sample", db_path=db_path)
    assert not report["critical_failures"], report["critical_failures"]
    return db_path


@pytest.fixture(scope="session")
def con(sample_db: Path):
    connection = load.connect(sample_db, read_only=True)
    yield connection
    connection.close()
