"""External URL scraping for solution discovery (Stack Overflow, docs, etc.)."""

from opencrawl.scrape.external_scraper import run_external_scraper
from opencrawl.scrape.url_discovery import extract_external_urls, is_scrapeable_url

__all__ = [
    "run_external_scraper",
    "extract_external_urls",
    "is_scrapeable_url",
]
