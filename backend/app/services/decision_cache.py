"""Decisions for the on-the-fly vacancy list (ADR 0007): a stored row as engine input, and a
per-process cache of decisions. Used by the list API; cleared by the pipeline and e2e reset."""

import hashlib
import threading
from collections import OrderedDict
from collections.abc import Sequence
from datetime import datetime

from app.config import settings
from app.filters.engine import evaluate
from app.filters.profile import Decision, FilterProfile
from app.models import Vacancy
from app.scrapers.base import VacancyDTO

_DTO_FIELDS = tuple(VacancyDTO.model_fields)


def row_dto(v: Vacancy) -> VacancyDTO:
    """A stored row as engine input. Stored values are already enriched, so reading them back
    as explicit gives the same verdicts as at scrape time (pinned in test_pipeline)."""
    return VacancyDTO.model_validate({f: getattr(v, f) for f in _DTO_FIELDS})


# ponytail: per-process dict, fine for a few users and one uvicorn worker. Per DB + profile + day
# (so the age filter moves on): vacancy id -> (last_seen_at it was evaluated at, decision).
# The DB is in the key because e2e workers each have their own DB with overlapping ids.
_cache: OrderedDict[str, dict[int, tuple[datetime, Decision]]] = OrderedDict()
# The Profiles page uses two per profile (all, last day). ~5 KB per decision: 16 full entries of
# 5,000 vacancies would be ~400 MB, so a user with many profiles just counts again.
_CACHE_PROFILES = 16
_cache_lock = threading.Lock()  # guards _cache itself (sync endpoint: threadpool requests)
# Entries are filled outside the lock: dict setitem is atomic, so a race usually costs one
# duplicate evaluation. One exception: a request that read rows before a pipeline commit and
# writes after clear() can cache one stale decision; under a frozen e2e clock (unchanged
# last_seen_at) it is served until the next clear.


def clear() -> None:
    """After a pipeline run or an e2e reset: rows were rewritten, and under a frozen clock
    their last_seen_at may not have moved."""
    with _cache_lock:
        _cache.clear()


def decisions(
    db_url: str, profile: FilterProfile, rows: Sequence[Vacancy], now: datetime
) -> dict[int, Decision]:
    key = hashlib.sha256(f"{db_url}|{now.date()}|{profile.model_dump_json()}".encode()).hexdigest()
    with _cache_lock:
        entry = _cache.pop(key, {})
        _cache[key] = entry
        while len(_cache) > _CACHE_PROFILES:
            _cache.popitem(last=False)
    out = {}
    for v in rows:
        hit = entry.get(v.id)
        if hit is None or hit[0] != v.last_seen_at:  # the pipeline bumps it on every rewrite
            d = evaluate(
                profile, row_dto(v), rates=settings.rates, now=now, first_seen_at=v.first_seen_at
            )
            entry[v.id] = hit = (v.last_seen_at, d)
        out[v.id] = hit[1]
    return out
