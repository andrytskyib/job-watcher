import json
import re
from typing import Any

from app.scrapers.base import BaseScraper, SalaryPeriod, VacancyDTO
from app.scrapers.fields import (
    as_obj,
    as_str,
    as_text,
    as_texts,
    html_text,
    is_cut,
    job_list,
    pay,
    stated_levels,
    utc_naive,
)

_LINK = re.compile(
    r"https://jobicy\.com/jobs/(\d{1,12})-[\w%-]{1,300}/?(?:\?[\w%=&.-]{0,200})?", re.ASCII
)
_PERIODS: dict[str, SalaryPeriod] = {"yearly": "year", "monthly": "month", "hourly": "hour"}


def _jobs(raw: str) -> list[Any]:
    """ValueError for anything but a job list: an error page is not an empty one."""
    doc = as_obj(json.loads(raw))
    if doc.get("success") is not True:
        raise ValueError("unexpected job feed shape")
    return job_list(doc.get("jobs"))


def _levels(x: Any) -> list[str]:
    """ "Entry-Level, Junior" → both; "Any" says nothing; "Midweight" is their middle."""
    names = [s.strip() for s in as_text(x).split(",")]
    return ["middle" if s == "Midweight" else s for s in names if s and s != "Any"]


class JobicyScraper(BaseScraper):
    """jobicy.com public jobs API; remote jobs of the last 7 days: docs/SOURCES.md.

    One request, no paging: the search had 34 jobs of at most 100 (2026-12-28), newest first."""

    name = "jobicy"

    def parse(self, raw: str, params: dict[str, Any]) -> list[VacancyDTO]:
        out = []
        for j in map(as_obj, _jobs(raw)):
            link = _LINK.fullmatch(as_str(j.get("url")) or "")
            if not link:
                continue  # not a jobicy.com vacancy link: nothing safe to key on
            # Every field is type-checked on its own: an odd value costs that field, not the job.
            title = as_text(j.get("jobTitle"))
            description = html_text(j.get("jobDescription"))
            period = _PERIODS.get(as_str(j.get("salaryPeriod")) or "")
            out.append(
                VacancyDTO(
                    source=self.name,
                    external_id=link[1],
                    url=link[0],
                    title=title,
                    company=as_text(j.get("companyName")),
                    location=as_text(j.get("jobGeo")) or None,
                    work_format="remote",  # the board lists remote jobs only
                    employment_type=", ".join(as_texts(j.get("jobType"))) or None,
                    seniority=stated_levels(_levels(j.get("jobLevel")), title),
                    description=description,
                    description_is_full=bool(description) and not is_cut(j.get("jobDescription")),
                    tags=as_texts(j.get("jobIndustry")),
                    published_at=utc_naive(j.get("pubDate")),
                    expires_at=utc_naive(j.get("expiryDate")),
                    **pay(j.get("salaryMin"), j.get("salaryMax"), j.get("salaryCurrency"), period),
                )
            )
        return out
