"""Stage D: Repo analyzer - gather evidence from candidate artifacts (parallel)."""

import asyncio
import base64
import logging
import os
import re
from pathlib import Path
from urllib.parse import urlparse

from crawlee.storages import Dataset

from opencrawl.github.client import GitHubClient
from opencrawl.models import (
    AstSymbolHit,
    CommitMessageHit,
    DiffStats,
    ExternalDocHit,
    FileOverlap,
    ReadmeDocsHit,
    RepoEvidence,
    TestRef,
)
from opencrawl.storage import (
    STAGE_B_DATASET,
    STAGE_C_DATASET,
    STAGE_CX_DATASET,
    STAGE_D_DATASET,
    dataset_name,
    generate_run_id,
)

logger = logging.getLogger(__name__)

BASE_URL = "https://api.github.com"
TEST_PATTERN = re.compile(r"test|spec|_test|\.test\.|acceptance", re.I)


def _parse_repo(url: str) -> tuple[str, str] | None:
    """Parse owner/repo from GitHub URL."""
    if "github.com/" not in url:
        return None
    try:
        p = urlparse(url)
        parts = [x for x in p.path.strip("/").split("/") if x]
        if len(parts) >= 2:
            return (parts[0], parts[1])
    except Exception:
        pass
    return None


def _parse_pr_number(url: str) -> int | None:
    """Extract PR number from URL like .../pull/123."""
    m = re.search(r"/pull/(\d+)", url)
    return int(m.group(1)) if m else None


def _keywords_from_text(text: str, max_n: int = 15) -> set[str]:
    """Extract domain keywords for overlap scoring."""
    words = re.findall(r"[A-Za-z0-9_]{3,}", text.lower())
    stop = {"the", "and", "for", "fix", "update", "error", "issue"}
    kept = [w for w in words if w not in stop][:max_n]
    return set(kept)


async def _analyze_candidate(
    client: GitHubClient,
    candidate: dict,
    issue_keywords: set[str],
    run_id: str,
    external_docs: list[ExternalDocHit] | None = None,
) -> RepoEvidence:
    """Gather evidence for one candidate (PR/issue)."""
    url = candidate.get("url", "")
    cid = url
    repo_tuple = _parse_repo(url)
    repo_str = f"{repo_tuple[0]}/{repo_tuple[1]}" if repo_tuple else ""
    pr_num = _parse_pr_number(url)

    file_overlap: list[FileOverlap] = []
    commit_hits: list[CommitMessageHit] = []
    readme_hits: list[ReadmeDocsHit] = []
    test_refs: list[TestRef] = []
    ast_hits: list[AstSymbolHit] = []
    diff_stats = DiffStats()

    external_docs_hits = list(external_docs) if external_docs else []

    if not repo_tuple:
        return RepoEvidence(
            schema_version="1.0.0",
            run_id=run_id,
            candidate_id=cid,
            candidate_url=url,
            repo=repo_str,
            file_overlap=file_overlap,
            commit_message_hits=commit_hits,
            readme_docs_hits=readme_hits,
            test_refs=test_refs,
            ast_symbol_hits=ast_hits,
            external_docs_hits=external_docs_hits,
            diff_stats=diff_stats,
        )

    owner, repo = repo_tuple

    # PR files + diff stats (404/errors fall through; we still gather commits + README)
    if pr_num:
        try:
            pr_url = f"{BASE_URL}/repos/{owner}/{repo}/pulls/{pr_num}"
            pr_data = await client.get(pr_url)
            if pr_data:
                diff_stats = DiffStats(
                    files_changed=pr_data.get("changed_files", 0) or 0,
                    additions=pr_data.get("additions", 0) or 0,
                    deletions=pr_data.get("deletions", 0) or 0,
                )
            files_url = f"{BASE_URL}/repos/{owner}/{repo}/pulls/{pr_num}/files"
            files_data = await client.get(files_url)
            py_paths: list[str] = []
            if isinstance(files_data, list):
                for f in files_data:
                    path = f.get("filename", "")
                    if not path:
                        continue
                    matched = issue_keywords & _keywords_from_text(path)
                    score = len(matched) / max(len(issue_keywords), 1) if issue_keywords else 0
                    file_overlap.append(FileOverlap(path=path, score=score, matched_keywords=list(matched)))
                    if TEST_PATTERN.search(path):
                        test_refs.append(TestRef(path=path, ref_type="path"))
                    if path.endswith(".py"):
                        py_paths.append(path)
                # Optional AST: fetch Python file content and match symbols to keywords
                try:
                    from opencrawl.analyze.ast_symbols import extract_python_symbols, has_ast_support
                    if has_ast_support() and issue_keywords and py_paths:
                        for path in py_paths[:5]:
                            try:
                                contents_url = f"{BASE_URL}/repos/{owner}/{repo}/contents/{path}"
                                contents_data = await client.get(contents_url)
                                if contents_data and isinstance(contents_data, dict):
                                    enc = contents_data.get("encoding", "")
                                    content_b64 = contents_data.get("content", "")
                                    if enc == "base64" and content_b64:
                                        decoded = base64.b64decode(content_b64).decode("utf-8", errors="replace")
                                        for _sym_type, sym_name in extract_python_symbols(decoded):
                                            sym_lower = sym_name.lower()
                                            if any(kw in sym_lower or sym_lower in kw for kw in issue_keywords):
                                                ast_hits.append(AstSymbolHit(symbol=sym_name, file=path, line=None))
                            except Exception:
                                pass
                except ImportError:
                    pass
        except Exception:
            pass

    # Shallow commits (prefer PR-specific when we have a PR)
    commits_data = None
    if pr_num:
        pr_commits_url = f"{BASE_URL}/repos/{owner}/{repo}/pulls/{pr_num}/commits?per_page=10"
        commits_data = await client.get(pr_commits_url)
    if not isinstance(commits_data, list):
        commits_url = f"{BASE_URL}/repos/{owner}/{repo}/commits?per_page=10"
        commits_data = await client.get(commits_url)
    if isinstance(commits_data, list):
        for c in commits_data:
            msg = (c.get("commit", {}) or {}).get("message", "")
            sha = c.get("sha", "")[:7]
            matched = issue_keywords & _keywords_from_text(msg)
            if matched:
                commit_hits.append(CommitMessageHit(sha=sha, message=msg[:200], score=len(matched) / 5.0))

    # README
    readme_url = f"{BASE_URL}/repos/{owner}/{repo}/readme"
    readme_data = await client.get(readme_url)
    if readme_data and isinstance(readme_data, dict):
        content = readme_data.get("content", "")
        if content:
            try:
                decoded = base64.b64decode(content).decode("utf-8", errors="replace")
                matched = issue_keywords & _keywords_from_text(decoded)
                if matched:
                    readme_hits.append(ReadmeDocsHit(
                        path="README",
                        snippet=decoded[:300],
                        matched_keywords=list(matched),
                    ))
            except Exception:
                pass

    return RepoEvidence(
        schema_version="1.0.0",
        run_id=run_id,
        candidate_id=cid,
        candidate_url=url,
        repo=repo_str,
        pr_number=pr_num,
        file_overlap=file_overlap,
        commit_message_hits=commit_hits,
        readme_docs_hits=readme_hits,
        test_refs=test_refs,
        ast_symbol_hits=ast_hits,
        external_docs_hits=external_docs_hits,
        diff_stats=diff_stats,
    )



async def run_analyzer(
    out_path: Path | None = None,
    run_id: str | None = None,
) -> int:
    """Run Stage D: analyze each candidate and produce RepoEvidence."""
    run_id = run_id or generate_run_id()
    out_path = out_path or Path(os.environ.get("CRAWLEE_STORAGE_DIR", "./storage"))
    os.environ["CRAWLEE_STORAGE_DIR"] = str(out_path.resolve())

    token = os.environ.get("GITHUB_TOKEN")
    client = GitHubClient(token=token, cache_dir=out_path, requests_per_minute=10)

    logger.info("stage_d_start run_id=%s", run_id)

    # Build issue_id -> keywords from normalized
    norm_dataset = await Dataset.open(name=dataset_name(STAGE_B_DATASET, run_id))
    issue_keywords_map: dict[str, set[str]] = {}
    async for item in norm_dataset.iterate_items():
        iid = item.get("issue_id", "")
        text = (item.get("problem_statement", "") or "") + " " + " ".join(item.get("requirements", [])[:5])
        issue_keywords_map[iid] = _keywords_from_text(text)

    try:
        cand_dataset = await Dataset.open(name=dataset_name(STAGE_C_DATASET, run_id))
    except Exception as e:
        logger.error("stage_d_no_input run_id=%s error=%s", run_id, str(e))
        return 1

    external_by_candidate: dict[str, list[ExternalDocHit]] = {}
    try:
        ext_dataset = await Dataset.open(name=dataset_name(STAGE_CX_DATASET, run_id))
        async for item in ext_dataset.iterate_items():
            cand_url = item.get("source_candidate_url", "")
            ext_url = item.get("external_url", "")
            snippet = item.get("snippet", "")
            if cand_url and snippet:
                external_by_candidate.setdefault(cand_url, []).append(
                    ExternalDocHit(url=ext_url, snippet=snippet, source_candidate_url=cand_url)
                )
    except Exception:
        pass

    out_dataset = await Dataset.open(name=dataset_name(STAGE_D_DATASET, run_id))

    candidate_batch_size = int(os.environ.get("OPENCRAWL_CANDIDATE_BATCH_SIZE", "5"))
    count = 0

    async def analyze_all(artifacts: dict) -> int:
        iid = artifacts.get("issue_id", "")
        keywords = issue_keywords_map.get(iid, set())
        candidates = artifacts.get("candidates", [])
        tasks = [
            _analyze_candidate(
                client,
                c,
                keywords,
                run_id,
                external_docs=external_by_candidate.get(c.get("url", ""), []),
            )
            for c in candidates
        ]
        batch_count = 0
        for i in range(0, len(tasks), candidate_batch_size):
            batch_tasks = tasks[i : i + candidate_batch_size]
            results = await asyncio.gather(*batch_tasks, return_exceptions=True)
            for r in results:
                if isinstance(r, Exception):
                    logger.warning("stage_d_candidate_failed error=%s", str(r))
                else:
                    await out_dataset.push_data(r.model_dump(mode="json"))
                    batch_count += 1
        return batch_count

    async for artifacts in cand_dataset.iterate_items():
        count += await analyze_all(artifacts)

    logger.info("stage_d_complete run_id=%s evidence_count=%d", run_id, count)
    return 0
