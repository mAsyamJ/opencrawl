"""Stage E: Scoring engine - TF-IDF, code overlap, activity, domain."""

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from crawlee.storages import Dataset

from opencrawl.models import (
    EvidenceItem,
    FinalMatch,
    GitHubCandidate,
    RankedCandidate,
    RepoEvidence,
    ScoreBreakdown,
)
from opencrawl.storage import (
    STAGE_B_DATASET,
    STAGE_C_DATASET,
    STAGE_D_DATASET,
    STAGE_E_DATASET,
    dataset_name,
    generate_run_id,
)

logger = logging.getLogger(__name__)


def _text_score(issue_text: str, candidate_text: str) -> float:
    """TF-IDF cosine similarity."""
    if not issue_text.strip() or not candidate_text.strip():
        return 0.0
    try:
        vectorizer = TfidfVectorizer(max_features=500, stop_words="english")
        matrix = vectorizer.fit_transform([issue_text, candidate_text])
        return float(cosine_similarity(matrix[0:1], matrix[1:2])[0][0])
    except Exception:
        return 0.0


def _code_score(evidence: dict) -> float:
    """File overlap + symbol hits + external docs, normalized."""
    overlaps = evidence.get("file_overlap", [])
    avg = sum(o.get("score", 0) for o in overlaps) / max(len(overlaps), 1) if overlaps else 0.0
    symbol_count = len(evidence.get("ast_symbol_hits", []))
    symbol_bonus = min(symbol_count * 0.1, 0.3)
    external_count = len(evidence.get("external_docs_hits", []))
    external_bonus = min(external_count * 0.15, 0.3)
    return min(1.0, avg * 0.7 + symbol_bonus + external_bonus)


def _activity_score(candidate: dict, evidence: dict) -> float:
    """Merged PR bonus + recency."""
    score = 0.0
    if candidate.get("merged"):
        score += 0.5
    closed = candidate.get("closed_at") or ""
    if closed:
        try:
            # ISO format
            dt = datetime.fromisoformat(closed.replace("Z", "+00:00"))
            days_ago = (datetime.now(timezone.utc) - dt).days
            if days_ago < 30:
                score += 0.3
            elif days_ago < 90:
                score += 0.15
        except Exception:
            pass
    return min(1.0, score)


def _domain_score(issue_categories: list[str], candidate: dict) -> float:
    """Category alignment."""
    if not issue_categories:
        return 0.5
    cand_text = (candidate.get("title", "") + " " + candidate.get("body", "")).lower()
    hits = sum(1 for c in issue_categories if c.lower() in cand_text)
    return min(1.0, 0.3 + hits * 0.2)


def _build_evidence_items(evidence: dict, candidate: dict) -> list[dict]:
    """Convert RepoEvidence to EvidenceItem list."""
    items = []
    for fo in evidence.get("file_overlap", [])[:3]:
        if fo.get("score", 0) > 0:
            items.append({
                "snippet": fo.get("path", ""),
                "source_url": candidate.get("url", ""),
                "evidence_type": "file_overlap",
                "weight": fo.get("score", 0),
            })
    for cm in evidence.get("commit_message_hits", [])[:2]:
        items.append({
            "snippet": cm.get("message", "")[:150],
            "source_url": candidate.get("url", ""),
            "evidence_type": "commit_hit",
            "weight": cm.get("score", 0),
        })
    for rd in evidence.get("readme_docs_hits", [])[:1]:
        items.append({
            "snippet": rd.get("snippet", "")[:150],
            "source_url": candidate.get("url", ""),
            "evidence_type": "readme_hit",
            "weight": 0.5,
        })
    for ed in evidence.get("external_docs_hits", [])[:2]:
        items.append({
            "snippet": ed.get("snippet", "")[:150],
            "source_url": ed.get("url", candidate.get("url", "")),
            "evidence_type": "external_doc",
            "weight": 0.4,
        })
    return items


async def run_scoring(
    out_path: Path | None = None,
    run_id: str | None = None,
) -> int:
    """Run Stage E: score and rank candidates."""
    import os

    run_id = run_id or generate_run_id()
    out_path = out_path or Path(os.environ.get("CRAWLEE_STORAGE_DIR", "./storage"))
    os.environ["CRAWLEE_STORAGE_DIR"] = str(out_path.resolve())

    logger.info("stage_e_start run_id=%s", run_id)

    # Load normalized, candidates, evidence
    norm_dataset = await Dataset.open(name=dataset_name(STAGE_B_DATASET, run_id))
    norm_data: dict[str, dict] = {}
    async for item in norm_dataset.iterate_items():
        norm_data[item.get("issue_id", "")] = item

    cand_dataset = await Dataset.open(name=dataset_name(STAGE_C_DATASET, run_id))
    cand_data: list[dict] = []
    async for item in cand_dataset.iterate_items():
        cand_data.append(item)

    evidence_by_url: dict[str, dict] = {}
    try:
        ev_dataset = await Dataset.open(name=dataset_name(STAGE_D_DATASET, run_id))
        async for item in ev_dataset.iterate_items():
            evidence_by_url[item.get("candidate_url", "")] = item
    except Exception:
        pass

    out_dataset = await Dataset.open(name=dataset_name(STAGE_E_DATASET, run_id))

    count = 0
    for artifacts in cand_data:
        iid = artifacts.get("issue_id", "")
        source_url = norm_data.get(iid, {}).get("source_url", "")
        issue_text = (norm_data.get(iid, {}).get("problem_statement", "") or "") + " " + (
            norm_data.get(iid, {}).get("title", "") or ""
        )
        categories = norm_data.get(iid, {}).get("technical_categories", []) or []

        ranked: list[dict] = []
        for c in artifacts.get("candidates", []):
            cand_url = c.get("url", "")
            ev = evidence_by_url.get(cand_url, {})

            text_s = _text_score(issue_text, (c.get("title", "") or "") + " " + (c.get("body", "") or ""))
            code_s = _code_score(ev)
            activity_s = _activity_score(c, ev)
            domain_s = _domain_score(categories, c)

            # Weighted final
            final = 0.3 * text_s + 0.3 * code_s + 0.25 * activity_s + 0.15 * domain_s
            # Penalize weak code evidence when text is high
            if text_s > 0.5 and code_s < 0.2:
                final *= 0.7

            ev_items = _build_evidence_items(ev, c)
            is_partial = final > 0.3 and (code_s < 0.2 or len(ev_items) < 2)

            ranked.append({
                "candidate": c,
                "score_breakdown": {
                    "text_score": round(text_s, 4),
                    "code_score": round(code_s, 4),
                    "activity_score": round(activity_s, 4),
                    "domain_score": round(domain_s, 4),
                    "final_score": round(final, 4),
                },
                "evidence_items": ev_items,
                "evidence_notes": "Partial solution" if is_partial else "",
                "is_partial": is_partial,
            })

        ranked.sort(key=lambda x: x["score_breakdown"]["final_score"], reverse=True)
        ranked = ranked[:5]

        norm = norm_data.get(iid, {})
        issue_title = norm.get("title", "") or ""
        requirements_summary = " | ".join((norm.get("requirements", []) or [])[:3])

        fm = FinalMatch(
            schema_version="1.0.0",
            run_id=run_id,
            issue_id=iid,
            source_url=source_url,
            issue_title=issue_title,
            requirements_summary=requirements_summary,
            ranked_candidates=[
                RankedCandidate(
                    candidate=GitHubCandidate.model_validate(r["candidate"]) if isinstance(r["candidate"], dict) else r["candidate"],
                    score_breakdown=ScoreBreakdown(**r["score_breakdown"]),
                    evidence_items=[EvidenceItem(**e) for e in r["evidence_items"]],
                    evidence_notes=r.get("evidence_notes", ""),
                    is_partial=r.get("is_partial", False),
                )
                for r in ranked
            ],
        )
        await out_dataset.push_data(fm.model_dump(mode="json"))
        count += 1

    logger.info("stage_e_complete run_id=%s match_count=%d", run_id, count)
    return 0
