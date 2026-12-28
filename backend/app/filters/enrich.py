"""Enrichment: pure extraction of facts from a VacancyDTO. Semantics: docs/FILTERS.md.

Explicit DTO field first, then text. Never guess: no evidence gives None / empty, not a default.
The one exception is the salary period: numbers without a period are monthly (Decisions #8).
A false positive in text becomes a hard drop, so text extraction needs a clear cue.
No DB, no network, no clock. The engine (and later the pipeline) consume `Enriched`.
"""

import math
import re
import unicodedata
from functools import lru_cache
from itertools import islice
from typing import Literal, NamedTuple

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
    remote_around: str = ""  # the text around a parsed restriction, see _Restriction
    remote_goes_on: str = ""
    remote_cut: bool = False
    remote_unclear: str = ""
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


def mentions(text: str, cues: tuple[str, ...]) -> bool:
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

# Countries and regions as they are named in a location field or a restriction. Latin letters
# are matched without diacritics (`fold`). Names that are ordinary words elsewhere (Turkey, Chad,
# Georgia) are safe here: descriptions are only read right after "located in" or before "only".
_EUROPE: dict[str, str] = {
    "Ukraine": r"ukraine|ukraina|україн\w*|украин\w*",
    "UK": r"uk|united kingdom|(?:great )?britain|(?<!new )england|scotland|(?<!south )wales"
    r"|northern ireland|велик\w* британ\w*|великобритан\w*|англі\w*",
    "Poland": r"poland|polska|польщ\w*|польш\w*",
    "Germany": r"germany|deutschland|німеччин\w*|германи\w*",
    "Romania": r"romania|румуні\w*|румыни\w*",
    "Moldova": r"moldova|молдов\w*",
    "Albania": r"albania|албані\w*",
    "Andorra": r"andorra|андорр\w*",
    "Armenia": r"armenia|вірмені\w*|армени\w*",
    "Austria": r"austria|osterreich|австрі[їяйю]\w*|австри[ияйю]\w*",
    "Azerbaijan": r"azerbaijan|азербайджан\w*",
    "Belarus": r"belarus|білорус\w*|беларус\w*",
    "Belgium": r"belgium|belgique|belgie|бельгі\w*|бельги\w*",
    "Bosnia and Herzegovina": r"bosnia(?: (?:and|&) herzegovina)?|босні\w*|босни\w*",
    "Bulgaria": r"bulgaria|болгарі\w*|болгари\w*",
    "Croatia": r"croatia|hrvatska|хорваті\w*|хорвати\w*",
    "Cyprus": r"cyprus|кіпр\w*|кипр\w*",
    "Czechia": r"czechia|czech republic|cesko|чехі\w*|чехи\w*",
    "Denmark": r"denmark|danmark|дані[їяйю]|дани[ияйю]",
    "Estonia": r"estonia|eesti|естоні\w*|эстони\w*",
    "Finland": r"finland|suomi|фінлянді\w*|финлянди\w*",
    "France": r"france|франці\w*|франци\w*",
    "Georgia": r"georgia|грузі[їяйю]\w*|грузи[ияйю]\w*",
    "Greece": r"greece|греці\w*|греци\w*",
    "Hungary": r"hungary|magyarorszag|угорщин\w*|венгри\w*",
    "Iceland": r"iceland|ісланді\w*|исланди\w*",
    "Ireland": r"(?<!northern )ireland|ірланді\w*|ирланди\w*",
    "Italy": r"italy|italia|італі\w*|итали\w*",
    "Kosovo": r"kosovo|косово",
    "Latvia": r"latvia|латві\w*|латви\w*",
    "Liechtenstein": r"liechtenstein|ліхтенштейн\w*",
    "Lithuania": r"lithuania|lietuva|литв[аиіоуы]\w*",
    "Luxembourg": r"luxembou?rg|люксембург\w*",
    "Malta": r"malta|мальт\w*",
    "Monaco": r"monaco|монако",
    "Montenegro": r"montenegro|чорногорі\w*|черногори\w*",
    "Netherlands": r"netherlands|holland|nederland|нідерланд\w*|нидерланд\w*|голланді\w*",
    "North Macedonia": r"(?:north )?macedonia|македоні\w*|македони\w*",
    "Norway": r"norway|norge|норвегі\w*|норвеги\w*",
    "Portugal": r"portugal|португалі\w*|португали\w*",
    "Russia": r"russia|russian federation|росі[їяйю]\w*|росси[ияйю]\w*",
    "Serbia": r"serbia|srbija|сербі\w*|серби\w*",
    "Slovakia": r"slovakia|slovensko|словаччин\w*|словаки\w*",
    "Slovenia": r"slovenia|slovenija|словені\w*|словени\w*",
    "Spain": r"spain|espana|іспані\w*|испани\w*",
    "Sweden": r"sweden|sverige|швеці\w*|швеци\w*",
    "Switzerland": r"switzerland|schweiz|suisse|швейцарі\w*|швейцари\w*",
    "Turkey": r"turkey|turkiye|туреччин\w*|турци\w*",
}
_MIDDLE_EAST: dict[str, str] = {
    "Israel": r"israel|ізраїл\w*|израил\w*",
    "UAE": r"uae|united arab emirates|оае|оаэ|емірат\w*|эмират\w*",
    "Saudi Arabia": r"saudi arabia|ksa|саудівськ\w* араві\w*",
    "Qatar": r"qatar|катар\w*",
    "Kuwait": r"kuwait|кувейт\w*",
    "Bahrain": r"bahrain|бахрейн\w*",
    "Oman": r"oman|оман",
    "Jordan": r"jordan|йорданія",
    "Lebanon": r"lebanon|ліван",
    "Iraq": r"iraq|ірак",
    "Iran": r"iran|іран",
}
_AFRICA: dict[str, str] = {
    "Egypt": r"egypt|єгип\w*|египет",
    "South Africa": r"south africa|південн\w* африк\w*",
    "Nigeria": r"nigeria|нігерія",
    "Kenya": r"kenya|кенія",
    "Ghana": r"ghana",
    "Morocco": r"morocco|марокко",
    "Tunisia": r"tunisia|туніс",
    "Algeria": r"algeria",
    "Ethiopia": r"ethiopia",
    "Uganda": r"uganda",
    "Tanzania": r"tanzania",
    "Rwanda": r"rwanda",
    "Senegal": r"senegal",
    "Cameroon": r"cameroon",
}
_ASIA_PACIFIC: dict[str, str] = {
    "India": r"india|інді[їяйю]|инди[ияйю]",
    "Pakistan": r"pakistan|пакистан\w*",
    "Bangladesh": r"bangladesh",
    "Sri Lanka": r"sri lanka|шрі-ланка",
    "Nepal": r"nepal",
    "China": r"china|кита[йєюяе]\w*",
    "Hong Kong": r"hong kong|гонконг",
    "Taiwan": r"taiwan|тайвань",
    "Japan": r"japan|японі\w*|япони\w*",
    "South Korea": r"(?:south )?korea|південн\w* коре\w*",
    "Singapore": r"singapore|сінгапур\w*|сингапур\w*",
    "Malaysia": r"malaysia|малайзі\w*",
    "Indonesia": r"indonesia|індонезі\w*",
    "Philippines": r"philippines|філіппін\w*",
    "Vietnam": r"viet ?nam|в'єтнам\w*",
    "Thailand": r"thailand|таїланд\w*|тайланд\w*",
    "Australia": r"australia|австралі\w*|австрали\w*",
    "New Zealand": r"new zealand|нов\w* зеланді\w*",
    "Kazakhstan": r"kazakhstan|казахстан\w*",
    "Uzbekistan": r"uzbekistan|узбекистан\w*",
    "Kyrgyzstan": r"kyrgyzstan|киргизстан\w*",
}
_NORTH_AMERICA: dict[str, str] = {
    # "US" is case-sensitive: not "join us"
    "US": r"(?-i:US|USA)|u\.s\.(?:a\.)?|united states(?: of america)?|сша|california|texas"
    r"|florida|colorado|massachusetts|new jersey|virginia|illinois|pennsylvania"
    r"|north carolina|ohio|arizona|oregon",
    "Canada": r"canada|канад[аиіуо]\w*",
    "Mexico": r"(?<!new )mexico|мексик\w*",
}
_SOUTH_AMERICA: dict[str, str] = {
    "Brazil": r"brazil|brasil|бразилі\w*|бразили\w*",
    "Argentina": r"argentina|аргентин\w*",
    "Colombia": r"colombia|колумбі\w*",
    "Chile": r"chile|чилі",
    "Peru": r"peru|перу",
    "Uruguay": r"uruguay|уругвай",
    "Paraguay": r"paraguay",
    "Ecuador": r"ecuador",
    "Bolivia": r"bolivia",
    "Venezuela": r"venezuela",
    "Costa Rica": r"costa rica",
    "Panama": r"panama",
    "Guatemala": r"guatemala",
    "Dominican Republic": r"dominican republic",
}
_REGIONS: dict[str, str] = {
    "Worldwide": r"worldwide|world-wide|anywhere|globally|global|будь-де|(?:весь|по всьому) світу?",
    "Europe": r"europe(?:an(?: union)?)?|eu|eea|європ\w*|европ\w*",
    "EMEA": r"emea",
    "DACH": r"dach",
    "CEE": r"cee|central and eastern europe",
    "Nordics": r"nordics?|nordic countries|scandinavia",
    "Baltics": r"baltics?|baltic (?:states|countries)",
    "Benelux": r"benelux",
    "Balkans": r"balkans?",
    "CIS": r"cis|снд|снг",
    "Middle East": r"middle east|mena|близьк\w* сх[оі]д\w*",
    "Africa": r"(?<!south )africa",
    "APAC": r"apac|asia(?:[- ]pacific)?|азі[їяйю]",
    "LATAM": r"latam|latin america|south america|central america|латинськ\w* америк\w*",
    "North America": r"north america|північн\w* америк\w*",
    "Americas": r"americas",
    **_EUROPE,
    **_MIDDLE_EAST,
    **_AFRICA,
    **_ASIA_PACIFIC,
    **_NORTH_AMERICA,
    **_SOUTH_AMERICA,
}
ALL_REGIONS = frozenset(_REGIONS)
# Region -> its countries. When in doubt a country is in: that shows more, never hides.
REGION_PARENTS: dict[str, set[str]] = {
    "Europe": set(_EUROPE),
    "EMEA": {*_EUROPE, *_MIDDLE_EAST, *_AFRICA},
    "DACH": {"Germany", "Austria", "Switzerland", "Liechtenstein"},
    "CEE": {
        "Ukraine", "Romania", "Moldova", "Poland", "Czechia", "Slovakia", "Hungary", "Bulgaria",
        "Slovenia", "Croatia", "Serbia", "Bosnia and Herzegovina", "Montenegro", "Albania",
        "North Macedonia", "Kosovo", "Estonia", "Latvia", "Lithuania", "Belarus",
    },
    "Nordics": {"Sweden", "Norway", "Denmark", "Finland", "Iceland"},
    "Baltics": {"Estonia", "Latvia", "Lithuania"},
    "Benelux": {"Belgium", "Netherlands", "Luxembourg"},
    "Balkans": {
        "Albania", "Bosnia and Herzegovina", "Bulgaria", "Croatia", "Greece", "Kosovo",
        "Montenegro", "North Macedonia", "Romania", "Serbia", "Slovenia", "Turkey",
    },
    "CIS": {
        "Ukraine", "Moldova", "Belarus", "Russia", "Armenia", "Azerbaijan", "Georgia",
        "Kazakhstan", "Uzbekistan", "Kyrgyzstan",
    },
    "Middle East": {*_MIDDLE_EAST, "Turkey", "Cyprus", "Egypt", "Morocco", "Tunisia", "Algeria"},
    "Africa": set(_AFRICA),
    "APAC": set(_ASIA_PACIFIC),
    "LATAM": {*_SOUTH_AMERICA, "Mexico"},
    "North America": set(_NORTH_AMERICA),
    "Americas": {*_NORTH_AMERICA, *_SOUTH_AMERICA},
}  # fmt: skip

# Latin letters with diacritics -> plain ("Iași", "Iaşi" -> "Iasi"); Cyrillic is left alone.
_PLAIN_LATIN = {
    c: base
    for c in range(0xC0, 0x250)
    if (base := unicodedata.normalize("NFD", chr(c))[0]).isascii()
} | str.maketrans("łŁøØđĐı", "lLoOdDi")


def fold(text: str) -> str:
    if text.isascii():
        return text
    return unicodedata.normalize("NFC", text).translate(_PLAIN_LATIN)


_REGION_RES = {name: word_re(body) for name, body in _REGIONS.items()}
_ANY_REGION = "(?:" + "|".join(f"(?:{body})" for body in _REGIONS.values()) + ")"
# One place or a list: "US", "Poland, Ukraine or the UK".
_REGION_LIST = (
    rf"{_ANY_REGION}(?:(?:, ?| ?[/&] ?| )(?:(?:and|or|та|або|і|чи|и|или) )?(?:the )?{_ANY_REGION})*"
)
_LIST_AFTER = re.compile(rf"{_REGION_LIST}(?!\w)", re.IGNORECASE)
_LIST_BEFORE = re.compile(rf"(?<!\w){_REGION_LIST}$", re.IGNORECASE)
_ENDS_WITH_REGION = re.compile(rf"(?<!\w){_ANY_REGION}$", re.IGNORECASE)
# Characters read around a cue. The list pattern is slow on long text, so it stops early; places
# past that are found in the rest of the sentence. 45 European countries take about 450.
_LIST_SPAN = 120
_SENTENCE_SPAN = 1000
_MAX_RESTRICTIONS = 20
_SENTENCE_END = re.compile(r"[!?\n]|\. ")
_SENTENCE_START = re.compile(r"[!?\n]|\. |[(\[](?=[^)\]]*$)")  # or a bracket still open
_GOES_ON = re.compile(
    r"(?: ?\([^)]{0,60}\))?(?:[,;/|+&]? ?(?i:or|або|чи|или) |[,;] ?(?=[A-ZА-ЯІЇЄҐ]))"
)
_ENDS_WITH_OR = re.compile(r"(?<!\w)(?:or|або|чи|или) $", re.IGNORECASE)
# The regions are looked up around a cue only: trying them at every word of a text is slow.
_RESTRICTION_CUE = re.compile(
    r"(?<!\w)(?P<in>located|based|resid\w*|living) in (?:the )?|[ -]only(?!\w)", re.IGNORECASE
)
# "located in X" restricts only when the subject is the candidate, not the company.
_CANDIDATE = word_re(r"you|candidates?|applicants?|must|should|need to|only|required")
_ORG = word_re(r"we|our|us|company|hq|headquarters|offices?|team|business|ми|наш\w*|компані\w*")


def regions_in(text: str) -> list[str]:
    text = fold(text)
    return [name for name, rx in _REGION_RES.items() if rx.search(text)]


# The places known before #30, with the spellings of that time.
FIRST_REGIONS = {
    "Worldwide": r"worldwide|anywhere|globally",
    "Europe": r"europe|eu|european union|європ\w*",
    "Ukraine": r"ukraine|україн\w*",
    "US": r"(?-i:US|USA)|u\.s\.(?:a\.)?|united states",
    "UK": r"uk|united kingdom|great britain",
    "Canada": r"canada",
    "Poland": r"poland|польщ\w*",
    "Germany": r"germany|німеччин\w*",
    "LATAM": r"latam|latin america",
}
_FIRST = "(?:" + "|".join(FIRST_REGIONS.values()) + ")"
_ENDS_WITH_FIRST = re.compile(rf"(?<!\w){_FIRST}$", re.IGNORECASE)
_STARTS_WITH_FIRST = re.compile(rf"{_FIRST}(?!\w)", re.IGNORECASE)
# "X only" and "located in X" in a description may be about a benefit, a client or the product.
# The first places restrict in any sentence, as before #30. The others only right after these
# phrases; anything else is unclear: UNKNOWN, never a drop.
_LIMITS_WHO = re.compile(
    r"(?:(?:this|the) (?:position|role|job|vacancy) is )?(?:we(?: are|'re)? )?(?:only |no )?"
    r"(?:(?:accept(?:ing)?|consider(?:ing)?|hir(?:e|ing)|open (?:to|for)|looking for) )*(?:only )?"
    r"(?:(?:candidates|applicants|applications|agencies|freelancers|contractors)"
    r"|(?:fully |100% )?remote(?:ly)?(?: work| job| role| position)?|hiring|open (?:to|for))"
    r"(?: (?:are |must be |should be )?(?:located|based|living|residing))?"
    r"(?: (?:from|in|within|to))?(?: the)?",
    re.IGNORECASE,
)


# The same before "located in": "Candidates must be", "Must be", "Only candidates". Without an
# obligation it says nothing about the others: "Candidates based in Spain get a gym card".
_MUST_BE = re.compile(
    r"(?:(?:(?:the |all |successful )*(?:candidates?|applicants?)|you) )?"
    r"(?:must|should|(?:are |is )?required to|need to|have to)"
    r"(?: be)?(?: (?:currently|physically|legally))?"
    r"|(?:we )?(?:only |accept only |only accept )(?:candidates|applicants)(?: who are| that are)?",
    re.IGNORECASE,
)
# Any other opening may be a condition or name another subject: "For visa support, you must be".
_LEAD_IN = re.compile(
    r"[\s\-–—•*]*(?:(?:(?:fully |100% )?remote(?:ly)?(?: work| job| role| position)?|location"
    r"|requirements?|no agencies)\s*[,;:(–—-]\s*)?",
    re.IGNORECASE,
)
# "?" and a line that ends with ":" belong to what follows them.
_NEW_SENTENCE = re.compile(r"!|\. |(?<!:)\n")


_MORE_PLACES = re.compile(
    rf"(?<!\w)(?:{_ANY_REGION}|the|or|and|або|чи|та|или|и)(?!\w)", re.IGNORECASE
)  # a list longer than _LIST_SPAN


def _limits(phrase: re.Pattern[str], before: str, after: str) -> bool:
    """The whole sentence is `phrase` and the place: no question, condition or alternative after
    it. ponytail: a heading without ":" is not seen ("Company car", next line "Must be in X")."""
    sentence = _NEW_SENTENCE.split(before)[-1]
    lead = _LEAD_IN.match(sentence)
    starts = {0, lead.end() if lead else 0}  # "Remote (": a phrase itself, or a lead-in
    if re.search(r"[\w?]", _NEW_SENTENCE.split(after, maxsplit=1)[0]):
        return False
    return any(phrase.fullmatch(sentence[i:].strip(" ,;:([-–—•*\t")) for i in starts)


class _Restriction(NamedTuple):
    regions: list[str]
    around: str  # the sentence or bracket it stands in: other places named there count too
    goes_on: str  # what follows "or" next to the list and is not a region: "or Narnia"
    cut: bool  # part of it was not read: my country may be named there
    unclear: str  # "X only", "located in X" that may not be about the candidate


def _denied(before: str) -> bool:
    """ "not limited to US only", but not "No agencies, US only"."""
    clause = re.split(r"[,(]", before)[-1]
    return negated(clause, len(clause))


def _restriction(title: str, desc: str) -> _Restriction:
    text = f"{title}\n{desc}"
    found: list[str] = []
    around: list[str] = []
    goes_on: list[str] = []
    unclear: list[str] = []
    cut = False
    taken = 0  # end of the last "located in X": "our HQ is located in the US only" is one phrase
    # Capped: a hostile text of nothing but cues is slow; a region missed only shows more.
    for cue in islice(_RESTRICTION_CUE.finditer(text), 200):
        if len(around) == 2 * _MAX_RESTRICTIONS:
            cut = True
            break
        if cue["in"]:
            after = fold(text[cue.end() : cue.end() + _SENTENCE_SPAN])
            m = _LIST_AFTER.match(after, 0, _LIST_SPAN)
            if not m:
                continue
            taken = cue.end() + m.end()
            subject = _last_words(text, cue.start())
            if not _CANDIDATE.search(subject) or _ORG.search(subject):
                continue
            if _denied(text[max(0, cue.start() - 80) : cue.start()]):
                continue
            if cue.start() > len(title) and not _STARTS_WITH_FIRST.match(m[0]):
                who = text[max(0, cue.start() - _SENTENCE_SPAN) : cue.start()]
                if not _limits(_MUST_BE, who, _MORE_PLACES.sub("", after[m.end() :])):
                    unclear.append(m[0])
                    continue
            rest, *ended = _SENTENCE_END.split(after[m.end() :], maxsplit=1)
            cut |= not ended and cue.end() + _SENTENCE_SPAN < len(text)
            more = _GOES_ON.match(rest)
        else:
            start = max(taken, cue.start() - _SENTENCE_SPAN)
            before = fold(text[start : cue.start()])
            # Most "only" follow no place: a look at the last words is enough to tell.
            if not _ENDS_WITH_REGION.search(before[-30:]):
                continue
            m = _LIST_BEFORE.search(before, max(0, len(before) - _LIST_SPAN))
            if not m or _denied(before[: m.start()]):
                continue
            if cue.start() > len(title) and not _ENDS_WITH_FIRST.search(m[0]):
                if not _limits(
                    _LIMITS_WHO, before[: m.start()], text[cue.end() : cue.end() + _SENTENCE_SPAN]
                ):
                    unclear.append(m[0])
                    continue
            *started, rest = _SENTENCE_START.split(before[: m.start()])
            cut |= not started and start > taken
            more = _ENDS_WITH_OR.search(rest)
        found += [r for r in regions_in(m[0]) if r not in found]
        around += [m[0], rest]
        goes_on += [rest] if more else []
    return _Restriction(found, "\n".join(around), "\n".join(goes_on), cut, "\n".join(unclear))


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
    if not _DIGIT.search(text) or not mentions(text, _CURRENCY_CUES):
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
    if not mentions(text, _EMPLOYMENT_CUES):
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
    parsed = _restriction(title, desc)
    parsed_regions = [r for r in parsed.regions if r not in explicit_regions]
    e.remote_around, e.remote_goes_on = parsed.around, parsed.goes_on
    e.remote_cut, e.remote_unclear = parsed.cut, parsed.unclear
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
