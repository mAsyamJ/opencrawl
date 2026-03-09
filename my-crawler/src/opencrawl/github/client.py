"""Throttled GitHub HTTP client with caching (ETag/Last-Modified) and backoff."""

import asyncio
import hashlib
import json
import logging
import time
from pathlib import Path
from typing import Any

import httpx

logger = logging.getLogger(__name__)

# Rate limits: unauthenticated 60/hr, 10/min for search; authenticated 30/min search
# Code search: 10 req/min (separate bucket, requires auth)
REQUESTS_PER_MINUTE = 10
CODE_SEARCH_REQUESTS_PER_MINUTE = 10
MAX_CONCURRENT = 2
MAX_CONCURRENT_WITH_TOKEN = 5
CIRCUIT_BREAKER_THRESHOLD = 5


def _rate_limit_from_profile(profile: str) -> tuple[int, int]:
    """Get RPM from profile via storage.rate_limit_profile."""
    from opencrawl.storage import rate_limit_profile
    return rate_limit_profile(profile)


class GitHubClient:
    """Rate-limited GitHub API client with ETag/Last-Modified caching."""

    def __init__(
        self,
        token: str | None = None,
        cache_dir: Path | None = None,
        requests_per_minute: int | None = None,
        rate_limit_profile: str = "balanced",
    ):
        self.token = token
        self.cache_dir = cache_dir
        rpm, code_rpm = _rate_limit_from_profile(rate_limit_profile)
        self.requests_per_minute = requests_per_minute if requests_per_minute is not None else rpm
        self._code_search_rpm = code_rpm
        concurrent = MAX_CONCURRENT_WITH_TOKEN if token else MAX_CONCURRENT
        self._semaphore = asyncio.Semaphore(concurrent)
        self._min_interval = 60.0 / self.requests_per_minute
        self._code_search_interval = 60.0 / self._code_search_rpm
        self._last_request_time = 0.0
        self._last_code_search_time = 0.0
        self._fail_count = 0
        self._circuit_open = False

    def _cache_key(self, url: str, params: dict | None = None) -> str:
        content = url + (json.dumps(params, sort_keys=True) if params else "")
        return f"gh_{hashlib.sha256(content.encode()).hexdigest()[:24]}"

    def _cache_path(self, key: str) -> Path | None:
        if not self.cache_dir:
            return None
        d = self.cache_dir / "github_cache"
        d.mkdir(parents=True, exist_ok=True)
        return d / f"{key}.json"

    def _load_cache_meta(self, cache_path: Path) -> tuple[Any, str | None, str | None]:
        """Load cached body, etag, last_modified. Handles legacy plain JSON cache."""
        if not cache_path or not cache_path.exists():
            return (None, None, None)
        try:
            raw = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and "body" in raw:
                return (raw.get("body"), raw.get("etag") or None, raw.get("last_modified") or None)
            return (raw, None, None)
        except Exception:
            return (None, None, None)

    def _save_cache(self, cache_path: Path | None, data: Any, etag: str | None = None, last_modified: str | None = None) -> None:
        if not cache_path:
            return
        try:
            payload = {"body": data, "etag": etag, "last_modified": last_modified}
            cache_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    async def _throttle(self) -> None:
        now = time.monotonic()
        elapsed = now - self._last_request_time
        if elapsed < self._min_interval:
            await asyncio.sleep(self._min_interval - elapsed)
        self._last_request_time = time.monotonic()

    async def get(self, url: str, params: dict | None = None) -> dict[str, Any] | None:
        """GET with ETag/Last-Modified cache, throttle, and backoff."""
        if self._circuit_open:
            logger.warning("circuit_open url=%s", url)
            return None

        cache_key = self._cache_key(url, params)
        cache_path = self._cache_path(cache_key)
        cached_body, cached_etag, cached_lm = self._load_cache_meta(cache_path)
        if cached_body is not None and cached_etag is None and cached_lm is None:
            return cached_body

        async with self._semaphore:
            await self._throttle()
            headers = {"Accept": "application/vnd.github.v3+json"}
            if self.token:
                headers["Authorization"] = f"Bearer {self.token}"
            if cached_etag:
                headers["If-None-Match"] = cached_etag
            if cached_lm:
                headers["If-Modified-Since"] = cached_lm

            for attempt in range(4):
                try:
                    async with httpx.AsyncClient(timeout=30.0) as client:
                        resp = await client.get(url, params=params, headers=headers)
                    if resp.status_code == 304 and cached_body is not None:
                        return cached_body
                    if resp.status_code == 200:
                        self._fail_count = 0
                        data = resp.json()
                        etag = resp.headers.get("ETag") or ""
                        lm = resp.headers.get("Last-Modified") or ""
                        self._save_cache(cache_path, data, etag, lm)
                        return data
                    if resp.status_code in (403, 429):
                        self._fail_count += 1
                        if self._fail_count >= CIRCUIT_BREAKER_THRESHOLD:
                            self._circuit_open = True
                        retry_after = int(resp.headers.get("Retry-After", 60))
                        logger.warning("rate_limited status=%s retry_after=%s", resp.status_code, retry_after)
                        await asyncio.sleep(min(retry_after, 120))
                        continue
                    logger.warning("github_api_error url=%s status=%s", url, resp.status_code)
                    return cached_body if resp.status_code == 404 and cached_body else None
                except httpx.HTTPError as e:
                    logger.warning("http_error url=%s error=%s", url, str(e))
                    await asyncio.sleep(2 ** attempt)
            return cached_body

    async def get_code_search(self, url: str, params: dict | None = None) -> dict[str, Any] | None:
        """GET for code search endpoint - uses stricter rate limit (10 req/min)."""
        if "search/code" not in url:
            return await self.get(url, params)
        # Code search has separate rate limit
        now = time.monotonic()
        elapsed = now - self._last_code_search_time
        if elapsed < self._code_search_interval:
            await asyncio.sleep(self._code_search_interval - elapsed)
        self._last_code_search_time = time.monotonic()
        result = await self.get(url, params)
        return result
