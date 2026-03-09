"""Storage paths and run ID management for pipeline stages."""

import hashlib
import uuid
from pathlib import Path


def generate_run_id() -> str:
    """Generate a unique run identifier."""
    return f"{uuid.uuid4().hex[:12]}_{int(__import__('time').time())}"


def dataset_name(stage: str, run_id: str) -> str:
    """Dataset name for a stage and run. Crawlee allows only [a-z0-9] and hyphen."""
    safe_id = run_id.replace("_", "-")
    stage_safe = stage.replace("_", "-")
    return f"{stage_safe}-{safe_id}"


def kvs_key(stage: str, run_id: str, suffix: str = "") -> str:
    """KeyValueStore key for cached items."""
    base = f"{stage}_{run_id}"
    return f"{base}_{suffix}" if suffix else base


def export_dir(storage_dir: Path, run_id: str) -> Path:
    """Output directory for Stage F exports."""
    d = storage_dir / "exports" / run_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def content_hash(content: str) -> str:
    """Deterministic hash for content (source URL hash, etc.)."""
    return hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]


def index_path(storage_dir: Path, wave: str = "stellar") -> Path:
    """Path to canonical issues index CSV for a wave."""
    return storage_dir / "index" / wave / "issues_index.csv"


def index_dir(storage_dir: Path, wave: str = "stellar") -> Path:
    """Directory containing issues_index.* for a wave."""
    return storage_dir / "index" / wave


def rate_limit_profile(profile: str) -> tuple[int, int]:
    """Return (requests_per_minute, code_search_requests_per_minute) for profile."""
    if profile == "conservative":
        return 5, 3
    return 10, 8  # balanced (default)


# Stage dataset names
STAGE_A_DATASET = "drips_raw"
STAGE_B_DATASET = "drips_normalized"
STAGE_C_DATASET = "candidates"
STAGE_CX_DATASET = "external_snippets"
STAGE_D_DATASET = "repo_evidence"
STAGE_E_DATASET = "final_matches"
