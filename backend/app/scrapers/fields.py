"""Type checks and text conversion for untrusted source data, shared by the JSON parsers."""

import html
import re
from datetime import UTC, datetime, tzinfo
from typing import Any

from selectolax.lexbor import LexborHTMLParser

from app.scrapers.base import SalaryPeriod

# A description may be plain text; strip markup only when it looks like HTML: a known
# tag or any closing tag. Plain "<Generics>" or "<T extends Foo=string>" keeps its words.
# Every scan is bounded ([^<>]{0,512}): this runs on untrusted text, so no quadratic backtracking.
# A known tag counts only when its name is followed by ">", "/" or attributes of which at least
# one has "=" ("<script async src=x>"), so a comparison such as "n<a and x>0" keeps its words.
# ponytail: heuristic; an unlisted tag, or a known one with only boolean attributes
# ("<input disabled>"), with no closing tag stays as text, rendered escaped. Attribute-based
# detection was tried and ate plain TypeScript.
HTML_TAG = re.compile(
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


def as_str(x: Any) -> str | None:
    """A string safe to store: a NUL (Postgres) or a lone surrogate would fail the whole page."""
    if not isinstance(x, str):
        return None
    return x.replace("\0", "").encode(errors="replace").decode()


def as_currency(x: Any) -> str | None:
    """A 3-letter code; anything else would not fit the DB column and fail the whole source."""
    return x.upper() if isinstance(x, str) and re.fullmatch(r"[A-Za-z]{3}", x) else None


def as_obj(x: Any) -> dict[str, Any]:
    return x if isinstance(x, dict) else {}


def as_amount(x: Any) -> int | None:
    """A salary amount: whole numbers only (2500.0 counts), bounded so it fits the DB."""
    if isinstance(x, float) and x.is_integer():
        x = int(x)
    return x if isinstance(x, int) and not isinstance(x, bool) and 0 <= x <= 10**9 else None


def utc_naive(raw: Any, tz: tzinfo = UTC) -> datetime | None:
    """ISO date → naive UTC, seconds precision. A date without an offset is in `tz`."""
    try:
        dt = datetime.fromisoformat(raw)
        dt = (dt if dt.tzinfo else dt.replace(tzinfo=tz)).astimezone(UTC)
    except (TypeError, ValueError, OverflowError):  # overflow: "0001-01-01T00:00+05:00"
        return None
    return dt.replace(microsecond=0, tzinfo=None)


# The HTML parser takes quadratic time on nested blocks ("<div>" * 100_000 = 7 s) and blocks the
# event loop: 0.05 s at this size. The longest of 792 real samples has 33,507 characters.
MAX_HTML = 50_000


def is_cut(raw: Any) -> bool:
    """html_text() loses the end of this text: the description is not full."""
    return isinstance(raw, str) and len(raw) > MAX_HTML


def html_text(raw: Any) -> str:
    """Untrusted text or HTML → plain text, one block per line. Entities are decoded on both
    paths; markup that was entity-encoded ("&lt;script&gt;") is detected after decoding and
    stripped too."""
    text = (as_str(raw) or "")[:MAX_HTML]
    if not HTML_TAG.search(text):
        text = html.unescape(text)
    if HTML_TAG.search(text):
        # In body mode a leading <noscript>/<style> stays an element, so strip_tags drops its text.
        tree = LexborHTMLParser("<body>" + text)
        tree.strip_tags(_HIDDEN)
        body = tree.body
        for node in body.css("*") if body else ():
            if node.tag not in _INLINE:
                node.insert_after("\n")
        text = tree.text(separator="")
    return "\n".join(line for raw_line in text.splitlines() if (line := raw_line.strip()))


MAX_JOBS = 200  # in one response; the feeds send 100 at most


def job_list(x: Any) -> list[Any]:
    """ValueError for anything but a list of plausible length: an error page is not an empty one,
    and every job costs the pipeline a query."""
    if not isinstance(x, list) or len(x) > MAX_JOBS:
        raise ValueError("unexpected job feed shape")
    return x


def as_text(x: Any) -> str:
    """One line of text; entities are decoded ("Creative&amp;Tech")."""
    return " ".join(html.unescape(as_str(x) or "").split())


def as_texts(x: Any) -> list[str]:
    return [s for i in x if (s := as_text(i))] if isinstance(x, list) else []


def pay(lo: Any, hi: Any, currency: Any, period: SalaryPeriod | None) -> dict[str, Any]:
    """The salary fields of a VacancyDTO. None without a known period: the filter reads a missing
    one as "month", so a weekly rate would hide a job."""
    lo, hi = as_amount(lo), as_amount(hi)
    if period is None or (lo is None and hi is None):
        return {}
    return {
        "salary_min": lo,
        "salary_max": hi,
        "salary_currency": as_currency(currency),
        "salary_period": period,
    }


_ABOVE_SENIOR = re.compile(r"\b(?:team|tech)?lead\b|\bprincipal\b|тімлід|техлід", re.I)


def stated_levels(levels: list[str], title: str) -> str | None:
    """For a board with no level between "Senior" and a manager: a title that names lead or
    principal adds it, so the job fits a profile of either level."""
    senior = any(level.casefold() == "senior" for level in levels)
    above = [m[0] for m in _ABOVE_SENIOR.finditer(title)] if senior else []
    return ", ".join(levels + above) or None
