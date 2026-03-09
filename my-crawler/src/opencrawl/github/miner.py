"""Stage C: GitHub candidate miner - multi-source solution discovery (batched async)."""

import asyncio
import html
import logging
import os
import re
from pathlib import Path
from urllib.parse import quote_plus, urlparse

from crawlee.storages import Dataset

from opencrawl.config import MAX_CANDIDATES_PER_ISSUE
from opencrawl.github.client import GitHubClient
from opencrawl.models import CandidateArtifacts, CandidateType, GitHubCandidate
from opencrawl.storage import STAGE_B_DATASET, STAGE_C_DATASET, dataset_name, generate_run_id

logger = logging.getLogger(__name__)

WORD_RE = re.compile(r"[A-Za-z0-9_/\-\.]{3,}")
BASE_URL = "https://api.github.com"
EXTERNAL_URL_RE = re.compile(
    r"https?://(?:[a-zA-Z0-9.-]+\.)?"
    r"(?:stackoverflow\.com|stackexchange\.com|github\.io|docs\.|developer\.)[^\s<>\"'\)]+",
    re.I,
)


def _parse_repo_from_url(url: str) -> str | None:
    """Parse owner/repo from github URL."""
    if "github.com/" not in url:
        return None
    try:
        p = urlparse(url)
        parts = [x for x in p.path.strip("/").split("/") if x and x != "issues" and x != "pulls"]
        if len(parts) >= 2:
            return f"{parts[0]}/{parts[1]}"
    except Exception:
        pass
    return None


def _extract_keywords(text: str, max_kw: int = 8) -> list[str]:
    """Extract meaningful keywords from text."""
    words = WORD_RE.findall(text)
    seen = set()
    keywords = []
    stop = {"drips", "stellar", "issue", "error", "fix", "update", "the", "and", "for"}
    for w in words:
        wl = w.lower()
        if wl in seen or wl in stop:
            continue
        seen.add(wl)
        keywords.append(w)
        if len(keywords) >= max_kw:
            break
    return keywords


def _extract_external_urls(text: str) -> list[str]:
    """Extract Stack Overflow, docs, etc. URLs from text."""
    if not text:
        return []
    found = EXTERNAL_URL_RE.findall(text)
    seen = set()
    return [u for u in found if u not in seen and not seen.add(u)]


def _candidate_from_item(item: dict, ctype: CandidateType) -> GitHubCandidate:
    """Build GitHubCandidate from API response item with solution snippets."""
    repo = item.get("repository", {}) or item.get("repo", {})
    if isinstance(repo, dict):
        full_name = repo.get("full_name", "")
    else:
        full_name = str(repo)
    body = (item.get("body") or "")[:1000]
    snippets = []
    if body:
        snippets.append(body.strip()[:800])
    external_urls = _extract_external_urls(body)
    return GitHubCandidate(
        type=ctype,
        url=item.get("html_url", ""),
        repo=full_name,
        title=item.get("title", item.get("body", ""))[:200],
        body=body,
        retrieval_metadata={"api_url": item.get("url", ""), "score": item.get("score")},
        merged=bool((item.get("pull_request") or {}).get("merged_at")),
        closed_at=item.get("closed_at"),
        state=item.get("state"),
        solution_snippets=snippets,
        external_urls=external_urls,
    )


async def _search_issues(client: GitHubClient, q: str, repo_qualifier: str | None) -> list[dict]:
    """Search issues/PRs via API."""
    full_q = f"{q} {repo_qualifier}" if repo_qualifier else q
    url = f"{BASE_URL}/search/issues"
    params = {"q": full_q, "per_page": 5, "sort": "relevance"}
    data = await client.get(url, params=params)
    if not data or "items" not in data:
        return []
    return data["items"]


async def _search_code(
    client: GitHubClient, keywords: list[str], repo_qualifier: str | None, has_token: bool
) -> list[GitHubCandidate]:
    """Search code via API (requires auth, 10 req/min)."""
    if not has_token or not keywords:
        return []
    try:
        kw = " ".join(keywords[:4])
        full_q = f"{kw} language:python"
        if repo_qualifier:
            full_q = f"{kw} {repo_qualifier} language:python"
        url = f"{BASE_URL}/search/code"
        params = {"q": full_q, "per_page": 5}
        data = await client.get_code_search(url, params=params)
        if not data or "items" not in data:
            return []
        candidates = []
        for it in data["items"]:
            repo = it.get("repository", {}) or {}
            full_name = repo.get("full_name", "")
            snippets = []
            for tm in it.get("text_matches", [])[:2]:
                frag = tm.get("fragment", "")
                if frag:
                    snippets.append(html.unescape(frag.strip())[:500])
            candidates.append(
                GitHubCandidate(
                    type=CandidateType.CODE_SNIPPET,
                    url=it.get("html_url", ""),
                    repo=full_name,
                    title=(it.get("path", "") or "")[:200],
                    body="",
                    retrieval_metadata={"path": it.get("path", ""), "score": it.get("score")},
                    solution_snippets=snippets,
                )
            )
        return candidates
    except Exception as e:
        logger.debug("code_search_failed keywords=%s error=%s", keywords[:3], str(e))
        return []


async def _search_commits(
    client: GitHubClient, keywords: list[str], repo_qualifier: str | None
) -> list[GitHubCandidate]:
    """Search commits via API."""
    if not keywords:
        return []
    try:
        kw = " ".join(keywords[:5])
        full_q = kw
        if repo_qualifier:
            full_q = f"{kw} {repo_qualifier}"
        url = f"{BASE_URL}/search/commits"
        params = {"q": full_q, "per_page": 5}
        data = await client.get(url, params=params)
        if not data or "items" not in data:
            return []
        candidates = []
        for it in data["items"]:
            repo = it.get("repository", {}) or {}
            full_name = repo.get("full_name", "")
            commit = it.get("commit", {}) or {}
            msg = (commit.get("message") or "")[:500]
            candidates.append(
                GitHubCandidate(
                    type=CandidateType.COMMIT,
                    url=it.get("html_url", ""),
                    repo=full_name,
                    title=msg.split("\n")[0][:200],
                    body=msg,
                    retrieval_metadata={"sha": it.get("sha", "")},
                    solution_snippets=[msg] if msg else [],
                )
            )
        return candidates
    except Exception as e:
        logger.debug("commit_search_failed error=%s", str(e))
        return []


async def _mine_discussions(
    client: GitHubClient, owner: str, repo: str, keywords: set[str]
) -> list[GitHubCandidate]:
    """Fetch discussions for a repo (if enabled)."""
    try:
        url = f"{BASE_URL}/repos/{owner}/{repo}/discussions"
        data = await client.get(url, params={"per_page": 5})
        if not isinstance(data, list):
            return []
        candidates = []
        for d in data:
            body = (d.get("body") or "")[:500]
            if keywords and not any(k.lower() in body.lower() for k in list(keywords)[:5]):
                continue
            candidates.append(
                GitHubCandidate(
                    type=CandidateType.DISCUSSION,
                    url=d.get("html_url", ""),
                    repo=f"{owner}/{repo}",
                    title=(d.get("title") or "")[:200],
                    body=body,
                    retrieval_metadata={"number": d.get("number")},
                    solution_snippets=[body] if body else [],
                )
            )
        return candidates[:3]
    except Exception:
        return []


async def _mine_wikis(
    client: GitHubClient, owner: str, repo: str, keywords: set[str]
) -> list[GitHubCandidate]:
    """Fetch wiki pages for a repo."""
    try:
        url = f"{BASE_URL}/repos/{owner}/{repo}/wiki"
        data = await client.get(url)
        if not data:
            return []
        wiki_url = data.get("html_url", "")
        pages_url = f"{BASE_URL}/repos/{owner}/{repo}/wiki/pages"
        pages = await client.get(pages_url)
        if not isinstance(pages, list):
            return []
        candidates = []
        for p in pages[:3]:
            slug = p.get("slug", "")
            page_url = p.get("html_url", wiki_url)
            content_url = f"{BASE_URL}/repos/{owner}/{repo}/wiki/{slug}"
            content = await client.get(content_url)
            if content and isinstance(content, dict):
                body = (content.get("content") or "")[:800]
                if body and (not keywords or any(k.lower() in body.lower() for k in list(keywords)[:5])):
                    candidates.append(
                        GitHubCandidate(
                            type=CandidateType.WIKI,
                            url=page_url,
                            repo=f"{owner}/{repo}",
                            title=(p.get("title", slug) or slug)[:200],
                            body=body,
                            solution_snippets=[body],
                        )
                    )
        return candidates
    except Exception:
        return []


def _add_unique(c: GitHubCandidate, candidates: list, seen_urls: set) -> None:
    """Add candidate if URL not seen."""
    u = c.url
    if u and u not in seen_urls:
        seen_urls.add(u)
        candidates.append(c)


async def mine_candidates_for_issue(
    client: GitHubClient,
    issue: dict,
) -> CandidateArtifacts:
    """Find GitHub candidates from multi-source discovery (PRs, issues, code, commits, discussions, wikis)."""
    problem = issue.get("problem_statement", "")
    requirements = issue.get("requirements", [])
    tags = issue.get("tags", [])
    issue_id = issue.get("issue_id", "")

    text = problem + " " + " ".join(requirements[:3]) + " " + " ".join(tags)
    keywords = _extract_keywords(text)
    keywords_set = set(kw.lower() for kw in keywords)
    title_phrase = (issue.get("title") or "").strip()

    repo_qualifier = None
    owner, repo = None, None
    for ctx_url in issue.get("github_context_urls", []) or []:
        r = _parse_repo_from_url(ctx_url)
        if r:
            repo_qualifier = f"repo:{r}"
            parts = r.split("/")
            if len(parts) >= 2:
                owner, repo = parts[0], parts[1]
            break

    candidates: list[GitHubCandidate] = []
    seen_urls: set[str] = set()

    # 1. Direct context link
    for gh_url in (issue.get("github_context_urls") or [])[:1]:
        if gh_url and gh_url not in seen_urls:
            seen_urls.add(gh_url)
            candidates.append(
                GitHubCandidate(
                    type=CandidateType.ISSUE,
                    url=gh_url,
                    repo=_parse_repo_from_url(gh_url) or "",
                    title="GitHub context from Drips",
                    retrieval_metadata={"source": "drips_context"},
                )
            )

    # 2-5. Run all discovery sources in parallel
    async def run_discovery() -> tuple:
        tasks = []
        if title_phrase:
            tasks.append(_search_issues(client, f'"{title_phrase}" in:title is:closed', repo_qualifier))
        if keywords:
            kw = " ".join(keywords[:5])
            tasks.append(_search_issues(client, f"{kw} is:pr is:merged", repo_qualifier))
            tasks.append(_search_issues(client, f"{kw} is:issue state:closed", repo_qualifier))
        tasks.append(_search_commits(client, keywords, repo_qualifier))
        if client.token:
            tasks.append(_search_code(client, keywords, repo_qualifier, True))
        if owner and repo:
            tasks.append(_mine_discussions(client, owner, repo, keywords_set))
            tasks.append(_mine_wikis(client, owner, repo, keywords_set))
        return await asyncio.gather(*tasks, return_exceptions=True)

    results = await run_discovery()

    # Process issue/PR search results (first 3 may be list[dict])
    for i, r in enumerate(results):
        if isinstance(r, Exception):
            continue
        for it in (r if isinstance(r, list) else []):
            if isinstance(it, dict):
                u = it.get("html_url", "")
                if u and u not in seen_urls:
                    is_pr = "pull_request" in it
                    _add_unique(_candidate_from_item(it, CandidateType.PR if is_pr else CandidateType.ISSUE), candidates, seen_urls)
            elif isinstance(it, GitHubCandidate):
                _add_unique(it, candidates, seen_urls)

    return CandidateArtifacts(
        schema_version="1.0.0",
        run_id=issue.get("run_id", ""),
        issue_id=issue_id,
        candidates=candidates[:MAX_CANDIDATES_PER_ISSUE],
    )


async def run_miner(
    out_path: Path | None = None,
    run_id: str | None = None,
) -> int:
    """Run Stage C: mine GitHub candidates for each normalized issue."""
    run_id = run_id or generate_run_id()
    out_path = out_path or Path(os.environ.get("CRAWLEE_STORAGE_DIR", "./storage"))
    os.environ["CRAWLEE_STORAGE_DIR"] = str(out_path.resolve())

    from opencrawl.config import RATE_LIMIT_PROFILE
    from opencrawl.storage import rate_limit_profile

    token = os.environ.get("GITHUB_TOKEN")
    rpm, _ = rate_limit_profile(RATE_LIMIT_PROFILE)
    client = GitHubClient(
        token=token,
        cache_dir=out_path,
        requests_per_minute=rpm,
        rate_limit_profile=RATE_LIMIT_PROFILE,
    )

    logger.info("stage_c_start run_id=%s", run_id)

    try:
        in_dataset = await Dataset.open(name=dataset_name(STAGE_B_DATASET, run_id))
    except Exception as e:
        logger.error("stage_c_no_input run_id=%s error=%s", run_id, str(e))
        return 1

    out_dataset = await Dataset.open(name=dataset_name(STAGE_C_DATASET, run_id))

    items = []
    async for item in in_dataset.iterate_items():
        items.append(item)

    from opencrawl.config import ISSUE_BATCH_SIZE

    batch_size = ISSUE_BATCH_SIZE
    count = 0

    async def process_one(item: dict):
        try:
            artifacts = await mine_candidates_for_issue(client, item)
            artifacts.run_id = run_id
            await out_dataset.push_data(artifacts.model_dump(mode="json"))
            return 1
        except Exception as e:
            logger.warning("stage_c_item_failed issue_id=%s error=%s", item.get("issue_id"), str(e))
            return 0

    for i in range(0, len(items), batch_size):
        batch = items[i : i + batch_size]
        results = await asyncio.gather(*[process_one(it) for it in batch])
        count += sum(results)

    logger.info("stage_c_complete run_id=%s processed_count=%d", run_id, count)
    return 0
