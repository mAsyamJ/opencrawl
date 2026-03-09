"""Tests for GitHub client backoff on 429/403."""

import json
from pathlib import Path

import pytest

from opencrawl.github.client import CIRCUIT_BREAKER_THRESHOLD, GitHubClient


@pytest.mark.asyncio
async def test_circuit_breaker_blocks_requests(tmp_path: Path) -> None:
    """When circuit is open, get returns None immediately."""
    client = GitHubClient(cache_dir=tmp_path)
    client._circuit_open = True
    result = await client.get("https://api.github.com/search/issues")
    assert result is None


@pytest.mark.asyncio
async def test_cache_hit_returns_without_api_call(tmp_path: Path) -> None:
    """Cached response returns without hitting API."""
    client = GitHubClient(cache_dir=tmp_path)
    cache_key = client._cache_key("https://api.github.com/test", {"q": "x"})
    cache_file = tmp_path / "github_cache" / f"{cache_key}.json"
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps({"cached": True}))

    result = await client.get("https://api.github.com/test", params={"q": "x"})
    assert result == {"cached": True}


def test_circuit_breaker_threshold_constant() -> None:
    """Circuit breaker threshold is set for production safety."""
    assert CIRCUIT_BREAKER_THRESHOLD >= 3
