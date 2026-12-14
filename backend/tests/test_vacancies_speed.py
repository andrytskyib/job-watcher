"""Speed budget for the on-the-fly list (ADR 0007): warm (cached decisions) <= 300 ms on 5,000
rows, cold (nothing cached) <= 2 s on 1,000 rows narrowed by `days`. If the warm budget fails,
the next step is loading light columns first; stored decisions are the last resort."""

import random
import time
from datetime import timedelta

from sqlalchemy import insert

from app.models import Vacancy, utcnow

WORDS = (
    "we are looking for a frontend developer with angular typescript rxjs experience remote "
    "work from ukraine europe team product client salary benefits english upper-intermediate "
    "years of experience node.js testing ci agile scrum ownership communication"
).split()
PROFILE = {
    "categories": ["frontend"], "must": ["angular", "typescript"], "nice": ["rxjs"],
    "exclude_kw": ["gambling"], "domains": ["crypto", "gambling"], "seniority": ["senior"],
    "salary_min": 3000, "english": "B2", "tz": "Europe/Kyiv", "locations": ["Kyiv"],
    "blacklist": ["epam"], "agency": "penalize", "relocation": "hide",
}  # fmt: skip


def seed(db, n: int, recent: int) -> None:
    rnd, now = random.Random(1), utcnow()
    db.execute(
        insert(Vacancy),
        [
            {
                "source": "dou",
                "external_id": str(i),
                "url": f"https://x/{i}",
                "title": f"Senior Frontend Developer {i}",
                "company": f"Company {i % 700}",
                "description": " ".join(rnd.choice(WORDS) for _ in range(450)),  # ~3 KB
                "description_is_full": True,
                "tags": ["angular"],
                "salary_min": rnd.choice([None, 2500, 4000]),
                "salary_currency": "USD",
                "published_at": now - timedelta(days=1 if i < recent else 30),
                "first_seen_at": now,
                "last_seen_at": now,
                "dedupe_key": f"k{i}",
            }
            for i in range(n)
        ],
    )
    db.commit()


def timed(client, **params) -> float:
    t = time.perf_counter()
    r = client.get("/api/vacancies", params=params)
    elapsed = time.perf_counter() - t
    assert r.status_code == 200, r.text
    return elapsed


def test_warm_list_of_5000_within_300ms(client, db):
    seed(db, 5000, recent=5000)
    timed(client, **PROFILE)  # cold: fills the cache
    warm = min(timed(client, **PROFILE, page=p) for p in (1, 2, 3))
    assert warm <= 0.3, f"warm list took {warm * 1000:.0f} ms"


def test_cold_list_of_1000_recent_within_2s(client, db):
    seed(db, 5000, recent=1000)
    cold = timed(client, **PROFILE, days=7)
    assert cold <= 2.0, f"cold list took {cold * 1000:.0f} ms"
