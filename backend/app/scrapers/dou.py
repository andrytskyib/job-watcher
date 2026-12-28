import html
import io
import re
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

import feedparser  # type: ignore[import-untyped]  # no stubs or py.typed upstream
from selectolax.lexbor import LexborHTMLParser

from app.scrapers.base import BaseScraper, VacancyDTO
from app.scrapers.fields import MAX_HTML, is_cut

# Cities DOU puts in feed titles. An unknown token stops the right-to-left peel and stays in
# the company name, so a missing city only costs a location, never a wrong company split.
# ponytail: static list; extend when a fixture shows a new city in the company name.
_CITIES = {
    "Київ", "Львів", "Харків", "Одеса", "Дніпро", "Запоріжжя", "Вінниця", "Івано-Франківськ",
    "Тернопіль", "Чернівці", "Ужгород", "Луцьк", "Рівне", "Житомир", "Хмельницький", "Черкаси",
    "Чернігів", "Суми", "Полтава", "Кропивницький", "Миколаїв", "Херсон", "Кривий Ріг",
    "Біла Церква", "Мукачево", "за кордоном",
}  # fmt: skip
_CITY_ABROAD = re.compile(r"^\S.* \(([^()]+)\)$")  # "Варшава (Польща)"; known country only
_COUNTRIES = {
    "Польща", "Німеччина", "Чехія", "Португалія", "Іспанія", "Нідерланди", "Велика Британія",
    "США", "Канада", "Румунія", "Болгарія", "Литва", "Латвія", "Естонія", "Кіпр", "Хорватія",
    "Словаччина", "Угорщина", "Австрія", "Франція", "Італія", "Грузія", "Молдова", "Ізраїль",
}  # fmt: skip
_SALARY = re.compile(r"^(?:(від|до)\s*)?\$(\d+)(?:\s*[–-]\s*(\d+))?$")
_REMOTE = "віддалено"
_PATH = re.compile(r"/companies/[^/]+/vacancies/(\d+)/")  # full path, see _vacancy_url


def _peel_title(raw: str) -> dict[str, Any]:
    """`Title в Company, city…, salary, віддалено` → fields (docs/SOURCES.md#dou).

    ponytail: splits at the first " в ", so a title that itself contains " в " ("Розробник в
    команду") loses its tail to the company; the feed has no separate field to do better.
    """
    title, _, rest = html.unescape(raw).replace("\xa0", " ").partition(" в ")
    parts = [p.strip() for p in rest.split(",")]
    out: dict[str, Any] = {"title": title.strip()}
    cities: list[str] = []
    while len(parts) > 1:
        tok = parts[-1]
        if tok == _REMOTE:
            out["work_format"] = "remote"
        elif m := _SALARY.match(tok):
            lo: int | None = int(m[2])
            hi = int(m[3]) if m[3] else (None if m[1] else lo)  # "$2000" = exactly 2000
            if m[1] == "до":
                lo, hi = None, lo
            out |= {"salary_min": lo, "salary_max": hi, "salary_currency": "USD"}
            out["salary_period"] = "month"
        elif tok in _CITIES or ((c := _CITY_ABROAD.match(tok)) and c[1] in _COUNTRIES):
            cities.insert(0, tok)
        else:
            break
        parts.pop()
    out["company"] = ", ".join(parts)
    out["location"] = ", ".join(cities) or None
    return out


def _vacancy_url(link: str) -> tuple[str, str] | None:
    """(external_id, canonical url) for a jobs.dou.ua vacancy link; None for anything else."""
    try:
        u = urlsplit(link)
    except ValueError:  # e.g. "https://[jobs.dou.ua/…": invalid IPv6 netloc
        return None
    m = _PATH.fullmatch(u.path)
    if u.scheme != "https" or u.hostname != "jobs.dou.ua" or not m:
        return None
    return m[1], f"https://jobs.dou.ua{u.path}"


class DouScraper(BaseScraper):
    """jobs.dou.ua RSS feed per category. Quirks and field mapping: docs/SOURCES.md#dou."""

    name = "dou"

    def parse(self, raw: str, params: dict[str, Any]) -> list[VacancyDTO]:
        out = []
        for e in feedparser.parse(io.BytesIO(raw.encode())).entries:
            # A stream, never a str: feedparser fetches URL strings and opens path strings.
            ident = _vacancy_url(e.get("link", ""))
            if not ident:
                continue  # not a jobs.dou.ua vacancy link: nothing safe to key on
            raw_body = e.get("description", "")
            body = LexborHTMLParser(raw_body[:MAX_HTML]).text(separator="\n")
            published = e.get("published_parsed")  # struct_time in UTC
            out.append(
                VacancyDTO(
                    source=self.name,
                    external_id=ident[0],
                    url=ident[1],
                    description=re.sub(r"\n\s*\n+", "\n", body).strip(),
                    description_is_full=not is_cut(raw_body),
                    category=params.get("category"),
                    published_at=datetime(*published[:6]) if published else None,
                    **_peel_title(e.get("title", "")),
                )
            )
        return out
