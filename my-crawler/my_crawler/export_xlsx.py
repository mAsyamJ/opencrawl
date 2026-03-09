import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote_plus

from openpyxl import Workbook
from openpyxl.utils import get_column_letter

DATASET_DIR = Path("storage/datasets/default")
OUT_DIR = Path("out")
OUT_DIR.mkdir(exist_ok=True)

# Simple keyword normalization
WORD_RE = re.compile(r"[A-Za-z0-9_/\-\.]{3,}")

@dataclass
class Match:
    title: str
    url: str
    reason: str


def load_issues() -> list[dict]:
    items = []
    for p in sorted(DATASET_DIR.glob("*.json")):
        if p.name.startswith("__"):
            continue
        data = json.loads(p.read_text(encoding="utf-8"))
        if data.get("type") == "issue":
            items.append(data)
    return items


def build_github_search_urls(issue: dict, k: int = 5) -> list[Match]:
    """
    GitHub-only, no API key required. We generate high-signal search URLs.
    Later we can scrape results pages and pick top 3–5 automatically.
    For now, this already gives you actionable links in Excel.
    """
    title = issue.get("title") or ""
    gh = issue.get("github_url")
    body = issue.get("body_snippet") or ""
    text = f"{title}\n{body}"

    # pick keywords (best-effort)
    words = WORD_RE.findall(text)
    # dedupe while keeping order
    seen = set()
    keywords = []
    for w in words:
        wl = w.lower()
        if wl in seen:
            continue
        seen.add(wl)
        # avoid very generic noise
        if wl in {"drips", "stellar", "issue", "error", "fix", "update"}:
            continue
        keywords.append(w)
        if len(keywords) >= 8:
            break

    # base query: the title phrase
    phrase = title.strip()
    q_phrase = f"\"{phrase}\"" if phrase else " ".join(keywords[:4])

    # If issue page exposes a repo link, you can later parse owner/repo from it.
    # For now, we build general + repo-scoped queries if possible.
    matches: list[Match] = []

    # General GitHub searches
    queries = [
        f'{q_phrase} in:title',
        f'{q_phrase} is:issue state:closed',
        f'{q_phrase} is:pr is:merged',
    ]

    # Add keyword-based queries (for code identifiers / error strings)
    if keywords:
        kw = " ".join(keywords[:5])
        queries += [
            f'{kw} is:issue state:closed',
            f'{kw} is:pr is:merged',
        ]

    # Create URLs (cap at k)
    for q in queries[:k]:
        url = f"https://github.com/search?q={quote_plus(q)}&type=issues"
        matches.append(Match(
            title=f"GitHub search: {q[:60]}",
            url=url,
            reason="Generated query from issue title/body keywords"
        ))

    # If GitHub context link exists (often points to repo/issue)
    if gh:
        matches.insert(0, Match(
            title="GitHub context link from Drips",
            url=gh,
            reason="Drips issue page contained a github.com link"
        ))

    # keep up to k
    return matches[:k]


def autosize(ws):
    for col in range(1, ws.max_column + 1):
        max_len = 0
        for row in range(1, ws.max_row + 1):
            val = ws.cell(row=row, column=col).value
            if val is None:
                continue
            max_len = max(max_len, len(str(val)))
        ws.column_dimensions[get_column_letter(col)].width = min(max_len + 2, 70)


def export_excel(issues: list[dict], path: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "drips_issues"

    headers = [
        "title",
        "drips_issue_url",
        "github_url",
        "body_snippet",
        "solution_1_url", "solution_1_reason",
        "solution_2_url", "solution_2_reason",
        "solution_3_url", "solution_3_reason",
        "solution_4_url", "solution_4_reason",
        "solution_5_url", "solution_5_reason",
    ]
    ws.append(headers)

    for it in issues:
        matches = build_github_search_urls(it, k=5)

        row = [
            it.get("title"),
            it.get("drips_issue_url"),
            it.get("github_url"),
            it.get("body_snippet"),
        ]

        # fill 5 solution slots
        for i in range(5):
            if i < len(matches):
                row += [matches[i].url, matches[i].reason]
            else:
                row += ["", ""]

        ws.append(row)

    autosize(ws)
    wb.save(path)


def main():
    issues = load_issues()
    out_path = OUT_DIR / "drips_issues_github_search.xlsx"
    export_excel(issues, out_path)
    print(f"Wrote: {out_path} ({len(issues)} issues)")


if __name__ == "__main__":
    main()