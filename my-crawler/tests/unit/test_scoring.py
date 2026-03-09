"""Tests for Stage E: scoring stability and ranking."""

import pytest

from opencrawl.score.scoring import _text_score, _code_score, _activity_score, _domain_score


def test_text_score_deterministic() -> None:
    """Same inputs produce same text score."""
    a = _text_score("wallet signing soroban", "Add Soroban signing support")
    b = _text_score("wallet signing soroban", "Add Soroban signing support")
    assert a == b


def test_text_score_empty_returns_zero() -> None:
    """Empty text returns 0."""
    assert _text_score("", "something") == 0.0
    assert _text_score("something", "") == 0.0


def test_code_score_empty_evidence() -> None:
    """Empty evidence returns 0."""
    assert _code_score({}) == 0.0


def test_code_score_with_overlap() -> None:
    """File overlap contributes to code score."""
    ev = {"file_overlap": [{"path": "src/wallet/sign.py", "score": 0.8, "matched_keywords": ["wallet", "sign"]}]}
    assert _code_score(ev) > 0


def test_activity_score_merged_bonus() -> None:
    """Merged PR gets activity bonus."""
    cand = {"merged": True, "closed_at": "2024-01-01T00:00:00Z"}
    ev = {}
    s = _activity_score(cand, ev)
    assert s >= 0.5


def test_domain_score_category_match() -> None:
    """Category alignment increases domain score."""
    cand = {"title": "wallet SDK integration", "body": "soroban support"}
    s = _domain_score(["wallet", "SDK"], cand)
    assert s > 0.5


def test_domain_score_empty_categories() -> None:
    """No categories returns baseline."""
    cand = {"title": "foo", "body": ""}
    s = _domain_score([], cand)
    assert s == 0.5
