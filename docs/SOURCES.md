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
  (must-have can't drop on text the cap removed). Descriptions in HTML are cut to 50 000 chars
  before parsing (`fields.MAX_HTML`), `tags` to 50 of 100 chars; a currency is a 3-letter code.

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
comments, `hx-headers` with its CSRF token; HTML pages and RSS keep the first 12 jobs, fewer than
a full Djinni page, so an offline run never asks for page 2; a JSON feed is pretty-printed, keeps
the first 12 jobs with its total set to match and no next-page cursor, and loses e-mail addresses) and saves to the fixture path. Then re-run the parser
tests and review the diff of `expected.json` by hand. Never auto-accept.

## dou

- Scraper: `DouScraper` (`name = "dou"`). RSS feed:
  `https://jobs.dou.ua/vacancies/feeds/?category=Front%20End`.
- Param `category`: DOU category names, e.g. `Front End`, `JavaScript`, `Node.js`.
- robots.txt allows `/vacancies/feeds/`.
- **Not a complete listing**, so it never closes a job. Feed gives ~25 latest items, each with `<title>`, `<link>`, `<description>`, `<pubDate>`, `<guid>`.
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
- Param `primary_keyword`: `JavaScript`, `Fullstack`, `Node.js`, `React.js`, one source each. The
  spelling must be exact. An unknown keyword (`React`, `TypeScript`) is not an error: the site
  lists **all** jobs. `Angular` and `Vue.js` exist but had 0 and 1 jobs on 2026-12-28: not used.
- Terms (<https://djinni.co/terms-of-use>, checked 2026-12-28) say nothing about automated access.
- robots.txt allows `/jobs/` (disallows `/jobs2`, `/q`, `/developers`).
- Page embeds one `<script type="application/ld+json">` with a list of schema.org
  `JobPosting` objects, one per card:
  - `identifier`, `url`, `title`, `hiringOrganization.name`;
  - `datePosted`: ISO, no timezone, Kyiv time (FILTERS.md Decisions #13);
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
    `category` (spelled like the keyword; fallback: the `primary_keyword` param), `industry` come from JSON-LD.
  - `published_at`: `datePosted` with microseconds dropped, Kyiv time → naive UTC (a tz offset,
    if one ever appears, wins); unparseable → `None`.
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
- Keyword guard: a posting whose JSON-LD `category` states another keyword is dropped (case
  ignored; the page heading may differ, "JavaScript / Front-End", the category doesn't). One
  without a category is kept.
- Paging: 15 jobs per page, `&page=N` from page 2. A page past the end redirects to `/jobs/` (all
  jobs, same host). `DjinniScraper.fetch` stops at the first page that isn't full or yields nothing
  new (a repeated page, or only other keywords). Cap: 20 pages; a still full page 20 fails the
  source, since a partial list would close live jobs (Fullstack had 7 pages, 93 jobs, on 2026-12-28).
- An error on any page, a page with more than 100 postings (`MAX_POSTINGS`) or a later page with
  no job data at all (a bot check) fails the whole
  source: the pipeline takes a returned list as complete and
  would close the jobs missing from a partial one.
- Rate limit: ≥ 2 s between pages (shared fetcher); about 11 requests per run for the four sources.

## happymonday

- Scraper: `HappyMondayScraper` (`name = "happymonday"`). Public JSON feed:
  `https://happymonday.ua/jobs-feed.json?category=<slug>&per_page=100` (format:
  <https://happymonday.ua/developers/job-feed>). Checked 2026-12-28.
- **Terms: the feed only, never the site's pages.** The
  [user agreement](https://happymonday.ua/ugoda-korystuvacha) forbids «використовувати будь-які
  автоматизовані засоби (боти, скрипти, краулери, парсери, агрегатори …) для доступу до Сайту …
  без попередньої письмової згоди Happy Monday». The feed is offered «для агрегаторів і
  партнерських платформ. Без реєстрації і без API-ключа». Its rule: "When republishing a job,
  always link to the original Happy Monday URL from the `url` field" (we store that `url`).
- robots.txt allows `/jobs-feed.*` (disallows `/*?s=`, `/*load_more=`, `/profile/`, `/mcp`…).
- Param `category`: a slug from `https://happymonday.ua/jobs-feed-categories.json`. Used:
  `frontend-developer` (7 jobs) and `fullstack-developer` (17). `node-js` also exists.
- Complete listing: every open job, no age window; closed and expired ones are left out.
  `fetch` reads pages until it has `meta.total` jobs, 5 pages at most. Fewer jobs than the total,
  a failed page or JSON of another shape fails the source: "Never treat absence from one page, an
  incremental response or a failed scan as evidence that a vacancy has closed."
- Rate limit: 30 requests/minute per IP, answers cached for about 10 minutes. We send one request
  per run per category (≥ 2 s apart).
- Field mapping:
  - `external_id`/`url`: only `https://happymonday.ua/jobs/<digits>`; any other link skips the job.
  - `title`, `company`: entities decoded (`Ranking &amp; Retrieval`). `is_anonymous` or a null
    `company` → empty company.
  - `location`: city names joined, `Barcelona, London`; many jobs are at foreign offices.
  - `work_format`: `job_format` when it has exactly one value; several → `None`.
  - `employment_type`, `seniority`: `job_type` and `job_level` joined. The levels `entry` and
    `top` mean nothing to the enricher, which then reads the title. `senior` is the feed's
    highest level, so lead or principal in the title is added to it (`senior, Principal`).
  - `english_level`: one value only, by the legend of the site's own filter: `pre-intermediate`
    A2, `intermediate` B1, `upper` B2, `advanced` C1, `not-important` («необов'язкова») `none`.
  - `salary`: `min`/`max` are strings, currency in lower case. Only `type: monthly` is read: the
    filter takes a missing period for a month, so an hourly rate could hide a job. Rare.
  - `tags`: the names in `categories`. `category`: the param. `published_at`: has an offset.
  - `description`: full HTML → text. `description_is_full` only from 200 characters: some jobs
    carry an unfilled template (headings only), and must-have can't drop on that.
  - Not provided: `experience_years`, `industry`. Not used: `updated_at`, `expires_at`.

## himalayas

- Scraper: `HimalayasScraper` (`name = "himalayas"`). Public JSON API, no key:
  `https://himalayas.app/jobs/api/search?q=frontend&country=RO&sort=recent&page=N` (docs:
  <https://himalayas.app/docs/remote-jobs-api>). Checked 2026-12-28.
- **Off in `sources.yaml`** (2026-12-29): the terms ask to "remove jobs once they expire". The feed
  states `expiryDate`, but storing it needs a new column, which the user has to approve.
- Terms (<https://himalayas.app/terms>, clause 113) allow it: "You may use the API in personal and
  commercial integrations, including showing Himalayas jobs on your own job board, website or app."
  Conditions: every Apply link is the API's `applicationLink`, unchanged; Himalayas is named as the
  source with a visible link (the card's source chip); jobs are not passed on to other boards or
  feeds; "remove jobs once they expire". Scraping the site's pages is forbidden (clause 30).
- robots.txt allows `/jobs/api/` with `page=`.
- Params: `q` (`frontend`, `full stack`), one `country` per request (`RO`, `UA`; region-wide and
  worldwide jobs are included), `sort: recent`. The search is loose: "frontend" also finds
  architects and PHP jobs, so `q` is **not** stored as the category.
- **Not a complete listing.** 20 jobs per page, about 142–168 per search; `fetch` reads the newest
  3 pages. The order is only roughly by date. A job missing from it can still be open. An error on
  any page fails the source.
- Rate limit: without a key all callers share one public allowance (HTTP 429 above it). Searches are
  cached for up to 4 hours, hence `interval_minutes: 240`; at most 12 requests per run.
- Field mapping:
  - `external_id`: `<company slug>/<job slug>` from the link. `url`: `applicationLink` as it is, with
    `?utm_source=api`. Only `https://himalayas.app/companies/…/jobs/…`; any other link skips the job.
  - `title`, `company`: entities decoded. Some names are odd at the source ("Description Ciklum").
  - `location`: `locationRestrictions` joined. An empty list means worldwide (API docs) →
    `Worldwide`. A list with an unreadable entry → `None`. The list is alphabetical and up to 2,405
    characters: one that reaches the 300-character cap is `UNKNOWN` for the filter
    ([FILTERS.md](FILTERS.md) §3).
  - `work_format`: always `remote`, the board lists remote jobs only.
  - `employment_type`, `seniority`: as stated (`Full Time`, `Mid-level`). `Senior` is the highest
    level below a manager, so lead or principal in the title is added (`Senior, Lead`).
    `Entry-level`, `Manager`, `Director` mean nothing to the enricher, which then reads the title.
  - `salary`: `annual` / `monthly` / `hourly`. `weekly` and `fortnightly` have no match in the DTO
    and the filter would read them as monthly → no salary.
  - `tags`: `categories`. `description`: full HTML → text.
  - `published_at`: `pubDate`, which is the date of the **last update**, Unix UTC. The source states
    no first publication date. It is never earlier than the publication, so the age filter can't
    hide a job too early, but an updated job looks new again.
  - Not provided: `experience_years`, `english_level`, `industry`, `category`. Not used:
    `timezoneRestrictions`, `expiryDate`.

## jobicy

- Scraper: `JobicyScraper` (`name = "jobicy"`). Public JSON API, no key:
  `https://jobicy.com/api/jobs?count=100&industry=engineering&geo=romania,ukraine` (docs:
  <https://jobi.cy/apidocs>). `/api/v2/remote-jobs` is the legacy address. Checked 2026-12-28.
- Terms (<https://jobicy.com/terms-and-conditions>, 4.7) allow it: "users may access, store, cache,
  process, display, and integrate API data into personal and commercial products and services".
  Fair use: "Clearly credit Jobicy as the original source" and link to the job's `url` (the card's
  source chip does both).
- robots.txt allows `/api/jobs` with our params.
- Rate limit: a new pass "no more than once per hour", and not at minute 00. We send one request per
  run, every 2 hours (`interval_minutes: 120`). **Nothing keeps it off minute 00**, and a manual
  run can come sooner (only the 10-minute response cache stops it).
- Params: `industry` and `geo` (comma = any of them; Europe, EMEA and "Anywhere" jobs are included).
- **Not a complete listing:** the last 7 days only, 34 jobs. "Jobs disappearing from the 7-day feed
  are not necessarily closed." One page of 100, newest first; `nextCursor` is not followed.
- Field mapping:
  - `external_id`/`url`: only `https://jobicy.com/jobs/<digits>-<slug>`; any other link skips the job.
  - `location`: `jobGeo` with double spaces collapsed (`EMEA, LATAM, Canada, USA`, `Anywhere`); it can
    pass the 300-character cap, as for Himalayas.
  - `work_format`: always `remote`, the board lists remote jobs only.
  - `employment_type`: `jobType` joined. `seniority`: `jobLevel`; `Any` → `None`, `Midweight` →
    `middle`, lead or principal in the title is added to `Senior`. `Entry-Level` and `Director` mean
    nothing to the enricher, which then reads the title.
  - `salary`: `yearly` / `monthly` / `hourly`, another period → no salary. Rare in this search.
  - `tags`: `jobIndustry` (`Software Engineering`, `QA & Testing`). `published_at`: `pubDate`, the
    original publication date. `description`: full HTML → text.
  - Not provided: `experience_years`, `english_level`, `industry`, `category`. Not used:
    `expiryDate`, `jobExcerpt`.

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

## Checked and not used

Checked on 2026-12-28 with our User-Agent (#31, #32, #33). "Relevant" = frontend, fullstack or a
JS framework in the title.

| Site | Why not |
|---|---|
| Work.ua, Robota.ua, eJobs.ro | answer 403 to our client |
| BestJobs | terms forbid scraping |
| Hipo.ro | the RSS feed is empty |
| DevJob.ro | skipped (user, 2026-12-29): terms not readable without JavaScript; 9 relevant jobs dated 2026 |
| Arbeitnow | allowed, but 3 of 300 relevant |
| Remote OK | allowed, but 1 of 100 relevant |
| Working Nomads | terms silent on the API; 3 of 34 relevant, the newest a week old |
| We Work Remotely | dropped (user, 2026-12-29): its API terms seem to forbid storing the data |
| Remotive, JustJoin.it, No Fluff Jobs | robots.txt disallows `/api/` |
