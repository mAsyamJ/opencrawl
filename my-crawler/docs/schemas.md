# OpenCrawl Schema Documentation

## Issue Index (issues_index.*)

Canonical index produced by the Index Build pipeline.

### CSV Columns

| Column | Type | Description |
|--------|------|-------------|
| schema_version | str | e.g. "2.0.0" |
| run_id | str | Run identifier |
| timestamp | str | ISO 8601 |
| drips_issue_url | str | Canonical Drips issue URL |
| issue_id | str | content_hash(drips_issue_url) |
| title | str | Issue title |
| status | str | open/closed (if present) |
| points | str | Complexity/points (if present) |
| repo_context | str | Repo name/URL from metadata |
| description | str | Raw body text |
| body_hash | str | content_hash(description) |
| github_urls | str | JSON array of GitHub links |
| docs_spec_urls | str | JSON array of docs/spec links |
| all_outbound_urls | str | JSON array of ALL discovered links |
| selector_version | str | Version of Drips selectors |
| scrape_timestamp | str | When page was scraped |

### JSONL Format

One JSON object per line. Fields match CSV columns; arrays are native JSON arrays.

### XML Structure

```xml
<issues_index run_id="..." schema_version="2.0.0" count="N">
  <issue>
    <drips_issue_url>...</drips_issue_url>
    <issue_id>...</issue_id>
    <title>...</title>
    ...
    <scrape_meta selector_version="..." scrape_timestamp="..." content_hash="..."/>
  </issue>
</issues_index>
```
