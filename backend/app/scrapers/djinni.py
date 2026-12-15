import html
import json
import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

from selectolax.lexbor import LexborHTMLParser

from app.scrapers.base import BaseScraper, SalaryPeriod, VacancyDTO

_PATH = re.compile(r"/jobs/(\d{1,12})-[\w-]+/", re.ASCII)  # full path, see _vacancy_url
_ENGLISH = re.compile(r"^English - (\S+)$")
_FORMATS = {"Full Remote": "remote", "Hybrid Remote": "hybrid", "Office Work": "office"}
_PERIODS: dict[str, SalaryPeriod] = {"MONTH": "month", "YEAR": "year", "HOUR": "hour"}
# The JSON-LD description is plain text; strip markup only when it looks like HTML: a known
# tag or any closing tag. Plain "<Generics>" or "<T extends Foo=string>" keeps its words.
# Every scan is bounded ([^<>]{0,512}): this runs on untrusted text, so no quadratic backtracking.
# A known tag counts only when its name is followed by ">", "/" or attributes of which at least
# one has "=" ("<script async src=x>"), so a comparison such as "n<a and x>0" keeps its words.
# ponytail: heuristic; an unlisted tag, or a known one with only boolean attributes
# ("<input disabled>"), with no closing tag stays as text, rendered escaped. Attribute-based
# detection was tried and ate plain TypeScript.
_HTML_TAG = re.compile(
    r"</?(?:p|br|li|ul|ol|b|i|u|em|strong|a|div|span|h[1-6]|script|style|img|table|tr|td"
    r"|svg|iframe|object|embed|math|form|input|link|meta|base)"
    r"(?:(?:\s{1,16}[\w:-]{1,64}){0,8}\s{1,16}[\w:-]{1,64}\s{0,8}=[^<>]{0,512}|\s{0,8}/?)>"
    r"|</[a-z][a-z0-9-]{0,30}\s{0,8}>",
    re.I,
)
_HIDDEN = ["script", "style", "noscript", "template"]  # their text is not vacancy text
# A line ends after every element except these, so cells, dt/dd and unlisted blocks never glue
# two words together; inline tags never split a line.
_INLINE = {"a", "b", "i", "u", "em", "strong", "span", "code", "small", "sub", "sup", "mark",
           "abbr", "s", "q", "cite", "kbd", "var", "time", "font", "-text"}  # fmt: skip


def _str(x: Any) -> str | None:
    return x if isinstance(x, str) else None


def _int(x: Any) -> int | None:
    """A salary amount: whole numbers only (2500.0 counts), bounded so it fits the DB."""
    if isinstance(x, float) and x.is_integer():
        x = int(x)
    return x if isinstance(x, int) and not isinstance(x, bool) and 0 <= x <= 10**9 else None


def _months(x: Any) -> float | None:
    """monthsOfExperience → years; anything odd (string, NaN, inf, absurd size) → None."""
    if isinstance(x, (int, float)) and not isinstance(x, bool) and 0 <= x <= 600:
        return x / 12
    return None


def _description(raw: Any) -> str:
    """Plain text, one block per line. Entities are decoded on both paths; markup that was
    entity-encoded ("&lt;script&gt;") is detected after decoding and stripped too."""
    text = _str(raw) or ""
    if not _HTML_TAG.search(text):
        text = html.unescape(text)
    if _HTML_TAG.search(text):
        # In body mode a leading <noscript>/<style> stays an element, so strip_tags drops its text.
        tree = LexborHTMLParser("<body>" + text)
        tree.strip_tags(_HIDDEN)
        body = tree.body
        for node in body.css("*") if body else ():
            if node.tag not in _INLINE:
                node.insert_after("\n")
        text = tree.text(separator="")
    return "\n".join(line for raw_line in text.splitlines() if (line := raw_line.strip()))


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


def _obj(x: Any) -> dict[str, Any]:
    return x if isinstance(x, dict) else {}


def _published(raw: Any) -> datetime | None:
    """ISO `datePosted` → naive UTC, seconds precision. No tz = UTC (ADR 0005 #4)."""
    try:
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo:
            dt = dt.astimezone(UTC)
    except (TypeError, ValueError, OverflowError):  # overflow: "0001-01-01T00:00+05:00"
        return None
    return dt.replace(microsecond=0, tzinfo=None)


def _card(page: LexborHTMLParser, ident: str) -> dict[str, Any]:
    """Work format, location and English level from the card `div#job-item-<id>`."""
    out: dict[str, Any] = {}
    card = page.css_first(f"div#job-item-{ident}")  # ident is digits only (_PATH)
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
    return out


class DjinniScraper(BaseScraper):
    """djinni.co job list: JSON-LD JobPosting + card metadata. See docs/SOURCES.md#djinni."""

    name = "djinni"

    def parse(self, raw: str, params: dict[str, Any]) -> list[VacancyDTO]:
        page = LexborHTMLParser(raw)  # never resolves URLs or paths
        out = []
        for p in _postings(page):
            ident = _vacancy_url(p.get("url"))
            if not ident:
                continue  # not a djinni.co vacancy link: nothing safe to key on
            # Every field is type-checked on its own: an odd value costs that field, not the job.
            salary = _obj(p.get("baseSalary"))
            value = _obj(salary.get("value"))
            employment = _str(p.get("employmentType"))
            out.append(
                VacancyDTO(
                    source=self.name,
                    external_id=ident[0],
                    url=ident[1],
                    title=_str(p.get("title")) or "",
                    company=_str(_obj(p.get("hiringOrganization")).get("name")) or "",
                    employment_type=employment.lower().replace("_", "-") if employment else None,
                    experience_years=_months(
                        _obj(p.get("experienceRequirements")).get("monthsOfExperience")
                    ),
                    salary_min=_int(value.get("minValue")),
                    salary_max=_int(value.get("maxValue")),
                    salary_currency=_str(salary.get("currency")),
                    salary_period=_PERIODS.get(_str(value.get("unitText")) or ""),
                    category=_str(p.get("category")) or _str(params.get("primary_keyword")),
                    industry=_str(p.get("industry")),
                    published_at=_published(p.get("datePosted")),
                    description=_description(p.get("description")),
                    description_is_full=True,
                    **_card(page, ident[0]),
                )
            )
        return out
