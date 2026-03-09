"""Tests for Stage B: requirement extraction and normalization."""

import pytest

from opencrawl.normalize.normalizer import normalize_raw


def test_extract_requirements(drips_raw_fixture: dict) -> None:
    """Requirement regex extracts must/should/need items."""
    norm = normalize_raw(drips_raw_fixture, "test_run")
    assert len(norm.requirements) >= 1
    assert any("multi-sig" in r or "SDK" in r or "validate" in r for r in norm.requirements)


def test_extract_acceptance_criteria(drips_raw_fixture: dict) -> None:
    """Acceptance criteria extracts checkbox and given/when/then items."""
    norm = normalize_raw(drips_raw_fixture, "test_run")
    assert len(norm.acceptance_criteria) >= 1
    assert any("test" in r.lower() or "documentation" in r.lower() for r in norm.acceptance_criteria)


def test_extract_categories(drips_raw_fixture: dict) -> None:
    """Technical categories inferred from keywords."""
    norm = normalize_raw(drips_raw_fixture, "test_run")
    assert "wallet" in norm.technical_categories or "SDK" in norm.technical_categories


def test_github_urls_preserved(drips_raw_fixture: dict) -> None:
    """GitHub context URLs passed through to normalized output."""
    norm = normalize_raw(drips_raw_fixture, "test_run")
    assert len(norm.github_context_urls) >= 1
    assert "github.com" in norm.github_context_urls[0]


def test_problem_statement_extracted(drips_raw_fixture: dict) -> None:
    """Problem statement from first paragraphs."""
    norm = normalize_raw(drips_raw_fixture, "test_run")
    assert "Soroban" in norm.problem_statement or "wallet" in norm.problem_statement.lower()
