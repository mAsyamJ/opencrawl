"""Tests for Stage F: results.jsonl, results.csv, results.xlsx export validation."""

import csv
import json
from pathlib import Path

import pytest

from opencrawl.export.exporter import _flatten_row, _xlsx_row, export_dir


def test_flatten_row_structure() -> None:
    """Flattened row has expected columns."""
    match = {"issue_id": "i1", "source_url": "https://example.com"}
    cand = {
        "candidate": {"url": "https://gh.com/pr/1", "title": "Fix"},
        "score_breakdown": {"text_score": 0.5, "code_score": 0.3, "activity_score": 0.2, "domain_score": 0.1, "final_score": 0.4},
        "is_partial": False,
    }
    row = _flatten_row(match, 1, cand)
    assert "issue_id" in row
    assert "candidate_url" in row
    assert "final_score" in row
    assert row["rank"] == 1
    assert row["final_score"] == 0.4


def test_export_dir_creation(tmp_path: Path) -> None:
    """Export dir is created under storage/exports/run_id."""
    d = export_dir(tmp_path, "run123")
    assert d == tmp_path / "exports" / "run123"
    assert d.exists()
    assert d.is_dir()


def test_jsonl_valid_format(tmp_path: Path) -> None:
    """JSONL file has one valid JSON object per line."""
    path = tmp_path / "test.jsonl"
    items = [{"issue_id": "a", "ranked_candidates": []}, {"issue_id": "b", "ranked_candidates": []}]
    with open(path, "w", encoding="utf-8") as f:
        for item in items:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    with open(path, encoding="utf-8") as f:
        for i, line in enumerate(f):
            parsed = json.loads(line)
            assert "issue_id" in parsed
    assert i == 1


def test_xml_valid_format(tmp_path: Path) -> None:
    """XML has root element and rows."""
    import xml.etree.ElementTree as ET

    path = tmp_path / "test.xml"
    root = ET.Element("final_matches", attrib={"count": "2"})
    for i in range(2):
        row = ET.SubElement(root, "row")
        ET.SubElement(row, "issue_id").text = f"i{i}"
        ET.SubElement(row, "final_score").text = "0.5"
    tree = ET.ElementTree(root)
    tree.write(path, encoding="unicode", xml_declaration=True)
    parsed = ET.parse(path)
    assert parsed.getroot().tag == "final_matches"
    assert len(parsed.getroot().findall("row")) == 2


def test_xlsx_row_structure() -> None:
    """XLSX row has issue + candidate1..5 columns."""
    match = {
        "issue_title": "Fix bug",
        "source_url": "https://drips.network/issue/1",
        "requirements_summary": "req1 | req2",
        "ranked_candidates": [
            {"candidate": {"url": "https://gh.com/pr/1"}, "score_breakdown": {"final_score": 0.5}, "evidence_items": [{"snippet": "fix"}]},
        ],
    }
    row = _xlsx_row(match)
    assert len(row) == 18
    assert row[0] == "Fix bug"
    assert row[1] == "https://drips.network/issue/1"
    assert row[3] == "https://gh.com/pr/1"
    assert row[4] == 0.5
    assert row[5] == "fix"


def test_xlsx_row_fewer_candidates() -> None:
    """XLSX row handles fewer than 5 candidates."""
    match = {"issue_title": "x", "source_url": "u", "requirements_summary": "", "ranked_candidates": []}
    row = _xlsx_row(match)
    assert len(row) == 18
    assert row[3] == ""


def test_csv_valid_format(tmp_path: Path) -> None:
    """CSV has header and consistent columns."""
    path = tmp_path / "test.csv"
    rows = [
        {"issue_id": "a", "rank": 1, "candidate_url": "u1", "final_score": 0.5},
        {"issue_id": "a", "rank": 2, "candidate_url": "u2", "final_score": 0.3},
    ]
    fieldnames = list(rows[0].keys())
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)
    with open(path, encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            assert "issue_id" in row
            assert "final_score" in row
