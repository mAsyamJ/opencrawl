"""CLI entry point for OpenCrawl pipeline."""

import argparse
import asyncio
import os
import sys
from pathlib import Path

from opencrawl.logging_config import configure_logging
from opencrawl.storage import generate_run_id


def _ensure_src_in_path() -> None:
    """Ensure src/ is in sys.path for development."""
    project_root = Path(__file__).resolve().parent.parent.parent
    src = project_root / "src"
    if src.exists() and str(src) not in sys.path:
        sys.path.insert(0, str(src))


def cmd_index(args: argparse.Namespace) -> int:
    """Run Index Build pipeline (Drips -> Issue Index)."""
    _ensure_src_in_path()
    from opencrawl.orchestrator import run_index_build
    from opencrawl.config import CONCURRENCY_DRIPS

    concurrency = getattr(args, "concurrency_drips", None) or CONCURRENCY_DRIPS
    return asyncio.run(run_index_build(
        wave=args.wave,
        out_path=Path(args.out),
        refresh=getattr(args, "refresh", True),
        concurrency_drips=concurrency,
        run_id=getattr(args, "run_id", None) or generate_run_id(),
        issue_limit=getattr(args, "limit", None),
        merge_existing=not getattr(args, "no_merge", False),
        skip_existing=not getattr(args, "scrape_all", False),
    ))


def cmd_solve(args: argparse.Namespace) -> int:
    """Run Solve pipeline (read index -> mine -> analyze -> score -> export)."""
    _ensure_src_in_path()
    from opencrawl.orchestrator import run_solve_pipeline
    from opencrawl.config import CONCURRENCY_GITHUB, CONCURRENCY_ANALYZER, RATE_LIMIT_PROFILE

    index_path_arg = Path(args.index) if getattr(args, "index", None) else None
    return asyncio.run(run_solve_pipeline(
        index_path_arg=index_path_arg,
        out_path=Path(args.out),
        wave=args.wave,
        max_issues=getattr(args, "max_issues", None),
        run_id=args.run_id or generate_run_id(),
        concurrency_github=getattr(args, "concurrency_github", None) or CONCURRENCY_GITHUB,
        concurrency_analyzer=getattr(args, "concurrency_analyzer", None) or CONCURRENCY_ANALYZER,
        rate_limit_profile=getattr(args, "rate_limit_profile", "balanced") or RATE_LIMIT_PROFILE,
    ))


def cmd_run(args: argparse.Namespace) -> int:
    """Run pipeline: index (optional) + solve, or legacy stages."""
    _ensure_src_in_path()
    # New flow: index + solve (--no-refresh-index default, --refresh-index to rebuild)
    stages = getattr(args, "stages", None)
    if stages is None:
        from opencrawl.cli import _run_combined
        return asyncio.run(_run_combined(args))
    from opencrawl.cli import _run_pipeline
    return asyncio.run(_run_pipeline(args))


def cmd_drips(args: argparse.Namespace) -> int:
    """Run Stage A only."""
    _ensure_src_in_path()
    from opencrawl.drips.extractor import run_drips_extractor

    return asyncio.run(run_drips_extractor(
        wave=args.wave,
        out_path=Path(args.out),
        limit=args.limit,
        run_id=getattr(args, "run_id", None) or generate_run_id(),
    ))


def cmd_normalize(args: argparse.Namespace) -> int:
    """Run Stage B only."""
    _ensure_src_in_path()
    from opencrawl.normalize.normalizer import run_normalizer

    return asyncio.run(run_normalizer(
        out_path=Path(args.out),
        run_id=args.run_id or generate_run_id(),
    ))


def cmd_github(args: argparse.Namespace) -> int:
    """Run Stage C only."""
    _ensure_src_in_path()
    from opencrawl.github.miner import run_miner

    return asyncio.run(run_miner(
        out_path=Path(args.out),
        run_id=args.run_id or generate_run_id(),
    ))


def cmd_analyze(args: argparse.Namespace) -> int:
    """Run Stage D only."""
    _ensure_src_in_path()
    from opencrawl.analyze.repo_analyzer import run_analyzer

    return asyncio.run(run_analyzer(
        out_path=Path(args.out),
        run_id=args.run_id or generate_run_id(),
    ))


def cmd_external(args: argparse.Namespace) -> int:
    """Run external scraper stage (Cx)."""
    _ensure_src_in_path()
    from opencrawl.scrape.external_scraper import run_external_scraper

    from opencrawl.config import SCRAPE_EXTERNAL

    return asyncio.run(
        run_external_scraper(
            out_path=Path(args.out),
            run_id=args.run_id or generate_run_id(),
            scrape_enabled=SCRAPE_EXTERNAL,
        )
    )


def cmd_score(args: argparse.Namespace) -> int:
    """Run Stage E only."""
    _ensure_src_in_path()
    from opencrawl.score.scoring import run_scoring

    return asyncio.run(run_scoring(
        out_path=Path(args.out),
        run_id=args.run_id or generate_run_id(),
    ))


def cmd_export(args: argparse.Namespace) -> int:
    """Run Stage F only."""
    _ensure_src_in_path()
    from opencrawl.export.exporter import run_exporter

    return asyncio.run(run_exporter(
        out_path=Path(args.out),
        run_id=args.run_id or generate_run_id(),
    ))


async def _run_pipeline(args: argparse.Namespace) -> int:
    """Execute pipeline stages in order (A,B,C,Cx,D,E,F)."""
    from opencrawl.drips.extractor import run_drips_extractor
    from opencrawl.normalize.normalizer import run_normalizer
    from opencrawl.github.miner import run_miner
    from opencrawl.scrape.external_scraper import run_external_scraper
    from opencrawl.analyze.repo_analyzer import run_analyzer
    from opencrawl.score.scoring import run_scoring
    from opencrawl.export.exporter import run_exporter

    from opencrawl.config import SCRAPE_EXTERNAL

    out_path = Path(args.out)
    run_id = generate_run_id()
    stages = [s.strip().upper() for s in (args.stages or "A,B,C,Cx,D,E,F").split(",")]

    stage_handlers = {
        "A": lambda: run_drips_extractor(wave=args.wave, out_path=out_path, limit=args.limit, run_id=run_id),
        "B": lambda: run_normalizer(out_path=out_path, run_id=run_id),
        "C": lambda: run_miner(out_path=out_path, run_id=run_id),
        "CX": lambda: run_external_scraper(out_path=out_path, run_id=run_id, scrape_enabled=SCRAPE_EXTERNAL),
        "D": lambda: run_analyzer(out_path=out_path, run_id=run_id),
        "E": lambda: run_scoring(out_path=out_path, run_id=run_id),
        "F": lambda: run_exporter(out_path=out_path, run_id=run_id),
    }

    for stage_id in stages:
        if stage_id not in stage_handlers:
            print(f"Unknown stage: {stage_id}", file=sys.stderr)
            return 1
        try:
            rc = await stage_handlers[stage_id]()
            if rc != 0:
                return rc
        except Exception as e:
            print(f"Stage {stage_id} failed: {e}", file=sys.stderr)
            return 1

    print(f"Pipeline completed. run_id={run_id}")
    return 0


async def _run_combined(args: argparse.Namespace) -> int:
    """Run combined index (optional) + solve pipeline."""
    from opencrawl.orchestrator import run_index_build, run_solve_pipeline
    from opencrawl.storage import index_path
    from opencrawl.config import CONCURRENCY_DRIPS, CONCURRENCY_GITHUB, CONCURRENCY_ANALYZER, RATE_LIMIT_PROFILE

    out_path = Path(args.out)
    wave = args.wave
    run_id = generate_run_id()
    refresh = getattr(args, "refresh_index", False)
    max_issues = getattr(args, "max_issues", None)
    limit = getattr(args, "limit", None)
    issue_limit = limit or max_issues  # Use --limit (index) or --max-issues when refreshing
    profile = getattr(args, "rate_limit_profile", "balanced") or RATE_LIMIT_PROFILE

    if refresh:
        rc = await run_index_build(
            wave=wave,
            out_path=out_path,
            refresh=True,
            concurrency_drips=CONCURRENCY_DRIPS,
            run_id=run_id,
            issue_limit=issue_limit,
            skip_existing=not getattr(args, "scrape_all", False),
        )
        if rc != 0:
            return rc

    idx_path = index_path(out_path, wave)
    return await run_solve_pipeline(
        index_path_arg=idx_path,
        out_path=out_path,
        wave=wave,
        max_issues=max_issues,
        run_id=run_id,
        concurrency_github=CONCURRENCY_GITHUB,
        concurrency_analyzer=CONCURRENCY_ANALYZER,
        rate_limit_profile=profile,
    )


def main() -> int:
    """Main CLI entry."""
    parser = argparse.ArgumentParser(
        prog="opencrawl",
        description="OpenCrawl: evidence-driven issue-to-solution discovery pipeline",
    )
    parser.add_argument("--json-logs", action="store_true", help="Output structured JSON logs")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # index (Index Build pipeline)
    index_parser = subparsers.add_parser("index", help="Build canonical Issue Index from Drips")
    index_parser.add_argument("--wave", default="stellar", help="Wave name")
    index_parser.add_argument("--refresh", action="store_true", help="Refresh/rebuild index")
    index_parser.add_argument("--out", default="./storage")
    index_parser.add_argument("--concurrency-drips", type=int, default=None)
    index_parser.add_argument("--limit", type=int, default=None, help="Max issues (default: all)")
    index_parser.add_argument("--no-merge", action="store_true", help="Replace index (default: merge new with existing)")
    index_parser.add_argument(
        "--scrape-all",
        action="store_true",
        help="Scrape all issues found (do not skip URLs already in index). Default: only scrape new URLs.",
    )
    index_parser.set_defaults(func=cmd_index)

    # solve (Solve pipeline - reads index)
    solve_parser = subparsers.add_parser("solve", help="Solve run: read index, mine candidates, export results")
    solve_parser.add_argument("--index", default=None, help="Path to issues_index.csv (default: storage/index/<wave>/)")
    solve_parser.add_argument("--max-issues", type=int, default=None)
    solve_parser.add_argument("--wave", default="stellar")
    solve_parser.add_argument("--out", default="./storage")
    solve_parser.add_argument("--run-id", default=None)
    solve_parser.add_argument("--concurrency-github", type=int, default=None)
    solve_parser.add_argument("--concurrency-analyzer", type=int, default=None)
    solve_parser.add_argument("--rate-limit-profile", default="balanced", choices=["conservative", "balanced"])
    solve_parser.set_defaults(func=cmd_solve)

    # run (combined: optional index refresh + solve)
    run_parser = subparsers.add_parser("run", help="Run full pipeline or selected stages")
    run_parser.add_argument("--wave", default="stellar", help="Wave name (default: stellar)")
    run_parser.add_argument("--out", default="./storage", help="Output/storage directory")
    run_parser.add_argument("--limit", type=int, default=None, help="Max issues to process (Stage A)")
    run_parser.add_argument("--refresh-index", action="store_true", help="Rebuild index before solve")
    run_parser.add_argument("--no-refresh-index", action="store_true", help="Skip Drips crawl, use existing index (default)")
    run_parser.add_argument("--scrape-all", action="store_true", help="When refreshing index: scrape all issues found (do not skip URLs already in index)")
    run_parser.add_argument("--max-issues", type=int, default=None, help="Max issues for solve run")
    run_parser.add_argument("--rate-limit-profile", default="balanced", choices=["conservative", "balanced"])
    run_parser.add_argument(
        "--stages",
        default=None,
        help="Comma-separated stages A,B,C,Cx,D,E,F (Cx=external scraper)",
    )
    run_parser.set_defaults(func=cmd_run)

    # drips
    drips_parser = subparsers.add_parser("drips", help="Run Stage A: Drips extractor")
    drips_parser.add_argument("--wave", default="stellar")
    drips_parser.add_argument("--out", default="./storage")
    drips_parser.add_argument("--limit", type=int, default=None)
    drips_parser.add_argument("--run-id", default=None, help="Run ID for dataset naming")
    drips_parser.set_defaults(func=cmd_drips)

    # normalize
    norm_parser = subparsers.add_parser("normalize", help="Run Stage B: Normalizer")
    norm_parser.add_argument("--out", default="./storage")
    norm_parser.add_argument("--run-id", default=None, help="Use existing run (reads drips_raw_<run_id>)")
    norm_parser.set_defaults(func=cmd_normalize)

    # github
    gh_parser = subparsers.add_parser("github", help="Run Stage C: GitHub miner")
    gh_parser.add_argument("--out", default="./storage")
    gh_parser.add_argument("--run-id", default=None)
    gh_parser.set_defaults(func=cmd_github)

    # external
    external_parser = subparsers.add_parser("external", help="Run Stage Cx: External URL scraper")
    external_parser.add_argument("--out", default="./storage")
    external_parser.add_argument("--run-id", default=None)
    external_parser.set_defaults(func=cmd_external)

    # analyze
    analyze_parser = subparsers.add_parser("analyze", help="Run Stage D: Repo analyzer")
    analyze_parser.add_argument("--out", default="./storage")
    analyze_parser.add_argument("--run-id", default=None)
    analyze_parser.set_defaults(func=cmd_analyze)

    # score
    score_parser = subparsers.add_parser("score", help="Run Stage E: Scoring engine")
    score_parser.add_argument("--out", default="./storage")
    score_parser.add_argument("--run-id", default=None)
    score_parser.set_defaults(func=cmd_score)

    # export
    export_parser = subparsers.add_parser("export", help="Run Stage F: Exporter")
    export_parser.add_argument("--out", default="./storage")
    export_parser.add_argument("--run-id", default=None)
    export_parser.set_defaults(func=cmd_export)

    args = parser.parse_args()
    configure_logging(use_json=getattr(args, "json_logs", False))
    out_dir = getattr(args, "out", "./storage")
    os.environ["CRAWLEE_STORAGE_DIR"] = str(Path(out_dir).resolve())

    return args.func(args)
