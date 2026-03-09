"""Pydantic models for OpenCrawl pipeline stages.

All models include schema_version, run_id, timestamp for versioning.
"""

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

SCHEMA_VERSION = "1.0.0"
INDEX_SCHEMA_VERSION = "2.0.0"


class TechnicalCategory(str, Enum):
    """Technical domain categories for Drips issues."""

    WALLET = "wallet"
    SDK = "SDK"
    PROTOCOL = "protocol"
    TOOLING = "tooling"
    DOCS = "docs"
    CI = "CI"
    SMART_CONTRACT = "smart_contract"


class CandidateType(str, Enum):
    """Artifact type for GitHub candidates."""

    PR = "pr"
    ISSUE = "issue"
    COMMIT = "commit"
    FILE = "file"
    DISCUSSION = "discussion"
    WIKI = "wiki"
    CODE_SNIPPET = "code_snippet"


class BaseVersioned(BaseModel):
    """Base for all pipeline items with versioning metadata."""

    schema_version: str = Field(default=SCHEMA_VERSION)
    run_id: str = Field(description="Unique run identifier")
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"))


class ScrapeMeta(BaseModel):
    """Metadata for scraped content reproducibility."""

    selector_version: str = "1"
    scrape_timestamp: str = ""
    content_hash: str = ""


class IssueIndexRow(BaseVersioned):
    """Canonical Issue Index row (Index Build pipeline output)."""

    schema_version: str = Field(default=INDEX_SCHEMA_VERSION)
    drips_issue_url: str
    issue_id: str
    title: str
    status: str | None = None
    points: str | None = None
    repo_context: str | None = None
    description: str = ""
    body_hash: str = ""
    github_urls: list[str] = Field(default_factory=list)
    docs_spec_urls: list[str] = Field(default_factory=list)
    all_outbound_urls: list[str] = Field(default_factory=list)
    scrape_meta: ScrapeMeta = Field(default_factory=ScrapeMeta)


# --- Stage A: DripsIssueRaw ---


class FailureMetadata(BaseModel):
    """Metadata recorded when an item fails processing."""

    stage: str
    error_type: str
    error_message: str
    retry_count: int = 0


class DripsIssueRaw(BaseVersioned):
    """Stage A output: raw extracted issue from Drips."""

    type: str = "issue"
    url: str
    title: str
    body_snippet: str
    github_context_urls: list[str] = Field(default_factory=list)
    points: int | None = None
    status: str | None = None
    repository_context: str | None = None
    failure_metadata: FailureMetadata | None = None

    # Legacy/compat fields from existing extractor
    drips_issue_url: str | None = None
    github_url: str | None = None
    all_links_count: int | None = None


# --- Stage B: DripsIssueNormalized ---


class DripsIssueNormalized(BaseVersioned):
    """Stage B output: normalized issue with requirements and categories."""

    issue_id: str
    source_url: str
    problem_statement: str
    requirements: list[str] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    technical_categories: list[str] = Field(default_factory=list)
    entities: list[str] = Field(default_factory=list)  # Repo names, SEP/RFC numbers, error codes, file hints
    title: str = ""
    body_snippet: str = ""
    github_context_urls: list[str] = Field(default_factory=list)


# --- Stage C: CandidateArtifacts ---


class ExternalSolutionSnippet(BaseModel):
    """Solution snippet scraped from external URL (Stack Overflow, docs, etc.)."""

    url: str
    snippet: str
    source_type: str = "external"


class GitHubCandidate(BaseModel):
    """Single candidate artifact (PR, issue, commit, file, discussion, wiki, code)."""

    type: CandidateType
    url: str
    repo: str
    title: str
    body: str = ""
    retrieval_metadata: dict[str, Any] = Field(default_factory=dict)
    merged: bool | None = None
    closed_at: str | None = None
    state: str | None = None
    solution_snippets: list[str] = Field(default_factory=list)
    external_snippets: list[ExternalSolutionSnippet] = Field(default_factory=list)
    external_urls: list[str] = Field(default_factory=list)


class CandidateArtifacts(BaseVersioned):
    """Stage C output: candidates per issue."""

    issue_id: str
    candidates: list[GitHubCandidate] = Field(default_factory=list)
    failure_metadata: FailureMetadata | None = None


# --- Stage D: RepoEvidence ---


class FileOverlap(BaseModel):
    path: str
    score: float
    matched_keywords: list[str] = Field(default_factory=list)


class CommitMessageHit(BaseModel):
    sha: str
    message: str
    score: float


class ReadmeDocsHit(BaseModel):
    path: str
    snippet: str
    matched_keywords: list[str] = Field(default_factory=list)


class TestRef(BaseModel):
    path: str
    ref_type: str


class AstSymbolHit(BaseModel):
    symbol: str
    file: str
    line: int | None = None


class DiffStats(BaseModel):
    files_changed: int = 0
    additions: int = 0
    deletions: int = 0


class ExternalDocHit(BaseModel):
    """Evidence from scraped external document (Stack Overflow, docs, etc.)."""

    url: str
    snippet: str
    source_candidate_url: str = ""


class RepoEvidence(BaseVersioned):
    """Stage D output: evidence from candidate repo analysis."""

    candidate_id: str
    candidate_url: str
    repo: str
    pr_number: int | None = None
    commit_sha: str | None = None
    file_overlap: list[FileOverlap] = Field(default_factory=list)
    commit_message_hits: list[CommitMessageHit] = Field(default_factory=list)
    readme_docs_hits: list[ReadmeDocsHit] = Field(default_factory=list)
    test_refs: list[TestRef] = Field(default_factory=list)
    ast_symbol_hits: list[AstSymbolHit] = Field(default_factory=list)
    external_docs_hits: list[ExternalDocHit] = Field(default_factory=list)
    diff_stats: DiffStats = Field(default_factory=DiffStats)


# --- Stage E: FinalMatch ---


class EvidenceItem(BaseModel):
    snippet: str
    source_url: str
    evidence_type: str
    weight: float = 1.0


class ScoreBreakdown(BaseModel):
    text_score: float = 0.0
    code_score: float = 0.0
    activity_score: float = 0.0
    domain_score: float = 0.0
    final_score: float = 0.0


class RankedCandidate(BaseModel):
    candidate: GitHubCandidate
    score_breakdown: ScoreBreakdown
    evidence_items: list[EvidenceItem] = Field(default_factory=list)
    evidence_notes: str = ""
    is_partial: bool = False


class FinalMatch(BaseVersioned):
    """Stage E output: ranked candidates with evidence."""

    issue_id: str
    source_url: str
    issue_title: str = ""
    requirements_summary: str = ""
    ranked_candidates: list[RankedCandidate] = Field(default_factory=list)
    failure_metadata: FailureMetadata | None = None
