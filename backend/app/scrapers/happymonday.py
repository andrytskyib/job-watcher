import html
import json
import re
from typing import Any
from urllib.parse import urlsplit

from app.scrapers.base import BaseScraper, VacancyDTO, WorkFormat
from app.scrapers.fields import as_amount, as_currency, as_obj, as_str, html_text, is_cut, utc_naive

MAX_PAGES = 5  # of 100 jobs; a category had 17 at most (2026-12-28)
# Some postings carry an unfilled template ("Description Requirements Nice to have"): text this
# short proves nothing about what the job lacks. Real ones start at about 900 characters.
MIN_FULL_DESCRIPTION = 200
_PATH = re.compile(r"/jobs/(\d{1,12})/?", re.ASCII)
_ABOVE_SENIOR = re.compile(r"\b(?:team|tech)?lead\b|\bprincipal\b|тімлід|техлід", re.I)
_FORMATS: dict[str, WorkFormat] = {"remote": "remote", "hybrid": "hybrid", "office": "office"}
# The levels the site's own search filter names; "not-important" = "Англійська необов'язкова".
_ENGLISH = {
    "not-important": "none", "pre-intermediate": "A2", "intermediate": "B1", "upper": "B2",
    "advanced": "C1",
}  # fmt: skip


def _page(raw: str) -> tuple[list[Any], int]:
    """(jobs, total in all pages); ValueError for anything else: an error page is not an empty
    list of jobs."""
    doc = as_obj(json.loads(raw))
    jobs, total = doc.get("data"), as_amount(as_obj(doc.get("meta")).get("total"))
    if doc.get("success") is not True or not isinstance(jobs, list) or total is None:
        raise ValueError("unexpected job feed shape")
    return jobs, total


def _list(x: Any) -> list[Any]:
    return x if isinstance(x, list) else []


def _strs(x: Any) -> list[str]:
    return [s for i in _list(x) if (s := as_str(i))]


def _names(x: Any) -> list[str]:
    return [s for i in _list(x) if (s := _text(as_obj(i).get("name")))]


def _text(x: Any) -> str:
    return html.unescape(as_str(x) or "").strip()  # titles come as "Ranking &amp; Retrieval"


def _only(x: Any) -> str:
    """The value of a one-item list: several mean "any of these", which one field can't say."""
    values = _strs(x)
    return values[0] if len(values) == 1 and len(_list(x)) == 1 else ""


def _bound(x: Any) -> int | None:
    """Salary bounds are strings ("2000") in the feed."""
    return as_amount(int(x) if isinstance(x, str) and re.fullmatch(r"[0-9]{1,10}", x) else x)


def _salary(x: Any) -> dict[str, Any]:
    s = as_obj(x)
    if s.get("type") != "monthly":
        return {}  # the filter reads a missing period as "month": an hourly rate would hide a job
    lo, hi = _bound(s.get("min")), _bound(s.get("max"))
    if lo is None and hi is None:
        return {}
    return {
        "salary_min": lo,
        "salary_max": hi,
        "salary_currency": as_currency(s.get("currency")),
        "salary_period": "month",
    }


def _seniority(levels: Any, title: str) -> str | None:
    """The stated levels. The feed has none above "senior", so a title that names lead or
    principal adds it: such a job fits a profile of either level."""
    names = _strs(levels)
    if "senior" in names:
        names += [m[0].lower() for m in _ABOVE_SENIOR.finditer(title)]
    return ", ".join(names) or None


def _vacancy_url(link: Any) -> tuple[str, str] | None:
    """(external_id, canonical url) for a happymonday.ua vacancy link; None for anything else."""
    try:
        u = urlsplit(as_str(link) or "")
    except ValueError:  # e.g. "https://[happymonday.ua/…": invalid IPv6 netloc
        return None
    m = _PATH.fullmatch(u.path)
    if u.scheme != "https" or u.hostname != "happymonday.ua" or not m:
        return None
    return m[1], f"https://happymonday.ua/jobs/{m[1]}"


class HappyMondayScraper(BaseScraper):
    """happymonday.ua public job feed, the only access its terms allow: docs/SOURCES.md."""

    name = "happymonday"

    async def fetch(self, base_url: str, params: dict[str, Any]) -> list[VacancyDTO]:
        """Every page, or an error: the pipeline takes a returned list as complete and closes
        what is missing from it."""
        found: dict[str, VacancyDTO] = {}
        ids: set[str] = set()
        total = 0
        for page in range(1, MAX_PAGES + 1):
            query = params if page == 1 else {**params, "page": page}
            raw = await self.fetcher.get_text(base_url, query)
            jobs, total = _page(raw)
            found |= {v.external_id: v for v in self.parse(raw, params)}
            before = len(ids)
            ids |= {str(as_obj(j).get("id") or j) for j in jobs}
            if len(ids) >= total:
                return list(found.values())
            if len(ids) == before:
                break
        raise RuntimeError(f"incomplete job feed: {len(ids)} of {total} jobs in {page} pages")

    def parse(self, raw: str, params: dict[str, Any]) -> list[VacancyDTO]:
        out = []
        for j in map(as_obj, _page(raw)[0]):
            ident = _vacancy_url(j.get("url"))
            if not ident:
                continue  # not a happymonday.ua vacancy link: nothing safe to key on
            # Every field is type-checked on its own: an odd value costs that field, not the job.
            anonymous = j.get("is_anonymous") is True
            description = html_text(j.get("description"))
            title = _text(j.get("title"))
            out.append(
                VacancyDTO(
                    source=self.name,
                    external_id=ident[0],
                    url=ident[1],
                    title=title,
                    company="" if anonymous else _text(as_obj(j.get("company")).get("name")),
                    location=", ".join(_names(j.get("cities"))) or None,
                    work_format=_FORMATS.get(_only(j.get("job_format"))),
                    employment_type=", ".join(_strs(j.get("job_type"))) or None,
                    seniority=_seniority(j.get("job_level"), title),
                    english_level=_ENGLISH.get(_only(j.get("english_level"))),
                    description=description,
                    description_is_full=len(description) >= MIN_FULL_DESCRIPTION
                    and not is_cut(j.get("description")),
                    tags=_names(j.get("categories")),
                    category=as_str(params.get("category")),
                    published_at=utc_naive(j.get("published_at")),
                    **_salary(j.get("salary")),
                )
            )
        return out
