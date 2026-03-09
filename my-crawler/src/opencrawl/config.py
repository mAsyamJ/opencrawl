"""Centralized configuration for OpenCrawl pipeline."""

import os


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def _bool_env(name: str, default: bool) -> bool:
    val = os.environ.get(name, "").lower()
    if val in ("1", "true", "yes"):
        return True
    if val in ("0", "false", "no"):
        return False
    return default


ISSUE_BATCH_SIZE = _int_env("OPENCRAWL_ISSUE_BATCH_SIZE", 4)
CANDIDATE_BATCH_SIZE = _int_env("OPENCRAWL_CANDIDATE_BATCH_SIZE", 5)
MAX_CANDIDATES_PER_ISSUE = _int_env("OPENCRAWL_MAX_CANDIDATES_PER_ISSUE", 5)
SCRAPE_EXTERNAL = _bool_env("OPENCRAWL_SCRAPE_EXTERNAL", True)
ENABLE_CODE_SEARCH = _bool_env("OPENCRAWL_ENABLE_CODE_SEARCH", True)
MAX_EXTERNAL_URLS_PER_RUN = _int_env("OPENCRAWL_MAX_EXTERNAL_URLS_PER_RUN", 100)

# Index build (unlimited scrape)
MAX_INDEX_REQUESTS_UNLIMITED = _int_env("OPENCRAWL_MAX_INDEX_REQUESTS", 500_000)
INDEX_CONVERGENCE_MAX_NO_NEW = _int_env("OPENCRAWL_INDEX_CONVERGENCE_MAX_NO_NEW", 20)
INDEX_SCROLL_WAIT_MS = _int_env("OPENCRAWL_INDEX_SCROLL_WAIT_MS", 1800)
INDEX_REQUEST_HANDLER_TIMEOUT_SECS = _int_env("OPENCRAWL_INDEX_REQUEST_HANDLER_TIMEOUT_SECS", 3600)

# Rate limit and concurrency
RATE_LIMIT_PROFILE = os.environ.get("OPENCRAWL_RATE_LIMIT_PROFILE", "balanced")
CONCURRENCY_DRIPS = _int_env("OPENCRAWL_CONCURRENCY_DRIPS", 2)
CONCURRENCY_GITHUB = _int_env("OPENCRAWL_CONCURRENCY_GITHUB", 3)
CONCURRENCY_ANALYZER = _int_env("OPENCRAWL_CONCURRENCY_ANALYZER", 5)
