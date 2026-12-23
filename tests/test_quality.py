"""The quality gate must pass on the committed sample."""
from __future__ import annotations

from airline_dwh import quality


def test_all_checks_pass_on_the_sample(con):
    results = quality.run_checks(con, quality.checks_for("sample"))
    assert [r.name for r in results if not r.passed] == []


def test_checks_are_not_empty(con):
    results = quality.run_checks(con, quality.checks_for("sample"))
    assert len(results) >= 15
