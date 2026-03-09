# OpenCrawl Troubleshooting

## Playwright / Dependencies

**Symptom**: `Executable doesn't exist` or Playwright browser not found.

**Fix**:
```bash
uv run playwright install chromium
```

## WSL Notes

- Playwright on WSL may require `playwright install-deps` for system libraries.
- If headless fails, try `PUPPETEER_HEADLESS=false` (Crawlee/Playwright respect this).
- For debugging: use `headless=False` in the crawler (development only).

## XLSX / Excel

**Symptom**: results.xlsx does not open or shows corrupted content.

- OpenCrawl uses openpyxl; outputs are valid Office Open XML.
- If Excel prompts "repair": try opening in LibreOffice Calc or Google Sheets first.
- Long cell content is truncated to 300 chars for evidence snippets.

## Index File Missing

**Symptom**: `solve_index_missing path=...`

**Fix**: Run index build first:
```bash
uv run opencrawl index --wave stellar --out ./storage
```

Then run solve:
```bash
uv run opencrawl solve --index storage/index/stellar/issues_index.csv --out ./storage
```

## GitHub Rate Limits

**Symptom**: `rate_limited status=403` or `status=429`.

**Fix**:
- Set `GITHUB_TOKEN` for higher limits.
- Use `--rate-limit-profile conservative` for stricter throttling.
- Cached responses avoid repeat downloads; clear `storage/github_cache/` only if needed.

## Drips Crawl Timeout

**Symptom**: `Request handler timed out after 60.0 seconds` when scrolling the issues listing (especially with `--limit 1000`).

**Fix**: The default request handler timeout is now 3600 seconds (1 hour). If you still hit timeouts, increase:

```bash
OPENCRAWL_INDEX_REQUEST_HANDLER_TIMEOUT_SECS=7200 uv run opencrawl index --wave stellar --refresh --limit 1000
```

**Symptom**: Crawler stalls or times out on issue pages.

**Fix**: Reduce concurrency: `OPENCRAWL_CONCURRENCY_DRIPS=1`. Add `--limit N` for testing.
