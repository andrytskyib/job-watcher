"""Enrichment: pure extraction of facts from a VacancyDTO. Semantics: docs/FILTERS.md.

Explicit DTO field first, then text. Never guess: no evidence gives None / empty, not a default.
The one exception is the salary period: numbers without a period are monthly (Decisions #8).
A false positive in text becomes a hard drop, so text extraction needs a clear cue.
No DB, no network, no clock. The engine (and later the pipeline) consume `Enriched`.
"""

import math
import re
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel

from app.filters.profile import EmploymentType, Seniority
from app.scrapers.base import SalaryPeriod, VacancyDTO, WorkFormat

Provenance = Literal["explicit", "parsed", "unknown"]
English = Literal["A1", "A2", "B1", "B2", "C1", "C2", "none"]

CEFR: tuple[English, ...] = ("A1", "A2", "B1", "B2", "C1", "C2")
SENIORITY_ORDER: tuple[Seniority, ...] = (
    "intern",
    "junior",
    "middle",
    "senior",
    "lead",
    "principal",
)
_PROVENANCE_KEYS = (
    "work_format",
    "remote_regions",
    "seniority_levels",
    "min_years",
    "salary",
    "english_level",
    "employment_types",
)
_MAX_TEXT = 50_000  # per field; longer text is cut (also bounds regex work)


class Enriched(BaseModel):
    work_format: WorkFormat | None = None
    remote_regions: list[str] = []  # canonical ("US", "Europe"…); "Worldwide" = no restriction
    seniority_levels: set[Seniority] = set()
    min_years: float | None = None  # lower bound of required experience
    salary_min: int | None = None
    salary_max: int | None = None
    salary_currency: str | None = None  # upper-case code; None = not stated
    salary_period: SalaryPeriod | None = None  # "month" when numbers come without a period
    salary_gross: bool | None = None  # True gross, False net, None not stated
    english_level: English | None = None  # "none" = explicitly not required
    employment_types: set[EmploymentType] = set()
    provenance: dict[str, Provenance] = {}  # same shape as Vacancy.provenance


def word_re(body: str) -> re.Pattern[str]:
    """Whole-token, case-insensitive pattern."""
    return re.compile(rf"(?<!\w)(?:{body})(?!\w)", re.IGNORECASE)


def clean_text(text: str) -> str:
    """Cap the length and collapse whitespace runs (one newline or one space): every text
    regex below may then assume single separators, which keeps them linear."""
    # Same as re.sub(r"\s+", newline-if-any-else-space): str.split() and \s share isspace().
    lines = (" ".join(part.split()) for part in text[:_MAX_TEXT].split("\n"))
    return "\n".join(line for line in lines if line)


_CLAUSE_END = re.compile(r"[.;+\n]")


def _before(text: str, i: int, n: int = 60) -> str:
    """The clause that ends at `i` (at most n chars)."""
    return _CLAUSE_END.split(text[max(0, i - n) : i])[-1]


def _after(text: str, i: int, n: int = 30) -> str:
    """The clause that starts at `i` (at most n chars)."""
    return _CLAUSE_END.split(text[i : i + n], maxsplit=1)[0]


def _last_words(text: str, i: int, n: int = 4) -> str:
    return " ".join(re.split(r"[.;,\n]", text[max(0, i - 50) : i])[-1].split()[-n:])


_NEGATORS = frozenset({"no", "not", "without", "never", "не", "без", "немає", "нет"})


_CONTRACTIONS = (
    (re.compile(r"won['’]t", re.I), "will not"),
    (re.compile(r"can['’]t", re.I), "can not"),
    (re.compile(r"n['’]t(?!\w)", re.I), " not"),
)


def negated(text: str, start: int) -> bool:
    """A negator within 5 words before `start`, in the same sentence: "No gambling or betting",
    "we don't work with gambling or betting". For an exclusion filter, over-negating
    only ever keeps a vacancy."""
    before = re.split(r"[.!?;\n]", text[max(0, start - 80) : start])[-1]
    if "'" in before or "’" in before:  # every contraction has one
        for rx, repl in _CONTRACTIONS:
            before = rx.sub(repl, before)
    return any(w in _NEGATORS for w in re.findall(r"\w+", before.casefold())[-5:])


# ---- shared whole-token matcher (engine: must_have, nice_to_have, category, exclude, domain)

_SYNONYMS: dict[str, str] = {
    # Angular 2+ (Angular17, "Angular 2+", NgRx); AngularJS, Angular.js and Angular 1.x are not.
    "angular": r"angular(?:\s?(?:[2-9]\d*|1\d+)\+?)?"
    r"(?!\w|\.js(?!\w)|\s+js(?!\w)|\s?1\.(?:\d+|x)(?!\w))|ngrx",
    "javascript": r"javascript|js|ecmascript",
    "typescript": r"typescript|ts",
}
_SYNONYMS["js"] = _SYNONYMS["javascript"]
_SYNONYMS["ts"] = _SYNONYMS["typescript"]


def _mentions(text: str, cues: tuple[str, ...]) -> bool:
    """Substring check that lets a scan be skipped: far cheaper than a regex of alternatives."""
    folded = text.casefold()
    return any(c in folded for c in cues)


@lru_cache(maxsize=1024)
def token_re(keyword: str) -> re.Pattern[str]:
    kw = keyword.strip().casefold()
    if kw in _SYNONYMS:
        return word_re(_SYNONYMS[kw])
    body = r"\s+".join(re.escape(w) for w in kw.rstrip("*").split())
    if kw.endswith("*"):  # stem, e.g. "оборонн*" matches "оборонних"
        return re.compile(rf"(?<!\w){body}", re.IGNORECASE)
    return word_re(body)


def has_token(text: str, keyword: str) -> bool:
    """Whole-token, case-insensitive match with synonyms; a trailing `*` makes a stem."""
    if not keyword.strip().rstrip("*").strip():
        return False
    return token_re(keyword).search(text) is not None


# ---- work format and remote regions

_REMOTE = word_re(r"remote(?:ly)?|віддален\w*|дистанційн\w*|удал[её]нн\w*|work from home")
# Hybrid / office only count in a work-mode phrase: "hybrid mobile apps", "MS Office",
# "back office" and "our offices in Kyiv" say nothing about where you work.
_HYBRID = word_re(
    r"hybrid[- ](?:work\w*|schedule|format|mode|model|setup|arrangement)"
    r"|(?:work\w*|format|mode|model|schedule):? hybrid"
    r"|гібридн?\w* (?:формат|графік|режим)\w*|(?:формат|графік|режим)\w*(?: роботи)?:? гібрид\w*"
    r"|гибридн?\w* (?:формат|график|режим)\w*"
)
_OFFICE = re.compile(
    r"(?i:(?<!\w)(?:work\w* (?:from|in|at) (?:the |our |an )?office|in-office|office-based"
    r"|on-?site|робот\w* (?:в|у) офіс\w*|работ\w* в офис\w*)(?!\w))"
    r"|(?<!\w)(?i:офіс\w*) (?i:у|в) [А-ЯІЇЄҐ]\w*"  # "офіс у Львові" (a capitalised city)
)
# Order = precedence: remote wins when several appear ("віддалено або в офісі").
_FORMATS: tuple[tuple[WorkFormat, re.Pattern[str]], ...] = (
    ("remote", _REMOTE),
    ("hybrid", _HYBRID),
    ("office", _OFFICE),
)

_REGIONS: dict[str, str] = {
    "Worldwide": r"worldwide|anywhere|globally",
    "Europe": r"europe|eu|european union|європ\w*",
    "Ukraine": r"ukraine|україн\w*",
    "US": r"(?-i:US|USA)|u\.s\.(?:a\.)?|united states",  # case-sensitive: not "join us"
    "UK": r"uk|united kingdom|great britain",
    "Canada": r"canada",
    "Poland": r"poland|польщ\w*",
    "Germany": r"germany|німеччин\w*",
    "LATAM": r"latam|latin america",
}
_REGION_RES = {name: word_re(body) for name, body in _REGIONS.items()}
_ANY_REGION = "|".join(f"(?:{body})" for body in _REGIONS.values())
_RESTRICTION_RE = re.compile(
    rf"(?<!\w)(?:located|based|resid\w*|living) in (?:the )?(?P<a>{_ANY_REGION})(?!\w)"
    rf"|(?<!\w)(?P<b>{_ANY_REGION})[ -]only(?!\w)",
    re.IGNORECASE,
)
# "located in X" restricts only when the subject is the candidate, not the company.
_CANDIDATE = word_re(r"you|candidates?|applicants?|must|should|need to|only|required")
_ORG = word_re(r"we|our|us|company|hq|headquarters|offices?|team|business|ми|наш\w*|компані\w*")


def regions_in(text: str) -> list[str]:
    return [name for name, rx in _REGION_RES.items() if rx.search(text)]


_RESTRICTION_CUE = re.compile(r"only|located|based|resid|living", re.IGNORECASE)


def _restricted_regions(text: str) -> list[str]:
    found: list[str] = []
    if not _RESTRICTION_CUE.search(text):  # every _RESTRICTION_RE branch needs one: skip the scan
        return found
    for m in _RESTRICTION_RE.finditer(text):
        if m["a"]:
            subject = _last_words(text, m.start())
            if not _CANDIDATE.search(subject) or _ORG.search(subject):
                continue
        found += [r for r in regions_in(m["a"] or m["b"]) if r not in found]
    return found


# ---- seniority and years

_LEVELS: tuple[tuple[Seniority, re.Pattern[str]], ...] = (
    ("intern", word_re(r"intern(?:ship)?|trainee|стажер\w*")),
    ("junior", word_re(r"junior|jr|джуніор|джун")),
    ("middle", word_re(r"middle|mid(?:-level)?|мідл")),
    ("senior", word_re(r"senior|sr|сеньйор|синьйор")),
    ("lead", word_re(r"lead|team ?lead|tech ?lead|тімлід|техлід")),
    ("principal", word_re(r"principal")),
)


def _levels(text: str) -> set[Seniority]:
    return {level for level, rx in _LEVELS if rx.search(text)}


_N = r"\d{1,2}(?:[.,]\d)?(?!\d)"  # bounded: a long digit run never matches its tail
_DIGIT = re.compile(r"\d")
_MAX_YEARS = 50
_YEARS = r"(?:years?|yrs?|рок\w*|рік|лет|года?)"
_YEARS_RE = re.compile(
    rf"(?<![\w.])(?P<a>{_N}) ?(?:\+|plus|[-–] ?\d+) ?{_YEARS}(?!\w)"  # 3+ years, 3-5 years
    rf"|(?<!\w)(?:at least|minimum(?: of)?|min\.?|від|не менше(?: ніж)?|от|не менее) "
    rf"(?P<b>{_N}) ?{_YEARS}(?!\w)"
    rf"|(?<![\w.])(?P<c>{_N}) ?{_YEARS}(?: \w+){{0,3}}? (?:experience|досвід\w*|опыт\w*)",
    re.IGNORECASE,
)
# Company age, not a requirement: "10+ years on the market", "With 12 years …, we build".
# Only positive evidence after the match counts; the subject before it proves nothing.
_COMPANY_AGE = re.compile(
    r"(?<!\w)(?:(?:on|in) the market|на ринку|на рынке|in business|history|історі\w*|истори\w*)"
    r"(?!\w)|, ?(?:we|our|ми|наш\w*)(?!\w)",
    re.IGNORECASE,
)


def _min_years(text: str) -> float | None:
    """Smallest stated requirement: the lower bound that drops the fewest vacancies.
    A skip must never raise the result: a skipped value below the kept ones → None."""
    if not _DIGIT.search(text):
        return None  # skip the scan
    kept: list[float] = []
    skipped: list[float] = []
    for m in _YEARS_RE.finditer(text):
        years = float((m["a"] or m["b"] or m["c"]).replace(",", "."))
        company_age = _COMPANY_AGE.search(re.split(r"[.;\n]", text[m.end() : m.end() + 80])[0])
        if years <= _MAX_YEARS:
            (skipped if company_age else kept).append(years)
    if not kept or min(skipped, default=min(kept)) < min(kept):
        return None
    return min(kept)


# ---- salary

_CURRENCIES: dict[str, str] = {
    "$": "USD", "usd": "USD", "€": "EUR", "eur": "EUR", "£": "GBP", "gbp": "GBP",
    "₴": "UAH", "uah": "UAH", "грн": "UAH", "pln": "PLN", "zł": "PLN",
}  # fmt: skip
_CUR = r"\$|€|£|₴|usd|eur|gbp|uah|pln|грн\.?|zł"
_CURRENCY_CUES = tuple(_CURRENCIES)
# Bounded digits; the (?<!…) before `lo` and (?!\d) in _AMOUNT_END stop a long run matching
# its tail, so "$" + "9" * 400 gives no match.
_AMOUNT = r"\d{1,3}(?:[ ,]\d{3}){1,3}|\d{1,9}(?:[.,]\d{1,2})?(?: ?[kк](?!\w))?"
_MAX_AMOUNT = 10_000_000
# Not followed by more digits or a magnitude ("$10M" is funding, not pay).
_AMOUNT_END = r"(?!\d| ?(?:m|mln|million|млн|bn|billion|млрд)(?!\w))"
# Every branch starts on a non-space character, so a match can't start inside a space run.
_SALARY_RE = re.compile(
    rf"(?:(?<!\w)(?P<pre>from|від|up to|до|to) )?(?:(?P<c1>{_CUR}) ?)?"
    rf"(?<![\w.,])(?P<lo>{_AMOUNT}){_AMOUNT_END}(?: ?(?P<c2>{_CUR})(?!\w))?"
    rf"(?: ?(?:-|–|—|to|до) ?(?:(?P<c3>{_CUR}) ?)?(?P<hi>{_AMOUNT}){_AMOUNT_END}"
    rf"(?: ?(?P<c4>{_CUR})(?!\w))?)?",
    re.IGNORECASE,
)
# Salary nouns only: "оплата курсів", "compensation for gym", "we pay for courses" are perks.
_SALARY_CUE = word_re(
    r"salary|salaries|зарплат\w*|з/п|зп|заробітн\w* плат\w*|оплата праці|ставк\w*|rate"
    r"|pay range|pay(?=:)"
)
_PERIODS: dict[str, SalaryPeriod] = {
    "h": "hour", "hr": "hour", "hour": "hour", "hourly": "hour", "год": "hour",
    "mo": "month", "month": "month", "monthly": "month", "міс": "month", "місяць": "month",
    "yr": "year", "year": "year", "annum": "year", "yearly": "year", "annually": "year",
    "рік": "year",
}  # fmt: skip
# The period must directly follow the amount/currency ("$30/h", "4000 USD gross per month");
# the clause stops at a comma, so "$4000, review once a year" stays monthly.
_PERIOD_AFTER = re.compile(
    r"^ ?(?:(?:gross|net|брутто|нетто) )?(?:(?:/ ?|per |a |an |на |в |за )"
    r"(?P<unit>hour|hr|h|годину|год|month|mo|місяць|міс|year|yr|annum|рік)s?"
    r"|(?P<adv>hourly|monthly|yearly|annually))(?!\w)",
    re.IGNORECASE,
)
# Before the amount, only "annual/hourly/monthly salary|rate" right before it.
_PERIOD_BEFORE = re.compile(
    r"(?<!\w)(?P<adv>annual|yearly|hourly|monthly) (?:salary|rate|pay)\W*$", re.IGNORECASE
)
_GROSS = word_re(r"gross|брутто")
_NET = re.compile(r"(?<![\w.])(?:net|нетто|чистими)(?!\w)", re.IGNORECASE)  # not ".NET"


def _amount(s: str) -> int | None:
    """The amount as an int; None when it is not a plausible salary (> 10M, inf)."""
    s = s.casefold().replace(" ", "")
    if s[-1] in "kк":
        value = float(s[:-1].replace(",", ".")) * 1000
    else:
        value = float(s.replace(",", ""))
    return round(value) if math.isfinite(value) and value <= _MAX_AMOUNT else None


def _text_salary(
    text: str, *, title: bool = False
) -> tuple[int | None, int | None, str, SalaryPeriod, bool | None] | None:
    """First amount with a currency and a salary cue in its clause (or, in a title, at the
    very start). Period and gross/net come from the same clause only."""
    if not _DIGIT.search(text) or not _mentions(text, _CURRENCY_CUES):
        return None  # skip the scan
    for m in _SALARY_RE.finditer(text):
        cur = m["c1"] or m["c2"] or m["c3"] or m["c4"]
        before, after = _before(text, m.start()), _after(text, m.end())
        if not cur or not (_SALARY_CUE.search(before) or (title and m.start() == 0)):
            continue
        lo = _amount(m["lo"])
        hi = _amount(m["hi"]) if m["hi"] else None
        if lo is None or (m["hi"] and hi is None):
            continue
        pre = (m["pre"] or "").casefold()
        bounds: tuple[int | None, int | None]
        if hi:
            bounds = (lo, hi)
        elif pre in ("from", "від"):
            bounds = (lo, None)  # open-ended upward
        elif pre:
            bounds = (None, lo)  # "up to X"
        else:
            bounds = (lo, lo)  # a single value
        after = after.split(",", 1)[0]
        ctx = f"{before} {after}"
        period: SalaryPeriod = "month"
        if pm := _PERIOD_AFTER.search(after):
            period = _PERIODS[(pm["unit"] or pm["adv"]).casefold().replace("годину", "год")]
        elif pb := _PERIOD_BEFORE.search(before):
            period = _PERIODS[pb["adv"].casefold().replace("annual", "yearly")]
        gross = True if _GROSS.search(ctx) else False if _NET.search(ctx) else None
        return (*bounds, _CURRENCIES[cur.casefold().rstrip(".")], period, gross)
    return None


# ---- English

_EN_CONTEXT = re.compile(r"english|англ\w*", re.IGNORECASE)
_EN_LEVEL = word_re(
    r"upper[- ]?intermediate|pre[- ]?intermediate|intermediate|beginner|elementary"
    r"|advanced|proficient|[abc][12]"
    # "native" only when it qualifies English ("native speakers" is not a requirement)
    r"|native(?=(?:[- ]level)? english)|(?<=english )native|(?<=english: )native"
)
_EN_WORDS: dict[str, English] = {
    "beginner": "A1", "elementary": "A2", "preintermediate": "A2", "intermediate": "B1",
    "upperintermediate": "B2", "advanced": "C1", "proficient": "C2", "native": "C2",
    **{code.casefold(): code for code in CEFR},
}  # fmt: skip


def _lowest_english(text: str) -> English | None:
    """Lowest level named: "B2, C1 is a plus" requires B2. "Fluent" is not a level."""
    found = [_EN_WORDS[re.sub(r"[- ]", "", w.casefold())] for w in _EN_LEVEL.findall(text)]
    return min(found, key=CEFR.index) if found else None


def _text_english(text: str) -> English | None:
    sentences = (s for s in re.split(r"[.!?;\n]+", text) if _EN_CONTEXT.search(s))
    levels = [lvl for s in sentences if (lvl := _lowest_english(s))]
    return min(levels, key=CEFR.index) if levels else None


# ---- employment type

_FREELANCE = word_re(r"(?<!non-)(?:freelanc\w*|фріланс\w*|фриланс\w*)")
_EMPLOYMENT: tuple[tuple[EmploymentType, re.Pattern[str]], ...] = (
    ("full-time", word_re(r"full[- ]?time|повн\w* зайнят\w*|повний (?:робочий )?день")),
    ("part-time", word_re(r"part[- ]?time|часткова зайнятість|неповн\w* (?:робоч\w* )?день")),
    ("b2b", word_re(r"b2b|фоп|fop|sole proprietor\w*|private entrepreneur")),
    ("contract", word_re(r"(?<!smart )contract(?:or)?")),
    ("freelance", _FREELANCE),
)


# Every _EMPLOYMENT branch needs one.
_EMPLOYMENT_CUES = (
    "full", "part", "повн", "частк", "b2b", "фоп", "fop", "sole", "private", "contract",
    "freelanc", "фріланс", "фриланс",
)  # fmt: skip
_NOT_ONLY = word_re(r"not (?:only|just)|не (?:тільки|лише|только)")


def _employment(text: str) -> set[EmploymentType]:
    if not _mentions(text, _EMPLOYMENT_CUES):
        return set()  # skip the scans
    kinds = {kind for kind, rx in _EMPLOYMENT if rx.search(text)}
    if "freelance" not in kinds:
        return kinds
    unclear = False
    for m in _FREELANCE.finditer(text):
        if not negated(text, m.start()):
            return kinds
        clause = text[max(0, m.start() - 80) : m.start()].rpartition(",")[2]
        unclear |= not negated(clause, len(clause)) or bool(_NOT_ONLY.search(clause))
    # Every mention is negated: "not applicable for freelancers". When the "not" may belong to
    # something else ("Not only B2B, freelance is fine too"), a guess could hide the job: unknown.
    return set() if unclear else kinds - {"freelance"}


# ---- entry point


def enrich(v: VacancyDTO) -> Enriched:
    title, desc = clean_text(v.title), clean_text(v.description)
    location, tags = clean_text(v.location or ""), clean_text(" ".join(v.tags))
    title_desc = f"{title}\n{desc}"
    everything = f"{title}\n{location}\n{desc}\n{tags}"
    e = Enriched()
    prov: dict[str, Provenance] = {}

    if v.work_format:
        e.work_format, prov["work_format"] = v.work_format, "explicit"
    elif fmt := next((f for f, rx in _FORMATS if rx.search(everything)), None):
        e.work_format, prov["work_format"] = fmt, "parsed"

    explicit_regions = regions_in(location)
    parsed_regions = [r for r in _restricted_regions(title_desc) if r not in explicit_regions]
    e.remote_regions = explicit_regions + parsed_regions
    if explicit_regions:
        prov["remote_regions"] = "explicit"
    elif parsed_regions:
        prov["remote_regions"] = "parsed"

    if v.seniority and (levels := _levels(v.seniority)):
        e.seniority_levels, prov["seniority_levels"] = levels, "explicit"
    elif levels := _levels(title):
        e.seniority_levels, prov["seniority_levels"] = levels, "parsed"

    # An implausible explicit number is treated as missing, with no text fallback: the source
    # did state something, we just can't trust it.
    if v.experience_years is not None:
        if math.isfinite(v.experience_years) and 0 <= v.experience_years <= _MAX_YEARS:
            e.min_years, prov["min_years"] = v.experience_years, "explicit"
    elif (years := _min_years(title_desc)) is not None:
        e.min_years, prov["min_years"] = years, "parsed"

    explicit_pay = [x for x in (v.salary_min, v.salary_max) if x is not None]
    if explicit_pay:
        if all(0 <= x <= _MAX_AMOUNT for x in explicit_pay):
            e.salary_min, e.salary_max = v.salary_min, v.salary_max
            e.salary_currency = v.salary_currency.strip().upper() if v.salary_currency else None
            e.salary_period, prov["salary"] = v.salary_period or "month", "explicit"
    elif sal := _text_salary(title, title=True) or _text_salary(desc):
        e.salary_min, e.salary_max, e.salary_currency, e.salary_period, e.salary_gross = sal
        prov["salary"] = "parsed"

    if v.english_level and v.english_level.strip().casefold() == "none":
        e.english_level, prov["english_level"] = "none", "explicit"
    elif v.english_level and (lvl := _lowest_english(f"English: {clean_text(v.english_level)}")):
        e.english_level, prov["english_level"] = lvl, "explicit"
    elif lvl := _text_english(title_desc):
        e.english_level, prov["english_level"] = lvl, "parsed"

    if v.employment_type and (kinds := _employment(v.employment_type)):
        e.employment_types, prov["employment_types"] = kinds, "explicit"
    elif kinds := _employment(f"{title_desc}\n{tags}"):
        e.employment_types, prov["employment_types"] = kinds, "parsed"

    for key in _PROVENANCE_KEYS:
        prov.setdefault(key, "unknown")
    e.provenance = prov
    return e
