from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select

from app.config import settings
from app.db import DB
from app.models import ScrapeRun, Source
from app.pipeline import RunSummary
from app.schemas import RunSummaryOut, ScrapeRunOut, SourceCounts, SourceStatusOut
from app.scrapers.base import Fetcher
from app.services.scheduler import RunInProgress, run_sources, shared_fetcher
from app.sources_config import SourcesFile, load_sources

router = APIRouter(prefix="/api", tags=["runs"])


def get_fetcher() -> Fetcher:
    return shared_fetcher()  # process-wide, so politeness delays and caches hold across runs


def same_origin_or_allowed(request: Request) -> None:
    """Bodiless POSTs are CORS "simple requests": any page could start a run without a
    preflight. A browser sends Origin; no Origin (curl, server-to-server) is allowed."""
    origin = request.headers.get("origin")
    if origin and origin not in {*settings.cors_origins, str(request.base_url).rstrip("/")}:
        raise HTTPException(403, "Cross-origin run requests are not allowed")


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


@router.get("/sources", response_model=list[SourceStatusOut])
def list_sources(db: DB) -> list[SourceStatusOut]:
    state = {s.name: s for s in db.scalars(select(Source))}
    out = []
    for s in load_sources().sources:
        row = state.get(s.name)
        out.append(
            SourceStatusOut(
                name=s.name,
                scraper=s.scraper,
                enabled=s.enabled,
                last_run_at=row.last_run_at if row else None,
                last_status=row.last_status if row else None,
                last_error=row.last_error if row else None,
            )
        )
    return out
