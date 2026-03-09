"""IssueIndexExporter (A2): write canonical issues_index.csv, .jsonl, .xml."""

import csv
import json
import logging
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.dom import minidom

logger = logging.getLogger(__name__)

ISSUE_INDEX_CSV_HEADERS = [
    "schema_version",
    "run_id",
    "timestamp",
    "drips_issue_url",
    "issue_id",
    "title",
    "status",
    "points",
    "repo_context",
    "description",
    "body_hash",
    "github_urls",
    "docs_spec_urls",
    "all_outbound_urls",
    "selector_version",
    "scrape_timestamp",
]


def _load_from_jsonl(jsonl_path: Path) -> dict[str, dict]:
    """Load rows from JSONL file."""
    out: dict[str, dict] = {}
    if not jsonl_path.exists():
        return out
    with open(jsonl_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
                url = row.get("drips_issue_url") or ""
                if url:
                    out[url] = row
            except json.JSONDecodeError:
                continue
    return out


def _load_from_csv(csv_path: Path) -> dict[str, dict]:
    """Load rows from CSV file."""
    out: dict[str, dict] = {}
    if not csv_path.exists():
        return out
    with open(csv_path, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for r in reader:
            url = r.get("drips_issue_url") or ""
            if not url:
                continue
            try:
                github_urls = json.loads(r.get("github_urls") or "[]")
                docs_spec_urls = json.loads(r.get("docs_spec_urls") or "[]")
                all_outbound_urls = json.loads(r.get("all_outbound_urls") or "[]")
            except json.JSONDecodeError:
                github_urls = docs_spec_urls = all_outbound_urls = []
            out[url] = {
                "schema_version": r.get("schema_version", "2.0.0"),
                "run_id": r.get("run_id", ""),
                "timestamp": r.get("timestamp", ""),
                "drips_issue_url": url,
                "issue_id": r.get("issue_id", ""),
                "title": r.get("title", ""),
                "status": r.get("status") or None,
                "points": r.get("points") or None,
                "repo_context": r.get("repo_context") or None,
                "description": r.get("description", ""),
                "body_hash": r.get("body_hash", ""),
                "github_urls": github_urls,
                "docs_spec_urls": docs_spec_urls,
                "all_outbound_urls": all_outbound_urls,
                "scrape_meta": {
                    "selector_version": r.get("selector_version", ""),
                    "scrape_timestamp": r.get("scrape_timestamp", ""),
                    "content_hash": r.get("body_hash", ""),
                },
            }
    return out


def _load_existing_rows(index_dir: Path) -> dict[str, dict]:
    """Load existing issues from index files (CSV + JSONL union), keyed by drips_issue_url."""
    csv_path = index_dir / "issues_index.csv"
    jsonl_path = index_dir / "issues_index.jsonl"
    csv_rows = _load_from_csv(csv_path)
    jsonl_rows = _load_from_jsonl(jsonl_path)
    merged = {**csv_rows, **jsonl_rows}
    return merged


def load_existing_issue_urls(index_dir: Path) -> set[str]:
    """Return set of drips_issue_url already in index (for skip-already-scraped)."""
    return set(_load_existing_rows(index_dir).keys())


def _row_to_csv_dict(row: dict) -> dict:
    """Convert IssueIndexRow dict to flat CSV row."""
    sm = row.get("scrape_meta") or {}
    return {
        "schema_version": row.get("schema_version", "2.0.0"),
        "run_id": row.get("run_id", ""),
        "timestamp": row.get("timestamp", ""),
        "drips_issue_url": row.get("drips_issue_url", ""),
        "issue_id": row.get("issue_id", ""),
        "title": row.get("title", ""),
        "status": row.get("status") or "",
        "points": row.get("points") or "",
        "repo_context": row.get("repo_context") or "",
        "description": row.get("description", ""),
        "body_hash": row.get("body_hash", ""),
        "github_urls": json.dumps(row.get("github_urls") or []),
        "docs_spec_urls": json.dumps(row.get("docs_spec_urls") or []),
        "all_outbound_urls": json.dumps(row.get("all_outbound_urls") or []),
        "selector_version": sm.get("selector_version", ""),
        "scrape_timestamp": sm.get("scrape_timestamp", ""),
    }


async def run_issue_index_exporter(
    index_dir: Path,
    run_id: str,
    rows: list[dict],
    merge_existing: bool = True,
) -> int:
    """Write Issue Index files (CSV, JSONL, XML) from index rows.

    Args:
        index_dir: Directory to write issues_index.*
        run_id: Run identifier
        rows: List of IssueIndexRow as dicts (from index crawler output)
        merge_existing: If True, merge new rows with existing (dedupe by drips_issue_url)

    Returns:
        0 on success, 1 on failure
    """
    if not rows:
        logger.warning("issue_index_exporter no rows run_id=%s", run_id)
        return 0

    index_dir.mkdir(parents=True, exist_ok=True)
    csv_path = index_dir / "issues_index.csv"

    # Merge with existing when enabled (new rows overwrite same drips_issue_url)
    if merge_existing:
        existing = _load_existing_rows(index_dir)
        for row in rows:
            url = row.get("drips_issue_url") or ""
            if url:
                existing[url] = row
        rows = list(existing.values())
        logger.info("issue_index_exporter merged run_id=%s total_rows=%d", run_id, len(rows))
    jsonl_path = index_dir / "issues_index.jsonl"
    xml_path = index_dir / "issues_index.xml"

    # CSV
    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=ISSUE_INDEX_CSV_HEADERS, extrasaction="ignore")
        w.writeheader()
        for row in rows:
            w.writerow(_row_to_csv_dict(row))

    # JSONL
    with open(jsonl_path, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    # XML
    root = ET.Element(
        "issues_index",
        attrib={
            "run_id": run_id,
            "schema_version": rows[0].get("schema_version", "2.0.0"),
            "count": str(len(rows)),
        },
    )
    for row in rows:
        issue_el = ET.SubElement(root, "issue")
        for key in ["drips_issue_url", "issue_id", "title", "status", "points", "repo_context", "body_hash"]:
            child = ET.SubElement(issue_el, key.replace(" ", "_"))
            val = row.get(key)
            child.text = str(val) if val is not None else ""
        desc_el = ET.SubElement(issue_el, "description")
        desc_el.text = row.get("description", "") or ""
        for arr_key in ["github_urls", "docs_spec_urls", "all_outbound_urls"]:
            arr_el = ET.SubElement(issue_el, arr_key)
            for u in row.get(arr_key) or []:
                url_el = ET.SubElement(arr_el, "url")
                url_el.text = u
        sm = row.get("scrape_meta") or {}
        ET.SubElement(
            issue_el,
            "scrape_meta",
            attrib={
                "selector_version": sm.get("selector_version", ""),
                "scrape_timestamp": sm.get("scrape_timestamp", ""),
                "content_hash": sm.get("content_hash", ""),
            },
        )
    rough = ET.tostring(root, encoding="unicode", default_namespace="")
    dom = minidom.parseString(rough)
    with open(xml_path, "w", encoding="utf-8") as f:
        f.write(dom.toprettyxml(indent="  "))

    logger.info(
        "issue_index_exporter_complete run_id=%s csv=%s jsonl=%s xml=%s rows=%d",
        run_id, csv_path, jsonl_path, xml_path, len(rows),
    )
    return 0
