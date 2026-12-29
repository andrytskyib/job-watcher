import json
import re
from typing import Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from selectolax.lexbor import LexborHTMLParser, LexborNode

from app.scrapers.base import BaseScraper, SalaryPeriod, VacancyDTO
from app.scrapers.fields import as_amount, as_currency, as_obj, as_str, html_text, is_cut, utc_naive

PAGE_SIZE = 15  # postings on a full page
MAX_POSTINGS = 100  # more is no Djinni page; each one costs a search of its card
# A runaway guard: the biggest keyword (Fullstack) had 7 pages on 2026-12-28.
MAX_PAGES = 20
KYIV = ZoneInfo("Europe/Kyiv")  # datePosted has no offset: it is the site's local time

_PATH = re.compile(r"/jobs/(\d{1,12})-[\w-]+/", re.ASCII)  # full path, see _vacancy_url
_ENGLISH = re.compile(r"^English - (\S+)$")
_FORMATS = {"Full Remote": "remote", "Hybrid Remote": "hybrid", "Office Work": "office"}
_PERIODS: dict[str, SalaryPeriod] = {"MONTH": "month", "YEAR": "year", "HOUR": "hour"}


def _months(x: Any) -> float | None:
    """monthsOfExperience → years; anything odd (string, NaN, inf, absurd size) → None."""
    if isinstance(x, (int, float)) and not isinstance(x, bool) and 0 <= x <= 600:
        return x / 12
    return None


def _vacancy_url(link: Any) -> tuple[str, str] | None:
    """(external_id, canonical url) for a djinni.co vacancy link; None for anything else."""
    if not isinstance(link, str):
        return None
    try:
        u = urlsplit(link)
    except ValueError:  # e.g. "https://[djinni.co/…": invalid IPv6 netloc
        return None
    m = _PATH.fullmatch(u.path)
    if u.scheme != "https" or u.hostname != "djinni.co" or not m:
        return None
    return m[1], f"https://djinni.co{u.path}"


def _card(card: LexborNode | None) -> dict[str, Any]:
    """Work format, location and English level from the card `div#job-item-<id>`."""
    out: dict[str, Any] = {}
    if card is None:
        return out
    if loc := card.css_first(".location-text"):
        out["location"] = " ".join(loc.text().split()) or None
    meta = card.css_first("div.fw-medium.text-gray-800")
    for span in meta.iter() if meta else ():
        text = " ".join(span.text().split())
        if text in _FORMATS:
            out["work_format"] = _FORMATS[text]
        elif m := _ENGLISH.match(text):
            out["english_level"] = "none" if m[1] == "None" else m[1]
    return out


def _postings(page: LexborHTMLParser) -> list[dict[str, Any]]:
    out = []
    for script in page.css('script[type="application/ld+json"]'):
        try:
            data = json.loads(script.text())
        except ValueError:  # JSONDecodeError, or an int past the max-str-digits limit
            continue
        items = [data] if isinstance(data, dict) else data if isinstance(data, list) else []
        out += [i for i in items if isinstance(i, dict) and i.get("@type") == "JobPosting"]
    if len(out) > MAX_POSTINGS:
        raise ValueError(f"{len(out)} postings on one page")
    return out


class DjinniScraper(BaseScraper):
    """djinni.co job list: JSON-LD JobPosting + card metadata. See docs/SOURCES.md#djinni."""

    name = "djinni"
    complete_listing = True

    async def fetch(self, base_url: str, params: dict[str, Any]) -> list[VacancyDTO]:
        """Every page of the keyword. An error on any page propagates: the pipeline takes a
        returned list as complete and closes what is missing from it."""
        found: dict[str, VacancyDTO] = {}
        for page in range(1, MAX_PAGES + 1):
            query = params if page == 1 else {**params, "page": page}
            raw = await self.fetcher.get_text(base_url, query)
            postings = _postings(LexborHTMLParser(raw))
            if page > 1 and not postings:  # past the end there are other jobs, never none
                raise RuntimeError(f"page {page} has no job data")
            new = {v.external_id: v for v in self.parse(raw, params) if v.external_id not in found}
            found |= new
            # Past the end the site redirects to all jobs: other keywords, so nothing new.
            if not new or len(postings) < PAGE_SIZE:
                break
        else:
            raise RuntimeError(f"incomplete listing: page {MAX_PAGES} is still full")
        return list(found.values())

    def parse(self, raw: str, params: dict[str, Any]) -> list[VacancyDTO]:
        page = LexborHTMLParser(raw)  # never resolves URLs or paths
        keyword = as_str(params.get("primary_keyword"))
        # One pass over the page instead of a search of all of it per posting.
        cards = {c.id: c for c in reversed(page.css("div[id^=job-item-]"))}  # first one wins
        out = []
        for p in _postings(page):
            ident = _vacancy_url(p.get("url"))
            if not ident:
                continue  # not a djinni.co vacancy link: nothing safe to key on
            category = as_str(p.get("category"))
            if keyword and category and category.casefold() != keyword.casefold():
                continue  # an unknown keyword or a page past the end lists every job
            # Every field is type-checked on its own: an odd value costs that field, not the job.
            salary = as_obj(p.get("baseSalary"))
            value = as_obj(salary.get("value"))
            employment = as_str(p.get("employmentType"))
            out.append(
                VacancyDTO(
                    source=self.name,
                    external_id=ident[0],
                    url=ident[1],
                    title=as_str(p.get("title")) or "",
                    company=as_str(as_obj(p.get("hiringOrganization")).get("name")) or "",
                    employment_type=employment.lower().replace("_", "-") if employment else None,
                    experience_years=_months(
                        as_obj(p.get("experienceRequirements")).get("monthsOfExperience")
                    ),
                    salary_min=as_amount(value.get("minValue")),
                    salary_max=as_amount(value.get("maxValue")),
                    salary_currency=as_currency(salary.get("currency")),
                    salary_period=_PERIODS.get(as_str(value.get("unitText")) or ""),
                    category=category or keyword,
                    industry=as_str(p.get("industry")),
                    published_at=utc_naive(p.get("datePosted"), KYIV),
                    description=html_text(p.get("description")),
                    description_is_full=not is_cut(p.get("description")),
                    **_card(cards.get(f"job-item-{ident[0]}")),
                )
            )
        return out
