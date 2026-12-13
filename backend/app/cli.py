"""Dev entry points: `python -m app.cli run-once [--fixtures]`, `scrape NAME`, `explain ID`."""

import argparse
import asyncio
import sys
import unicodedata
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import SessionLocal, make_engine
from app.fetchers import FixtureFetcher, PoliteFetcher
from app.filters.profile import Verdict
from app.models import Base, FilterDecision, FilterProfileRow, Vacancy
from app.pipeline import run_once
from app.scrapers.base import Fetcher
from app.scrapers.registry import all_scrapers
from app.sources_config import SourceConfig, SourcesFile, load_sources

_UNSAFE = {"Cc", "Cf", "Cs", "Zl", "Zp"}  # controls, format (bidi), surrogates, line seps


def _safe(s: str | None) -> str:
    """Third-party text for a terminal: control/format chars (ESC, CR/LF, bidi) -> space."""
    return " ".join(
        "".join(" " if unicodedata.category(c) in _UNSAFE else c for c in s or "").split()
    )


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


def _session(fixtures: bool) -> Session:
    if not fixtures:
        return SessionLocal()
    # Throwaway DB: fixture runs never touch jobwatcher.db and need no migration.
    engine = make_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(engine, expire_on_commit=False)()


async def _run_once(cfg: SourcesFile, fixtures: bool) -> int:
    with _session(fixtures) as db:
        async with _fetcher(cfg, fixtures) as fetcher:
            s = await run_once(db, cfg, fetcher)
    for name, (found, new) in s.per_source.items():
        print(f"{name}: found {found}, new {new}")
    for name, err in s.errors.items():
        print(f"{name}: ERROR {_safe(err)}")
    print(f"visible {s.visible}, hidden {s.hidden}")
    return 1 if s.errors else 0


async def _scrape(cfg: SourcesFile, src: SourceConfig, fixtures: bool) -> int:
    async with _fetcher(cfg, fixtures) as fetcher:
        dtos = await all_scrapers()[src.scraper](fetcher).fetch(src.base_url, src.params)
    for d in dtos:
        print(
            f"{_safe(d.external_id)}  {_safe(d.title)} — {_safe(d.company)}"
            f"  [{_safe(d.location) or '?'}]"
        )
    print(f"{len(dtos)} vacancies")
    return 0


def _explain(vacancy_id: int) -> int:
    with SessionLocal() as db:
        v = db.get(Vacancy, vacancy_id)
        if v is None:
            print(f"no vacancy with id {vacancy_id}", file=sys.stderr)
            return 1
        print(f"#{v.id} {_safe(v.title)} — {_safe(v.company)}")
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
            f"\nprofile {_safe(profile)}: {'visible' if d.visible else 'hidden'}, score {d.score}"
        )
        for r in d.results:
            kind = "hard" if r["hard"] else "soft"
            line = f"{_safe(r['filter']):<16} {_safe(r['verdict']):<9} {kind}  {_safe(r['reason'])}"
            print(f"  {line}")
        for r in d.results:
            if r["verdict"] == Verdict.UNKNOWN:
                print(f"  unverified: {_safe(r['filter'])}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run-once", help="run the whole pipeline once and print a summary")
    run.add_argument("--fixtures", action="store_true", help="in-memory DB + fixtures, no network")
    scrape = sub.add_parser("scrape", help="run one source and print parsed vacancies")
    scrape.add_argument("name", help="source name from config/sources.yaml")
    scrape.add_argument("--fixtures", action="store_true")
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
