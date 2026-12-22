"""One-time copy of the pre-#21 SQLite file into Postgres (ADR 0011 §12,
docs/MIGRATE_TO_POSTGRES.md).

Tables are reflected on both sides, never the ORM models: the file and the database must be at
the same Alembic revision, which may be older than the code."""

from pathlib import Path

import sqlalchemy as sa


class ImportRefused(Exception):
    """A precondition failed; nothing was written."""


def _revision(c: sa.Connection) -> str | None:
    if not sa.inspect(c).has_table("alembic_version"):
        return None
    rev: str | None = c.scalar(sa.text("SELECT version_num FROM alembic_version"))
    return rev


def _tables(c: sa.Connection) -> dict[str, sa.Table]:
    meta = sa.MetaData()
    meta.reflect(c)
    return {t.name: t for t in meta.sorted_tables if t.name != "alembic_version"}  # FK order


def _count(c: sa.Connection, t: sa.Table) -> int:
    return c.scalar(sa.select(sa.func.count()).select_from(t)) or 0


def import_sqlite(path: Path, target: sa.Engine, *, force: bool = False) -> dict[str, int]:
    """Copies every table in one transaction, keeping ids; returns rows per table. `force`
    deletes the target's rows first (same transaction: a failed import restores them)."""
    if not path.is_file():
        raise ImportRefused(f"no such file: {path}")
    source = sa.create_engine(
        sa.URL.create(
            "sqlite", database=path.resolve().as_uri(), query={"mode": "ro", "uri": "true"}
        )
    )
    try:
        with source.connect() as src, target.begin() as dst:
            return _copy(src, dst, force)
    finally:
        source.dispose()


def _copy(src: sa.Connection, dst: sa.Connection, force: bool) -> dict[str, int]:
    have, want = _revision(dst), _revision(src)
    if want is None:
        raise ImportRefused("the SQLite file has no alembic_version: not a Job Watcher database")
    if have != want:
        raise ImportRefused(
            f"Postgres is at revision {have}, the SQLite file at {want}: "
            f"run `uv run alembic upgrade {want}` (or `downgrade {want}`) first"
        )
    old, new = _tables(src), _tables(dst)
    if old.keys() != new.keys():
        raise ImportRefused(f"different tables: {sorted(old.keys() ^ new.keys())}")
    if used := [n for n, t in new.items() if _count(dst, t)]:
        if not force:
            raise ImportRefused(f"Postgres is not empty ({', '.join(used)}): see --force")
        for t in reversed(new.values()):
            dst.execute(t.delete())
    counts = {}
    for name, t in new.items():
        # The reflected SQLite types turn its text into Python values (JSON, bool, datetime).
        # Ordered by key: a repost's original, always an older row, goes in before it.
        q = sa.select(*(old[name].c[c.name] for c in t.c)).order_by(*old[name].primary_key)
        if rows := [dict(r) for r in src.execute(q).mappings()]:
            dst.execute(t.insert(), rows)
        counts[name] = _count(src, old[name])
        if (got := _count(dst, t)) != counts[name]:
            raise RuntimeError(f"{name}: {counts[name]} rows in SQLite, {got} in Postgres")
        if "id" in t.c:  # serial keys: the next insert continues after the imported ids
            top = sa.func.max(t.c.id)
            seq = sa.func.pg_get_serial_sequence(name, "id")
            dst.execute(sa.select(sa.func.setval(seq, sa.func.coalesce(top, 1), top.is_not(None))))
    return counts
