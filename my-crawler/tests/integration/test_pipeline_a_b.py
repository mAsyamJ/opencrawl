"""Integration test: Stage A output flows correctly to Stage B."""

import pytest

from crawlee.storages import Dataset

from opencrawl.normalize.normalizer import run_normalizer
from opencrawl.storage import STAGE_A_DATASET, STAGE_B_DATASET, dataset_name


@pytest.mark.asyncio
async def test_pipeline_a_to_b(tmp_storage, drips_raw_fixture) -> None:
    """Stage B reads Stage A output and produces normalized items."""
    run_id = "integration_test_run_001"

    # Seed Stage A dataset (simulate extractor output)
    ds_name = dataset_name(STAGE_A_DATASET, run_id)
    dataset = await Dataset.open(name=ds_name)
    await dataset.push_data(drips_raw_fixture)

    # Run Stage B
    rc = await run_normalizer(out_path=tmp_storage, run_id=run_id)
    assert rc == 0

    # Verify Stage B output
    out_name = dataset_name(STAGE_B_DATASET, run_id)
    out_dataset = await Dataset.open(name=out_name)
    items = []
    async for item in out_dataset.iterate_items():
        items.append(item)

    assert len(items) == 1
    norm = items[0]
    assert norm.get("issue_id")
    assert norm.get("source_url") == drips_raw_fixture.get("url")
    assert norm.get("problem_statement")
    assert "requirements" in norm
    assert "technical_categories" in norm
    assert norm.get("run_id") == run_id
