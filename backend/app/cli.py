"""Dev entry points: `python -m app.cli run-once [--fixtures]`, `scrape NAME`, `explain ID`,
`import-sqlite PATH`, `create-admin EMAIL`."""

import argparse
import asyncio
import getpass
import sys
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import column, insert, select, table
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app import db as app_db
from app.auth import first_admin
from app.db import SessionLocal, create_database, make_engine, scratch_url
from app.fetchers import FixtureFetcher, PoliteFetcher
from app.filters.profile import Verdict
from app.import_sqlite import ImportRefused, import_sqlite
from app.models import Base, FilterDecision, FilterProfileRow, User, Vacancy, utcnow
from app.pipeline import run_once
from app.schemas import Email, NewPassword
from app.scrapers.base import Fetcher
from app.scrapers.registry import all_scrapers
from app.services.passwords import hash_password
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


def _explain(vacancy_id: int, email: str | None) -> int:
    with SessionLocal() as db:
        if email is None:
            user = first_admin(db)
        else:
            user = db.scalar(select(User).where(User.email == email.strip().lower()))
        if user is None:
            who = f"no user {safe_line(email)}" if email else "no admin yet: run create-admin"
            print(who, file=sys.stderr)
            return 1
        v = db.get(Vacancy, vacancy_id)
        if v is None:
            print(f"no vacancy with id {vacancy_id}", file=sys.stderr)
            return 1
        print(f"#{v.id} {safe_line(v.title)} — {safe_line(v.company)}")
        if v.expires_at is not None and v.expires_at <= utcnow():
            print(f"expired {v.expires_at:%Y-%m-%d}: only a user with a status or notes sees it")
        rows = db.execute(
            select(FilterDecision, FilterProfileRow.name)
            .join(FilterProfileRow, FilterProfileRow.id == FilterDecision.profile_id)
            .where(FilterDecision.vacancy_id == vacancy_id, FilterProfileRow.user_id == user.id)
        ).all()
    if not rows:
        print(
            f"no filter decisions for {user.email} (no active profile when the pipeline last ran)"
        )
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


def _import_sqlite(path: Path, force: bool) -> int:
    try:
        counts = import_sqlite(path, app_db.engine, force=force)
    except ImportRefused as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1
    except DBAPIError as e:  # not str(e): it carries the row's values
        msg = getattr(getattr(e.orig, "diag", None), "message_primary", None) or str(e.orig)
        print(f"failed, nothing imported: {safe_line(msg)}", file=sys.stderr)
        return 1
    for name, n in counts.items():
        print(f"{name}: {n} in SQLite, {n} in Postgres")
    return 0


# #23's columns by name, never the ORM model: create-admin also runs while the database is still
# at #23's revision, before #24's migration can move data to the admin (ADR 0010 §10).
_USERS = table("users", *map(column, ("email", "password_hash", "role", "is_active", "created_at")))


def _create_admin(raw_email: str) -> int:
    try:
        email = TypeAdapter(Email).validate_python(raw_email)
    except ValidationError:
        print(f"not an email address: {safe_line(raw_email)}", file=sys.stderr)
        return 1
    password = getpass.getpass(f"Password for {email} (12 to 128 characters): ")
    try:
        TypeAdapter(NewPassword).validate_python(password)
    except ValidationError:
        print("the password must be 12 to 128 characters", file=sys.stderr)
        return 1
    if getpass.getpass("Repeat it: ") != password:
        print("the passwords don't match", file=sys.stderr)
        return 1
    with SessionLocal() as db:
        try:
            db.execute(
                insert(_USERS).values(
                    email=email,
                    password_hash=hash_password(password),
                    role="admin",
                    is_active=True,
                    created_at=utcnow(),
                )
            )
            db.commit()
        except IntegrityError:
            print(f"{email} already has an account", file=sys.stderr)
            return 1
    print(f"admin {email} created")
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
    explain.add_argument("--user", metavar="EMAIL", help="whose profiles; default: first admin")
    imp = sub.add_parser("import-sqlite", help="copy the old SQLite file into Postgres, once")
    imp.add_argument("path", type=Path, help="e.g. jobwatcher.db")
    imp.add_argument("--force", action="store_true", help="DELETE the rows Postgres has first")
    admin = sub.add_parser("create-admin", help="create an admin account; asks for the password")
    admin.add_argument("email")
    args = p.parse_args(argv)
    if args.cmd == "create-admin":
        return _create_admin(args.email)
    if args.cmd == "import-sqlite":
        return _import_sqlite(args.path, args.force)
    if args.cmd == "explain":
        return _explain(args.id, args.user)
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
