"""DripsIndexCrawler (A1): crawl ALL Drips wave issues, extract full metadata and links."""

import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin

from crawlee import ConcurrencySettings, Request
from crawlee.crawlers import PlaywrightCrawler, PlaywrightCrawlingContext
from crawlee.router import Router
from crawlee.storages import Dataset

from opencrawl.config import (
    INDEX_CONVERGENCE_MAX_NO_NEW,
    INDEX_REQUEST_HANDLER_TIMEOUT_SECS,
    INDEX_SCROLL_WAIT_MS,
    MAX_INDEX_REQUESTS_UNLIMITED,
)
from opencrawl.drips.content_parser import parse_drips_issue_body
from opencrawl.index.exporter import load_existing_issue_urls
from opencrawl.models import IssueIndexRow, ScrapeMeta
from opencrawl.storage import STAGE_A_DATASET, content_hash, dataset_name, generate_run_id, index_dir

logger = logging.getLogger(__name__)

BASE = "https://www.drips.network"
SELECTOR_VERSION = "1"
ISSUE_RE = re.compile(r"^/wave/stellar/issues/[^/?#]+")
GITHUB_RE = re.compile(r"https?://(?:www\.)?github\.com/[^\s<>\"'\\)\\]]+", re.I)
DOCS_SPEC_RE = re.compile(
    r"https?://(?:[a-zA-Z0-9.-]+\.)?"
    r"(?:docs\.|readthedocs\.io|developer\.|spec\.|rfc-editor\.org|staging\.developers\.stellar\.org)[^\s<>\"'\\)\\]]*",
    re.I,
)
URL_RE = re.compile(r"https?://[^\s<>\"'\\)\\]]+", re.I)


def _extract_all_urls(text: str) -> list[str]:
    """Extract all HTTP(S) URLs from text."""
    if not text:
        return []
    found = URL_RE.findall(text)
    seen: set[str] = set()
    return [u for u in found if u not in seen and not seen.add(u)]


REPO_CONTEXT_RE = re.compile(r"^([\w][\w.-]*/[\w.-]+)$", re.MULTILINE)  # org/repo on its own line
POINTS_RE = re.compile(r"(?:^|\s)(\d+)\s*Points?(?:\s|$)|Total\s+(\d+)(?:\s|$)", re.I)
STATUS_RE = re.compile(r"\b(Not assigned|Assigned|Open|Closed)\b", re.I)
GITHUB_OWNER_REPO_RE = re.compile(r"github\.com[/:]([^/]+)/([^/\s?#]+)")


def _extract_metadata_from_page(
    full_page_text: str,
    issue_content: str,
    github_urls: list[str],
) -> tuple[str | None, str | None, str | None]:
    """Extract status, points, repo_context from page text.

    Uses full_page_text for status/points (sidebar). Prefers issue_content for repo_context.

    Returns:
        (status, points, repo_context)
    """
    status = None
    points = None
    repo_context = None

    for m in STATUS_RE.finditer(full_page_text):
        status = m.group(1)
        break

    for m in POINTS_RE.finditer(full_page_text):
        pts = m.group(1) or m.group(2)
        if pts:
            points = pts
            break

    for text in (issue_content, full_page_text):
        for m in REPO_CONTEXT_RE.finditer(text):
            repo_context = m.group(1)
            break
        if repo_context:
            break
    if not repo_context and github_urls:
        for url in github_urls:
            gm = GITHUB_OWNER_REPO_RE.search(url)
            if gm:
                repo_context = f"{gm.group(1)}/{gm.group(2)}"
                break

    return (status, points, repo_context)


def _classify_urls(urls: list[str]) -> tuple[list[str], list[str], list[str]]:
    """Classify into github_urls, docs_spec_urls, all_outbound_urls."""
    github_urls: list[str] = []
    docs_spec_urls: list[str] = []
    seen: set[str] = set()
    for u in urls:
        if "github.com/" in u and "github.com/login" not in u:
            if u not in seen:
                seen.add(u)
                github_urls.append(u)
        elif any(d in u.lower() for d in ["docs.", "readthedocs", "developer.", "spec.", "rfc-editor", "stellardevelopers"]):
            if u not in seen:
                seen.add(u)
                docs_spec_urls.append(u)
    all_outbound = list(dict.fromkeys(urls))
    return github_urls, docs_spec_urls, all_outbound


def _issue_uuid_from_url(url: str) -> str | None:
    """Extract issue UUID from Drips URL, e.g. .../issues/342e5ae6-5151-49b3-8282-f5ad5ec60558."""
    parts = url.rstrip("/").split("/")
    if len(parts) >= 1:
        last = parts[-1]
        if len(last) == 36 and last.count("-") == 4:
            return last
    return None


async def _extract_issue_content(page, drips_url: str) -> str:
    """Extract issue body from Drips page.

    Targets the issue detail element via view-transition-name: issue-{uuid} (from URL).
    Fallback to prose/markdown, then main, then body + parser.
    """
    uuid = _issue_uuid_from_url(drips_url)
    if uuid:
        try:
            loc = page.locator(f'[style*="view-transition-name: issue-{uuid}"]').first
            text = await loc.inner_text(timeout=2000)
            if text and len(text.strip()) > 100:
                return text
        except Exception:
            pass
    selectors = [
        "[class*='prose']",
        "[class*='Prose']",
        "[class*='markdown']",
        "[class*='Markdown']",
        "main",
        "article",
        "[role='main']",
    ]
    for selector in selectors:
        try:
            loc = page.locator(selector).first
            text = await loc.inner_text(timeout=2000)
            if text and len(text.strip()) > 200:
                return text
        except Exception:
            continue
    return await page.inner_text("body")


async def _collect_issue_urls_convergence(ctx: PlaywrightCrawlingContext, limit: int | None = None) -> list[str]:
    """Collect issue URLs by scrolling until convergence or limit reached.

    When limit is set: keep scrolling until we find enough URLs or hit max_iterations
    (do not converge early when below target). Uses scroll-to-bottom every few
    iterations to trigger lazy-load on infinite-scroll pages.
    """
    page = ctx.page
    seen: set[str] = set()
    no_new_count = 0
    max_no_new = INDEX_CONVERGENCE_MAX_NO_NEW
    # Scale iterations with limit: for limit=1000 we need many scroll cycles
    if limit is None:
        max_iterations = 1000
    else:
        max_iterations = min(1200, max(300, limit))
    scroll_px = 3000
    scroll_wait_ms = INDEX_SCROLL_WAIT_MS

    await page.wait_for_timeout(3000)

    for iteration in range(max_iterations):
        prev_size = len(seen)
        hrefs = await page.eval_on_selector_all(
            "a[href]",
            "els => els.map(a => a.getAttribute('href')).filter(Boolean)",
        )
        for h in hrefs:
            if ISSUE_RE.match(h):
                full_url = urljoin(BASE, h)
                seen.add(full_url)
        if len(seen) > prev_size:
            no_new_count = 0
        else:
            no_new_count += 1

        # Reached target limit
        if limit and len(seen) >= limit:
            logger.info("index_crawler limit_reached iteration=%d found=%d", iteration + 1, len(seen))
            break
        # Convergence: when no limit set, stop when no new URLs for N cycles
        # When limit IS set: never converge early (keep scrolling until limit or max_iterations)
        if limit is None and no_new_count >= max_no_new:
            logger.info(
                "index_crawler convergence at iteration %d found %d issue URLs",
                iteration + 1,
                len(seen),
            )
            break
        # When below limit and stagnant: extra scroll-to-bottom to trigger lazy load
        if limit and len(seen) < limit and no_new_count >= 5 and iteration % 10 == 9:
            await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            await page.wait_for_timeout(scroll_wait_ms * 2)

        # Scroll: alternate between incremental and scroll-to-bottom for lazy-load pages
        if iteration % 5 == 4:
            await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        else:
            await page.evaluate(f"window.scrollBy(0, {scroll_px})")
        await page.wait_for_timeout(scroll_wait_ms)

    return list(seen)[:limit] if limit else list(seen)


def _build_router(run_id: str, wave: str, ds_name: str, issue_limit: int | None, existing_urls: set[str]):
    """Build router for index crawler."""
    router = Router[PlaywrightCrawlingContext]()
    start_url = f"{BASE}/wave/{wave}/issues"

    @router.default_handler
    async def handle_default(ctx: PlaywrightCrawlingContext) -> None:
        url = ctx.request.url
        if url.rstrip("/") == start_url.rstrip("/"):
            issue_urls = await _collect_issue_urls_convergence(ctx, limit=issue_limit)
            to_scrape = [u for u in issue_urls if u not in existing_urls]
            skipped = len(issue_urls) - len(to_scrape)
            logger.info(
                "index_crawler_listing found=%d to_scrape=%d skipped=%d existing_in_index=%d",
                len(issue_urls), len(to_scrape), skipped, len(existing_urls),
            )
            await ctx.add_requests([Request.from_url(u, label="ISSUE") for u in to_scrape])
            dataset = await Dataset.open(name=ds_name)
            await dataset.push_data({"type": "list", "url": url, "found_issue_urls": len(issue_urls), "to_scrape": len(to_scrape), "skipped": skipped})
            return
        dataset = await Dataset.open(name=ds_name)
        await dataset.push_data({"type": "ignored", "url": url})

    @router.handler("ISSUE")
    async def handle_issue(ctx: PlaywrightCrawlingContext) -> None:
        page = ctx.page
        await page.wait_for_timeout(1500)

        drips_url = ctx.request.url
        title = await page.title()
        body_text = await _extract_issue_content(page, drips_url)

        parsed = parse_drips_issue_body(body_text)
        cleaned_body = parsed["description"]

        cleaned_title = title.strip()
        if parsed.get("title_override"):
            cleaned_title = parsed["title_override"]
        elif cleaned_title.lower().endswith("drips"):
            cleaned_title = cleaned_title[:-5].strip()

        full_page_text = await page.inner_text("body")
        hrefs = await page.eval_on_selector_all("a[href]", "els => els.map(a => a.href)")
        hrefs = [h for h in hrefs if h and isinstance(h, str)]
        github_urls, docs_spec_urls, all_outbound = _classify_urls(hrefs)
        status, points, repo_context = _extract_metadata_from_page(
            full_page_text, body_text or cleaned_body, github_urls
        )
        body_urls = _extract_all_urls(body_text if body_text else cleaned_body)
        for u in body_urls:
            if u not in all_outbound:
                all_outbound.append(u)
        github_from_body = [u for u in body_urls if "github.com/" in u and "github.com/login" not in u]
        for u in github_from_body:
            if u not in github_urls:
                github_urls.append(u)
        docs_from_body = [u for u in body_urls if any(d in u.lower() for d in ["docs.", "readthedocs", "developer.", "stellardevelopers"])]
        for u in docs_from_body:
            if u not in docs_spec_urls:
                docs_spec_urls.append(u)

        scrape_ts = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        body_hash = content_hash(cleaned_body)
        scrape_meta = ScrapeMeta(
            selector_version=SELECTOR_VERSION,
            scrape_timestamp=scrape_ts,
            content_hash=body_hash,
        )

        row = IssueIndexRow(
            schema_version="2.0.0",
            run_id=run_id,
            drips_issue_url=drips_url,
            issue_id=content_hash(drips_url),
            title=cleaned_title,
            status=status,
            points=points,
            repo_context=repo_context,
            description=cleaned_body[:50000],
            body_hash=body_hash,
            github_urls=github_urls,
            docs_spec_urls=docs_spec_urls,
            all_outbound_urls=all_outbound,
            scrape_meta=scrape_meta,
        )
        dataset = await Dataset.open(name=ds_name)
        await dataset.push_data(row.model_dump(mode="json"))

    return router


async def run_index_crawler(
    wave: str = "stellar",
    out_path: Path | None = None,
    issue_limit: int | None = None,
    concurrency_drips: int = 2,
    run_id: str | None = None,
    skip_existing: bool = True,
) -> list[dict]:
    """Crawl Drips wave and return list of IssueIndexRow dicts.

    Returns:
        List of IssueIndexRow as dicts for the exporter.
    """
    run_id = run_id or generate_run_id()
    out_path = out_path or Path(os.environ.get("CRAWLEE_STORAGE_DIR", "./storage"))
    os.environ["CRAWLEE_STORAGE_DIR"] = str(out_path.resolve())
    ds_name = dataset_name(STAGE_A_DATASET, run_id)
    idx_dir = index_dir(out_path, wave)
    existing_urls = load_existing_issue_urls(idx_dir) if skip_existing else set()

    router = _build_router(run_id, wave, ds_name, issue_limit, existing_urls)
    max_requests = (issue_limit + 1) if issue_limit else MAX_INDEX_REQUESTS_UNLIMITED
    crawler = PlaywrightCrawler(
        request_handler=router,
        headless=True,
        max_requests_per_crawl=max_requests,
        max_request_retries=5,
        request_handler_timeout=timedelta(seconds=INDEX_REQUEST_HANDLER_TIMEOUT_SECS),
        concurrency_settings=ConcurrencySettings(desired_concurrency=concurrency_drips, max_concurrency=concurrency_drips),
        abort_on_error=False,
    )

    start = f"{BASE}/wave/{wave}/issues"
    await crawler.run([start])

    rows: list[dict] = []
    dataset = await Dataset.open(name=ds_name)
    async for item in dataset.iterate_items():
        if item.get("type") == "issue" or "drips_issue_url" in item:
            if "drips_issue_url" in item:
                rows.append(item)
    logger.info("index_crawler_complete run_id=%s wave=%s row_count=%d", run_id, wave, len(rows))
    return rows
