# OpenCrawl Architecture

## Two Pipelines

OpenCrawl implements two primary pipelines:

### Pipeline 1: Index Build (Drips → Issue Index)

```
DripsIndexCrawler (A1) → IssueIndexExporter (A2) → issues_index.csv | .jsonl | .xml
```

- **A1 DripsIndexCrawler**: Playwright crawler that collects ALL issue URLs (scroll until convergence), visits each issue page, extracts full metadata and ALL outbound links (GitHub, docs, specs).
- **A2 IssueIndexExporter**: Writes canonical index files to `storage/index/<wave>/`.

**Output**: `issues_index.csv`, `issues_index.jsonl`, `issues_index.xml`

### Pipeline 2: Solve Run (Issue Index → Ranked Candidates)

```
IssueNormalizer (B) → CandidateMiner (C) → ExternalScraper (Cx) → GitHubDeepAnalyzer (D) → ScoringAndEvidenceBuilder (E) → ResultExporter (F)
```

- **B IssueNormalizer**: Reads from `issues_index.csv` or `.jsonl`; extracts requirements, entities, categories.
- **C CandidateMiner**: GitHub Search (repo-scoped when available), REST APIs for PRs/issues/commits/code/discussions/wikis. Outputs 3–5 candidates per issue.
- **Cx ExternalScraper**: Scrapes Stack Overflow, docs, etc. URLs found in candidate bodies.
- **D GitHubDeepAnalyzer**: PR files, commits, README, file overlap, diff stats, optional AST symbols.
- **E ScoringAndEvidenceBuilder**: TF-IDF text score, code overlap, activity (merged/recency), domain alignment. Labels partial solutions.
- **F ResultExporter**: Writes `results.jsonl`, `results.csv`, `results.xlsx`, `results.xml`.

**Output**: `storage/exports/<run_id>/results.*`

## Data Flow

```mermaid
flowchart TB
    subgraph indexBuild [Index Build]
        A1[DripsIndexCrawler]
        A2[IssueIndexExporter]
        A1 --> A2
    end

    subgraph solveRun [Solve Run]
        B[IssueNormalizer]
        C[CandidateMiner]
        D[GitHubDeepAnalyzer]
        E[ScoringEngine]
        F[ResultExporter]
        B --> C --> D --> E --> F
    end

    IDX[(issues_index.csv)]
    A2 --> IDX
    IDX --> B
```

## Concurrency

| Stage | Concurrency | Notes |
|-------|-------------|-------|
| DripsIndexCrawler | 1–2 | Low; Playwright sessions |
| GitHub Search | 1 (global queue) | Strict; backoff on 429 |
| GitHub artifact retrieval | 2–5 | Caching + semaphore |
| External scraper | 1–2 | Throttled |
| Normalizer, Scoring, Export | N/A | CPU-bound |

## Default Behavior

- **Index build**: `opencrawl index --wave stellar --refresh` fetches all Drips issues.
- **Solve run**: `opencrawl solve` reads existing index; skips Drips crawl.
- **Combined**: `opencrawl run --wave stellar` uses existing index by default (`--no-refresh-index`). Use `--refresh-index` to rebuild index first.
