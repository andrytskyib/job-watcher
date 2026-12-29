import json
import re
from datetime import UTC, datetime
from typing import Any

from app.scrapers.base import BaseScraper, SalaryPeriod, VacancyDTO
from app.scrapers.fields import (
    as_amount,
    as_obj,
    as_str,
    as_text,
    as_texts,
    html_text,
    is_cut,
    job_list,
    pay,
    stated_levels,
)

PAGE_SIZE = 20
MAX_PAGES = 3  # the newest 60 of about 160 jobs per search (2026-12-28)
# Company and job slug: together the id, at most 200 characters (the DB column). The query is kept:
# the terms ask for `applicationLink` as it is.
_LINK = re.compile(
    r"https://himalayas\.app/companies/([\w%-]{1,80})/jobs/([\w%-]{1,119})/?"
    r"(?:\?[\w%=&.-]{0,200})?",
    re.ASCII,
)
_PERIODS: dict[str, SalaryPeriod] = {"annual": "year", "monthly": "month", "hourly": "hour"}


def _page(raw: str) -> tuple[list[Any], int]:
    """(jobs, total in all pages); ValueError for anything else: an error page is not an empty
    list of jobs."""
    doc = as_obj(json.loads(raw))
    jobs, total = doc.get("jobs"), as_amount(doc.get("totalCount"))
    if total is None:
        raise ValueError("unexpected job feed shape")
    return job_list(jobs), total


def _location(x: Any) -> str | None:
    """An empty list means worldwide (API docs). With an entry we can't read the rest would look
    like the whole restriction, so then nothing is stated."""
    if x == []:
        return "Worldwide"
    places = as_texts(x)
    return ", ".join(places) if places and len(places) == len(x) else None


def _date(x: Any) -> datetime | None:
    """Unix seconds. Before 2001 is a placeholder (0), which would hide the job."""
    if not isinstance(x, int) or x < 10**9:
        return None
    try:
        return datetime.fromtimestamp(x, UTC).replace(tzinfo=None)
    except (ValueError, OverflowError, OSError):  # e.g. milliseconds
        return None


class HimalayasScraper(BaseScraper):
    """himalayas.app public search API; remote jobs only: docs/SOURCES.md."""

    name = "himalayas"

    async def fetch(self, base_url: str, params: dict[str, Any]) -> list[VacancyDTO]:
        """The newest MAX_PAGES pages: a job missing here is not a closed job."""
        found: dict[str, VacancyDTO] = {}
        for page in range(1, MAX_PAGES + 1):
            query = params if page == 1 else {**params, "page": page}
            raw = await self.fetcher.get_text(base_url, query)
            found |= {v.external_id: v for v in self.parse(raw, params)}
            if page * PAGE_SIZE >= _page(raw)[1]:
                break
        return list(found.values())

    def parse(self, raw: str, params: dict[str, Any]) -> list[VacancyDTO]:
        out = []
        for j in map(as_obj, _page(raw)[0]):
            link = _LINK.fullmatch(as_str(j.get("applicationLink")) or "")
            if not link:
                continue  # not a himalayas.app vacancy link: nothing safe to key on
            # Every field is type-checked on its own: an odd value costs that field, not the job.
            title = as_text(j.get("title"))
            description = html_text(j.get("description"))
            period = _PERIODS.get(as_str(j.get("salaryPeriod")) or "")
            out.append(
                VacancyDTO(
                    source=self.name,
                    external_id=f"{link[1]}/{link[2]}",
                    url=link[0],
                    title=title,
                    company=as_text(j.get("companyName")),
                    location=_location(j.get("locationRestrictions")),
                    work_format="remote",  # the board lists remote jobs only
                    employment_type=as_text(j.get("employmentType")) or None,
                    seniority=stated_levels(as_texts(j.get("seniority")), title),
                    description=description,
                    description_is_full=bool(description) and not is_cut(j.get("description")),
                    tags=as_texts(j.get("categories")),
                    published_at=_date(j.get("pubDate")),  # of the last update
                    expires_at=_date(j.get("expiryDate")),
                    **pay(j.get("minSalary"), j.get("maxSalary"), j.get("currency"), period),
                )
            )
        return out
