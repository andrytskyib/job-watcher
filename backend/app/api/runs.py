from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select

from app.config import settings
from app.db import DB
from app.models import ScrapeRun, Source
from app.pipeline import RunSummary, switched_off
from app.schemas import (
    RunSummaryOut,
    ScrapeRunOut,
    SourceCounts,
    SourcePatch,
    SourceStatusOut,
)
from app.scrapers.base import Fetcher
from app.scrapers.registry import all_scrapers
from app.services.scheduler import RunInProgress, next_run_at, run_sources, shared_fetcher
from app.sources_config import SourceConfig, SourcesFile, load_sources

router = APIRouter(prefix="/api", tags=["runs"])


def get_fetcher() -> Fetcher:
    return shared_fetcher()  # process-wide, so politeness delays and caches hold across runs


def same_origin_or_allowed(request: Request) -> None:
    """Guards the run POSTs and the source toggle PATCH. Bodiless POSTs are CORS "simple
    requests": any page could start a run without a preflight. A browser sends Origin; no
    Origin (curl, server-to-server) is allowed."""
    origin = request.headers.get("origin")
    if origin and origin not in {*settings.cors_origins, str(request.base_url).rstrip("/")}:
        raise HTTPException(403, "Cross-origin write requests are not allowed")


FetcherDep = Annotated[Fetcher, Depends(get_fetcher)]


async def _run(db: DB, cfg: SourcesFile, fetcher: Fetcher, only: set[str] | None) -> RunSummaryOut:
    try:
        summary: RunSummary = await run_sources(db, cfg, fetcher, only)
    except RunInProgress:
        raise HTTPException(409, "A run is already in progress; try again later") from None
    return RunSummaryOut(
        per_source={
            n: SourceCounts(found=found, new=new) for n, (found, new) in summary.per_source.items()
        },
        errors=summary.errors,
        visible=summary.visible,
        hidden=summary.hidden,
    )


@router.post("/runs", response_model=RunSummaryOut, dependencies=[Depends(same_origin_or_allowed)])
async def run_all(db: DB, fetcher: FetcherDep) -> RunSummaryOut:
    return await _run(db, load_sources(), fetcher, None)


@router.post(
    "/sources/{name}/run",
    response_model=RunSummaryOut,
    dependencies=[Depends(same_origin_or_allowed)],
)
async def run_source(name: str, db: DB, fetcher: FetcherDep) -> RunSummaryOut:
    cfg = load_sources()
    src = next((s for s in cfg.sources if s.name == name), None)
    if src is None:
        raise HTTPException(404, "Source not found")
    if not src.enabled:
        raise HTTPException(409, "Source is disabled in sources.yaml")
    if name in switched_off(db):
        raise HTTPException(409, "Source is disabled")
    return await _run(db, cfg, fetcher, {name})


@router.get("/runs", response_model=list[ScrapeRunOut])
def list_runs(db: DB, limit: int = Query(50, ge=1, le=200)) -> list[ScrapeRunOut]:
    rows = db.execute(
        select(ScrapeRun, Source.name)
        .join(Source)
        .order_by(ScrapeRun.started_at.desc(), ScrapeRun.id.desc())
        .limit(limit)
    ).all()
    return [
        ScrapeRunOut(
            id=r.id,
            source=name,
            started_at=r.started_at,
            finished_at=r.finished_at,
            found_count=r.found_count,
            new_count=r.new_count,
            error=r.error,
        )
        for r, name in rows
    ]


def _status(s: SourceConfig, row: Source | None) -> SourceStatusOut:
    enabled = s.enabled and (row is None or row.enabled)
    return SourceStatusOut(
        name=s.name,
        scraper=s.scraper,
        enabled=enabled,
        enabled_in_config=s.enabled,
        last_run_at=row.last_run_at if row else None,
        last_status=row.last_status if row else None,
        last_error=row.last_error if row else None,
        next_run_at=next_run_at(s.name) if enabled else None,
    )


@router.get("/sources", response_model=list[SourceStatusOut])
def list_sources(db: DB) -> list[SourceStatusOut]:
    state = {s.name: s for s in db.scalars(select(Source))}
    return [_status(s, state.get(s.name)) for s in load_sources().sources]


@router.patch(
    "/sources/{name}",
    response_model=SourceStatusOut,
    dependencies=[Depends(same_origin_or_allowed)],
)
def update_source(name: str, patch: SourcePatch, db: DB) -> SourceStatusOut:
    src = next((s for s in load_sources().sources if s.name == name), None)
    if src is None:
        raise HTTPException(404, "Source not found")
    row = db.scalar(select(Source).where(Source.name == name))
    if row is None:
        cls = all_scrapers().get(src.scraper)
        if cls is None:
            raise HTTPException(409, f"Unknown scraper {src.scraper!r}")
        row = Source(name=name, kind=cls.name, config=src.params)
        db.add(row)
    row.enabled = patch.enabled
    db.commit()
    return _status(src, row)
