"""Stage A: Drips extractor with network hooks and DOM fallback."""

import logging
import os
import re
from pathlib import Path
from urllib.parse import urljoin

from crawlee import ConcurrencySettings, Request
from crawlee.crawlers import PlaywrightCrawler, PlaywrightCrawlingContext
from crawlee.router import Router
from crawlee.storages import Dataset

from opencrawl.models import DripsIssueRaw, FailureMetadata
from opencrawl.storage import STAGE_A_DATASET, dataset_name, generate_run_id

logger = logging.getLogger(__name__)

BASE = "https://www.drips.network"
ISSUE_RE = re.compile(r"^/wave/stellar/issues/[^/?#]+")


def _extract_github_urls(hrefs: list[str]) -> list[str]:
    """Extract all github.com links (excluding login)."""
    urls = []
    seen = set()
    for h in hrefs:
        if "github.com/" in h and "github.com/login" not in h:
            if h not in seen:
                seen.add(h)
                urls.append(h)
    return urls


async def _collect_issue_urls(ctx: PlaywrightCrawlingContext, limit: int = 100) -> list[str]:
    """Collect issue detail URLs from listing page with infinite scroll."""
    page = ctx.page
    seen: set[str] = set()

    await page.wait_for_timeout(2500)

    for _ in range(30):
        hrefs = await page.eval_on_selector_all(
            "a[href]",
            "els => els.map(a => a.getAttribute('href')).filter(Boolean)",
        )
        for h in hrefs:
            if ISSUE_RE.match(h):
                seen.add(urljoin(BASE, h))
        if len(seen) >= limit:
            break
        await page.mouse.wheel(0, 3000)
        await page.wait_for_timeout(900)

    return list(seen)[:limit]


def _build_router(run_id: str, issue_limit: int = 100):
    """Build router with handlers that write to run-specific dataset."""
    router = Router[PlaywrightCrawlingContext]()
    start_url = f"{BASE}/wave/stellar/issues"
    ds_name = dataset_name(STAGE_A_DATASET, run_id)

    @router.default_handler
    async def handle_default(ctx: PlaywrightCrawlingContext) -> None:
        url = ctx.request.url
        if url.rstrip("/") == start_url.rstrip("/"):
            issue_urls = await _collect_issue_urls(ctx, limit=issue_limit)
            await ctx.add_requests([Request.from_url(u, label="ISSUE") for u in issue_urls])
            dataset = await Dataset.open(name=ds_name)
            await dataset.push_data({"type": "list", "url": url, "found_issue_urls": len(issue_urls)})
            return
        dataset = await Dataset.open(name=ds_name)
        await dataset.push_data({"type": "ignored", "url": url})

    @router.handler("ISSUE")
    async def handle_issue(ctx: PlaywrightCrawlingContext) -> None:
        page = ctx.page
        await page.wait_for_timeout(1500)

        title = await page.title()
        body_text = await page.inner_text("body")
        hrefs = await page.eval_on_selector_all("a[href]", "els => els.map(a => a.href)")
        github_urls = _extract_github_urls(hrefs)

        cleaned_title = title.strip()
        if cleaned_title.lower().endswith("drips"):
            cleaned_title = cleaned_title[:-5].strip()

        raw = DripsIssueRaw(
            schema_version="1.0.0",
            run_id=run_id,
            url=ctx.request.url,
            drips_issue_url=ctx.request.url,
            title=cleaned_title,
            body_snippet=body_text[:4000],
            github_context_urls=github_urls,
            github_url=github_urls[0] if github_urls else None,
            all_links_count=len(hrefs),
        )
        dataset = await Dataset.open(name=ds_name)
        await dataset.push_data(raw.model_dump(mode="json"))

    return router


async def _run_with_network_hooks(
    storage_dir: Path,
    run_id: str,
    limit: int | None,
) -> int:
    """Run crawler with DOM fallback (network observation can be added via page.route)."""
    os.environ["CRAWLEE_STORAGE_DIR"] = str(storage_dir.resolve())

    from crawlee.storages import Dataset

    ds_name = dataset_name(STAGE_A_DATASET, run_id)
    router = _build_router(run_id, issue_limit=limit or 100)

    crawler = PlaywrightCrawler(
        request_handler=router,
        headless=True,
        max_requests_per_crawl=limit or 100,
        max_request_retries=5,
        concurrency_settings=ConcurrencySettings(desired_concurrency=2, max_concurrency=2),
        abort_on_error=False,
    )

    @crawler.failed_request_handler
    async def on_failed_request(ctx: PlaywrightCrawlingContext, error: Exception) -> None:
        url = ctx.request.url
        err_msg = str(error)
        status = getattr(error, "status_code", None) or "unknown"
        logger.warning("issue_failed url=%s status=%s error=%s", url, status, err_msg[:100])
        failure = FailureMetadata(
            stage="A",
            error_type=type(error).__name__,
            error_message=err_msg[:500],
            retry_count=getattr(ctx.request, "retry_count", 0),
        )
        raw = DripsIssueRaw(
            type="issue_failed",
            schema_version="1.0.0",
            run_id=run_id,
            url=url,
            drips_issue_url=url,
            title="",
            body_snippet="",
            failure_metadata=failure,
        )
        dataset = await Dataset.open(name=ds_name)
        await dataset.push_data(raw.model_dump(mode="json"))

    start = f"{BASE}/wave/stellar/issues"
    await crawler.run([start])

    dataset = await Dataset.open(name=dataset_name(STAGE_A_DATASET, run_id))
    count = 0
    async for item in dataset.iterate_items():
        if item.get("type") == "issue":
            count += 1
    logger.info("stage_a_complete run_id=%s issue_count=%d", run_id, count)
    return 0


async def run_drips_extractor(
    wave: str = "stellar",
    out_path: Path | None = None,
    limit: int | None = None,
    run_id: str | None = None,
) -> int:
    """Run Stage A: extract issues from Drips Wave."""
    run_id = run_id or generate_run_id()
    out_path = out_path or Path(os.environ.get("CRAWLEE_STORAGE_DIR", "./storage"))
    logger.info("stage_a_start run_id=%s wave=%s limit=%s", run_id, wave, limit)

    try:
        return await _run_with_network_hooks(out_path, run_id, limit)
    except Exception as e:
        logger.exception("stage_a_failed run_id=%s error=%s", run_id, str(e))
        return 1
