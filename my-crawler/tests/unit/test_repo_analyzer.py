"""Tests for Stage D: repo analyzer - parsing and evidence gathering."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from opencrawl.analyze.repo_analyzer import (
    _analyze_candidate,
    _keywords_from_text,
    _parse_pr_number,
    _parse_repo,
)


def test_parse_repo_valid_github_url() -> None:
    """Parse owner/repo from standard GitHub URL."""
    assert _parse_repo("https://github.com/foo/bar") == ("foo", "bar")
    assert _parse_repo("https://github.com/stellar/js-stellar-sdk") == ("stellar", "js-stellar-sdk")


def test_parse_repo_pr_url() -> None:
    """Parse owner/repo from PR URL."""
    assert _parse_repo("https://github.com/foo/bar/pull/42") == ("foo", "bar")


def test_parse_repo_invalid() -> None:
    """Non-GitHub URLs return None."""
    assert _parse_repo("https://drips.network/issue/123") is None
    assert _parse_repo("https://example.com") is None
    assert _parse_repo("") is None


def test_parse_repo_single_segment() -> None:
    """URL with only one path segment returns None."""
    assert _parse_repo("https://github.com/foo") is None


def test_parse_pr_number_valid() -> None:
    """Extract PR number from URL."""
    assert _parse_pr_number("https://github.com/foo/bar/pull/123") == 123
    assert _parse_pr_number("https://github.com/a/b/pull/1") == 1


def test_parse_pr_number_invalid() -> None:
    """URLs without /pull/N return None."""
    assert _parse_pr_number("https://github.com/foo/bar") is None
    assert _parse_pr_number("https://github.com/foo/bar/issues/42") is None


def test_keywords_from_text_extracts_domain_terms() -> None:
    """Domain keywords extracted, stop words filtered."""
    kw = _keywords_from_text("wallet signing soroban support")
    assert "wallet" in kw
    assert "signing" in kw
    assert "soroban" in kw
    assert "support" in kw
    assert "the" not in kw
    assert "and" not in kw


def test_keywords_from_text_min_length() -> None:
    """Short words (less than 3 chars) are excluded."""
    kw = _keywords_from_text("ab cd ef wallet")
    assert "wallet" in kw
    assert "ab" not in kw
    assert "cd" not in kw


def test_keywords_from_text_max_n() -> None:
    """Respects max_n limit."""
    text = " ".join(f"word{i}" for i in range(20))
    kw = _keywords_from_text(text, max_n=5)
    assert len(kw) <= 5


def test_keywords_from_text_empty() -> None:
    """Empty text returns empty set."""
    assert _keywords_from_text("") == set()


def test_keywords_from_text_stop_words() -> None:
    """Stop words are filtered."""
    kw = _keywords_from_text("fix the update and error issue")
    assert "fix" not in kw
    assert "update" not in kw
    assert "error" not in kw
    assert "issue" not in kw


@pytest.mark.asyncio
async def test_analyze_candidate_invalid_url() -> None:
    """Non-GitHub candidate URL produces minimal RepoEvidence."""
    client = MagicMock(spec_set=["get"])
    client.get = AsyncMock(return_value=None)

    ev = await _analyze_candidate(client, {"url": "https://example.com/foo"}, set(), "run1")

    assert ev.candidate_url == "https://example.com/foo"
    assert ev.repo == ""
    assert ev.file_overlap == []
    assert ev.commit_message_hits == []
    client.get.assert_not_called()


@pytest.mark.asyncio
async def test_analyze_candidate_with_pr_files() -> None:
    """PR with file list produces file_overlap and diff_stats."""
    client = MagicMock(spec_set=["get"])
    # Order: pr_data, files_data, [contents for .py files if AST enabled], pr_commits, readme
    client.get = AsyncMock(side_effect=[
        {"changed_files": 2, "additions": 10, "deletions": 3},
        [{"filename": "src/wallet/sign.py"}, {"filename": "tests/test_wallet.py"}],
        None,  # contents src/wallet/sign.py (skip AST or 404)
        None,  # contents tests/test_wallet.py
        [],  # PR commits (preferred when PR exists)
        None,  # readme
    ])

    candidate = {"url": "https://github.com/foo/bar/pull/42"}
    keywords = {"wallet", "sign"}

    ev = await _analyze_candidate(client, candidate, keywords, "run1")

    assert ev.repo == "foo/bar"
    assert ev.pr_number == 42
    assert ev.diff_stats.files_changed == 2
    assert ev.diff_stats.additions == 10
    assert ev.diff_stats.deletions == 3
    assert len(ev.file_overlap) == 2
    paths = {f.path for f in ev.file_overlap}
    assert "src/wallet/sign.py" in paths
    assert "tests/test_wallet.py" in paths
    assert len(ev.test_refs) >= 1
