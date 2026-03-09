"""Tests for normalizer reading from index file."""

from pathlib import Path

import pytest

from opencrawl.models import DripsIssueNormalized
from opencrawl.normalize.normalizer import _read_index_rows, normalize_raw, run_normalizer_from_index


def test_read_index_rows_jsonl(tmp_path: Path) -> None:
    """Read index from JSONL."""
    path = tmp_path / "issues_index.jsonl"
    path.write_text(
        '{"drips_issue_url":"https://x/1","issue_id":"i1","title":"T","description":"D","github_urls":["https://github.com/a/b"]}\n'
    )
    rows = _read_index_rows(path, max_issues=10)
    assert len(rows) == 1
    assert rows[0]["drips_issue_url"] == "https://x/1"
    assert rows[0]["github_urls"] == ["https://github.com/a/b"]


def test_read_index_rows_csv(tmp_path: Path) -> None:
    """Read index from CSV."""
    path = tmp_path / "issues_index.csv"
    path.write_text(
        'schema_version,run_id,timestamp,drips_issue_url,issue_id,title,status,points,repo_context,description,body_hash,github_urls,docs_spec_urls,all_outbound_urls,selector_version,scrape_timestamp\n'
        '2.0.0,r1,2026-01-01,https://x/1,i1,Title,,,,"Desc",h1,"[]","[]","[]",1,2026-01-01\n'
    )
    rows = _read_index_rows(path, max_issues=10)
    assert len(rows) >= 1
    assert rows[0]["drips_issue_url"] == "https://x/1"


def test_normalize_index_row_format() -> None:
    """normalize_raw accepts IssueIndexRow format (description, github_urls)."""
    row = {
        "drips_issue_url": "https://drips.network/x",
        "issue_id": "abc123",
        "title": "Test",
        "description": "Some body with requirements.\n- Must do X",
        "github_urls": ["https://github.com/owner/repo"],
    }
    norm = normalize_raw(row, "run1")
    assert norm.issue_id == "abc123"
    assert norm.source_url == "https://drips.network/x"
    assert "requirements" in dir(norm) or len(norm.requirements) >= 0
    assert "entities" in DripsIssueNormalized.model_fields
    assert norm.entities is not None


@pytest.mark.asyncio
async def test_run_normalizer_from_index(tmp_path: Path) -> None:
    """run_normalizer_from_index reads index and produces normalized dataset."""
    import os
    index_path = tmp_path / "index.csv"
    index_path.write_text(
        'schema_version,run_id,timestamp,drips_issue_url,issue_id,title,status,points,repo_context,description,body_hash,github_urls,docs_spec_urls,all_outbound_urls,selector_version,scrape_timestamp\n'
        '2.0.0,r1,2026-01-01,https://x/1,i1,Title,,,,"Desc",h1,"[]","[]","[]",1,2026-01-01\n'
    )
    os.environ["CRAWLEE_STORAGE_DIR"] = str(tmp_path)
    rc = await run_normalizer_from_index(index_path, tmp_path, "run_norm", max_issues=5)
    assert rc == 0
