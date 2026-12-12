"""One full run: scrapers -> normalize -> enrich -> dedupe -> store -> filter engine.
See docs/ARCHITECTURE.md. Used by the scheduler, `make run-once` and the e2e test."""

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.scrapers.base import Fetcher
from app.sources_config import SourcesFile


@dataclass
class RunSummary:
    per_source: dict[str, tuple[int, int]]  # name -> (found, new)
    errors: dict[str, str]  # name -> error; one failing source never stops the others
    visible: int
    hidden: int


async def run_once(db: Session, sources: SourcesFile, fetcher: Fetcher) -> RunSummary:
    # TODO(next task): implement; tests/e2e/test_pipeline.py is the spec (xfail now).
    raise NotImplementedError
