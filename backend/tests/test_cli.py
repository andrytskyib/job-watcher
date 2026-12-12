"""`python -m app.cli` is the dev entry point; it is a stub until the pipeline exists."""

import pytest

from app.cli import main


@pytest.mark.xfail(strict=True, reason="TODO(next task): wire app.cli to app.pipeline.run_once")
def test_run_once_on_fixtures_succeeds() -> None:
    # In-process, so the conftest socket guard proves fixtures mode stays offline. When this
    # passes, delete the marker; scripts/gates/integration.sh then enforces run-once on push.
    assert main(["run-once", "--fixtures"]) == 0
