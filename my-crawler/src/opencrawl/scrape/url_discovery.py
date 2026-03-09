"""Extract and classify external URLs from GitHub content."""

import re

EXTERNAL_URL_RE = re.compile(
    r"https?://(?:[a-zA-Z0-9.-]+\.)?"
    r"(?:stackoverflow\.com|stackexchange\.com|github\.io|docs\.|developer\.|readthedocs\.io|"
    r"medium\.com|dev\.to)[^\s<>\"'\)\]]+",
    re.I,
)

SCRAPEABLE_DOMAINS = frozenset(
    {"stackoverflow.com", "stackexchange.com", "docs.", "developer.", "readthedocs.io", "github.io"}
)


def extract_external_urls(text: str) -> list[str]:
    """Extract external solution URLs (Stack Overflow, docs, etc.) from text."""
    if not text:
        return []
    found = EXTERNAL_URL_RE.findall(text)
    seen = set()
    return [u for u in found if u not in seen and not seen.add(u)]


def is_scrapeable_url(url: str) -> bool:
    """Return True if URL is from a domain we scrape for solutions."""
    lower = url.lower()
    return any(d in lower for d in SCRAPEABLE_DOMAINS)
