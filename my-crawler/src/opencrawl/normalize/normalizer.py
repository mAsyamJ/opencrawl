"""Stage B: Normalizer - extract requirements, acceptance criteria, tags, categories, entities."""

import json
import logging
import os
import re
from pathlib import Path
from typing import Any

from crawlee.storages import Dataset

from opencrawl.models import DripsIssueNormalized
from opencrawl.storage import (
    STAGE_A_DATASET,
    STAGE_B_DATASET,
    content_hash,
    dataset_name,
    generate_run_id,
)

logger = logging.getLogger(__name__)

# Category keyword rules: term -> category
CATEGORY_KEYWORDS = {
    "wallet": ["wallet", "account", "keychain", "keystore", "signing", "mnemonic"],
    "SDK": ["sdk", "client", "library", "api", "binding", "wrapper"],
    "protocol": ["protocol", "consensus", "ledger", "transaction", "block", "node"],
    "tooling": ["tool", "cli", "script", "build", "compile", "deploy"],
    "docs": ["documentation", "readme", "wiki", "tutorial", "guide", "docs"],
    "CI": ["ci", "cd", "pipeline", "github actions", "workflow", "test", "coverage"],
    "smart_contract": ["contract", "smart contract", "wasm", "soroban", "stellar"],
}

# Regex for requirement extraction
REQ_PATTERNS = [
    re.compile(r"(?:must|should|need to|has to|required to)\s+[^.]+\.?", re.I),
    re.compile(r"[-*]\s+(.+?)(?=\n[-*]|\n\n|$)", re.S),
    re.compile(r"^\d+\.\s+(.+)$", re.MULTILINE),
]
AC_PATTERNS = [
    re.compile(r"(?:acceptance criteria|acceptance)\s*:?\s*\n((?:(?:[-*]|\d+\.).+?\n?)+)", re.I | re.S),
    re.compile(r"\[[\sx]\]\s+(.+?)(?=\n\[[\sx]\]|\n\n|$)", re.S),
    re.compile(r"(?:given|when|then)\s+.+", re.I),
]
TAG_PATTERN = re.compile(r"#(\w+)")
GENERIC_STOP = {"drips", "stellar", "issue", "error", "fix", "update", "the", "and", "for"}


def _extract_problem_statement(text: str, title: str, max_len: int = 800) -> str:
    """First 1-2 paragraphs or title+body."""
    if not text:
        return title or ""
    paras = [p.strip() for p in text.split("\n\n") if p.strip()]
    if not paras:
        return (title + "\n" + text)[:max_len]
    combined = title + "\n\n" + "\n\n".join(paras[:2]) if title else "\n\n".join(paras[:2])
    return combined[:max_len]


def _extract_requirements(body: str) -> list[str]:
    """Extract requirements using regex patterns."""
    requirements = []
    seen = set()
    for pat in REQ_PATTERNS:
        for m in pat.finditer(body):
            s = m.group(1).strip() if m.lastindex else m.group(0).strip()
            s = s[:300]
            if s.lower() not in seen and len(s) > 10:
                seen.add(s.lower())
                requirements.append(s)
    return requirements[:15]


def _extract_acceptance_criteria(body: str) -> list[str]:
    """Extract acceptance criteria."""
    criteria = []
    seen = set()
    for pat in AC_PATTERNS:
        for m in pat.finditer(body):
            if m.lastindex:
                block = m.group(1)
            else:
                block = m.group(0)
            for line in block.split("\n"):
                line = re.sub(r"^[-*]\s*|^\d+\.\s*", "", line).strip()
                if line and line.lower() not in seen and len(line) > 5:
                    seen.add(line.lower())
                    criteria.append(line[:200])
    return criteria[:15]


def _extract_tags(body: str, title: str) -> list[str]:
    """Extract #tag style tags."""
    text = (title or "") + "\n" + (body or "")
    tags = TAG_PATTERN.findall(text)
    return [t for t in tags if t.lower() not in GENERIC_STOP][:20]


def _infer_categories(text: str) -> list[str]:
    """Infer technical categories from keyword rules."""
    lower = text.lower()
    found = []
    for cat, keywords in CATEGORY_KEYWORDS.items():
        if any(kw in lower for kw in keywords):
            found.append(cat)
    return found if found else ["tooling"]  # default


def _extract_entities(text: str, github_urls: list[str]) -> list[str]:
    """Extract entities: repo names, SEP/RFC numbers, error codes, file/module hints."""
    entities: list[str] = []
    seen: set[str] = set()
    lower = text.lower()
    # Repo names from github URLs
    for u in github_urls:
        m = re.search(r"github\.com/([^/]+/[^/\s?#]+)", u, re.I)
        if m:
            repo = m.group(1).strip("/")
            if repo and repo.lower() not in seen:
                seen.add(repo.lower())
                entities.append(repo)
    # SEP/RFC numbers
    for m in re.finditer(r"\b(?:SEP|RFC)\s*[-\s]?\s*(\d+)\b", text, re.I):
        e = f"{m.group(0).strip()}"
        if e.lower() not in seen:
            seen.add(e.lower())
            entities.append(e)
    # Error codes (e.g. E501, ERR_123)
    for m in re.finditer(r"\b[A-Z]{2,}_?\d{2,}\b|\bE\d{3}\b", text):
        e = m.group(0)
        if e.lower() not in seen:
            seen.add(e.lower())
            entities.append(e)
    # File/module hints (path-like)
    for m in re.finditer(r"\b(?:src/|lib/|tests/)?[\w/-]+\.(?:py|js|ts|rs|go)\b", lower):
        e = m.group(0)
        if e not in seen:
            seen.add(e)
            entities.append(e)
    return entities[:30]


def normalize_raw(raw: dict[str, Any], run_id: str) -> DripsIssueNormalized:
    """Convert raw issue to normalized form (DripsIssueRaw or IssueIndexRow)."""
    title = raw.get("title") or ""
    body = raw.get("body_snippet") or raw.get("description") or ""
    url = raw.get("url") or raw.get("drips_issue_url") or ""

    issue_id = raw.get("issue_id") or content_hash(url)
    github_urls = raw.get("github_context_urls") or raw.get("github_urls") or []
    if raw.get("github_url") and raw["github_url"] not in github_urls:
        github_urls = [raw["github_url"]] + [u for u in github_urls if u != raw["github_url"]]

    problem = _extract_problem_statement(body, title)
    requirements = _extract_requirements(body)
    acceptance = _extract_acceptance_criteria(body)
    tags = _extract_tags(body, title)
    categories = _infer_categories(title + "\n" + body)
    entities = _extract_entities(body, github_urls)

    return DripsIssueNormalized(
        schema_version="1.0.0",
        run_id=run_id,
        issue_id=issue_id,
        source_url=url,
        problem_statement=problem,
        requirements=requirements,
        acceptance_criteria=acceptance,
        tags=tags,
        technical_categories=categories,
        entities=entities,
        title=title,
        body_snippet=body[:2000],
        github_context_urls=github_urls,
    )


async def run_normalizer(
    out_path: Path | None = None,
    run_id: str | None = None,
) -> int:
    """Run Stage B: normalize issues from Stage A output."""
    import os

    run_id = run_id or generate_run_id()
    out_path = out_path or Path(os.environ.get("CRAWLEE_STORAGE_DIR", "./storage"))
    os.environ["CRAWLEE_STORAGE_DIR"] = str(out_path.resolve())

    logger.info("stage_b_start run_id=%s", run_id)

    try:
        in_dataset = await Dataset.open(name=dataset_name(STAGE_A_DATASET, run_id))
    except Exception as e:
        logger.error("stage_b_no_input run_id=%s error=%s", run_id, str(e))
        return 1

    out_dataset = await Dataset.open(name=dataset_name(STAGE_B_DATASET, run_id))

    count = 0
    async for item in in_dataset.iterate_items():
        if item.get("type") != "issue":
            continue
        try:
            norm = normalize_raw(item, run_id)
            await out_dataset.push_data(norm.model_dump(mode="json"))
            count += 1
        except Exception as e:
            logger.warning("stage_b_item_failed url=%s error=%s", item.get("url"), str(e))

    logger.info("stage_b_complete run_id=%s normalized_count=%d", run_id, count)
    return 0


def _read_index_rows(index_path: Path, max_issues: int | None) -> list[dict]:
    """Read index rows from CSV or JSONL."""
    rows: list[dict] = []
    if index_path.suffix == ".jsonl":
        with open(index_path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
                if max_issues and len(rows) >= max_issues:
                    break
    else:
        import csv as csv_module
        with open(index_path, encoding="utf-8") as f:
            r = csv_module.DictReader(f)
            for row in r:
                if row.get("drips_issue_url"):
                    github_urls = []
                    docs_spec_urls = []
                    all_outbound = []
                    try:
                        github_urls = json.loads(row.get("github_urls", "[]") or "[]")
                        docs_spec_urls = json.loads(row.get("docs_spec_urls", "[]") or "[]")
                        all_outbound = json.loads(row.get("all_outbound_urls", "[]") or "[]")
                    except json.JSONDecodeError:
                        pass
                    rows.append({
                        "drips_issue_url": row.get("drips_issue_url"),
                        "issue_id": row.get("issue_id"),
                        "title": row.get("title"),
                        "status": row.get("status") or None,
                        "points": row.get("points") or None,
                        "repo_context": row.get("repo_context") or None,
                        "description": row.get("description", ""),
                        "body_hash": row.get("body_hash", ""),
                        "github_urls": github_urls,
                        "docs_spec_urls": docs_spec_urls,
                        "all_outbound_urls": all_outbound,
                        "scrape_meta": {
                            "selector_version": row.get("selector_version", ""),
                            "scrape_timestamp": row.get("scrape_timestamp", ""),
                            "content_hash": row.get("body_hash", ""),
                        },
                    })
                if max_issues and len(rows) >= max_issues:
                    break
    return rows


async def run_normalizer_from_index(
    index_path: Path,
    out_path: Path | None = None,
    run_id: str | None = None,
    max_issues: int | None = None,
) -> int:
    """Run Stage B: normalize issues from canonical index file (CSV or JSONL)."""
    run_id = run_id or generate_run_id()
    out_path = out_path or Path(os.environ.get("CRAWLEE_STORAGE_DIR", "./storage"))
    os.environ["CRAWLEE_STORAGE_DIR"] = str(out_path.resolve())

    if not index_path.exists():
        logger.error("normalizer_index_not_found path=%s", index_path)
        return 1

    rows = _read_index_rows(index_path, max_issues)
    if not rows:
        logger.warning("normalizer_no_rows index=%s", index_path)
        return 0

    out_dataset = await Dataset.open(name=dataset_name(STAGE_B_DATASET, run_id))
    count = 0
    for row in rows:
        try:
            norm = normalize_raw(row, run_id)
            await out_dataset.push_data(norm.model_dump(mode="json"))
            count += 1
        except Exception as e:
            logger.warning("normalizer_item_failed url=%s error=%s", row.get("drips_issue_url"), str(e))

    logger.info("stage_b_from_index_complete run_id=%s normalized_count=%d", run_id, count)
    return 0
