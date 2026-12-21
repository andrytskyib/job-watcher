"""Dev entry points: `python -m app.cli run-once [--fixtures]`, `scrape NAME`, `explain ID`."""

import argparse
import asyncio
import sys
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.db import SessionLocal, create_database, make_engine, scratch_url
from app.fetchers import FixtureFetcher, PoliteFetcher
from app.filters.profile import Verdict
from app.models import Base, FilterDecision, FilterProfileRow, Vacancy
from app.pipeline import run_once
from app.scrapers.base import Fetcher
from app.scrapers.registry import all_scrapers
from app.sources_config import SourceConfig, SourcesFile, load_sources
from app.text import safe_line

RUNONCE_DB = "runonce"  # run-once --fixtures DB, see db.scratch_url; unit tests use their own


@asynccontextmanager
async def _fetcher(cfg: SourcesFile, fixtures: bool) -> AsyncIterator[Fetcher]:
    if fixtures:
        yield FixtureFetcher(cfg)
        return
    polite = PoliteFetcher.from_config(cfg)
    try:
        yield polite
    finally:
        await polite.aclose()


@contextmanager
def _session(fixtures: bool) -> Iterator[Session]:
    if not fixtures:
        with SessionLocal() as db:
            yield db
        return
    # Throwaway DB, recreated empty every run (ADR 0011 §10): never the real data, never the
    # pytest database, and no migration needed.
    url = scratch_url(RUNONCE_DB)
    create_database(url, fresh=True)
    engine = make_engine(url)
    try:
        Base.metadata.create_all(engine)
        with sessionmaker(engine, expire_on_commit=False)() as db:
            yield db
    finally:
        engine.dispose()


async def _run_once(cfg: SourcesFile, fixtures: bool) -> int:
    with _session(fixtures) as db:
        async with _fetcher(cfg, fixtures) as fetcher:
            s = await run_once(db, cfg, fetcher, notify=not fixtures)
    for name, (found, new) in s.per_source.items():
        print(f"{name}: found {found}, new {new}")
    for name, err in s.errors.items():
        print(f"{name}: ERROR {safe_line(err)}")
    print(f"visible {s.visible}, hidden {s.hidden}")
    return 1 if s.errors else 0


async def _scrape(cfg: SourcesFile, src: SourceConfig, fixtures: bool) -> int:
    async with _fetcher(cfg, fixtures) as fetcher:
        dtos = await all_scrapers()[src.scraper](fetcher).fetch(src.base_url, src.params)
    for d in dtos:
        print(
            f"{safe_line(d.external_id)}  {safe_line(d.title)} — {safe_line(d.company)}"
            f"  [{safe_line(d.location) or '?'}]"
        )
    print(f"{len(dtos)} vacancies")
    return 0


def _explain(vacancy_id: int) -> int:
    with SessionLocal() as db:
        v = db.get(Vacancy, vacancy_id)
        if v is None:
            print(f"no vacancy with id {vacancy_id}", file=sys.stderr)
            return 1
        print(f"#{v.id} {safe_line(v.title)} — {safe_line(v.company)}")
        rows = db.execute(
            select(FilterDecision, FilterProfileRow.name)
            .join(FilterProfileRow, FilterProfileRow.id == FilterDecision.profile_id)
            .where(FilterDecision.vacancy_id == vacancy_id)
        ).all()
    if not rows:
        print("no filter decisions (no active profile when the pipeline last ran)")
        return 0
    for d, profile in rows:
        print(
            f"\nprofile {safe_line(profile)}: "
            f"{'visible' if d.visible else 'hidden'}, score {d.score}"
        )
        for r in d.results:
            kind = "hard" if r["hard"] else "soft"
            name, verdict = safe_line(r["filter"]), safe_line(r["verdict"])
            line = f"{name:<16} {verdict:<9} {kind}  {safe_line(r['reason'])}"
            print(f"  {line}")
        for r in d.results:
            if r["verdict"] == Verdict.UNKNOWN:
                print(f"  unverified: {safe_line(r['filter'])}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run-once", help="run the whole pipeline once and print a summary")
    run.add_argument("--fixtures", action="store_true", help="throwaway DB + fixtures, no network")
    scrape = sub.add_parser("scrape", help="run one source and print parsed vacancies")
    scrape.add_argument("name", help="source name from config/sources.yaml")
    scrape.add_argument(
        "--fixtures", action="store_true", help="parse the saved fixture page, no network"
    )
    explain = sub.add_parser("explain", help="print the stored filter decisions of one vacancy")
    explain.add_argument("id", type=int, help="vacancy id")
    args = p.parse_args(argv)
    if args.cmd == "explain":
        return _explain(args.id)
    cfg = load_sources()
    if args.cmd == "scrape":
        src = next((s for s in cfg.sources if s.name == args.name), None)
        if src is None:
            print(f"unknown source: {args.name}", file=sys.stderr)
            return 2
        return asyncio.run(_scrape(cfg, src, args.fixtures))
    return asyncio.run(_run_once(cfg, args.fixtures))


if __name__ == "__main__":
    sys.exit(main())
