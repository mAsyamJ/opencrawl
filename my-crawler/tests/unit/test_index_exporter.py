"""Tests for Issue Index exporter."""

import json
from pathlib import Path

import pytest

from opencrawl.index.exporter import _row_to_csv_dict, run_issue_index_exporter


@pytest.mark.asyncio
async def test_issue_index_exporter_writes_files(tmp_path: Path) -> None:
    """Exporter writes CSV, JSONL, XML."""
    rows = [
        {
            "schema_version": "2.0.0",
            "run_id": "test",
            "timestamp": "2026-01-01T00:00:00Z",
            "drips_issue_url": "https://drips.network/wave/stellar/issues/abc",
            "issue_id": "abc123",
            "title": "Test Issue",
            "status": None,
            "points": None,
            "repo_context": None,
            "description": "Body text",
            "body_hash": "hash1",
            "github_urls": ["https://github.com/owner/repo"],
            "docs_spec_urls": [],
            "all_outbound_urls": ["https://github.com/owner/repo"],
            "scrape_meta": {"selector_version": "1", "scrape_timestamp": "2026-01-01", "content_hash": "hash1"},
        },
    ]
    rc = await run_issue_index_exporter(tmp_path, "test", rows)
    assert rc == 0
    assert (tmp_path / "issues_index.csv").exists()
    assert (tmp_path / "issues_index.jsonl").exists()
    assert (tmp_path / "issues_index.xml").exists()


@pytest.mark.asyncio
async def test_issue_index_exporter_empty_rows(tmp_path: Path) -> None:
    """Exporter handles empty rows."""
    rc = await run_issue_index_exporter(tmp_path, "test", [])
    assert rc == 0
    assert not (tmp_path / "issues_index.csv").exists()


def test_row_to_csv_dict() -> None:
    """CSV row has expected columns."""
    row = {
        "drips_issue_url": "https://drips.network/x",
        "issue_id": "id1",
        "title": "T",
        "github_urls": ["https://github.com/a/b"],
        "scrape_meta": {"selector_version": "1", "scrape_timestamp": "ts"},
    }
    d = _row_to_csv_dict(row)
    assert d["drips_issue_url"] == "https://drips.network/x"
    assert d["issue_id"] == "id1"
    assert json.loads(d["github_urls"]) == ["https://github.com/a/b"]
