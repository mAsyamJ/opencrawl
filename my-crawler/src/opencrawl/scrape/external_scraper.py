"""Playwright-based scraper for Stack Overflow, docs, and other external solution URLs."""

import asyncio
import logging
import os
import re
from pathlib import Path

from crawlee import ConcurrencySettings, Request
from crawlee.crawlers import PlaywrightCrawler, PlaywrightCrawlingContext
from crawlee.router import Router
from crawlee.storages import Dataset

from opencrawl.config import MAX_EXTERNAL_URLS_PER_RUN
from opencrawl.scrape.url_discovery import is_scrapeable_url
from opencrawl.storage import STAGE_CX_DATASET, dataset_name, generate_run_id

logger = logging.getLogger(__name__)

# Selectors for main content extraction
STACKOVERFLOW_SELECTORS = [
    "[itemprop='text']",
    ".post-text",
    ".answer",
    "#answers .answer",
    ".s-prose",
]
DOCS_SELECTORS = [
    "article",
    ".documentation",
    ".content",
    "main",
    "[role='main']",
    ".md-content",
    "#content",
]
GENERIC_SELECTORS = ["main", "article", ".content", "#content", "body"]


def _extract_text_from_page(page, url: str) -> str:
    """Extract main content text from page."""
    lower = url.lower()
    selectors = (
        STACKOVERFLOW_SELECTORS
        if "stackoverflow" in lower or "stackexchange" in lower
        else DOCS_SELECTORS
        if any(d in lower for d in ["docs.", "readthedocs", "developer."])
        else GENERIC_SELECTORS
    )
    for sel in selectors:
        try:
            loc = page.locator(sel)
            if loc.count() > 0:
                text = loc.first.inner_text(timeout=3000)
                if text and len(text.strip()) > 80:
                    return re.sub(r"\s+", " ", text.strip())[:2000]
        except Exception:
            continue
    try:
        body = page.locator("body").inner_text(timeout=2000)
        return re.sub(r"\s+", " ", body.strip())[:1500] if body else ""
    except Exception:
        return ""


def _build_router(run_id: str, results: dict):
    """Build router that extracts content and stores results."""
    router = Router[PlaywrightCrawlingContext]()

    @router.default_handler
    async def handle_page(ctx: PlaywrightCrawlingContext) -> None:
        url = ctx.request.url
        user_data = ctx.request.user_data or {}
        source_candidate_url = user_data.get("source_candidate_url", "")
        try:
            await ctx.page.wait_for_timeout(2000)
            snippet = _extract_text_from_page(ctx.page, url)
            if snippet:
                results[url] = {"snippet": snippet, "source_candidate_url": source_candidate_url}
        except Exception as e:
            logger.debug("scrape_failed url=%s error=%s", url[:80], str(e))

    return router


async def _scrape_urls(
    urls_with_sources: list[tuple[str, str]],
    storage_dir: Path,
) -> dict[str, dict]:
    """Scrape URLs and return {url: {snippet, source_candidate_url}}."""
    if not urls_with_sources:
        return {}

    results: dict[str, dict] = {}
    router = _build_router("", results)

    max_urls = min(len(urls_with_sources), MAX_EXTERNAL_URLS_PER_RUN)
    crawler = PlaywrightCrawler(
        request_handler=router,
        headless=True,
        max_requests_per_crawl=max_urls,
        max_request_retries=1,
        concurrency_settings=ConcurrencySettings(desired_concurrency=2, max_concurrency=2),
        abort_on_error=False,
    )

    requests = []
    for url, source in urls_with_sources:
        requests.append(
            Request.from_url(url, user_data={"source_candidate_url": source})
        )

    await crawler.run(requests)
    return results


async def run_external_scraper(
    out_path: Path | None = None,
    run_id: str | None = None,
    scrape_enabled: bool = True,
) -> int:
    """Run external scraper: read candidates, scrape external URLs, write snippets dataset."""
    if not scrape_enabled:
        logger.info("external_scraper_skipped scrape_disabled")
        return 0

    run_id = run_id or generate_run_id()
    out_path = out_path or Path(os.environ.get("CRAWLEE_STORAGE_DIR", "./storage"))
    os.environ["CRAWLEE_STORAGE_DIR"] = str(out_path.resolve())

    logger.info("external_scraper_start run_id=%s", run_id)

    try:
        cand_dataset = await Dataset.open(name=dataset_name("candidates", run_id))
    except Exception as e:
        logger.warning("external_scraper_no_input run_id=%s error=%s", run_id, str(e))
        return 0

    urls_with_sources: list[tuple[str, str]] = []
    seen_urls: set[str] = set()

    async for artifacts in cand_dataset.iterate_items():
        for c in artifacts.get("candidates", []):
            cand_url = c.get("url", "")
            for ext_url in c.get("external_urls", []) or []:
                if ext_url and ext_url not in seen_urls and is_scrapeable_url(ext_url):
                    seen_urls.add(ext_url)
                    urls_with_sources.append((ext_url, cand_url))

    if not urls_with_sources:
        logger.info("external_scraper_no_urls run_id=%s", run_id)
        return 0

    logger.info("external_scraper_scraping run_id=%s url_count=%d max=%d", run_id, len(urls_with_sources), MAX_EXTERNAL_URLS_PER_RUN)
    results = await _scrape_urls(urls_with_sources[:MAX_EXTERNAL_URLS_PER_RUN], out_path)

    out_dataset = await Dataset.open(name=dataset_name(STAGE_CX_DATASET, run_id))
    for url, data in results.items():
        await out_dataset.push_data({
            "external_url": url,
            "snippet": data.get("snippet", "")[:1000],
            "source_candidate_url": data.get("source_candidate_url", ""),
        })

    logger.info("external_scraper_complete run_id=%s scraped=%d", run_id, len(results))
    return 0
