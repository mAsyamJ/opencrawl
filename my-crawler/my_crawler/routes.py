import re
from urllib.parse import urljoin

from crawlee import Request
from crawlee.crawlers import PlaywrightCrawlingContext
from crawlee.router import Router

router = Router[PlaywrightCrawlingContext]()

BASE = "https://www.drips.network"
START = f"{BASE}/wave/stellar/issues"

# Drips issue detail pages look like /wave/stellar/issues/<uuid>
ISSUE_RE = re.compile(r"^/wave/stellar/issues/[^/?#]+")


async def _collect_issue_urls(ctx: PlaywrightCrawlingContext, limit: int = 50) -> list[str]:
    """
    Collect issue detail URLs from the issues listing page.
    Drips is JS-rendered and likely uses infinite scroll.
    We scroll until we have `limit` unique issue URLs (best-effort).
    """
    page = ctx.page
    seen: set[str] = set()

    # wait for initial render
    await page.wait_for_timeout(2500)

    for _ in range(30):
        hrefs = await page.eval_on_selector_all(
            "a[href]",
            "els => els.map(a => a.getAttribute('href')).filter(Boolean)"
        )

        for h in hrefs:
            if ISSUE_RE.match(h):
                seen.add(urljoin(BASE, h))

        if len(seen) >= limit:
            break

        # scroll down to trigger lazy loading
        await page.mouse.wheel(0, 3000)
        await page.wait_for_timeout(900)

    return list(seen)[:limit]


def _extract_first_github_link(hrefs: list[str]) -> str | None:
    for h in hrefs:
        if "github.com/" in h:
            # avoid generic github home / login links if possible
            if "github.com/login" in h:
                continue
            return h
    return None


@router.default_handler
async def handle_default(ctx: PlaywrightCrawlingContext) -> None:
    url = ctx.request.url

    # Only process the Issues listing page.
    if url.rstrip("/") == START.rstrip("/"):
        issue_urls = await _collect_issue_urls(ctx, limit=60)

        # enqueue each issue detail page with a label
        await ctx.add_requests([Request.from_url(u, label="ISSUE") for u in issue_urls])

        await ctx.push_data({
            "type": "list",
            "url": url,
            "found_issue_urls": len(issue_urls),
        })
        return

    # Do not crawl random pages (prevents wave/login/orgs/etc).
    await ctx.push_data({"type": "ignored", "url": url})


@router.handler("ISSUE")
async def handle_issue(ctx: PlaywrightCrawlingContext) -> None:
    page = ctx.page
    await page.wait_for_timeout(1500)

    # Basic robust extraction (you can tighten selectors later)
    title = await page.title()
    body_text = await page.inner_text("body")

    hrefs = await page.eval_on_selector_all("a[href]", "els => els.map(a => a.href)")
    github_url = _extract_first_github_link(hrefs)

    # Attempt to extract a more “issue-like” title from the page content
    # (page title can be generic sometimes)
    # Keep it best-effort.
    cleaned_title = title.strip()
    if cleaned_title.lower().endswith("drips"):
        cleaned_title = cleaned_title[:-5].strip()

    await ctx.push_data({
        "type": "issue",
        "drips_issue_url": ctx.request.url,
        "title": cleaned_title,
        "github_url": github_url,
        "body_snippet": body_text[:4000],
        "all_links_count": len(hrefs),
    })