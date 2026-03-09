"""Parse and clean Drips issue page content.

Drips issue pages have:
- Left sidebar: nav, filters
- Main content: #N Title, Repo Avatar, org/repo, Description, Requirements and context,
  Suggested execution, Verification Plan, Example commit message, Guidelines
- Right sidebar: Applications, ASSIGNED APPLICANT, DUE DATE, WAVE PROGRAM, ORG, POINTS, etc.

Targets issue detail via view-transition-name: issue-{uuid}. Strips sidebar junk.
"""

import re
import logging

logger = logging.getLogger(__name__)

def _find_content_start(text: str) -> int:
    """Return line index where actual issue content starts."""
    lines = text.split("\n")
    for i, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            continue
        if re.match(r"^#\s*\d+\s+.+", stripped):  # #81 Title
            return i
        if re.match(r"^Description\s*$", stripped, re.I):
            return i
        if re.match(r"^Context\s*&\s*Impact\s*$", stripped, re.I):
            return i
        if re.match(r"^##\s*Context", stripped, re.I):
            return i
        if re.match(r"^#\s+[A-Za-z].+", stripped) and len(stripped) > 10:
            return i
        if re.match(r"^[\w-]+/[\w.-]+$", stripped):  # org/repo
            return i
        if "github.com" in stripped.lower():
            return i
    return 0


def _find_content_end(text: str) -> int:
    """Return character index where metadata junk (right sidebar) starts.

    Use multi-line patterns to avoid cutting at main-content section headers
    (e.g. 'Complexity' exists in both; sidebar has 'COMPLEXITY\\n\\nHigh').
    """
    candidates = []
    lower = text.lower()
    # Multi-line patterns unique to sidebar (label + value)
    sidebar_patterns = [
        r"\nShow more\s*\nApplications\s*\nApply to work",  # truncated + sidebar
        r"\nApplications\s*\nApply to work on this issue\s*$",  # sidebar at end
        r"\nCreation Date \(oldest first\)",
        r"\nCreation Date \(newest first\)",
        r"\nASSIGNED APPLICANT\s*\n\s*[\w-]+",  # ASSIGNED APPLICANT\nusername
        r"\nDUE DATE\s*\n\s*[\w\s,]+",
        r"\nWAVE PROGRAM\s*\n\s*\w+",
        r"\nORG\s*\n\s*[\w-]+",
        r"\nADDED BY\s*\n\s*\w+",
        r"\nBase Points\s*\n\s*\d+",
        r"\nComplexity Bonus\s*\n",
        r"\nTotal\s+\d+\s*\n",
        r"\nCOMPLEXITY\s*\n\s*(?:High|Medium|Low|Trivial)\s*$",
        r"\nView on GitHub\s*\n",
    ]
    for pat in sidebar_patterns:
        m = re.search(pat, text, re.I | re.MULTILINE)
        if m:
            candidates.append(m.start())
    if not candidates:
        # Fallback: any of these standalone
        for phrase in ["\nASSIGNED APPLICANT\n", "\nDUE DATE\n", "\nWAVE PROGRAM\n", "\nCreation Date (oldest"]:
            idx = lower.find(phrase.lower())
            if idx >= 0:
                candidates.append(idx)
    return min(candidates) if candidates else len(text)


def _strip_leading_junk(text: str) -> str:
    """Remove nav/sidebar junk from start."""
    lines = text.split("\n")
    start = _find_content_start(text)
    return "\n".join(lines[start:]).lstrip()


def _strip_trailing_junk(text: str) -> str:
    """Remove right sidebar / metadata from end."""
    end_idx = _find_content_end(text)
    return text[:end_idx].rstrip()


def _normalize_sections(text: str) -> str:
    """Ensure consistent section formatting for Drips issue templates."""
    sections = [
        ("Description", ["description"]),
        ("Requirements and context", ["requirements and context", "requirements & context"]),
        ("Suggested execution", ["suggested execution"]),
        ("Verification Plan", ["verification plan", "verification"]),
        ("Example commit message", ["example commit message", "example commit"]),
        ("Guidelines", ["guidelines"]),
        ("Context & Impact", ["context", "impact", "context & impact"]),
        ("Complexity", ["complexity"]),
        ("Implementation Guidelines", ["implementation", "implementation guidelines"]),
        ("Acceptance Criteria", ["acceptance criteria", "acceptance"]),
        ("Getting Started", ["getting started"]),
        ("PR Submission Guide", ["pr submission", "pr guide"]),
    ]
    out = text
    for canonical, aliases in sections:
        for alias in aliases:
            pat = re.compile(rf"^#*\s*{re.escape(alias)}\s*$", re.I | re.MULTILINE)
            out = pat.sub(f"## {canonical}", out)
    return out


def _extract_title_from_content(text: str) -> str | None:
    """Extract issue title from '#8 Title' or '# Title' at start."""
    m = re.match(r"^#\s*\d+\s+(.+?)(?:\n|$)", text.strip(), re.DOTALL)
    if m:
        return m.group(1).strip()
    m = re.match(r"^#\s+(.+?)(?:\n|$)", text.strip(), re.DOTALL)
    if m:
        return m.group(1).strip()
    return None


def parse_drips_issue_body(raw_body: str) -> dict[str, str | None]:
    """Parse raw Drips issue page body into cleaned structured content.

    Returns:
        dict with:
        - description: Full cleaned content (Description, Requirements and context,
          Suggested execution, Verification Plan, Guidelines, etc. - no sidebar junk)
        - title_override: Extracted title from content (#N Title) if found, else None
    """
    if not raw_body or not raw_body.strip():
        return {"description": "", "title_override": None}

    text = raw_body
    text = _strip_leading_junk(text)
    text = _strip_trailing_junk(text)
    text = _normalize_sections(text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = text.strip()

    title_override = _extract_title_from_content(text)

    return {
        "description": text[:50000],
        "title_override": title_override,
    }
