# Filters

> **Only drop a vacancy on an explicit mismatch. Missing or unknown data is NEVER a reason to drop.**

Every filter returns `MATCH`, `UNKNOWN` or `MISMATCH` plus a human-readable reason.
A vacancy is **hidden only if at least one hard filter returns `MISMATCH`**. `UNKNOWN` keeps
the vacancy visible with an `unverified: <field>` badge.

- Code: `backend/app/filters/profile.py` (types), `backend/app/filters/engine.py` (logic).
- Executable spec: `backend/tests/filters/golden_cases.yaml`. **Every rule change
  adds or updates a row there first.** Case ids are cited below in `[brackets]`.
- Changing these semantics needs the user's approval.

## Pipeline per vacancy

1. **Normalize**: plain text (no HTML), currency codes, location aliases, naive-UTC dates.
2. **Enrich**: extract work format, seniority, salary, technologies, English level and
   employment type from title, description and tags. Each value records its provenance:
   `explicit` (a source field) > `parsed` (from text) > `unknown`. Explicit always wins.
3. **Evaluate** each *configured* filter → `FilterResult(filter, verdict, hard, reason)`.
   Unconfigured filters (empty list / `None` in the profile) record nothing (`SKIPPED`).
   Only miltech is on by default.
4. **Decide**: `visible = not any(r.hard and r.verdict == MISMATCH)`; compute the score.
5. **Store** the `Decision` as a `FilterDecision` trace (see `/explain-vacancy`).

`evaluate(profile, vacancy, *, rates, now, first_seen_at=None)` is pure: no DB, no network, rates,
clock and first-seen date injected.

## Two kinds of filters

| Kind | Filters | No data / nothing found |
|---|---|---|
| **Requirement** (does the vacancy fit me?) | category, must_have, work_format, seniority, salary, employment_type, english | `UNKNOWN` |
| **Exclusion** (does the vacancy contain something I reject?) | exclude_keywords, company, relocation, timezone, agency, domain, miltech, age | `MATCH` |

Exclusion filters look for positive evidence; absence of evidence is a pass, not an unknown
[ex-nothing-found, tz-not-stated, dom-none-detected]. This keeps "unverified" badges meaningful.

## FilterProfile

One object holds all settings (`FilterProfile` in `profile.py`); a future CV parser fills it.
Several named profiles can exist (e.g. "Angular remote", "Fullstack Kyiv hybrid"), each with
`notify`. When a profile changes, stored vacancies are re-evaluated without re-scraping.

## Hard filters

### 1. Category: `categories: [javascript|typescript|frontend|backend|fullstack]`
- Source side: only as a broad category parameter (`config/sources.yaml`), never stricter.
- `MATCH` if the vacancy category, title or tech stack fits a selected category; source
  aliases map onto ours (DOU "Front End" → frontend) [cat-dou-front-end-alias].
- `UNKNOWN` if there is no category and title/stack don't decide it [cat-missing].
- `MISMATCH` only if the category is explicitly something else (QA, Design, Java…) **and** no
  selected tech keyword appears anywhere [cat-qa-no-tech, cat-design, cat-java-vs-javascript];
  a selected keyword rescues it [cat-qa-with-selected-tech].
- An unrecognised category ("Other", "Інше") is `UNKNOWN`, not "something else"
  [cat-other-is-unknown]; a compound category ("JavaScript / Front-End") matches if any part
  maps to a selected category [cat-compound-alias].
- One of our categories that overlaps a selected one (JavaScript, TypeScript, Fullstack vs
  frontend, and the reverse) is `UNKNOWN` unless the stack confirms it [cat-js-overlaps-frontend,
  cat-fullstack-overlaps-frontend]; only backend vs frontend are disjoint and stay `MISMATCH`.

### 2. Technology keywords: `must_have {keywords, mode: any|all}` (hard), `nice_to_have` (soft)
- Searched in title, tags and description, matching **whole tokens** via a synonyms map:
  `Angular` = Angular 2+, Angular17, `NgRx` context [mh-angular-version-and-ngrx,
  mh-angular-2-plus]; `JavaScript` = JS [mh-js-synonym]. `AngularJS` is a separate technology
  [mh-angularjs-is-not-angular]. `Java` never matches `JavaScript` [mh-java-is-not-javascript].
- `any`: one hit is enough. `all`: every keyword must appear [mh-all-mode-*]. Tags count
  [mh-found-in-tags].
- `MISMATCH` only when `description_is_full` and nothing matches; snippet only → `UNKNOWN`
  [mh-angularjs-snippet-only].
- `nice_to_have` hits raise the score; misses return a soft `MISMATCH` that never drops
  [nh-hits-raise-score, nh-miss-is-soft].

### 3. Work format: `work_format {remote_ok, hybrid_ok, office_ok, my_locations, my_countries}`
Classify the vacancy as `remote | hybrid | office | unknown` (explicit field first, then text:
"remote", "віддалено", "hybrid", "office"…).

| Vacancy | Result |
|---|---|
| remote, no restriction | `MATCH` if remote_ok [wf-remote-plain, wf-remote-worldwide] |
| remote, restricted ("US only") | see *My countries*; with none selected `MATCH` [wfc-none-remote-restricted] |
| hybrid | `MISMATCH` if not hybrid_ok [wf-hybrid-not-accepted]; else, with my_locations empty, see *My countries* (`MATCH` if none selected); `MATCH` if location ∈ my_locations, `MISMATCH` if location ∉ my_locations [wf-hybrid-kyiv-ok, wf-hybrid-any-city, wf-hybrid-wrong-city] |
| office | same with office_ok [wf-office-lviv-vs-kyiv, wf-office-alias-kiev, wf-office-not-accepted, wf-office-abroad, wf-office-any-city] |
| hybrid / office, no location | format not allowed → `MISMATCH` [wf-office-not-allowed-no-location]; allowed and my_locations set → `UNKNOWN` [wf-office-no-location, wf-hybrid-no-location]; my_locations empty → `MATCH` [wf-office-any-city-no-location] |
| unknown (e.g. only "Kyiv") | `UNKNOWN`: no remote mention is **not** a drop [wf-city-only-remote-profile] |

Locations compare after normalization with aliases: Kyiv = Kiev = Київ, Lviv = Львів, …
[wf-office-alias-kiev]. DOU "Київ, віддалено" = remote available [wf-remote-parsed-from-text].
A country-only location ("Ukraine") for my Ukrainian city is `UNKNOWN` (city not stated); a
different known city or a foreign country stays `MISMATCH` [wf-office-country-only]. The same
holds for an oblast of my city ("Київська область") or the country's region ("Europe")
[wf-office-oblast-only, wf-office-region-only].

**My countries** (`my_countries`): the vacancy has to fit **one** of them; none selected = the
countries play no part.

| Vacancy, with Romania and Ukraine selected | Result |
|---|---|
| remote, no location or "Worldwide" | `MATCH` [wfc-remote-no-location, wfc-remote-worldwide] |
| remote, a restriction that includes one of them ("Ukraine only", "Europe", "EMEA") | `MATCH` [wfc-remote-ukraine-only, wfc-remote-europe, wfc-remote-emea] |
| remote, a restriction to other countries or regions | `MISMATCH` [wfc-remote-us-only, wfc-remote-netherlands, wfc-remote-latam] |
| remote, a location we can't place | `UNKNOWN`, not "no restriction" [wfc-remote-unplaced] |
| hybrid / office in one of them (country, city or oblast) | `MATCH` [wfc-hybrid-cluj, wfc-office-country, wfc-office-oblast] |
| hybrid / office in a known other country or city | `MISMATCH` [wfc-office-berlin, wfc-office-other-country] |
| hybrid / office, place missing, not recognised, or only a region ("Europe") | `UNKNOWN` [wfc-office-no-location, wfc-office-unplaced, wfc-office-region] |

- A restriction is a country or region in the location field, or in the text "located in X"
  (about the candidate) and "X only". In a description both may be about a benefit, a client or
  the product: they restrict only when the whole sentence is a phrase like "Remote (X only)",
  "Candidates from X only" or "You must be based in X" [wfc-only-remote, wfc-only-candidates,
  wfc-only-located-candidates], without a condition, an alternative or another opening
  [wfc-only-located-condition, wfc-only-one-track]; otherwise it is
  `UNKNOWN` [wfc-only-benefit, wfc-only-alone, wfc-only-located-customers,
  wfc-only-clients], also beside a clear restriction to another country if it names mine
  [wfc-only-also-welcome]. Lists count whole: "Ukraine, Poland only"
  [wfc-remote-list-only], and so does every other place in the same sentence or bracket, cities
  too: "in Poland (Warsaw) or Kyiv" [wfc-remote-list-02, wfc-remote-list-07], but not another
  sentence [wfc-remote-list-14]. A list that goes on with a place we can't read ("Germany or
  Narnia") is `UNKNOWN` [wfc-remote-list-12, wfc-remote-list-13], and so is
  a sentence too long to read whole [wfc-remote-endless-sentence] or a location cut at 300
  characters. A denied restriction
  ("not limited to US only") is none [wfc-remote-not-only, wfc-remote-not-located]. A known city next to "remote" is not a restriction [wfc-remote-city];
  beside another country it still counts as its own ("Київ, Варшава (Польща)")
  [wfc-remote-city-abroad-too].
- With `my_locations` set, the cities decide for hybrid/office and the countries only for remote
  [wfc-cities-decide, wfc-cities-dont-limit-remote].
- An unrecognised part next to a foreign city ("Berlin, Narnia", "Berlin, Dej") is `UNKNOWN`
  [wfc-office-berlin-or-unplaced, wfc-office-short-town]; a code of up to 3 capitals is not a
  place [wfc-office-code]. Only a plain town and country is explained by the country
  ("Utrecht, Netherlands", in that order) [wfc-office-unplaced-in-country,
  wfc-office-country-then-town]; with a known city beside it or with
  alternatives ("Drohobych / Poland") it stays `UNKNOWN` [wfc-office-town-after-country,
  wfc-office-town-or-country, wfc-remote-town-or-country].
- A name shared with a US place counts for both countries: "Dublin, CA", "Georgia"
  [wfc-us-dublin-ca, wfc-us-georgia].
- With cities but no countries selected nothing is hidden that wasn't before #30
  [wfc-none-global, wfc-none-england].
- A selected region ("Europe") stands for all its countries. A selected name we can't place never
  hides a vacancy.
- Known places: `_REGIONS` and `REGION_PARENTS` in `enrich.py`, `_CITY_ALIASES` and `_OBLASTS` in
  `engine.py`. "EU" is the same as "Europe". `US` is case-sensitive [wfc-remote-us-case-sensitive].
  Latin letters match with or without diacritics [wfc-office-diacritics, wfc-office-cedilla].
- Profiles saved with the old single `my_country` are read as a list of one.

### 4. Seniority: `seniority: [intern|junior|middle|senior|lead|principal]`
- Precedence: explicit field > title > "N+ years" [sen-title-beats-years].
- Ranges overlap: "Middle/Senior" matches senior [sen-range-overlaps]; "Strong Middle" /
  "Middle Strong" = middle [sen-strong-middle]; "Senior II" = senior.
- "N+ years" is a **lower bound**: map N → minimum level, then the vacancy fits that level and
  above. `MISMATCH` only if every selected level (with `senior` also covering `lead`, see
  below) is below it [sen-years-*]:

  | years | 0 | 1–2 | 3–4 | 5–7 | 8+ |
  |---|---|---|---|---|---|
  | minimum level | intern | junior | middle | senior | lead |

  So "5+ years" → senior [sen-5-years-is-senior]; "3+ years" still fits a senior.
- Selecting `senior` also accepts `lead` (not `principal`) [sen-senior-accepts-lead,
  sen-senior-rejects-principal, sen-lead-years-fit-senior].
- Nothing found → `UNKNOWN` [sen-unknown].

### 5. Salary: `salary {min, max?, currency=USD, period=month}` (hard when set)
- Convert to `profile.currency` with the configurable `rates` table (1 unit = N USD) and to
  monthly: hour × 160, year ÷ 12 [sal-uah-*, sal-eur-*, sal-hourly-*, sal-yearly-match].
  No period → monthly [sal-no-period-is-monthly].
- Parse from text if no explicit field ("4000–5000 USD gross") [sal-parsed-from-text]; record
  gross/net when stated.
- `UNKNOWN` if no salary [sal-missing], or no currency / a currency missing from `rates`
  [sal-no-currency-unknown, sal-currency-not-in-rates].
- `MISMATCH` only if the vacancy's maximum (or its single value) < my min [sal-below-min,
  sal-up-to-only-below]. A "from X" value with no max is open-ended upward: compare X
  [sal-from-only-equals-min]. Any overlap → `MATCH` [sal-overlaps-min].

### Exclude keywords: `exclude_keywords` (hard)
Whole-token match in title or description → `MISMATCH`; the reason names the keyword
[ex-in-description, ex-in-title].

### Company: `company_blacklist` (hard) / `company_whitelist` (soft)
Compare normalized names (legal suffixes LLC/LTD/Inc/ТОВ/ФОП dropped; entry tokens contained
in company tokens): blacklisted → `MISMATCH` [co-blacklisted, co-blacklist-ignores-legal-suffix];
whitelisted → `MATCH` + score boost [co-whitelisted-boost].

### Employment type: `employment_types: [full-time|part-time|contract|b2b|freelance]`
Explicit field or text ("PARTTIME", "ФОП" = b2b) [emp-fop-is-b2b, emp-parttime-in-title].
Unknown → `UNKNOWN` [emp-unknown]. "Freelance" and "freelancers"
count [emp-freelance-stated, emp-freelancers-on-b2b] unless negated: "not applicable for
freelancers", "not a freelance position" [emp-not-for-freelancers, emp-not-freelance,
emp-non-freelance]. When it isn't clear what the "not" belongs to (a comma in between, "not
only"), the whole type is unknown [emp-not-only-b2b-freelance-too,
emp-not-only-b2b-but-freelance, emp-not-for-a-list-with-freelancers].

### English: `english_level` (mine)
Required > mine → `MISMATCH` [en-required-higher]; required ≤ mine → `MATCH` [en-c1-meets-c1]. Parsed from text with CEFR mapping
(Intermediate = B1, Upper-Intermediate = B2, Advanced = C1) [en-parsed-from-text].
Djinni "English - None" = not required → `MATCH` [en-explicitly-not-required]. Unknown →
`UNKNOWN` [en-unknown].

### Age: `max_age_days`
Age from `published_at`, falling back to `first_seen_at` (passed to `evaluate`); older →
`MISMATCH` [age-*, age-fallback-first-seen-too-old]. Aware dates are converted to naive UTC.
A date up to a day ahead is clock skew (age 0); one more than a day ahead is unknown, so the
next date is tried [age-future-date-falls-back-to-first-seen]; with none left the age is
unknown: `MATCH`, and no freshness in the score [age-future-date-unknown].

### Relocation: `accept_relocation`
`False` + relocation **required** → `MISMATCH`. An offered relocation package is not a
requirement [rel-offered-not-required]. A negated requirement ("Relocation is not required",
"no relocation required", "isn't required") is not a requirement [rel-not-required,
rel-no-relocation-required, rel-isnt-required].

### Time zone: `timezone {tz, work_hours, min_overlap_hours}`
If the vacancy states hours or a time zone, compute the overlap with my hours; below the
minimum → `MISMATCH` [tz-pst-no-overlap, tz-cet-overlap]. A zone without hours ("PST") means
9–18 in that zone [tz-zone-only-assumes-office-hours]. A zone alone counts only as the
working time zone ("work in the PST time zone", "overlap with CET"), not "clients in EST"
[tz-clients-zone-not-a-requirement]. A negated cue ("No overlap with PST required") states no
requirement [tz-no-overlap-required].

### Agency: `agency_mode: show|penalize|hide`
Detect agency postings (company names like "… HR", "… Recruiting", "our client is…"; a product
named "Recruitee" is not an agency). `penalize`: soft
`MISMATCH` (score only); `hide`: hard [agency-*].

### Domain: `excluded_domains` (e.g. gambling, crypto, defense, adult)
From the source industry field or text, including Ukrainian terms (оборонн-, військов-) [dom-*].
`defense` uses the same cues as Miltech below [dom-defense-military-unit].
Negated hits ("No gambling", "we don't work with gambling") don't count [dom-negated-gambling,
dom-negated-dont]; cryptography (Web Crypto,
crypto-js) is not the crypto domain [dom-web-crypto-api].

### Miltech: `miltech_mode: show|hide` (default `hide`)
Military units and defence-tech companies are hidden unless the profile says `show` [mil-show].
It is the only filter on by default, so it also applies with no profile and to profiles saved
before it existed. `MISMATCH` needs positive evidence:
- the source industry (`miltech`, `defense`) [mil-djinni-industry];
- a military employer in the **company or title**: НГУ, ЗСУ, батальйон, "окрема … бригада",
  Міністерство оборони, військовослужбовець, "military service" [mil-national-guard-corps,
  mil-assault-brigade, mil-serviceman-in-title];
- in the **description**, only text about the employer or the job itself: "we are a defence tech
  startup", "розробляємо дрони для ЗСУ", "передбачає військову службу", "служба за контрактом"
  [mil-defence-tech-company, mil-drones-for-army, mil-service-in-description,
  mil-contract-service-in-description]. "Our client is a military tech company" counts too: an
  agency naming the employer [mil-agency-client].

A mention is not evidence: veterans welcome, donations and support, clients and partners,
experience that is a plus, "відстрочка від військової служби", "military-grade encryption", games,
"корпус 2" [mil-veterans-welcome, mil-donations, mil-title-supports, mil-clients-include,
mil-partner-company, mil-experience-plus, mil-reservation, mil-military-grade-encryption,
mil-game-tech-tree, mil-building-and-corporate]. Nothing found → `MATCH` [mil-none-detected], in
the trace only: it is not a chip on the card.

## Score (0–100), only for visible vacancies
Start at 50. +8 per must-have hit (max +24), +5 per nice-to-have hit (max +15), +10 salary above
my min, +5 seniority fit, +10 whitelisted company, +0..10 freshness (linear over `max_age_days`
or 14 days; none when the age is unknown, see Age), −10 for unknown salary
[score-unknown-salary-weighs-10], −2 for unknown English (a requirement rarely excludes)
[score-unknown-english-weighs-2], −5 per other `UNKNOWN`, −10 agency in `penalize` mode. Clamp
to 0–100.
Weights are tunable; tests only pin `min_score`/`max_score` where a case is about score.

## Display
- Cards: score, "match reasons" chips (MATCH reasons, except miltech), `unverified: <field>` badges (UNKNOWN).
- A **Filtered out** view (hidden by default) lists dropped vacancies with their MISMATCH
  reasons, for spotting bad rules.

## Related behaviour (not filters; specified in `backend/tests/test_pipeline.py` and `backend/tests/e2e/test_pipeline.py`)
Dedupe by normalized company + title across sources → one card with all links; repost (same
content, new id, original last seen within 30 days) keeps the original `first_seen_at`; "closed" after missing 2+ runs (complete lists only); source
health warns when a run finds 0 items or parse errors spike.

## Decisions (user, 2026-12-12; ADR 0005)
1. Exclusion filters (time zone, domain, relocation, agency, exclude keywords) return `MATCH`
   when nothing is detected, not `UNKNOWN`.
2. "N+ years" is a lower bound: a senior profile keeps "1+ years" vacancies.
3. `senior` also accepts lead roles; `principal` must be selected explicitly.
4. Djinni `datePosted` (no time zone) is treated as UTC. Replaced by 13.
5. Unknown salary weighs more than unknown English (−10 vs −2).

## Decisions (user, 2026-12-13; ADR 0005)
6. A time zone stated without hours ("PST") means working hours 9–18 in that zone.
7. Hybrid/office with no vacancy location → work_format `UNKNOWN`. Empty `my_locations` → any
   city is fine → `MATCH`. Both only when hybrid_ok/office_ok allows the format; a disallowed
   format is `MISMATCH` regardless of location.
8. Salary with numbers but no period → monthly. No currency, or a currency not in `rates` →
   salary `UNKNOWN`.

## Decisions (user, 2026-12-14; ADR 0005)
9. A repost links only to an original last seen within 30 days; an older one makes it a new job.

## Decisions (user, 2026-12-28; ADR 0005)
10. Miltech and military vacancies are hidden by default, for every profile and with none (#29).
11. A profile holds a list of countries, and a vacancy has to fit one of them (#30). This narrows
    decision 7: with countries selected and no cities, hybrid/office abroad is `MISMATCH` instead
    of "any city is fine". Without countries nothing changes.

## Decisions (user, 2026-12-29; ADR 0005)
12. "X only" and "located in X" in a description hide a job only in a phrase that is clearly about
    the candidate, for every country (#30): "Our clients are in the US only" is `UNKNOWN`.
13. Djinni `datePosted` is Kyiv time.
14. Only a source that lists every open job can close a vacancy or link a repost (#31).
