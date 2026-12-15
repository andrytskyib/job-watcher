# Sources

Sources are declared in `config/sources.yaml`; each entry names a `BaseScraper` subclass
(`app/scrapers/`), registered automatically by class name (`app/scrapers/registry.py`).

## General rules

- A source runs only when `enabled` is true in `sources.yaml` **and** in the Sources page
  toggle (`Source.enabled` in the DB). The toggle can switch a source off, never on against the yaml.
- Respect robots.txt; only fetch allowed paths.
- User-Agent: `JobWatcher/0.1 (personal, non-commercial job monitor)`.
- ≥2 s between requests to one host (`rate_limit.min_delay_seconds`), `max_concurrency: 1`.
  `PoliteFetcher.from_config` refuses less, except with `APP_ENV=e2e` (local fake pages).
- Only the origins (scheme, host, port) of the configured `base_url`s are fetched
  (`PoliteFetcher.from_config`).
- Random jitter `0..jitter_minutes` on every scheduled run.
- Responses cached by the polite `Fetcher` (TTL 10 min); scrapers never create their own HTTP client.
- Responses capped at 5 MiB and 60 s total; redirects followed on the same origin only.
- Source-side `params` narrow by **broad category only**. All real filtering is ours
  ([FILTERS.md](FILTERS.md)).
- `parse` extracts only facts the source states; `None` = source didn't say. Text-derived
  values belong to the enricher.
- Scraped text is untrusted: `VacancyDTO` truncates `title`, `company` and `location` to 300
  chars and `description` to 100 000; a cut description is no longer `description_is_full`
  (must-have can't drop on text the cap removed).

## Adding a source

1. Entry in `config/sources.yaml` (`name`, `scraper`, `base_url`, `params`, `fixture`).
2. `BaseScraper` subclass in `backend/app/scrapers/` with a unique `name` and a pure `parse`.
3. Fixture in `backend/tests/fixtures/<scraper name>/` (see refresh procedure below).
4. Golden `expected.json` next to the fixture, reviewed by hand.
5. Parser test `backend/tests/scrapers/test_<name>.py`.
6. A section in this file.

## Refreshing fixtures

`/refresh-fixtures <source>` slash command, or from `backend/`:

```sh
uv run python -m scripts.refresh_fixtures <source-name>
```

It fetches once through the app's `PoliteFetcher` (robots.txt and the delay on every hop,
same-origin redirects only, the size cap), sanitizes (strips non-JSON-LD
`<script>`, `<style>`, `<svg>`, `<noscript>`, `<iframe>`, `<link>`, `<meta>`, hidden inputs,
comments; RSS keeps the first 12 items) and saves to the fixture path. Then re-run the parser
tests and review the diff of `expected.json` by hand. Never auto-accept.

## dou

- Scraper: `DouScraper` (`name = "dou"`). RSS feed:
  `https://jobs.dou.ua/vacancies/feeds/?category=Front%20End`.
- Param `category`: DOU category names, e.g. `Front End`, `JavaScript`, `Node.js`.
- robots.txt allows `/vacancies/feeds/`.
- Feed gives ~25 latest items, each with `<title>`, `<link>`, `<description>`, `<pubDate>`, `<guid>`.
  - `<description>` is the full vacancy HTML → `description_is_full = true`.
  - `<pubDate>` is RFC 822 with `+0200` offset → convert to naive UTC.
- No structured salary/location/company fields. `<title>` packs
  `Title в Company, city1, city2, salary, віддалено`.
- Title parsing: company names can contain commas (`Svitla Systems, Inc.`,
  `Азов, 12-та бригада спеціального призначення НГУ`), so peel tail tokens from the right:
  - salary: `$1700–2300`, `$2000` (exactly: min = max), `від $3000` (min only), `до $3000` (max only);
    USD/month;
  - `віддалено` = remote option; `за кордоном` = abroad;
  - known city names; `City (Country)` like `Варшава (Польща)` when the country is known
    (so `Bar (Group)` stays part of the company).
  The rest after the first ` в ` is the company. Known limit: a title that itself contains
  ` в ` is split there too.
- Work format: `віддалено` (with or without cities) → `remote`; cities only → `None`
  (unknown), **not** `office`.
- `external_id`: numeric id from `https://jobs.dou.ua/companies/<slug>/vacancies/<id>/`; any
  other link (another host, scheme or path) skips the item. Canonical `url` drops the query
  and fragment.
- The feed body goes to feedparser as a byte stream: given a `str`, feedparser fetches URLs
  and opens file paths itself.
- `category` = the feed's `category` param.
- Rate limit: one request per run per category.

## djinni

- Scraper: `DjinniScraper` (`name = "djinni"`). Page:
  `https://djinni.co/jobs/?primary_keyword=JavaScript`.
- Param `primary_keyword`.
- robots.txt allows `/jobs/` (disallows `/jobs2`, `/q`, `/developers`).
- Page embeds one `<script type="application/ld+json">` with a list of schema.org
  `JobPosting` objects, one per card:
  - `identifier`, `url`, `title`, `hiringOrganization.name`;
  - `datePosted`: ISO, no timezone, treated as UTC (decided 2026-12-12, FILTERS.md Decisions #4);
  - `baseSalary {currency, value {minValue, maxValue, unitText: MONTH}}` or absent;
  - `employmentType` (`FULL_TIME`…), `experienceRequirements.monthsOfExperience`;
  - `jobLocationType` (`TELECOMMUTE` or absent), `category`, `industry` (slug, e.g. `saas`);
  - `description`: full plain text → `description_is_full = true`;
  - `applicantLocationRequirements`.
- Each card (`div#job-item-<id>`) adds metadata missing from JSON-LD:
  - work format: `Full Remote` → `remote`, `Hybrid Remote` → `hybrid`,
    `Office Work` → `office`, absent → unknown;
  - location text: `Countries of Europe or Ukraine`, `Worldwide`, `Romania`;
  - `N years of experience`;
  - `English - B2`; `English - None` = explicitly not required (`english_level = "none"`);
  - domain label: `Gambling`, `Blockchain / Crypto`.
- Salary shown as `$$$` when hidden → no salary.
- Parse JSON-LD first, join card metadata by id. Field mapping:
  - `external_id`/`url`: only `https://djinni.co/jobs/<digits>-<slug>/` is accepted: scheme,
    host and full path checked, ASCII only, 1–12 digits, a non-empty slug of word chars and `-`.
    The id comes from the path; query and fragment are dropped. Any other `url` (other host,
    `http://`, `javascript:`, no id, missing) → the posting is skipped.
  - `title`, `company`, `employment_type` (`FULL_TIME` → `full-time`), `experience_years`
    (`monthsOfExperience / 12`), salary (whole amounts 0–10⁹, `2500.0` counts; `unitText`
    MONTH/YEAR/HOUR → month/year/hour),
    `category` (fallback: the `primary_keyword` param), `industry` come from JSON-LD.
  - `published_at`: `datePosted` with microseconds dropped, naive UTC (a tz offset, if one
    ever appears, is converted to UTC); unparseable → `None`.
  - `description`: plain text in JSON-LD, kept as is apart from decoding entities (`&amp;` →
    `&`; a literal `<Generics>` survives). When it looks like HTML, before or after decoding (a
    known tag such as `<p>`/`<li>`/`<script>` followed by `>`, `/` or attributes with an `=`,
    or any closing tag), it is converted to text: `script`/`style`/`noscript`/`template` go
    with their text, and a line ends after every element except inline ones (`b`, `a`, `span`…).
    A heuristic that favours keeping words: an unlisted tag without a closing tag
    (`<details ontoggle=…>`) survives, so the field stays untrusted and is rendered as text only
    (Angular interpolation, never `[innerHTML]`; a SAST rule enforces it, ADR 0006).
  - `location`, `work_format`, `english_level` come from the card only. JSON-LD
    `jobLocation`/`applicantLocationRequirements` disagree with the card and are ignored;
    `jobLocationType: TELECOMMUTE` is not used for `work_format` (no card label → `None`).
  - Not provided: `seniority` (enricher, from the title), `tags`.
- Untrusted page: malformed JSON-LD scripts and non-`JobPosting` items are skipped one by one;
  the rest of the page still parses. Each field is type-checked on its own: an odd value (a
  list `employmentType`, a string or absurd `monthsOfExperience`, NaN) gives `None` for that
  field only, never a lost vacancy.
- Pagination `?page=N` exists; MVP reads page 1 only (~11 jobs per page).

## linkedin

- Never scraped ([ADR 0003](decisions/0003-no-linkedin-scraping.md)).
- Plan: parse LinkedIn job-alert emails via IMAP. Settings in `.env`: `IMAP_HOST`,
  `IMAP_USER`, `IMAP_PASSWORD`, `IMAP_FOLDER`.
- Disabled by default in `sources.yaml` (`linkedin-alerts`).
- Stub class `LinkedInEmailScraper` (`name = "linkedin"`, the `vacancies.source` value; the
  module stays `linkedin_email.py`).
- Needs a sanitized email fixture before implementation. Until then the stub is marked
  `TODO(linkedin-imap)` with no xfail test: only the *next* task's stubs use `TODO(next task)` +
  a strict xfail (CLAUDE.md); others use `TODO(<feature>)` and get a test with their fixture.
