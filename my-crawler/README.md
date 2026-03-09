# OpenCrawl

Evidence-driven issue-to-solution discovery pipeline for Drips Wave. Non-LLM only: classical IR/ML, TF-IDF, static analysis. Every issue→candidate mapping includes auditable evidence.

## Quickstart

```bash
# Install (uses uv)
uv sync

# Index build (fetch all Drips issues)
uv run opencrawl index --wave stellar --refresh --out ./storage

# Solve run (use existing index)
uv run opencrawl solve --index storage/index/stellar/issues_index.csv --max-issues 10 --out ./storage

# Full run with index refresh
uv run opencrawl run --wave stellar --refresh-index --out ./storage

# Fast run (no Drips crawl, use cached index)
uv run opencrawl run --wave stellar --no-refresh-index --max-issues 5 --out ./storage


# Index build
uv run opencrawl index --wave stellar --refresh --out ./storage
uv run opencrawl index --wave stellar --limit 5

# Solve run
uv run opencrawl solve --index storage/index/stellar/issues_index.csv --max-issues 10

# Combined
uv run opencrawl run --wave stellar --no-refresh-index   # default, uses existing index
uv run opencrawl run --wave stellar --refresh-index     # rebuild index first

# Legacy
uv run opencrawl run --wave stellar --stages A,B,C,Cx,D,E,F
```

Index runs merge new scraped issues with existing data (deduped by `drips_issue_url`). Use `--no-merge` to replace entirely.

Outputs:
- **Index**: `storage/index/<wave>/issues_index.csv`, `.jsonl`, `.xml`
- **Results**: `storage/exports/<run_id>/results.jsonl`, `.csv`, `.xlsx`, `.xml`

## Architecture

Two pipelines: **Index Build** (Drips → Issue Index) and **Solve Run** (Index → Candidates → Evidence → Results).

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for details.

| Stage | Module | Output |
|-------|--------|--------|
| A1 | `opencrawl.drips.index_crawler` | IssueIndexRow (ALL links, scrape_meta) |
| A2 | `opencrawl.index.exporter` | issues_index.csv, .jsonl, .xml |
| B | `opencrawl.normalize.normalizer` | `DripsIssueNormalized` (requirements[], entities[], tags[]) |
| C | `opencrawl.github.miner` | `CandidateArtifacts` (3–5 candidates per issue) |
| Cx | `opencrawl.scrape.external_scraper` | External solution snippets |
| D | `opencrawl.analyze.repo_analyzer` | `RepoEvidence` (file_overlap, commit_hits, README) |
| E | `opencrawl.score.scoring` | `FinalMatch` (ScoreBreakdown + evidence_items) |
| F | `opencrawl.export.exporter` | results.jsonl, .csv, .xlsx, .xml |

## Data contracts

All items include `schema_version`, `run_id`, `timestamp`. Models in `opencrawl.models`.

- **ScoreBreakdown**: `text_score` (TF-IDF cosine), `code_score` (file overlap), `activity_score` (merged, recency), `domain_score` (category alignment)
- **Evidence**: `snippet`, `source_url`, `evidence_type`, `weight`

## Rate limits

- **GitHub**: 10 req/min (unauthenticated), 30 with `GITHUB_TOKEN`. Code Search: 10 req/min (requires auth). Caching to `./storage/github_cache/`. Circuit breaker on repeated 429/403.
- **Drips**: Concurrency 5. External scraper: 2 concurrent, up to 100 URLs per run (configurable via `OPENCRAWL_MAX_EXTERNAL_URLS_PER_RUN`).

## Tests

```bash
uv run pytest tests/ -v
```

## Run commands (WSL/Ubuntu)

```bash
# Index build
uv run opencrawl index --wave stellar --refresh --out ./storage
uv run opencrawl index --wave stellar --refresh --limit 100 --scrape-all --out ./storage  # Scrape all issues (don't skip existing)
uv run opencrawl index --wave stellar --out ./storage --limit 5

# Solve run
uv run opencrawl solve --index storage/index/stellar/issues_index.csv --max-issues 10

# Combined (default: no refresh)
uv run opencrawl run --wave stellar --out ./storage
uv run opencrawl run --wave stellar --refresh-index --out ./storage

# Legacy: stage-by-stage
uv run opencrawl drips --wave stellar --out ./storage --limit 5
uv run opencrawl normalize --out ./storage --run-id <run_id>
# ...

# Tests
uv run pytest tests/ -v
```

## Development

```bash
# Install with dev dependencies (pytest, pytest-asyncio)
uv sync --extra dev

# Optional: AST-based evidence (tree-sitter for symbol detection in Stage D)
uv sync --extra ast
```

The primary entry point is the `opencrawl` CLI. The `my_crawler/` directory contains a legacy app.