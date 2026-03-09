"""Stage F: ResultExporter - produce results.jsonl, results.csv, results.xlsx, results.xml."""

import csv
import json
import logging
import os
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.dom import minidom

from crawlee.storages import Dataset
from openpyxl import Workbook
from openpyxl.utils import get_column_letter

from opencrawl.storage import STAGE_E_DATASET, dataset_name, export_dir, generate_run_id

logger = logging.getLogger(__name__)

EXPORT_HEADERS = [
    "issue_id", "source_url", "rank", "candidate_url", "candidate_title", "candidate_type",
    "text_score", "code_score", "activity_score", "domain_score", "final_score", "is_partial",
    "solution_snippet", "external_snippet", "evidence_types",
]

XLSX_HEADERS = [
    "issue_title", "issue_url", "requirements_summary",
    "candidate1_url", "candidate1_score", "candidate1_evidence_snippet",
    "candidate2_url", "candidate2_score", "candidate2_evidence_snippet",
    "candidate3_url", "candidate3_score", "candidate3_evidence_snippet",
    "candidate4_url", "candidate4_score", "candidate4_evidence_snippet",
    "candidate5_url", "candidate5_score", "candidate5_evidence_snippet",
]


def _flatten_row(match: dict, rank: int, cand: dict) -> dict:
    """Flatten one ranked candidate for CSV row."""
    sb = cand.get("score_breakdown", {})
    c = cand.get("candidate", {})
    solution_snippets = c.get("solution_snippets") or []
    external_snippets = c.get("external_snippets") or []
    ev_items = cand.get("evidence_items") or []
    evidence_types = ",".join(e.get("evidence_type", "") for e in ev_items if e.get("evidence_type")) or ""
    return {
        "issue_id": match.get("issue_id", ""),
        "source_url": match.get("source_url", ""),
        "rank": rank,
        "candidate_url": c.get("url", ""),
        "candidate_title": (c.get("title") or "")[:100],
        "candidate_type": c.get("type", "pr"),
        "text_score": sb.get("text_score", 0),
        "code_score": sb.get("code_score", 0),
        "activity_score": sb.get("activity_score", 0),
        "domain_score": sb.get("domain_score", 0),
        "final_score": sb.get("final_score", 0),
        "is_partial": cand.get("is_partial", False),
        "solution_snippet": (solution_snippets[0][:500] if solution_snippets else "") or "",
        "external_snippet": (
            external_snippets[0].get("snippet", "")[:500]
            if external_snippets
            and isinstance(external_snippets[0], dict)
            else (getattr(external_snippets[0], "snippet", "")[:500] if external_snippets else "")
        ),
        "evidence_types": evidence_types,
    }


def _evidence_snippet(cand: dict, max_len: int = 300) -> str:
    """Extract key evidence snippet from ranked candidate."""
    ev_items = cand.get("evidence_items") or []
    if ev_items:
        first = ev_items[0]
        snip = first.get("snippet", "") if isinstance(first, dict) else getattr(first, "snippet", "")
        return str(snip)[:max_len]
    solution_snippets = (cand.get("candidate") or {}).get("solution_snippets") or []
    if solution_snippets:
        return str(solution_snippets[0])[:max_len]
    return ""


def _xlsx_row(match: dict) -> list:
    """Build one XLSX row: issue + candidate1..5."""
    row = [
        match.get("issue_title", ""),
        match.get("source_url", ""),
        match.get("requirements_summary", ""),
    ]
    cands = match.get("ranked_candidates") or []
    for i in range(1, 6):
        cand = cands[i - 1] if len(cands) >= i else None
        if cand:
            c = cand.get("candidate", {})
            sb = cand.get("score_breakdown", {})
            row.append(c.get("url", ""))
            row.append(sb.get("final_score", 0))
            row.append(_evidence_snippet(cand))
        else:
            row.extend(["", "", ""])
    return row


async def run_exporter(
    out_path: Path | None = None,
    run_id: str | None = None,
) -> int:
    """Run Stage F: export FinalMatches to results.jsonl, results.csv, results.xlsx, results.xml."""
    run_id = run_id or generate_run_id()
    out_path = out_path or Path(os.environ.get("CRAWLEE_STORAGE_DIR", "./storage"))
    os.environ["CRAWLEE_STORAGE_DIR"] = str(out_path.resolve())

    export_path = export_dir(out_path, run_id)

    logger.info("stage_f_start run_id=%s export_dir=%s", run_id, str(export_path))

    try:
        dataset = await Dataset.open(name=dataset_name(STAGE_E_DATASET, run_id))
    except Exception as e:
        logger.error("stage_f_no_input run_id=%s error=%s", run_id, str(e))
        return 1

    jsonl_path = export_path / "results.jsonl"
    csv_path = export_path / "results.csv"
    xlsx_path = export_path / "results.xlsx"
    xml_path = export_path / "results.xml"

    rows_for_csv: list[dict] = []
    matches: list[dict] = []

    async for item in dataset.iterate_items():
        matches.append(item)
        for i, rc in enumerate(item.get("ranked_candidates", []), 1):
            rows_for_csv.append(_flatten_row(item, i, rc))

    # JSONL
    with open(jsonl_path, "w", encoding="utf-8") as f:
        for m in matches:
            f.write(json.dumps(m, ensure_ascii=False) + "\n")

    # CSV (long format)
    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=EXPORT_HEADERS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows_for_csv)

    # XLSX (wide format: one row per issue, candidate1..5)
    wb = Workbook()
    ws = wb.active
    ws.title = "results"
    ws.append(XLSX_HEADERS)
    for m in matches:
        ws.append(_xlsx_row(m))

    for col in range(1, ws.max_column + 1):
        max_len = 0
        for row in range(1, min(ws.max_row + 1, 1000)):
            val = ws.cell(row=row, column=col).value
            if val is not None:
                max_len = max(max_len, len(str(val)))
        ws.column_dimensions[get_column_letter(col)].width = min(max_len + 2, 70)

    wb.save(xlsx_path)

    # XML
    root = ET.Element("results", attrib={"run_id": run_id, "count": str(len(rows_for_csv))})
    for r in rows_for_csv:
        row_el = ET.SubElement(root, "row")
        for h in EXPORT_HEADERS:
            child = ET.SubElement(row_el, h.replace(" ", "_"))
            child.text = str(r.get(h, ""))
    rough = ET.tostring(root, encoding="unicode")
    dom = minidom.parseString(rough)
    with open(xml_path, "w", encoding="utf-8") as f:
        f.write(dom.toprettyxml(indent="  "))

    logger.info(
        "stage_f_complete run_id=%s jsonl=%s csv=%s xlsx=%s xml=%s rows=%d",
        run_id, str(jsonl_path), str(csv_path), str(xlsx_path), str(xml_path), len(rows_for_csv),
    )
    return 0
