"""Fill the DB with ~20 fake vacancies. Run: `uv run python -m app.seed` (skips if data exists)."""

import random
from datetime import timedelta

from sqlalchemy import select

from app.auth import first_admin
from app.db import SessionLocal
from app.models import Source, Status, UserVacancyState, Vacancy, utcnow
from app.services.dedupe import dedupe_key

COMPANIES = ["SoftServe", "EPAM", "GlobalLogic", "Grammarly", "MacPaw", "Preply", "Ajax Systems"]
TITLES = [
    ("Senior Python Developer", "senior", ["python", "django"]),
    ("Middle Angular Developer", "middle", ["angular", "typescript"]),
    ("Fullstack Engineer (Python/Angular)", "middle", ["python", "angular"]),
    ("Junior QA Engineer", "junior", ["qa"]),
    ("Lead Backend Engineer", "lead", ["python", "fastapi"]),
    ("Розробник Python", "middle", ["python"]),
    ("Senior Frontend Engineer", "senior", ["angular", "rxjs"]),
]
LOCATIONS = ["Kyiv", "Lviv", "Remote", "Warsaw", "Odesa"]


def make_vacancies(n: int = 20, seed: int = 42) -> list[Vacancy]:
    rnd = random.Random(seed)
    now = utcnow()
    out: list[Vacancy] = []
    for i in range(n):
        title, seniority, tags = rnd.choice(TITLES)
        company = rnd.choice(COMPANIES)
        loc = rnd.choice(LOCATIONS)
        low = rnd.choice([None, 1500, 2500, 3500, 5000])
        published = now - timedelta(hours=rnd.randint(1, 24 * 10))
        out.append(
            Vacancy(
                source=rnd.choice(["dou", "djinni"]),
                external_id=f"seed-{i}",
                url=f"https://example.com/jobs/{i}",
                title=title,
                company=company,
                location=loc,
                work_format="remote" if loc == "Remote" or rnd.random() < 0.4 else None,
                employment_type=rnd.choice(["full-time", "part-time", "contract"]),
                seniority=seniority,
                salary_min=low,
                salary_max=low + 1500 if low else None,
                salary_currency="USD" if low else None,
                description=f"{title} at {company}. Stack: {', '.join(tags)}.",
                tags=tags,
                published_at=published,
                first_seen_at=published,
                last_seen_at=now,
                dedupe_key=dedupe_key(company, title),
            )
        )
    # Same job on the other source, so the UI shows a grouped duplicate.
    for i, src in enumerate(out[:3]):
        other = "djinni" if src.source == "dou" else "dou"
        out.append(
            Vacancy(
                **{
                    c: getattr(src, c)
                    for c in (
                        "title",
                        "company",
                        "location",
                        "work_format",
                        "seniority",
                        "description",
                        "tags",
                        "published_at",
                        "first_seen_at",
                        "last_seen_at",
                        "dedupe_key",
                    )
                },
                source=other,
                external_id=f"seed-dup-{i}",
                url=f"https://example.org/jobs/dup-{i}",
            )
        )
    return out


def main() -> None:
    with SessionLocal() as db:
        if db.scalar(select(Vacancy.id).limit(1)):
            print("DB already has vacancies; skipping seed.")
            return
        db.add_all(
            [
                Source(kind="dou", name="DOU Python", config={"category": "Python"}),
                Source(kind="djinni", name="Djinni Python", config={"keywords": "python"}),
                Source(kind="linkedin", name="LinkedIn alerts", enabled=False, config={}),
            ]
        )
        vs = make_vacancies()
        db.add_all(vs)
        db.flush()
        if admin := first_admin(db):  # statuses are per user
            for v, status in zip(vs, Status, strict=False):
                db.add(UserVacancyState(user_id=admin.id, vacancy_id=v.id, status=status))
        db.commit()
        print(f"Seeded {len(vs)} vacancies and 3 sources.")
        if not admin:
            print("No statuses: there is no admin yet (make create-admin EMAIL=...).")


if __name__ == "__main__":
    main()
