"""Filter engine: enrich -> evaluate every configured filter -> decide.

Contract (docs/FILTERS.md): pure function, no DB, no network. `rates` converts any currency to
USD (1 unit = rates[cur] USD); `now` is naive UTC, injected for deterministic tests.
`first_seen_at` (from the stored vacancy) stands in for a missing `published_at`.
Golden table: tests/filters/golden_cases.yaml. Every rule change adds or updates a row there.

Requirement filters give UNKNOWN without data; exclusion filters need positive evidence and
give MATCH when nothing is found. Text cues are narrow on purpose: a false positive is a drop.
"""

import math
import re
from collections.abc import Callable, Iterator, Set
from datetime import UTC, datetime
from functools import lru_cache
from itertools import islice
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.filters.enrich import (
    ALL_REGIONS,
    CEFR,
    REGION_PARENTS,
    SENIORITY_ORDER,
    Enriched,
    clean_text,
    enrich,
    fold,
    has_token,
    mentions,
    negated,
    regions_in,
    token_re,
    word_re,
)
from app.filters.profile import Decision, FilterName, FilterProfile, FilterResult, Verdict
from app.scrapers.base import VacancyDTO

MATCH, UNKNOWN, MISMATCH = Verdict.MATCH, Verdict.UNKNOWN, Verdict.MISMATCH
HOURS_PER_MONTH = 160
TO_MONTH = {"hour": HOURS_PER_MONTH, "month": 1.0, "year": 1 / 12}  # salary period -> monthly


def _r(f: FilterName, verdict: Verdict, reason: str, *, hard: bool = True) -> FilterResult:
    return FilterResult(filter=f, verdict=verdict, hard=hard, reason=reason)


def _clip(s: str, n: int = 120) -> str:
    """Untrusted text in a reason (UI, trace) stays short."""
    return s if len(s) <= n else s[: n - 1] + "…"


def _naive_utc(when: datetime | None) -> datetime | None:
    """Naive UTC; None for no date or one out of range ("0001-01-01T00:00+14:00")."""
    if when is None or when.tzinfo is None:
        return when
    try:
        return when.astimezone(UTC).replace(tzinfo=None)
    except (OverflowError, ValueError):
        return None


class _V:
    """Cleaned vacancy text, computed once per evaluation."""

    def __init__(
        self,
        v: VacancyDTO,
        now: datetime,
        rates: dict[str, float],
        first_seen_at: datetime | None = None,
    ) -> None:
        self.dto, self.rates, self.e = v, rates, enrich(v)
        self.now = _naive_utc(now) or now.replace(tzinfo=None)
        self.first_seen_at = first_seen_at
        self.title, self.desc = clean_text(v.title), clean_text(v.description)
        self.tags, self.company = clean_text(" ".join(v.tags)), clean_text(v.company)
        self.location = clean_text(v.location or "")
        self.industry = clean_text(v.industry or "")
        self.category = clean_text(v.category or "")

    def where(self, keyword: str, fields: tuple[str, ...]) -> str | None:
        """Name of the first field that contains the keyword (whole token)."""
        return next((f for f in fields if has_token(getattr(self, f), keyword)), None)


_TEXT = ("title", "tags", "desc")
_FIELD_NAMES = {"desc": "description", "tags": "tags", "title": "title"}


# ---- category

_CATEGORY_ALIASES: dict[str, str] = {
    "front end": "frontend", "front-end": "frontend", "frontend": "frontend",
    "back end": "backend", "back-end": "backend", "backend": "backend",
    "fullstack": "fullstack", "full stack": "fullstack", "full-stack": "fullstack",
    "javascript": "javascript", "js": "javascript", "typescript": "typescript",
    "node.js": "javascript", "nodejs": "javascript",
}  # fmt: skip
# Explicitly something else: only these may MISMATCH. Unrecognised ("Other") → UNKNOWN.
_OTHER_CATEGORIES = frozenset({
    "qa", "manual qa", "qa automation", "design", "ui", "ux", "java", ".net", "c#", "c++",
    "python", "php", "ruby", "go", "golang", "scala", "kotlin", "swift", "rust", "mobile",
    "ios", "android", "flutter", "devops", "sysadmin", "data", "data science",
    "data engineering", "big data", "ml", "ai", "pm", "project manager", "product manager",
    "project management", "product management", "marketing", "sales", "hr", "recruiter",
    "support", "technical support", "1c", "erp", "sap", "salesforce", "security", "embedded",
    "gamedev", "unity", "unreal", "ba", "business analyst", "analyst", "seo", "copywriting", "dba",
})  # fmt: skip
_DISJOINT = {("backend", "frontend"), ("frontend", "backend")}
# What counts as "the stack fits a selected category" (title, tags, description).
_CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "javascript": ("javascript",),
    "typescript": ("typescript",),
    "frontend": ("frontend", "front-end", "front end", "angular", "react", "vue", "svelte"),
    "backend": ("backend", "back-end", "back end", "node.js", "nestjs"),
    "fullstack": ("fullstack", "full-stack", "full stack"),
}


def _category(p: FilterProfile, v: _V) -> FilterResult | None:
    if not p.categories:
        return None
    f, shown = FilterName.category, _clip(v.category)
    parts = [x.strip().casefold() for x in re.split(r"[/,]", v.category) if x.strip()]
    ours = [a for x in parts if (a := _CATEGORY_ALIASES.get(x))]
    if hit := next((a for a in ours if a in p.categories), None):
        return _r(f, MATCH, f"category '{shown}' is {hit}")
    for cat in p.categories:
        for kw in _CATEGORY_KEYWORDS[cat]:
            if field := v.where(kw, _TEXT):
                return _r(f, MATCH, f"'{kw}' in {_FIELD_NAMES[field]} fits {cat}")
    # Our categories overlap (JavaScript/TypeScript/Fullstack vs frontend…): unconfirmed, not
    # other. Only backend vs frontend are disjoint.
    if any(not all((a, sel) in _DISJOINT for sel in p.categories) for a in ours):
        return _r(f, UNKNOWN, f"category '{shown}' overlaps, stack not confirmed")
    if ours or any(x in _OTHER_CATEGORIES for x in parts):
        selected = ", ".join(p.categories)
        return _r(f, MISMATCH, f"category '{shown}', no {selected} keyword found")
    if v.category:
        return _r(f, UNKNOWN, f"category '{shown}' not recognised")
    return _r(f, UNKNOWN, "no category, and title/stack don't decide it")


# ---- keywords


def _hits(keywords: list[str], v: _V) -> list[str]:
    return [kw for kw in keywords if v.where(kw, _TEXT)]


def _must_have(p: FilterProfile, v: _V) -> FilterResult | None:
    kws = p.must_have.keywords
    if not kws:
        return None
    f, hits = FilterName.must_have, _hits(kws, v)
    missing = [kw for kw in kws if kw not in hits]
    ok = bool(hits) if p.must_have.mode == "any" else not missing
    if ok:
        return _r(f, MATCH, f"found {', '.join(hits)}")
    want = ", ".join(missing) if p.must_have.mode == "all" else " or ".join(kws)
    if not v.dto.description_is_full:
        return _r(f, UNKNOWN, f"{want} not in the snippet; full description not available")
    return _r(f, MISMATCH, f"{want} not found")


def _nice_to_have(p: FilterProfile, v: _V) -> FilterResult | None:
    if not p.nice_to_have:
        return None
    f, hits = FilterName.nice_to_have, _hits(p.nice_to_have, v)
    if hits:
        return _r(f, MATCH, f"found {', '.join(hits)}", hard=False)
    return _r(f, MISMATCH, f"none of {', '.join(p.nice_to_have)} found", hard=False)


def _exclude_keywords(p: FilterProfile, v: _V) -> FilterResult | None:
    if not p.exclude_keywords:
        return None
    f = FilterName.exclude_keywords
    for kw in p.exclude_keywords:
        if field := v.where(kw, ("title", "desc")):
            return _r(f, MISMATCH, f"excluded keyword '{kw}' in {_FIELD_NAMES[field]}")
    return _r(f, MATCH, "no excluded keyword found")


# ---- work format

_CITY_ALIASES: tuple[tuple[str, tuple[str, ...]], ...] = (  # (country, one city's names)
    # Matched in the location field only. Left out: Nice, Bar, Split, Reading, Cork, Bath, Mobile.
    ("Ukraine", ("kyiv", "kiev", "київ", "києв*", "киев*")),
    ("Ukraine", ("lviv", "lvov", "львів", "львов*")),
    ("Ukraine", ("kharkiv", "kharkov", "харків", "харков*", "харьков*")),
    ("Ukraine", ("odesa", "odessa", "одеса", "одес*")),
    ("Ukraine", ("dnipro", "dnepr", "дніпро", "дніпр*", "днепр*")),
    ("Ukraine", ("zaporizhzhia", "zaporozhye", "запоріжжя", "запоріжж*", "запорож*")),
    ("Ukraine", ("ivano-frankivsk", "івано-франківськ*", "ивано-франковск*")),
    ("Ukraine", ("vinnytsia", "vinnitsa", "вінниц*", "винниц*")),
    ("Ukraine", ("ternopil", "тернопіл*", "тернопол*")),
    ("Ukraine", ("uzhhorod", "ужгород*")),
    ("Ukraine", ("chernivtsi", "чернівц*", "черновц*")),
    ("Poland", ("warsaw", "warszawa", "варшав*")),
    ("Poland", ("krakow", "kraków", "краків", "кракові", "краков*")),
    ("Ukraine", ("cherkasy", "черкаси", "черкассы")),
    ("Ukraine", ("chernihiv", "chernigov", "чернігів", "чернигов")),
    ("Ukraine", ("khmelnytskyi", "khmelnitsky", "хмельницький", "хмельницкий")),
    ("Ukraine", ("zhytomyr", "zhitomir", "житомир")),
    ("Ukraine", ("rivne", "rovno", "рівне", "ровно")),
    ("Ukraine", ("lutsk", "луцьк", "луцк")),
    ("Ukraine", ("poltava", "полтава")),
    ("Ukraine", ("sumy", "суми", "сумы")),
    ("Ukraine", ("kropyvnytskyi", "кропивницький", "кропивницкий")),
    ("Ukraine", ("mykolaiv", "nikolaev", "миколаїв", "николаев")),
    ("Ukraine", ("kherson", "херсон")),
    ("Ukraine", ("kryvyi rih", "krivoy rog", "кривий ріг", "кривой рог")),
    ("Ukraine", ("kremenchuk", "кременчук", "кременчуг")),
    ("Ukraine", ("bila tserkva", "біла церква", "белая церковь")),
    ("Ukraine", ("mariupol", "маріуполь", "мариуполь")),
    ("Ukraine", ("donetsk", "донецьк", "донецк")),
    ("Ukraine", ("luhansk", "lugansk", "луганськ", "луганск")),
    ("Ukraine", ("simferopol", "сімферополь", "симферополь")),
    ("Ukraine", ("irpin", "ірпінь", "ирпень")),
    ("Ukraine", ("bucha", "буча")),
    ("Ukraine", ("brovary", "бровари", "бровары")),
    ("Ukraine", ("mukachevo", "мукачево")),
    ("Romania", ("bucharest", "bucuresti", "бухарест*")),
    ("Romania", ("cluj-napoca", "cluj napoca", "cluj", "клуж*")),
    ("Romania", ("iasi", "ясси", "яси")),
    ("Romania", ("timisoara", "тімішоар*", "тимишоар*")),
    ("Romania", ("brasov", "брашов*")),
    ("Romania", ("constanta", "констанца")),
    ("Romania", ("sibiu", "сібіу", "сибиу")),
    ("Romania", ("craiova", "крайова")),
    ("Romania", ("oradea", "орадя")),
    ("Romania", ("galati", "галац")),
    ("Romania", ("ploiesti", "плоєшті")),
    ("Romania", ("arad",)),
    ("Romania", ("pitesti",)),
    ("Romania", ("bacau",)),
    ("Romania", ("targu mures", "targu-mures", "tirgu mures")),
    ("Romania", ("baia mare",)),
    ("Romania", ("satu mare",)),
    ("Romania", ("suceava", "сучава")),
    ("Romania", ("botosani",)),
    ("Romania", ("braila",)),
    ("Romania", ("buzau",)),
    ("Romania", ("bistrita",)),
    ("Romania", ("alba iulia",)),
    ("Romania", ("ramnicu valcea",)),
    ("Romania", ("piatra neamt", "piatra-neamt")),
    ("Romania", ("targoviste",)),
    ("Romania", ("focsani",)),
    ("Romania", ("resita",)),
    ("Romania", ("tulcea",)),
    ("Romania", ("deva",)),
    ("Romania", ("hunedoara",)),
    ("Romania", ("zalau",)),
    ("Romania", ("otopeni",)),
    ("Romania", ("voluntari",)),
    ("Romania", ("ilfov",)),
    ("Poland", ("wroclaw", "вроцлав*")),
    ("Poland", ("gdansk", "гданськ*")),
    ("Poland", ("poznan", "познань")),
    ("Poland", ("lodz", "лодзь")),
    ("Poland", ("katowice", "катовіце")),
    ("Germany", ("berlin", "берлін*", "берлин*")),
    ("Germany", ("munich", "munchen", "мюнхен*")),
    ("Germany", ("hamburg", "гамбург*")),
    ("Germany", ("frankfurt", "франкфурт*")),
    ("Germany", ("cologne", "koln", "кельн")),
    ("Germany", ("dusseldorf", "дюссельдорф*")),
    ("Germany", ("stuttgart", "штутгарт*")),
    ("Germany", ("leipzig", "лейпциг*")),
    ("UK", ("london", "лондон*")),
    ("UK", ("manchester", "манчестер*")),
    ("UK", ("edinburgh", "единбург*")),
    ("Netherlands", ("amsterdam", "амстердам*")),
    ("Netherlands", ("rotterdam", "роттердам*")),
    ("Netherlands", ("eindhoven",)),
    ("Czechia", ("prague", "praha", "прага", "празі")),
    ("Czechia", ("brno", "брно")),
    ("Austria", ("vienna", "wien", "відень", "вена")),
    ("Switzerland", ("zurich", "цюрих*")),
    ("Switzerland", ("geneva", "geneve", "женева")),
    ("France", ("paris", "париж*")),
    ("France", ("lyon", "ліон")),
    ("Spain", ("madrid", "мадрид*")),
    ("Spain", ("barcelona", "барселон*")),
    ("Spain", ("valencia", "валенсія")),
    ("Spain", ("malaga", "малага")),
    ("Portugal", ("lisbon", "lisboa", "лісабон*", "лиссабон*")),
    ("Portugal", ("porto", "порту")),
    ("Italy", ("milan", "milano", "мілан*", "милан*")),
    ("Italy", ("rome", "roma", "рим")),
    ("Belgium", ("brussels", "bruxelles", "брюссель")),
    ("Ireland", ("dublin", "дублін*")),
    ("Denmark", ("copenhagen", "kobenhavn", "копенгаген*")),
    ("Sweden", ("stockholm", "стокгольм*")),
    ("Sweden", ("gothenburg", "goteborg")),
    ("Norway", ("oslo", "осло")),
    ("Finland", ("helsinki", "гельсінкі", "хельсинки")),
    ("Estonia", ("tallinn", "таллінн*", "таллин*")),
    ("Latvia", ("riga", "рига")),
    ("Lithuania", ("vilnius", "вільнюс*", "вильнюс*")),
    ("Lithuania", ("kaunas", "каунас")),
    ("Slovakia", ("bratislava", "братислав*")),
    ("Hungary", ("budapest", "будапешт*")),
    ("Bulgaria", ("sofia", "софія", "софия")),
    ("Bulgaria", ("varna", "варна")),
    ("Bulgaria", ("plovdiv",)),
    ("Serbia", ("belgrade", "beograd", "белград*", "бєлград*")),
    ("Serbia", ("novi sad",)),
    ("Croatia", ("zagreb", "загреб*")),
    ("Slovenia", ("ljubljana", "любляна")),
    ("Greece", ("athens", "афіни", "афины")),
    ("Greece", ("thessaloniki",)),
    ("Cyprus", ("limassol", "лімассол*", "лимассол*")),
    ("Cyprus", ("nicosia", "нікосія")),
    ("Moldova", ("chisinau", "kishinev", "кишинів", "кишинев")),
    ("Turkey", ("istanbul", "стамбул*")),
    ("Turkey", ("ankara", "анкара")),
    ("Georgia", ("tbilisi", "тбілісі", "тбилиси")),
    ("Armenia", ("yerevan", "єреван", "ереван")),
    ("Israel", ("tel aviv", "tel-aviv", "тель-авів", "тель-авив")),
    ("UAE", ("dubai", "дубай", "дубаї")),
    ("UAE", ("abu dhabi",)),
    ("US", ("new york", "nyc", "нью-йорк*")),
    ("US", ("san francisco", "bay area", "сан-франциско")),
    ("US", ("los angeles",)),
    ("US", ("seattle",)),
    ("US", ("boston",)),
    ("US", ("chicago",)),
    ("US", ("austin",)),
    ("US", ("denver",)),
    ("US", ("atlanta",)),
    ("US", ("miami",)),
    ("Canada", ("toronto", "торонто")),
    ("Canada", ("vancouver",)),
    ("Canada", ("montreal",)),
    ("India", ("bangalore", "bengaluru")),
    ("India", ("mumbai",)),
    ("India", ("hyderabad",)),
    ("India", ("pune",)),
    ("India", ("new delhi", "delhi")),
    ("Australia", ("sydney",)),
    ("Australia", ("melbourne",)),
    ("Japan", ("tokyo", "токіо")),
    ("Brazil", ("sao paulo",)),
    ("Argentina", ("buenos aires",)),
)
# What `_country_only` knew before #30, patterns included. Newer names only make it say UNKNOWN
# more often, never MISMATCH: a profile without countries hides nothing it used to show.
_FIRST_CITIES = _CITY_ALIASES[:13]
_FIRST_REGIONS = {
    name: word_re(body)
    for name, body in {
        "Worldwide": r"worldwide|anywhere|globally",
        "Europe": r"europe|eu|european union|європ\w*",
        "Ukraine": r"ukraine|україн\w*",
        "US": r"(?-i:US|USA)|u\.s\.(?:a\.)?|united states",
        "UK": r"uk|united kingdom|great britain",
        "Canada": r"canada",
        "Poland": r"poland|польщ\w*",
        "Germany": r"germany|німеччин\w*",
        "LATAM": r"latam|latin america",
    }.items()
}
# Oblast forms ("Київська область"): the region of my city, the city itself not stated.
_OBLASTS: dict[str, tuple[str, ...]] = {
    "kyiv": ("київськ*", "киевск*"),
    "lviv": ("львівськ*", "львовск*"),
    "kharkiv": ("харківськ*", "харьковск*"),
    "odesa": ("одеськ*", "одесск*"),
    "dnipro": ("дніпропетровськ*", "дніпровськ*", "днепропетровск*"),
    "zaporizhzhia": ("запорізьк*", "запорожск*"),
    "vinnytsia": ("вінницьк*", "винницк*"),
    "ternopil": ("тернопільськ*", "тернопольск*"),
    "uzhhorod": ("закарпатськ*", "закарпатск*"),
    "chernivtsi": ("чернівецьк*", "черновицк*"),
    "cherkasy": ("черкаськ*", "черкасск*"),
    "chernihiv": ("чернігівськ*", "черниговск*"),
    "khmelnytskyi": ("хмельницька", "хмельницкая"),
    "zhytomyr": ("житомирськ*", "житомирск*"),
    "rivne": ("рівненськ*", "ровенск*"),
    "lutsk": ("волинськ*", "волынск*"),
    "poltava": ("полтавськ*", "полтавск*"),
    "sumy": ("сумськ*", "сумск*"),
    "kropyvnytskyi": ("кіровоградськ*", "кировоградск*"),
    "mykolaiv": ("миколаївськ*", "николаевск*"),
    "kherson": ("херсонськ*", "херсонск*"),
}


def _with_parents(regions: Set[str]) -> set[str]:
    """The regions plus the ones containing them (Ukraine → also Europe, EMEA…)."""
    return set(regions) | {parent for parent, kids in REGION_PARENTS.items() if regions & kids}


def _city_group(mine: str) -> tuple[str | None, tuple[str, ...]]:
    key = fold(mine.strip()).casefold()
    return next(((c, g) for c, g in _CITY_ALIASES if key in g or f"{key}*" in g), (None, (mine,)))


def _names_city(location: str, aliases: tuple[str, ...]) -> bool:
    return _has_alias(fold(location), aliases)


def _has_alias(folded: str, aliases: tuple[str, ...]) -> bool:
    return any(has_token(folded, fold(alias)) for alias in aliases)


def _country_only(location: str, my_locations: list[str]) -> bool:
    """Location is only my cities' oblast, country or its region ("Київська область",
    "Ukraine", "Europe"): the city isn't stated."""
    if any(_names_city(location, g) for _, g in _FIRST_CITIES):
        return False
    groups = [_city_group(x) for x in my_locations]
    if any(_names_city(location, _OBLASTS.get(g[0], ())) for _, g in groups):
        return True
    mine = _with_parents({c for c, _ in groups if c})
    if any(name not in mine and rx.search(location) for name, rx in _FIRST_REGIONS.items()):
        return False
    return not mine.isdisjoint(regions_in(location))


def _cities_named(location: str) -> frozenset[str]:
    """Countries of the cities (and Ukrainian oblasts) that the location names."""
    folded = fold(location)  # once: it is slow on a long text, and there are ~180 groups
    found = {c for c, g in _CITY_ALIASES if _has_alias(folded, g)}
    if any(_has_alias(folded, g) for g in _OBLASTS.values()):
        found.add("Ukraine")
    return frozenset(found)


_cached_cities = lru_cache(maxsize=4096)(_cities_named)  # few distinct locations, ~150 cities


def _city_countries(text: str) -> frozenset[str]:
    """`_cities_named`, cached for locations; text from a description would fill the cache."""
    return _cached_cities(text) if len(text) <= 300 else _cities_named(text)


# "Dublin, CA", "Athens, GA": a US town that shares its name with a city we know.
_US_STATE = re.compile(
    r"(?<=, )(?:A[KLRZ]|C[AOT]|D[CE]|FL|GA|HI|I[ADLN]|K[SY]|LA|M[ADEINOST]|N[CDEHJMVY]|O[HKR]|PA|RI"
    r"|S[CD]|T[NX]|UT|V[AT]|W[AIVY])(?!\w)"
)


def _places(text: str) -> set[str]:
    """Every region and country the text names, by its cities too. A name that a US place shares
    counts for both countries."""
    regions, cities = set(regions_in(text)), _city_countries(text)
    if _US_STATE.search(text) or ("Georgia" in regions and "Georgia" not in cities):
        regions.add("US")
    return regions | cities


@lru_cache(maxsize=1024)
def _selected(country: str) -> tuple[frozenset[str], frozenset[str]]:
    """(the country, the same plus every region containing it). A region ("Europe") selects its
    countries. Both are empty for a name we can't place."""
    named = set(regions_in(country))
    if "Worldwide" in named:
        return ALL_REGIONS, ALL_REGIONS
    home = named.union(*(REGION_PARENTS.get(r, set()) for r in named))
    return frozenset(home), frozenset(_with_parents(home))


_PLACE_SEP = re.compile(
    r"[,;/|()\[\]·•\n:+&]| [-–—] | (?:or|and|або|та|і|чи|и|или) ", re.IGNORECASE
)
_NOT_A_PLACE = word_re(
    r"remote(?:ly)?|віддален\w*|дистанційн\w*|удал[её]нн\w*|hybrid|гібрид\w*|office|офіс\w*|on-?site"
    r"|fully|full|only|any|flexible|work|job|from|home|робота|location|the|in|or|and|за кордоном"
)


def _unplaced(location: str, codes: bool = True) -> Iterator[str]:
    """The parts of the location that name no place we know: "Narnia" in "Berlin, Narnia".
    Without `codes`, "CA" in "San Francisco, CA" is left out: up to 3 capitals, not a name."""
    for part in _PLACE_SEP.split(location):
        rest = _NOT_A_PLACE.sub(" ", part).strip(" -–—.")
        if not re.search(r"[^\W\d_]{2}", rest) or (not codes and len(rest) < 4 and rest.isupper()):
            continue
        if not (regions_in(part) or _city_countries(part)):
            yield rest


_ALTERNATIVES = re.compile(r"[;/|•\n+&]| (?:or|and|або|та|і|чи|и|или) ", re.IGNORECASE)


_LOCATION_CAP = 300  # VacancyDTO cuts a longer location: the rest may name my country


def _maybe_elsewhere(location: str) -> bool:
    """A part we can't place may be in my country. Only a plain "Utrecht, Netherlands" says where
    the unknown town is; in "Kraków, Poland / Drohobych" the country belongs to the known city."""
    if len(location) >= _LOCATION_CAP:
        return True
    rest = list(islice(_unplaced(location, codes=False), 2))
    if len(rest) != 1 or len(regions_in(location)) != 1:
        return bool(rest)
    if _city_countries(location) or _ALTERNATIVES.search(location):
        return True
    named = [p for p in _PLACE_SEP.split(location) if _NOT_A_PLACE.sub("", p).strip(" -–—.")]
    return not regions_in(named[-1])  # "Poland, Drohobych": two places


def _remote_place(countries: list[str], v: _V) -> FilterResult:
    """Remote: a stated restriction has to include one of my countries."""
    f, regions = FilterName.work_format, v.e.remote_regions
    where = _clip(", ".join(regions))
    if "Worldwide" in regions:
        return _r(f, MATCH, "remote, no location restriction")
    if not regions:
        if countries and (rest := next(_unplaced(v.location), None)):
            return _r(f, UNKNOWN, f"remote, can't place {_clip(rest)}")
        unclear = _places(v.e.remote_unclear)
        if unclear and countries and all(unclear.isdisjoint(_selected(c)[1]) for c in countries):
            where = _clip(", ".join(sorted(unclear)))
            return _r(f, UNKNOWN, f"remote; {where} named, maybe not for the candidate")
        return _r(f, MATCH, "remote, no location restriction")
    if not countries:
        return _r(f, MATCH, f"remote ({where}); my country not set")
    explicit = v.e.provenance["remote_regions"] == "explicit"
    stated = set(regions) | (_places(v.e.remote_around) - {"Worldwide"})
    if explicit:  # "Київ, Варшава (Польща)"
        stated |= _places(v.location)
    if fit := next((c for c in countries if stated & _selected(c)[1]), None):
        if _selected(fit)[1].isdisjoint(regions):  # a city, or named elsewhere in the sentence
            return _r(f, MATCH, f"remote, open to {_clip(fit)}")
        return _r(f, MATCH, f"remote, {where} includes {_clip(fit)}")
    if lost := next((c for c in countries if not _selected(c)[0]), None):
        return _r(f, UNKNOWN, f"remote limited to {where}; can't place {_clip(lost)}")
    maybe = _places(v.e.remote_unclear)  # "Candidates based in Ukraine are also welcome"
    if "Worldwide" in maybe or any(maybe & _selected(c)[1] for c in countries):
        return _r(f, UNKNOWN, f"remote limited to {where}, but maybe open to my country")
    unread = v.e.remote_cut or next(_unplaced(v.e.remote_goes_on), None)
    if unread or (explicit and _maybe_elsewhere(v.dto.location or "")):
        return _r(f, UNKNOWN, f"remote limited to {where} or a place not recognised")
    return _r(f, MISMATCH, f"remote limited to {where}, not {_clip(' or '.join(countries))}")


def _on_site_place(fmt: str, countries: list[str], v: _V) -> FilterResult:
    """Hybrid / office without cities: the place has to be in one of my countries."""
    f, where = FilterName.work_format, _clip(v.location)
    if not v.location:
        return _r(f, UNKNOWN, f"{fmt}, location not stated")
    stated = _places(v.location)
    if any(stated & _selected(c)[0] for c in countries):
        return _r(f, MATCH, f"{fmt} in {where}")
    if lost := next((c for c in countries if not _selected(c)[0]), None):
        return _r(f, UNKNOWN, f"{fmt} in {where}; can't place {_clip(lost)}")
    if "Worldwide" in stated or any(stated & _selected(c)[1] for c in countries):
        return _r(f, UNKNOWN, f"{fmt} in {where}, country not stated")
    if not stated or _maybe_elsewhere(v.dto.location or ""):
        return _r(f, UNKNOWN, f"{fmt} in {where}, place not recognised")
    return _r(f, MISMATCH, f"{fmt} in {where}, not in {_clip(' or '.join(countries))}")


def _work_format(p: FilterProfile, v: _V) -> FilterResult | None:
    prefs = p.work_format
    if prefs is None:
        return None
    f, fmt = FilterName.work_format, v.e.work_format
    if fmt is None:
        return _r(f, UNKNOWN, "work format not stated")
    if fmt == "remote":
        if not prefs.remote_ok:
            return _r(f, MISMATCH, "remote, but remote is not accepted")
        return _remote_place(prefs.my_countries, v)
    if not (prefs.hybrid_ok if fmt == "hybrid" else prefs.office_ok):
        return _r(f, MISMATCH, f"{fmt}, but {fmt} is not accepted")
    if not prefs.my_locations and prefs.my_countries:
        return _on_site_place(fmt, prefs.my_countries, v)
    if not prefs.my_locations:
        return _r(f, MATCH, f"{fmt}, any city is fine")
    if not v.location:
        return _r(f, UNKNOWN, f"{fmt}, location not stated")
    where = _clip(v.location)
    for mine_city in prefs.my_locations:
        if _names_city(v.location, _city_group(mine_city)[1]):
            return _r(f, MATCH, f"{fmt} in {where}")
    if _country_only(v.location, prefs.my_locations):
        return _r(f, UNKNOWN, f"{fmt} in {where}, city not stated")
    return _r(f, MISMATCH, f"{fmt} in {where}, not in {', '.join(prefs.my_locations)}")


# ---- seniority

_YEARS_TO_LEVEL = ((8, "lead"), (5, "senior"), (3, "middle"), (1, "junior"), (0, "intern"))


def _seniority(p: FilterProfile, v: _V) -> FilterResult | None:
    if not p.seniority:
        return None
    f = FilterName.seniority
    accepted = set(p.seniority) | ({"lead"} if "senior" in p.seniority else set())
    levels = v.e.seniority_levels
    if levels:
        found = "/".join(lvl for lvl in SENIORITY_ORDER if lvl in levels)
        if levels & accepted:
            return _r(f, MATCH, f"{found} fits")
        return _r(f, MISMATCH, f"{found}, not {', '.join(p.seniority)}")
    if v.e.min_years is not None:
        years = v.e.min_years
        need = next((lvl for n, lvl in _YEARS_TO_LEVEL if years >= n), None)
        if need is None:
            return _r(f, UNKNOWN, f"{years:g} years is not a usable requirement")
        top = max(SENIORITY_ORDER.index(lvl) for lvl in accepted)
        msg = f"{years:g}+ years = {need} or above"
        if top >= SENIORITY_ORDER.index(need):
            return _r(f, MATCH, msg)
        return _r(f, MISMATCH, f"{msg}, above {', '.join(p.seniority)}")
    return _r(f, UNKNOWN, "seniority not stated")


# ---- salary


def _usable(rate: float | None) -> bool:
    return rate is not None and math.isfinite(rate) and rate > 0


def _salary_range(
    p: FilterProfile, e: Enriched, rates: dict[str, float]
) -> tuple[float | None, float | None, float] | None:
    """Vacancy (lo, hi) and my min, all monthly in my currency; None if not comparable."""
    s, cur = p.salary, e.salary_currency
    if s is None or cur is None or not (_usable(rates.get(cur)) and _usable(rates.get(s.currency))):
        return None

    def conv(x: int | None) -> float | None:
        if x is None:
            return None
        return x * TO_MONTH[e.salary_period or "month"] * rates[cur] / rates[s.currency]

    return conv(e.salary_min), conv(e.salary_max), s.min * TO_MONTH[s.period]


def _salary(p: FilterProfile, v: _V) -> FilterResult | None:
    s = p.salary
    if s is None:
        return None
    f, e = FilterName.salary, v.e
    if e.salary_min is None and e.salary_max is None:
        return _r(f, UNKNOWN, "salary not stated")
    rng = _salary_range(p, e, v.rates)
    if rng is None:
        cur = _clip(e.salary_currency or "no currency", 12)
        return _r(f, UNKNOWN, f"salary in {cur}: can't convert to {s.currency}")
    lo, hi, my_min = rng
    top = hi if hi is not None else lo
    shown = "–".join(f"{x:.0f}" for x in (lo, hi) if x is not None)
    msg = f"salary {shown} {s.currency}/month"
    if top is not None and top < my_min:
        return _r(f, MISMATCH, f"{msg} < min {my_min:.0f}")
    return _r(f, MATCH, f"{msg}, min {my_min:.0f}")


# ---- company, employment, English, age


_LEGAL = word_re(r"llc|ltd|inc|corp|gmbh|llp|plc|sp\. ?z ?o\. ?o\.|тов|фоп|пп")


def _company_tokens(name: str) -> set[str]:
    return set(re.findall(r"\w+", _LEGAL.sub(" ", name).casefold()))


def _listed(company: str, entries: list[str]) -> str | None:
    have = _company_tokens(company)
    return next((x for x in entries if (want := _company_tokens(x)) and want <= have), None)


def _company(p: FilterProfile, v: _V) -> FilterResult | None:
    if not p.company_blacklist and not p.company_whitelist:
        return None
    f, name = FilterName.company, _clip(v.company)
    if hit := _listed(v.company, p.company_blacklist):
        return _r(f, MISMATCH, f"company '{name}' is blacklisted ({_clip(hit)})")
    if hit := _listed(v.company, p.company_whitelist):
        return _r(f, MATCH, f"company '{name}' is whitelisted ({_clip(hit)})", hard=False)
    if p.company_blacklist:
        return _r(f, MATCH, "company not blacklisted")
    return _r(f, MISMATCH, "company not on the whitelist", hard=False)


def _employment(p: FilterProfile, v: _V) -> FilterResult | None:
    if not p.employment_types:
        return None
    f, types = FilterName.employment_type, v.e.employment_types
    if not types:
        return _r(f, UNKNOWN, "employment type not stated")
    found = ", ".join(sorted(types))
    if types & set(p.employment_types):
        return _r(f, MATCH, f"{found}")
    return _r(f, MISMATCH, f"{found}, not {', '.join(p.employment_types)}")


def _english(p: FilterProfile, v: _V) -> FilterResult | None:
    mine = p.english_level
    if mine is None:
        return None
    f, need = FilterName.english, v.e.english_level
    if need is None:
        return _r(f, UNKNOWN, "English level not stated")
    if need == "none":
        return _r(f, MATCH, "English not required")
    if CEFR.index(need) <= CEFR.index(mine):
        return _r(f, MATCH, f"English {need} required, mine {mine}")
    return _r(f, MISMATCH, f"English {need} required, mine {mine}")


def _age_days(v: _V) -> float | None:
    """Days since publication, falling back to when we first saw it. None = unknown: no date,
    one that can't be converted, or one more than a day in the future (clock skew → 0)."""
    for when in (v.dto.published_at, v.first_seen_at):
        if (days := _days_since(v.now, _naive_utc(when))) is not None:
            return days
    return None


def _days_since(now: datetime, when: datetime | None) -> float | None:
    if when is None:
        return None
    days = (now - when).total_seconds() / 86400
    return None if days < -1 else max(0.0, days)


def _age(p: FilterProfile, v: _V) -> FilterResult | None:
    if p.max_age_days is None:
        return None
    f, days = FilterName.age, _age_days(v)
    if days is None:
        return _r(f, MATCH, "publication date unknown")
    if days > p.max_age_days:
        return _r(f, MISMATCH, f"{days:.0f} days old > max {p.max_age_days}")
    return _r(f, MATCH, f"{days:.0f} days old")


# ---- relocation

_RELOCATION = word_re(r"relocat\w*|релокац\w*|переїзд\w*|переезд\w*")
_REQUIRED = word_re(r"required|mandatory|obligatory|must|обов.язков\w*|необхідн\w*|обязательн\w*")
_OFFERED = word_re(
    r"package|support|assistance|bonus|help|optional|if you want|possible|available|offer\w*"
    r"|пакет\w*|допомог\w*|підтримк\w*|можлив\w*|помощ\w*"
)


def _relocation(p: FilterProfile, v: _V) -> FilterResult | None:
    if p.accept_relocation is None:
        return None
    f = FilterName.relocation
    if p.accept_relocation:
        return _r(f, MATCH, "relocation accepted")
    text = f"{v.title}\n{v.desc}"
    if not _RELOCATION.search(text):  # each sentence needs one: skip the per-sentence scan
        return _r(f, MATCH, "no relocation requirement found")
    for sentence in re.split(r"[.!?;\n]", text):
        rel, req = _RELOCATION.search(sentence), _REQUIRED.search(sentence)
        if not rel or not req or _OFFERED.search(sentence):
            continue
        if negated(sentence, rel.start()) or negated(sentence, req.start()):
            continue  # "no relocation required", "relocation is not required"
        return _r(f, MISMATCH, f"relocation required: '{_clip(sentence.strip())}'")
    return _r(f, MATCH, "no relocation requirement found")


# ---- time zone

# ponytail: fixed whole-hour offsets, standard time (no DST for vacancy zones); a summer-time
# zone name (PDT, CEST…) carries its own offset. Use zoneinfo per zone if this proves too coarse.
_ZONES: dict[str, int] = {
    "PST": -8, "PDT": -7, "MST": -7, "MDT": -6, "EST": -5, "EDT": -4,
    "GMT": 0, "UTC": 0, "WET": 0, "BST": 1, "CET": 1, "CEST": 2, "EET": 2, "EEST": 3,
}  # fmt: skip
_ZONE_NAMES = "|".join(_ZONES)
_ZONE = rf"(?P<zone>(?-i:{_ZONE_NAMES}))"
_ANY_ZONE = re.compile(_ZONE_NAMES)
_OFFSET = r"(?: ?(?P<sign>[+\-−]) ?(?P<off>\d{1,2})(?!\d))?"
_H = r"(?<!\d)(?P<{0}>\d{{1,2}})(?::[0-5]\d)? ?(?P<{0}ap>am|pm)?"
_HOURS_ZONE = re.compile(
    rf"{_H.format('h1')} ?(?:-|–|—|to|до) ?{_H.format('h2')} ?\(?{_ZONE}{_OFFSET}(?!\w)",
    re.IGNORECASE,
)
# A zone alone counts only as the working time zone: a cue right before it ("work in the PST",
# "overlap with CET", "time zone: EET") or right after it ("PST time zone", "CET hours").
_ZONE_AFTER_CUE = re.compile(
    r"(?<!\w)(?:time ?zones?|timezones?|overlap|working hours|hours|works? (?:in|within)"
    rf"|working (?:in|within)|schedule|shift):? (?:with )?(?:in )?(?:the )?{_ZONE}{_OFFSET}(?!\w)",
    re.IGNORECASE,
)
_ZONE_BEFORE_CUE = re.compile(
    rf"(?<!\w){_ZONE}{_OFFSET} (?:time ?zones?|timezones?|working hours|hours|time)(?!\w)",
    re.IGNORECASE,
)
# "clients in EST" is where they are, not when I work. Checked on a short window before the zone.
_NOT_MY_ZONE = re.compile(
    r"(?<!\w)(?:clients?|customers?|users?|partners?|offices?) (?:in|across|from) (?:the )?$",
    re.IGNORECASE,
)
# Without a work/overlap verb, a zone after a mention of clients is theirs: "Our clients are
# from the US (EST time zone)".
_CLIENTS = word_re(r"clients?|customers?|users?|partners?")
_WORK_VERB = re.compile(r"overlap|work", re.IGNORECASE)
_DEFAULT_HOURS = (9, 18)  # Decisions #6: a zone without hours means 9–18 there


def _to24(h: int, ap: str | None) -> int:
    if not ap or h > 12:  # 24-hour clock
        return h
    return h % 12 + (12 if ap.casefold() == "pm" else 0)


def _utc_hours(start: int, end: int, offset: int) -> set[int]:
    length = (end - start) % 24 or 24
    return {(h - offset) % 24 for h in range(start, start + length)}


def _zone_offset(m: re.Match[str]) -> int:
    sign = -1 if m["sign"] in ("-", "−") else 1
    return _ZONES[m["zone"].upper()] + (sign * int(m["off"]) if m["off"] else 0)


def _stated_windows(text: str) -> list[tuple[str, set[int]]]:
    """(label, UTC hours) for each stated working window."""
    out: list[tuple[str, set[int]]] = []
    if not _ANY_ZONE.search(text):  # all three patterns need a (case-sensitive) zone name
        return out
    for sentence in re.split(r"[.!?;\n]", text):
        found = False
        for m in _HOURS_ZONE.finditer(sentence):
            h1, h2 = int(m["h1"]), int(m["h2"])
            if h1 > 24 or h2 > 24 or negated(sentence, m.start()):
                continue
            ap1, ap2 = m["h1ap"], m["h2ap"]
            if not ap1 and ap2:  # "9-5pm": 9 is am; "1-5pm": 1 is pm
                ap1 = ap2 if h1 <= h2 else {"am": "pm", "pm": "am"}[ap2.casefold()]
            a, b = _to24(h1, ap1), _to24(h2, ap2)
            out.append((m[0].strip(), _utc_hours(a, b, _zone_offset(m))))
            found = True
        if found:
            continue
        for rx in (_ZONE_AFTER_CUE, _ZONE_BEFORE_CUE):
            for m in rx.finditer(sentence):
                z = m.start("zone")
                if negated(sentence, m.start()) or _NOT_MY_ZONE.search(
                    sentence[max(0, z - 40) : z]
                ):
                    continue  # "No overlap with PST required", "clients in EST"
                if not _WORK_VERB.search(m[0]) and _CLIENTS.search(sentence[max(0, z - 200) : z]):
                    continue
                label = f"{m['zone']} (9–18 assumed)"
                out.append((label, _utc_hours(*_DEFAULT_HOURS, _zone_offset(m))))
    return out


def _timezone(p: FilterProfile, v: _V) -> FilterResult | None:
    tz = p.timezone
    if tz is None:
        return None
    f = FilterName.timezone
    windows = _stated_windows(f"{v.title}\n{v.desc}")
    if not windows:
        return _r(f, MATCH, "no working hours or time zone stated")
    try:
        local = v.now.replace(tzinfo=UTC).astimezone(ZoneInfo(tz.tz))
    except (ZoneInfoNotFoundError, ValueError):
        return _r(f, UNKNOWN, f"unknown time zone '{_clip(tz.tz, 40)}' in my profile")
    offset = local.utcoffset()
    my_offset = round(offset.total_seconds() / 3600) if offset else 0
    mine = _utc_hours(*tz.work_hours, my_offset)
    # Several stated windows (e.g. "EST or CET"): the best one decides.
    label, hours = max(windows, key=lambda w: len(w[1] & mine))
    overlap = len(hours & mine)
    msg = f"{overlap} h overlap with {label}, need {tz.min_overlap_hours}"
    return _r(f, MATCH if overlap >= tz.min_overlap_hours else MISMATCH, msg)


# ---- agency and domain

# Whole words only: "HR" as the last word ("HR Tech" may be a product), no bare "recruit"
# stem ("Recruitee" is a product).
_AGENCY_COMPANY = word_re(
    r"hr(?=$)|recruiting(?: (?:agency|company))?|recruitment(?: (?:agency|company))?"
    r"|recruiters?|staffing|headhunt\w*|кадров\w* агенц\w*|рекрутингов\w*"
)
_AGENCY_TEXT = re.compile(
    r"(?<!\w)(?:our client(?=,| is| —| -)|on behalf of (?:our )?client"
    r"|наш клієнт|нашого клієнта|наш клиент|нашего клиента)(?!\w)",
    re.IGNORECASE,
)


def _agency(p: FilterProfile, v: _V) -> FilterResult | None:
    if p.agency_mode == "show":
        return None
    f, hard = FilterName.agency, p.agency_mode == "hide"
    if m := _AGENCY_COMPANY.search(v.company):
        return _r(f, MISMATCH, f"agency: '{m[0]}' in company '{_clip(v.company)}'", hard=hard)
    if m := _AGENCY_TEXT.search(f"{v.title}\n{v.desc}"):
        return _r(f, MISMATCH, f"agency: '{m[0]}' in description", hard=hard)
    return _r(f, MATCH, "not an agency posting", hard=hard)


# Phrases, not bare words: "we support the military" is not a defense employer.
_DOMAINS: dict[str, re.Pattern[str]] = {
    "gambling": word_re(
        r"gambling|igaming|casino\w*|betting|bookmaker\w*|sportsbook|гемблінг\w*|казино"
        r"|букмекер\w*|беттінг\w*"
    ),
    # No bare "crypto": Web Crypto API and crypto-js are cryptography.
    "crypto": word_re(
        r"cryptocurrenc\w*|crypto[- ](?:exchange|wallet|trading|project|company|startup|market"
        r"|platform|fund)s?|blockchain|web3|defi|nft|криптовалют\w*|блокчейн\w*|криптобірж\w*"
    ),
    # Industry, company and title; a description needs the stricter _DEFENSE_TEXT.
    "defense": word_re(
        r"mil-?tech|мілтех\w*|(?<!cyber )(?<!cyber-)(?<!self-)(?<!tower )defen[cs]e[- ]"
        r"(?:tech\w*|industry|sector|contractor|company)"
        r"|military[- ](?:tech\w*|industry|contractor)|оборонн\w* (?:технолог|промисл|галуз|сектор"
        r"|компан|підприєм|продукт|рішен)\w*|військов\w* (?:техн|технолог|продукт)\w*"
    ),
    "adult": word_re(r"adult (?:content|entertainment)|nsfw|onlyfans|18\+ content"),
}
# Who hires, so company and title only: descriptions name the army for many other reasons.
_MILITARY_EMPLOYER = word_re(
    r"НГУ|(?<!на )(?<!для )(?:ЗСУ|збройн\w* сил\w*)|національн\w* гварді\w*|нацгварді\w*"
    r"|міністерств\w* оборони|міноборони|генеральн\w* штаб\w*|сил\w* (?:безпілотних систем|оборони)"
    r"|батальйон\w*"
    r"|(?:окрем|штурмов|механізован|десантн|артилерійськ|танков)\w*(?: \w+){0,2} (?:бригад\w*|полк)"
    r"|\d+(?:-\w+)? бригада|бригада(?= «)|defen[cs]e forces"
    r"|армійськ\w* корпус|військовослужбов(?:ець|иця)|військов\w* (?:контракт|служб|частин)\w*"
    r"|military service(?! (?:exempt|defer))|armed forces"
)
# In a description only the employer or the job itself counts: donations, client sectors and
# "experience in military tech is a plus" don't, and miltech is hidden by default for everyone.
_DEFENSE_TEXT = word_re(
    r"передбача\w* (?:військову службу|службу [ву])|служба за контрактом"
    r"|(?:we are|we['’]re|is) an? (?:[\w-]+ ){0,3}(?<!cyber )(?:mil-?tech"
    r"|(?:defen[cs]e|military)[- ](?:tech\w*|company|contractor|startup))"
    r"|(?:mil-?tech|(?:defen[cs]e|military)[- ]tech)[- ](?:company|startup|компанія|стартап)"
    r"|we(?: are|['’]re)? (?:build|develop)(?:ing)? (?:(?!for )[\w-]+ ){0,3}"
    r"(?:mil-?tech|(?:defen[cs]e|military)[- ]tech\w*)"
    r"|працює(?:мо)? [ву] (?:\w+ )?оборонн\w* (?:галуз|сектор|сфер)\w*"
    r"|ми (?:[—–-] )?(?:\w+ ){0,3}оборонн\w* (?:компанія|підприємство|стартап)"
    r"|(?:розробля|виробля|створю)\w* (?:(?!збор|збір|донат|ігр|гр[ауи] )[\w-]+ ){0,3}"
    r"для (?:потреб )?(?:ЗСУ|збройн\w* сил|сил\w* оборони)"
    r"|(?:develop|build|produc|manufactur)\w* (?:[\w-]+ ){0,3}"
    r"for the (?:\w+ )?(?:armed|defen[cs]e) forces"
    # "розробляємо гру про військову техніку" is a game studio
    r"|(?:розробля|виробля|створю)\w* (?:(?!про |для |ігр|гр[ауи] )[\w-]+ ){0,3}"
    r"(?:оборонн|військов)\w* (?:техн|технолог|продукт|рішен)\w*"
)
# "Відстрочка від військової служби", "підтримуємо ЗСУ", "our partner is a military tech company":
# a perk, support or a third party. "Сили підтримки" and "IT Support" do name the employer.
_NOT_EMPLOYER = re.compile(
    r"(?<!\w)(?:(?:(?:відстроч|бронюв|звільнен|підтриму|допом|донат|exempt|donat|experience|досвід)"
    r"\w*|we support|support(?:s|ing)|(?:на|фонд\w*) підтримк[иу])\W+(?:\w+ ){0,2}"
    r"|(?:від|from|partner|customer|investor) )$",
    re.IGNORECASE,
)
# "Our clients include a defense tech company". "Our client is…" is an agency naming the employer.
_THIRD_PARTY = word_re(
    r"clients|(?<!our )client|customers?|partners?|investors?|portfolio"
    r"|(?<!наш )клієнт\w*|замовник\w*|партнер\w*|інвестор\w*"
)
# "military tech tree" is a game; "служба за контрактом вам не загрожує" is a perk.
_NOT_EMPLOYER_AFTER = re.compile(
    r" (?:[\w-]+ ){0,3}(?:trees?|games?|shooter|не загрож\w*)(?!\w)", re.IGNORECASE
)
_DEFENSE_INDUSTRY = word_re(r"(?<!cyber )(?<!cyber-)defen[cs]e|military")


def _is_mention(text: str, m: re.Match[str], field: str) -> bool:
    """A "defense" hit that doesn't describe the employer or the job."""
    before = text[max(0, m.start() - 80) : m.start()]
    if _NOT_EMPLOYER.search(before) or _NOT_EMPLOYER_AFTER.match(text, m.end()):
        return True
    sentence = re.split(r"[.!?;\n]", before)[-1]
    return field == "desc" and _THIRD_PARTY.search(sentence) is not None


# Every _DEFENSE_TEXT phrase holds one of these: most descriptions skip the regex.
_DEFENSE_CUES = (
    "miltech", "mil-tech", "defen", "military", "armed forces",
    "оборон", "військ", "служб", "зсу", "збройн",
)  # fmt: skip
_DOMAIN_FIELDS = ("industry", "company", "title", "desc")


def _find_domain(domain: str, v: _V) -> str | None:
    """Why the vacancy belongs to the domain ("'НГУ' in company"), None without evidence."""
    name = domain.strip().casefold()
    phrases = _DOMAINS.get(name)
    for field in _DOMAIN_FIELDS:
        text = getattr(v, field)
        if name == "defense" and field == "desc" and not mentions(text, _DEFENSE_CUES):
            continue
        rxs = [phrases] if phrases else []
        if name == "defense" and field == "desc":
            rxs = [_DEFENSE_TEXT]
        # the bare name counts in the industry field, or for a domain without a phrase list
        if field == "industry" or phrases is None:
            rxs.append(_DEFENSE_INDUSTRY if name == "defense" else token_re(domain))
        if name == "defense" and field in ("company", "title"):
            rxs.append(_MILITARY_EMPLOYER)
        for rx in rxs:
            for m in rx.finditer(text):
                if negated(text, m.start()) or (name == "defense" and _is_mention(text, m, field)):
                    continue
                return f"'{_clip(m[0], 60)}' in {_FIELD_NAMES.get(field, field)}"
    return None


def _domain(p: FilterProfile, v: _V) -> FilterResult | None:
    if not p.excluded_domains:
        return None
    f = FilterName.domain
    for domain in p.excluded_domains:
        if not domain.strip().rstrip("*").strip():
            continue
        if why := _find_domain(domain, v):
            return _r(f, MISMATCH, f"domain {domain}: {why}")
    return _r(f, MATCH, f"none of {', '.join(p.excluded_domains)} detected")


def _miltech(p: FilterProfile, v: _V) -> FilterResult | None:
    if p.miltech_mode == "show":
        return None
    if why := _find_domain("defense", v):
        return _r(FilterName.miltech, MISMATCH, f"miltech/military: {why}")
    return _r(FilterName.miltech, MATCH, "not a miltech or military posting")


# ---- decide and score

_FILTERS: tuple[Callable[[FilterProfile, _V], FilterResult | None], ...] = (
    _category,
    _must_have,
    _nice_to_have,
    _work_format,
    _seniority,
    _salary,
    _exclude_keywords,
    _company,
    _employment,
    _english,
    _age,
    _relocation,
    _timezone,
    _agency,
    _domain,
    _miltech,
)
_UNKNOWN_COST = {FilterName.salary: 10, FilterName.english: 2}


def _score(p: FilterProfile, v: _V, results: list[FilterResult]) -> int:
    by = {r.filter: r for r in results}
    score = 50.0
    score += 8 * min(len(_hits(p.must_have.keywords, v)), 3)
    score += 5 * min(len(_hits(p.nice_to_have, v)), 3)
    sal = by.get(FilterName.salary)
    rng = _salary_range(p, v.e, v.rates)
    if sal and sal.verdict is MATCH and rng and rng[0] is not None and rng[0] >= rng[2]:
        score += 10  # the whole range is at or above my min
    if (sen := by.get(FilterName.seniority)) and sen.verdict is MATCH:
        score += 5
    if (co := by.get(FilterName.company)) and co.verdict is MATCH and not co.hard:
        score += 10
    if (days := _age_days(v)) is not None:
        window = p.max_age_days or 14
        score += 10 * max(0.0, min(1.0, 1 - days / window))
    for r in results:
        if r.verdict is UNKNOWN:
            score -= _UNKNOWN_COST.get(r.filter, 5)
    if (ag := by.get(FilterName.agency)) and ag.verdict is MISMATCH and not ag.hard:
        score -= 10
    return max(0, min(100, math.floor(score + 0.5)))


def evaluate(
    profile: FilterProfile,
    vacancy: VacancyDTO,
    *,
    rates: dict[str, float],
    now: datetime,
    first_seen_at: datetime | None = None,
) -> Decision:
    v = _V(vacancy, now, rates, first_seen_at)
    results = [r for fn in _FILTERS if (r := fn(profile, v)) is not None]
    visible = not any(r.hard and r.verdict is MISMATCH for r in results)
    score = _score(profile, v, results) if visible else 0
    return Decision(visible=visible, score=score, results=results)
