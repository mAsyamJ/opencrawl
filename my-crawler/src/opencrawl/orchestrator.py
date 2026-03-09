"""Orchestrator for index build and solve runs."""

import asyncio
import logging
from pathlib import Path

from opencrawl.storage import generate_run_id, index_dir, index_path

logger = logging.getLogger(__name__)


async def run_index_build(
    wave: str = "stellar",
    out_path: Path | None = None,
    refresh: bool = True,
    concurrency_drips: int = 2,
    run_id: str | None = None,
    issue_limit: int | None = None,
    merge_existing: bool = True,
    skip_existing: bool | None = None,
) -> int:
    """Run Index Build pipeline: DripsIndexCrawler -> IssueIndexExporter."""
    run_id = run_id or generate_run_id()
    out_path = out_path or Path("./storage")
    idx_dir = index_dir(out_path, wave)
    idx_dir.mkdir(parents=True, exist_ok=True)

    from opencrawl.drips.index_crawler import run_index_crawler
    from opencrawl.index.exporter import run_issue_index_exporter

    _skip = skip_existing if skip_existing is not None else merge_existing
    rows = await run_index_crawler(
        wave=wave,
        out_path=out_path,
        issue_limit=issue_limit,
        concurrency_drips=concurrency_drips,
        run_id=run_id,
        skip_existing=_skip,
    )
    rc = await run_issue_index_exporter(idx_dir, run_id, rows, merge_existing=merge_existing)
    if rc != 0:
        return rc

    logger.info("index_build_complete run_id=%s wave=%s index_dir=%s row_count=%d", run_id, wave, idx_dir, len(rows))
    return 0


async def run_solve_pipeline(
    index_path_arg: Path | None = None,
    out_path: Path | None = None,
    wave: str = "stellar",
    max_issues: int | None = None,
    run_id: str | None = None,
    concurrency_github: int = 3,
    concurrency_analyzer: int = 5,
    rate_limit_profile: str = "balanced",
) -> int:
    """Run Solve pipeline: read index -> normalize -> mine -> analyze -> score -> export."""
    import os

    run_id = run_id or generate_run_id()
    out_path = out_path or Path("./storage")
    os.environ["CRAWLEE_STORAGE_DIR"] = str(out_path.resolve())

    idx_path = index_path_arg or index_path(out_path, wave)
    if not idx_path.exists():
        logger.error("solve_index_missing path=%s", idx_path)
        return 1

    logger.info("solve_pipeline_start run_id=%s index=%s max_issues=%s", run_id, idx_path, max_issues)

    from opencrawl.normalize.normalizer import run_normalizer_from_index
    from opencrawl.github.miner import run_miner
    from opencrawl.scrape.external_scraper import run_external_scraper
    from opencrawl.analyze.repo_analyzer import run_analyzer
    from opencrawl.score.scoring import run_scoring
    from opencrawl.export.exporter import run_exporter
    from opencrawl.config import SCRAPE_EXTERNAL

    if concurrency_github:
        os.environ["OPENCRAWL_CONCURRENCY_GITHUB"] = str(concurrency_github)
    if concurrency_analyzer:
        os.environ["OPENCRAWL_CANDIDATE_BATCH_SIZE"] = str(concurrency_analyzer)
    if rate_limit_profile:
        os.environ["OPENCRAWL_RATE_LIMIT_PROFILE"] = rate_limit_profile

    rc = await run_normalizer_from_index(idx_path, out_path, run_id, max_issues)
    if rc != 0:
        return rc
    rc = await run_miner(out_path=out_path, run_id=run_id)
    if rc != 0:
        return rc
    rc = await run_external_scraper(out_path=out_path, run_id=run_id, scrape_enabled=SCRAPE_EXTERNAL)
    if rc != 0:
        return rc
    rc = await run_analyzer(out_path=out_path, run_id=run_id)
    if rc != 0:
        return rc
    rc = await run_scoring(out_path=out_path, run_id=run_id)
    if rc != 0:
        return rc
    rc = await run_exporter(out_path=out_path, run_id=run_id)
    if rc != 0:
        return rc

    logger.info("solve_pipeline_complete run_id=%s", run_id)
    return 0
