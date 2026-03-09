"""Global GitHub search queue for rate-limit safety."""

import asyncio
import logging
from typing import Optional

from opencrawl.storage import rate_limit_profile

logger = logging.getLogger(__name__)

_search_semaphore: Optional[asyncio.Semaphore] = None
_profile: Optional[str] = None


def get_search_semaphore(profile: str = "balanced") -> asyncio.Semaphore:
    """Return global semaphore for GitHub search endpoints (1 concurrent by default)."""
    global _search_semaphore, _profile
    if _search_semaphore is None or _profile != profile:
        _profile = profile
        _search_semaphore = asyncio.Semaphore(1)
    return _search_semaphore


async def with_search_queue(coro):
    """Run coroutine with global search semaphore (serialize search requests)."""
    sem = get_search_semaphore()
    async with sem:
        return await coro
