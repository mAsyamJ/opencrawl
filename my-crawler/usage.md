# OpenCrawl Usage Guide

Complete documentation for navigating and using the OpenCrawl evidence-driven issue-to-solution discovery pipeline.

---

## Table of Contents

1. [Overview](#overview)
2. [Installation & Setup](#installation--setup)
3. [Architecture: Two Pipelines](#architecture-two-pipelines)
4. [CLI Commands Reference](#cli-commands-reference)
5. [Common Workflows](#common-workflows)
6. [Output Locations & File Structure](#output-locations--file-structure)
7. [Configuration (Environment Variables)](#configuration-environment-variables)
8. [Pipeline Stages Reference](#pipeline-stages-reference)
9. [Run ID & Data Flow](#run-id--data-flow)
10. [Troubleshooting](#troubleshooting)

---

## Overview

OpenCrawl scrapes issues from [Drips Wave](https://www.drips.network/wave), normalizes them, discovers solution candidates from GitHub and external sources (Stack Overflow, docs), gathers evidence, scores candidates, and exports ranked results. Every issue→candidate mapping includes auditable evidence (snippets, source URLs). Non-LLM only: classical IR/ML, TF-IDF, static analysis.

**Primary entry point**: `uv run opencrawl <command> [options]`

---

## Installation & Setup

```bash
# Install dependencies (uses uv)
uv sync

# Optional: Install Playwright browser for Drips crawling
uv run playwright install chromium

# Optional: Set GITHUB_TOKEN for higher GitHub rate limits and Code Search
export GITHUB_TOKEN=ghp_xxxx
```

---

## Architecture: Two Pipelines

OpenCrawl has two main pipelines:

### Pipeline 1: Index Build (Drips → Issue Index)

```
DripsIndexCrawler (A1) → IssueIndexExporter (A2) → issues_index.csv | .jsonl | .xml
```

- Crawls Drips Wave issue listing and detail pages
- Extracts metadata, GitHub links, docs URLs, outbound links
- Writes canonical index to `storage/index/<wave>/`

### Pipeline 2: Solve Run (Issue Index → Ranked Candidates)

```
Normalize (B) → Mine (C) → External Scrape (Cx) → Analyze (D) → Score (E) → Export (F)
```

- Reads from issues index
- Finds GitHub candidates (PRs, issues, commits, code, discussions, wikis)
- Scrapes external URLs (Stack Overflow, docs)
- Analyzes repos, scores candidates, exports results

---

## CLI Commands Reference

### Top-level

```bash
uv run opencrawl [--json-logs] <command> [options]
```

- `--json-logs` — Output structured JSON logs (useful for tooling)

---

### `index` — Build canonical Issue Index from Drips

**Purpose**: Crawl Drips Wave and produce `issues_index.csv` (and `.jsonl`, `.xml`).

| Option | Default | Description |
|--------|---------|-------------|
| `--wave` | stellar | Wave name (e.g. stellar) |
| `--refresh` | — | Refresh/rebuild index (trigger crawl) |
| `--out` | ./storage | Storage directory |
| `--concurrency-drips` | 2 | Parallel Playwright sessions |
| `--limit` | (all) | Max issues to crawl |
| `--no-merge` | — | Replace index entirely (default: merge new with existing) |
| `--scrape-all` | — | Scrape all issues found; do *not* skip URLs already in index |

**Examples**:

```bash
# Full refresh, merge with existing index
uv run opencrawl index --wave stellar --refresh --out ./storage

# Scrape up to 100 issues, all of them (don't skip existing)
uv run opencrawl index --wave stellar --refresh --limit 100 --scrape-all --out ./storage

# Replace index with only 50 issues (no merge)
uv run opencrawl index --wave stellar --refresh --limit 50 --no-merge --out ./storage

# Incremental: only new issues (default when no --scrape-all)
uv run opencrawl index --wave stellar --refresh --limit 100 --out ./storage
```

**Behavior**:
- **Default (merge)**: Only scrapes URLs not already in the index; merges new rows with existing.
- **`--scrape-all`**: Scrapes all found URLs (up to `--limit`); still merges at export.
- **`--no-merge`**: Scrapes all found URLs; replaces index with scraped rows only.

---

### `solve` — Solve run: read index, mine candidates, export results

**Purpose**: Read the issue index and run the full solve pipeline (B→C→Cx→D→E→F).

| Option | Default | Description |
|--------|---------|-------------|
| `--index` | storage/index/&lt;wave&gt;/issues_index.csv | Path to issues index (CSV or JSONL) |
| `--max-issues` | (all) | Max issues to process from index |
| `--wave` | stellar | Wave name (for default index path) |
| `--out` | ./storage | Storage directory |
| `--run-id` | (auto) | Run ID for datasets and exports |
| `--concurrency-github` | 3 | Parallel GitHub API calls |
| `--concurrency-analyzer` | 5 | Parallel candidate analyses |
| `--rate-limit-profile` | balanced | `balanced` or `conservative` |

**Examples**:

```bash
# Process up to 100 issues from default index
uv run opencrawl solve --index storage/index/stellar/issues_index.csv --max-issues 100 --out ./storage

# Conservative rate limiting (fewer GitHub calls)
uv run opencrawl solve --max-issues 50 --rate-limit-profile conservative --out ./storage

# Custom index path
uv run opencrawl solve --index /path/to/issues_index.csv --out ./storage
```

---

### `run` — Combined pipeline: index (optional) + solve

**Purpose**: Run index build (optional) and solve in one command.

| Option | Default | Description |
|--------|---------|-------------|
| `--wave` | stellar | Wave name |
| `--out` | ./storage | Storage directory |
| `--limit` | (all) | Max issues for index crawl (when refreshing) |
| `--refresh-index` | — | Rebuild index before solve |
| `--no-refresh-index` | (default) | Use existing index; skip Drips crawl |
| `--scrape-all` | — | When refreshing: scrape all issues (don't skip existing) |
| `--max-issues` | (all) | Max issues for solve run |
| `--rate-limit-profile` | balanced | Rate limit profile |
| `--stages` | — | Comma-separated stages: A,B,C,Cx,D,E,F (legacy mode) |

**Examples**:

```bash
# Use existing index, solve all issues (default)
uv run opencrawl run --wave stellar --out ./storage

# Refresh index first, then solve up to 100 issues
uv run opencrawl run --wave stellar --refresh-index --max-issues 100 --out ./storage

# Refresh index with --scrape-all, then solve 100
uv run opencrawl run --wave stellar --refresh-index --scrape-all --limit 100 --max-issues 100 --out ./storage

# Legacy: run specific stages with legacy Stage A (drips extractor)
uv run opencrawl run --wave stellar --stages A,B,C,Cx,D,E,F --out ./storage
```

---

### `drips` — Run Stage A only (Legacy)

**Purpose**: Legacy Drips extractor. For new flows, use `index` instead.

| Option | Default | Description |
|--------|---------|-------------|
| `--wave` | stellar | Wave name |
| `--out` | ./storage | Storage directory |
| `--limit` | (100) | Max issues to extract |
| `--run-id` | (auto) | Run ID for dataset naming |

---

### `normalize` — Run Stage B only

**Purpose**: Normalize raw Drips data. Requires `drips_raw_<run_id>` dataset.

| Option | Default | Description |
|--------|---------|-------------|
| `--out` | ./storage | Storage directory |
| `--run-id` | — | Use existing run (reads drips_raw_&lt;run_id&gt;) |

---

### `github` — Run Stage C only

**Purpose**: GitHub candidate miner. Requires normalized dataset.

| Option | Default | Description |
|--------|---------|-------------|
| `--out` | ./storage | Storage directory |
| `--run-id` | — | Run ID |

---

### `external` — Run Stage Cx only

**Purpose**: External URL scraper (Stack Overflow, docs). Requires candidates dataset.

| Option | Default | Description |
|--------|---------|-------------|
| `--out` | ./storage | Storage directory |
| `--run-id` | — | Run ID |

---

### `analyze` — Run Stage D only

**Purpose**: Repo analyzer. Requires candidates and external snippets.

| Option | Default | Description |
|--------|---------|-------------|
| `--out` | ./storage | Storage directory |
| `--run-id` | — | Run ID |

---

### `score` — Run Stage E only

**Purpose**: Scoring engine. Requires repo evidence.

| Option | Default | Description |
|--------|---------|-------------|
| `--out` | ./storage | Storage directory |
| `--run-id` | — | Run ID |

---

### `export` — Run Stage F only

**Purpose**: Export results to JSONL, CSV, XLSX, XML.

| Option | Default | Description |
|--------|---------|-------------|
| `--out` | ./storage | Storage directory |
| `--run-id` | — | Run ID |

---

## Common Workflows

### 1. First-time full run

```bash
# 1. Build index (crawl all Drips issues)
uv run opencrawl index --wave stellar --refresh --out ./storage

# 2. Solve (mine, analyze, score, export)
uv run opencrawl solve --max-issues 50 --out ./storage
```

### 2. Fast run with existing index

```bash
uv run opencrawl run --wave stellar --no-refresh-index --max-issues 10 --out ./storage
```

### 3. Scrape 1000 issues (large target)

```bash
uv run opencrawl index --wave stellar --refresh --limit 1000 --scrape-all --out ./storage
uv run opencrawl solve --max-issues 1000 --out ./storage
```

For large limits (500–1000+), the crawler will scroll more aggressively and avoid early convergence. If the Drips page loads slowly, increase wait time:

```bash
OPENCRAWL_INDEX_SCROLL_WAIT_MS=3000 uv run opencrawl index --wave stellar --refresh --limit 1000 --scrape-all --out ./storage
```

### 4. Scrape 100 issues and always refresh them

```bash
uv run opencrawl index --wave stellar --refresh --limit 100 --scrape-all --out ./storage
uv run opencrawl solve --max-issues 100 --out ./storage
```

### 5. Combined run with index refresh

```bash
uv run opencrawl run --wave stellar --refresh-index --scrape-all --limit 100 --max-issues 100 --out ./storage
```

### 6. Incremental index update (only new issues)

```bash
uv run opencrawl index --wave stellar --refresh --out ./storage
# (Defaults: merges new with existing; skips URLs already in index)
```

### 7. Stage-by-stage (debugging)

```bash
uv run opencrawl drips --wave stellar --limit 5 --run-id myrun --out ./storage
uv run opencrawl normalize --run-id myrun --out ./storage
uv run opencrawl github --run-id myrun --out ./storage
uv run opencrawl external --run-id myrun --out ./storage
uv run opencrawl analyze --run-id myrun --out ./storage
uv run opencrawl score --run-id myrun --out ./storage
uv run opencrawl export --run-id myrun --out ./storage
```

---

## Output Locations & File Structure

```
storage/
├── index/
│   └── <wave>/                    # e.g. stellar
│       ├── issues_index.csv      # Canonical issue index
│       ├── issues_index.jsonl
│       └── issues_index.xml
├── exports/
│   └── <run_id>/                 # e.g. a1b2c3d4_1234567890
│       ├── results.jsonl
│       ├── results.csv
│       ├── results.xlsx
│       └── results.xml
├── datasets/                     # Crawlee datasets (internal)
└── github_cache/                 # GitHub API response cache
```

**Index files** (`storage/index/<wave>/`):
- `issues_index.csv` — Primary index (CSV)
- `issues_index.jsonl` — Same data, JSON lines
- `issues_index.xml` — Same data, XML

**Export files** (`storage/exports/<run_id>/`):
- `results.jsonl` — One JSON object per line (issue + ranked candidates)
- `results.csv` — Flattened for spreadsheets
- `results.xlsx` — Excel workbook
- `results.xml` — XML format

---

## Configuration (Environment Variables)

| Variable | Default | Description |
|----------|---------|-------------|
| `OPENCRAWL_MAX_INDEX_REQUESTS` | 500000 | Max requests for index crawl when unlimited |
| `OPENCRAWL_INDEX_CONVERGENCE_MAX_NO_NEW` | 20 | No-new-URL scroll cycles before convergence |
| `OPENCRAWL_INDEX_SCROLL_WAIT_MS` | 1800 | Wait (ms) after scroll for lazy load. Increase (e.g. 2500–3000) if the Drips page loads slowly and you get fewer URLs than expected. |
| `OPENCRAWL_INDEX_REQUEST_HANDLER_TIMEOUT_SECS` | 3600 | Max seconds for listing-page handler (scrolling to collect URLs). Default 1 hour; increase if you hit "Request handler timed out" for large limits. |
| `OPENCRAWL_ISSUE_BATCH_SIZE` | 4 | Parallel issues in Stage C (GitHub miner) |
| `OPENCRAWL_CANDIDATE_BATCH_SIZE` | 5 | Parallel candidates in Stage D (analyzer) |
| `OPENCRAWL_MAX_CANDIDATES_PER_ISSUE` | 5 | Max candidates per issue |
| `OPENCRAWL_SCRAPE_EXTERNAL` | true | Enable external URL scraping |
| `OPENCRAWL_MAX_EXTERNAL_URLS_PER_RUN` | 100 | Max external URLs to scrape per run |
| `OPENCRAWL_ENABLE_CODE_SEARCH` | true | Enable GitHub Code Search |
| `OPENCRAWL_CONCURRENCY_DRIPS` | 2 | Drips crawler concurrency |
| `OPENCRAWL_CONCURRENCY_GITHUB` | 3 | GitHub API concurrency |
| `OPENCRAWL_CONCURRENCY_ANALYZER` | 5 | Analyzer concurrency |
| `OPENCRAWL_RATE_LIMIT_PROFILE` | balanced | `balanced` or `conservative` |
| `GITHUB_TOKEN` | — | GitHub token (recommended: higher limits, Code Search) |

**Rate limit profiles**:
- `balanced`: 10 req/min search, 8 req/min code search
- `conservative`: 5 req/min search, 3 req/min code search

---

## Pipeline Stages Reference

| Stage | Command | Module | Input | Output |
|-------|---------|--------|-------|--------|
| A1 | (index) | `drips.index_crawler` | Drips URL | IssueIndexRow |
| A2 | (index) | `index.exporter` | IssueIndexRow | issues_index.* |
| B | normalize | `normalize.normalizer` | issues_index | DripsIssueNormalized |
| C | github | `github.miner` | normalized | CandidateArtifacts |
| Cx | external | `scrape.external_scraper` | candidates | External snippets |
| D | analyze | `analyze.repo_analyzer` | candidates + snippets | RepoEvidence |
| E | score | `score.scoring` | evidence | FinalMatch (ranked) |
| F | export | `export.exporter` | final_matches | results.* |

**Legacy Stage A** (`drips`): Uses older extractor; outputs `drips_raw_<run_id>` dataset. The modern flow uses `index` (A1+A2) which writes directly to `issues_index.*`.

---

## Run ID & Data Flow

Each run gets a unique `run_id` (e.g. `a1b2c3d4e5f6_1709123456`). It links:

- Crawlee datasets: `drips-normalized-<run_id>`, `candidates-<run_id>`, etc.
- Export directory: `storage/exports/<run_id>/`

**Solve pipeline** (B→F) uses one `run_id`. Pass `--run-id <id>` to chain stages or reuse a run.

**Index build** uses a `run_id` internally for the crawler dataset but writes to the canonical `issues_index.*` path (not run-specific).

---

## Troubleshooting

| Symptom | Fix |
|---------|-----|
| `Executable doesn't exist` (Playwright) | `uv run playwright install chromium` |
| `solve_index_missing` | Run `opencrawl index --wave stellar --refresh` first |
| `rate_limited status=403` or `429` | Set `GITHUB_TOKEN`; use `--rate-limit-profile conservative` |
| Crawler stalls on Drips | `OPENCRAWL_CONCURRENCY_DRIPS=1`; add `--limit N` for testing |
| XLSX won't open | Try LibreOffice or Google Sheets; content may be long |

See [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) for more details.

---

## Index Bot (Auto-scrape)

A bot runs the index crawl periodically and **skips URLs already in the index** (no re-scraping).

```bash
# Run once (limit 1000, skip existing URLs)
uv run python scripts/index_bot.py

# Run in loop every 6 hours
uv run python scripts/index_bot.py --loop

# Custom interval (e.g. every 12 hours)
uv run python scripts/index_bot.py --loop --interval-hours 12

# Custom limit
uv run python scripts/index_bot.py --loop --limit 500
```

**Environment variables**:
- `OPENCRAWL_BOT_INTERVAL_HOURS` — Hours between runs when `--loop` (default 6)
- `OPENCRAWL_BOT_LIMIT` — Max issues per run (default 1000)
- `OPENCRAWL_BOT_SCRAPE_ALL` — Set to `1` to re-scrape all (default: skip existing)
- `OPENCRAWL_BOT_OUT` — Storage directory (default `./storage`)

By default the bot **does not** use `--scrape-all`, so it never re-scrapes the same URL.
