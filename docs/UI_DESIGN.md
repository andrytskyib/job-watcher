# UI design

The approved design for every page (issue #1). The UI tickets (#7, #8, #9, #10) build from it.

**Design:** https://claude.ai/artifact/SoGuz2AGGPKTqhqvvLfT8K (Claude Design canvas). Every desktop
artboard has *Theme* (light/dark) and *State* (ready/loading/empty/error) tweaks; mobile frames
and a states/tokens sheet sit in the bottom row.

Built with Angular Material (M3). Single user, no login.

## Decisions (user, 2026-12-13)

1. **Filters are edited on the Vacancies page.** The filter panel edits a working copy of the
   active `FilterProfile`; the working copy lives in URL query params, results update at once,
   and "Save to profile" writes it back. The Profiles page only lists, activates, duplicates and
   deletes profiles and sets the Telegram toggle.
2. **UI words for filter kinds.** `hard` is shown as **"can hide"**, `soft` as **"score only"**
   (section badges, field hints, the decision-trace *Effect* column). `docs/FILTERS.md` keeps
   hard/soft.
3. **Pipeline columns** are `saved → applied → interview → rejected`. `new` and `hidden` are not
   columns; saving a vacancy puts it on the board.
4. Accepted additions: Matches / Filtered out counts on the tabs, a *Best match (score)* sort,
   dashboard tiles that link to the filtered list. Not accepted: a Telegram "Send test message"
   button.
5. **The detail page explains the working copy you are looking at.** The title and *Why?* links
   carry the list's query params to `/vacancies/:id`, and the trace is evaluated against them, so
   it always agrees with the card. When they differ from the saved base profile, the trace header
   says "unsaved changes".

## Routes

| Route | Screen | Default |
|---|---|---|
| `/` | redirect to `/vacancies` | |
| `/dashboard` | Dashboard | |
| `/vacancies` | Vacancies list, tab *Matches* | yes |
| `/vacancies?tab=filtered` | Filtered out view | |
| `/vacancies/:id` | Vacancy detail / explain | |
| `/pipeline` | Pipeline board | |
| `/profiles` | Filter profiles | |
| `/sources` | Sources | |
| `**` | redirect to `/vacancies` | |

The current drawer on `/vacancies` becomes the `/vacancies/:id` page. It takes the same query
params as the list (decision 5); *Back* returns to the list with them. Opened without params
(e.g. a bookmark), it follows the bare-`/vacancies` rule and explains the active profile.

## URL query params (`/vacancies`)

**The URL holds the whole working copy.** Every profile field the panel shows is in the URL;
an absent or empty param means that filter is not configured (SKIPPED), never "inherit from the
profile". Lists repeat the key (`must=a&must=b`), as the API takes them.

- `profile=<id>` only names the base profile (the target of *Save to profile*); it does not
  load fields by itself.
- A URL with any profile param (`profile` included) or any retired param is a complete working
  copy; old links are mapped without merging the active profile (the rewrite adds the active
  profile's id as `profile`, the Save target, so the copy stays complete even when empty). Only a URL with none of them
  loads the active profile.
- Opening `/vacancies` with no profile params writes the **active profile** into the URL:
  `profile=<id>` plus every configured field (`replaceUrl`). No active profile → an empty working
  copy (nothing hidden).
- *Reset filters* does the same for the base profile: `profile=<id>` plus all its fields; it
  also clears the view params `q`, `sources`, `status`, `show_duplicates` (as today).
- *Clear all filters* removes every profile field and the same view params, and keeps
  `profile=<id>` (with none, it writes the active profile's id: a URL with no profile param
  would load the active profile's fields again).
- An unknown `profile` id is replaced by the active profile's id (snackbar); the URL's other
  fields stay as the working copy. If the URL has no other profile or retired params, the active
  profile's fields are loaded as on a bare `/vacancies`. With no active profile, `profile` is
  removed (snackbar) and the other params stay as the working copy. The Profiles page *Edit*
  link writes `profile=<id>` plus all that profile's fields.
- Whenever the URL has no `profile` (bare `/vacancies` with no active profile, or the case
  above): *Save to profile* opens the new-profile dialog and *Reset filters* acts like *Clear all
  filters*.
- *Save to profile* writes the working copy back to `profile` (or creates a new profile).
- `work_format` is configured if any of `remote_ok`, `hybrid_ok`, `office_ok`, `locations`,
  `country` is present; a missing `*_ok` flag then takes the model default (`1`). The panel
  always writes all three flags.
- `timezone` is configured if `tz` is present; `work_from`, `work_to`, `overlap` default to 9, 18
  and 4.
- Salary is configured only when `salary_min` is set (`SalaryPrefs.min` is required);
  `salary_max`, `currency` and `period` are ignored without it. The field label shows the chosen
  currency ("Profile min salary (USD)").

Profile params (four reuse today's names and change meaning, see *Retired and changed params*):

| Param | `FilterProfile` field | Values |
|---|---|---|
| `profile` | base profile id | int |
| `categories` | `categories` | `javascript,typescript,frontend,backend,fullstack` |
| `must`, `must_mode` | `must_have.keywords`, `.mode` | text list; `any` \| `all` |
| `nice` | `nice_to_have` | text list |
| `exclude_kw` | `exclude_keywords` (title + description) | text list |
| `remote_ok`, `hybrid_ok`, `office_ok` | `work_format.*_ok` | `1` \| `0` |
| `locations`, `country` | `work_format.my_locations`, `.my_country` | text |
| `seniority` | `seniority` | `intern…principal` |
| `employment_type` | `employment_types` | `full-time,part-time,contract,b2b,freelance` |
| `salary_min`, `salary_max`, `currency`, `period` | `salary.*` | int; `USD`…; `hour` \| `month` \| `year` |
| `english` | `english_level` | `A1`…`C2` |
| `tz`, `work_from`, `work_to`, `overlap` | `timezone.*` | IANA tz; hours; hours |
| `blacklist` | `company_blacklist` | text list |
| `whitelist` | `company_whitelist` | text list |
| `domains` | `excluded_domains` | text list |
| `agency` | `agency_mode` | `show` \| `penalize` \| `hide` |
| `relocation` | `accept_relocation` | `hide` → `False`; absent → not set (the panel shows one checkbox, "Hide vacancies that require relocation") |
| `days` | `max_age_days` | int |

View params (not part of a profile): `q` (search), `page`, `page_size`, `sources`, `status`,
`show_duplicates` are kept as they are. `tab` (`matches` default \| `filtered`) is new. `sort`
gains `-score` and it becomes the default on the Matches tab (was `-date`), so links without
`sort` change order. Ties break by `-date`, then `-id`, so the order is stable. Hidden vacancies
have no score, so `tab=filtered` defaults to `-date` and does not offer `-score`:
`tab=filtered&sort=-score` is rewritten to `-date` (`replaceUrl`) and the backend treats it as
`-date`. The backend side is in ADR 0007.

- `tab=filtered` lists only vacancies hidden by the filter engine (a hard MISMATCH). It ignores the
  default "all but hidden" status exclusion but applies an explicit `status` param. Vacancies the
  user hid are reached through `status=hidden` on either tab. Tab counts use the same view params
  (`q`, `sources`, `status`, `show_duplicates`) and `days`: `days` narrows in SQL before the
  engine, so vacancies older than `days` are in neither tab nor count (ADR 0007 #2).

**Retired and changed params.** The old view filters are replaced by profile fields. An old link
is rewritten once (`replaceUrl`) to the new names and from then on follows `docs/FILTERS.md`
(whole-token matching with synonyms, company normalisation, work format rules, *missing data
never hides*), not today's SQL filters. So an old link can show more vacancies (unknown data
stays) or fewer (`exclude` now also matches the description, `blacklist` matches normalised
company tokens) than before.

| Old | New |
|---|---|
| `include` | `must` + `must_mode=any` |
| `exclude` (title only today) | `exclude_kw` (title + description) |
| `exclude_companies` | `blacklist` |
| `location` | `locations` |
| `remote=true` | `remote_ok=1&hybrid_ok=0&office_ok=0` |
| `remote=false` | dropped (no work format filter): with no `locations`, the hybrid/office rule would hide everything that is not remote |
| `seniority`, `employment_type`, `salary_min`, `days` | same names, now profile fields with FILTERS.md semantics |

Moving `saved_filters` into `filter_profiles` is **not lossless**: `q`, `sources`, `status` and
`show_duplicates` have no `FilterProfile` field. What happens to them (dropped, kept as the
profile's default view params, or another column) is a data decision for #16, to be approved by
the user before the migration.

The backend evaluates the working copy on the fly: `docs/decisions/0007-evaluate-list-on-the-fly.md`.

## App shell (8)

- A plain `nav.nav` beside the `router-outlet` (240 px column ≥ 721 px; below that a top row of
  icon+label links, the brand text and the footer hidden), as in the canvas.
- Items: Dashboard, Vacancies (new count), Pipeline (count), Filter profiles, Sources. Active item
  has `aria-current="page"`.
- Footer: "Next run in N min" and the button **Theme: system / light / dark**, which cycles in that
  order. `light` | `dark` are stored in `localStorage.theme`; *system* removes the key and follows
  the OS. On mobile the footer is hidden, as in the canvas, except the theme button, which stays
  as an icon (its `aria-label` names the theme).
- Not built yet (no API): the nav counts and "Next run in N min" (#18).

## Screens and states

Every screen has **loading** (`mat-progress-bar` + skeleton blocks), **empty** (icon, one
sentence, one action) and **error** (`role="alert"`, what failed, *Retry*) states, in both themes.

### 1. Vacancies (`/vacancies`)
- Header: title, active profile chip, *Switch* → `/profiles`.
- Search field, sort select, tabs **Matches** / **Filtered out**, each with a count badge
  (`role="tab"` links, `aria-selected`), driven by `tab`. Pager below the list: "a–b of N" with
  Previous / Next page (page size fixed at 20).
- Filter panel (left; on mobile a collapsed expander with the text "Filters" and a separate
  "N active" badge). Header buttons: *Reset filters*, *Save to profile*; then the
  explanation of "can hide" / "score only", ending in a *Clear all filters* link; then `<details>`
  sections (the last three start closed unless they hold a value): Role & keywords · Work format & location · Seniority & employment · Salary · English &
  time zone · Companies & domains · Freshness & view. Each **section** carries a "can hide" badge
  with a tooltip; soft fields say "(score only)" in their label (nice to have, company whitelist).
  Lists of fixed values (categories, seniority, employment, sources, status) are checkbox chips. The panel root keeps `data-testid="filters"`. Labels match the e2e specs ("Remote OK",
  "My locations", "Must have", "Profile min salary (USD)", "Exclude keywords (profile)", "Company blacklist", …).
- Card (`.card`, `data-testid="vacancy-card"`): score badge (0–100, text + colour
  band ≥ 80 / 60–79 / < 60), title link → detail, `new` chip, company, location, work format,
  salary (when not USD, the converted value follows as "(≈ $3,200 USD)"), age; chips: MATCH reasons, `unverified:
  <field>` (UNKNOWN); actions Save / Mark applied / Hide (`aria-pressed`), *Why?* → detail;
  status chip; one source link per source (dedupe → several).
- Empty: "No vacancies match these filters.", *Reset filters*, *Open Filtered out*.

### 2. Filtered out (`/vacancies?tab=filtered`)
- Same card, score replaced by "— HIDDEN", the hard MISMATCH reasons that hid it as red chips
  first (soft mismatches appear only in the detail trace, Effect "score only")
  (the engine's reason text, e.g. `excluded keyword 'gambling' in title`), no status actions, *Why?* link.

### 3. Vacancy detail / explain (`/vacancies/:id`)
- Root `data-testid="vacancy-detail"` (e2e `drawer` locator renamed); title is an `h2`; keeps the
  `vacancy-description` testid, the "Notes" label and the "Save notes" button.
- Back link, score, title, meta line, status select, and an **Open original on <source>** button
  (kept on request: one prominent way to the posting; only for http(s) links).
- **Why it is shown / hidden**: verdict chip (visible / hidden by …), base profile name plus
  "unsaved changes" when the working copy in the URL differs from it, evaluation time, table of the decision trace: Filter · Verdict (MATCH / UNKNOWN / MISMATCH chip) · Effect
  (can hide / score only) · Reason. Unconfigured filters are not listed.
- Description as plain text (never HTML), tags.
- Side: actions (Save, Mark applied, Hide), *Posted on* (all source links), notes + *Save notes*.
- A status or notes change PATCHes the vacancy; the reply is the bare row, so the list and the
  page merge only `status`/`notes` and keep the evaluated fields (score, reasons) they have.
- Empty = "Vacancy not found".

### 4. Filter profiles (`/profiles`)
- *New profile*; *From CV (later)* disabled.
- One card per profile: radio "active" (`radiogroup`), name, rule summary chips, stats (matches,
  filtered out, new in 24h), Telegram `mat-slide-toggle` ("one message per run"), Edit (→
  `/vacancies` with the profile loaded), Duplicate, Delete (confirm dialog).
- Notice when the Telegram bot is not configured (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` in
  `backend/.env`).
- Empty: "No saved profiles", *Set filters* → `/vacancies`.

### 5. Pipeline (`/pipeline`)
- Four columns (`cdkDropListGroup`). Each column is a `<section aria-labelledby>` named by its
  status (`role="region"`, as `e2e/pages/pipeline-page.ts` finds it) holding a `cdkDropList`
  `<ul>`; cards are `<li cdkDrag tabindex="0">`. Column headers show counts; an empty column
  shows "Drop a card here".
- Keyboard: Space picks up, ←/→ moves, Space drops, Esc cancels (instructions linked by
  `aria-describedby`). Each card also has ← / → icon buttons ("Move to applied"). Every move is
  announced in a `role="status"` live region.
- Mobile: columns scroll horizontally with snap, ~85 % width each.

### 6. Sources (`/sources`)
- *Run all enabled* button (accessible name contains "Run all").
- A plain `.t` table (as on vacancy detail), one row per source: Source (name, scraper) · Last
  run (status chip success / error / running / never run, time + duration, error text in the
  error colour) · Found / new · Enabled (native `.sw` checkbox with `role="switch"`, as on
  profiles; locked when `sources.yaml` disables the source) · *Run now* (disabled while a run is
  going or the source is disabled). The e2e page object finds rows by `role="row"`, so this must
  stay a table; on mobile it scrolls horizontally.
- The toggle only switches a source off or back on: a source runs when `sources.yaml` **and** the
  toggle say enabled (`PATCH /api/sources/{name}`).
- Health: "failed N runs in a row", "0 items found" warnings.
- Built differently from the artboard: a disabled row is tinted (`--sc-low`), not faded to
  opacity .7, which fails 4.5:1 text contrast; the Source cell shows the scraper, as the API has
  no per-source description; the intro line names no interval (the API doesn't expose it).

### 7. Dashboard (`/dashboard`)
- Stat tiles (links): New in 24h, Matches for the active profile, In pipeline, Source health.
  Tiles link to the filtered list (decision 4):
  - New in 24h → `profile=<active id>` plus all its fields plus `days=1`, `sort=-date` (the
    working copy with the age limit overridden).
  - Matches → `/vacancies`; status counters → `/vacancies?status=<status>`. These carry no
    profile param, so they open the active profile's Matches view plus the status.
  - In pipeline → `/pipeline`; Source health → `/sources`.
  Counts are global except *Matches*, so a linked list can be shorter than its tile's count.
  With no active profile, *Matches* counts every vacancy except status `hidden` (the same as the
  Matches tab with an empty working copy). The By source bars are not links.
- By source (bar per source), by status (six counters), recent runs table. Each stat is a
  `role="group"` named by its label (`dou`, `saved`, `New in 24h`, …), as
  `e2e/pages/dashboard-page.ts` finds them; links sit inside the group.
- Empty: "Nothing collected yet", *Go to sources*.

## Security requirements

What the UI needs from the implementation. The exact middleware, settings and tests are designed
and reviewed in the ticket that builds them (#14, #15, #16, #8), not here.

- Vacancy text (title, description, company) is rendered as text only: never `[innerHTML]` or
  `bypassSecurityTrust*`.
- Source links come only from stored, backend-validated `http(s)` URLs without userinfo whose
  host is the source's host or a subdomain of it (LinkedIn email alerts: `linkedin.com`). Hosts
  are compared in lower case; a subdomain means the hostname ends with `.` + host, never a plain
  suffix match. `[href]` is bound only to those API fields, never to URLs built from params or
  the description. Links open with `target="_blank" rel="noopener noreferrer"`.
- Source error text shown on the Sources page is a short, length-capped summary without secrets
  (no setting marked secret), credentials or full URLs; tracebacks stay in the server log.
- Query params are untrusted input: validated (enums, bounded numbers, valid time zone, capped
  lists); user keywords are literal text, never regex; search uses bound, escaped parameters.
- State changes use POST / PATCH / DELETE only. A mutation is rejected unless its `Origin` is
  present and on an explicit allow-list (never `*`; missing or `null` is rejected) and any body is
  `application/json`; CORS alone is not enough.
- The `/__test__/*` routes exist only with `APP_ENV=e2e`; any exemption from the Origin check
  applies to them only there.
- The API listens on loopback only and rejects requests whose `Host` is not on an explicit list
  of exact names (`localhost`, `127.0.0.1`, optionally `[::1]`, any port).
- The backend test client and the e2e helpers are set up to pass these checks; the ticket that adds
  them updates both.

## E2E impact (for #7)

Currently passing specs that the design changes; #7 rewrites them together with the feature:

- `filters.spec.ts` "opening a filtered URL restores the view": use the new params and the
  Remote OK / Hybrid OK / Office OK checkboxes; Kashtan Labs (unknown format) stays visible with
  `unverified: work format`. `e2e/pages/filter-panel.ts` drops `remoteOnly`, renames `include` →
  "Must have", `exclude` → "Exclude keywords (profile)", `excludeCompanies` → "Company blacklist",
  `location` → "My locations", `minSalary` → "Profile min salary (USD)".
- `saved-filters.spec.ts` becomes the profiles flow (*Reset filters* still clears `q`): *Save to profile*
  (dialog with "Profile name"), switch on `/profiles` (radio "Make <name> active"), *Delete
  <name>* with a confirm dialog, survives a reload. The old "Name for current filters" / "Apply saved filter" controls go.
- `smoke.spec.ts`, `vacancy-actions.spec.ts`, `a11y.spec.ts`: the drawer becomes the
  `/vacancies/:id` page (`vacancy-detail`).
- `e2e/pages/filter-panel.ts`: the search field moves to the page header, so `search` is looked
  up on the page, not inside `filters`. `open()` keys off an element inside the panel (the
  "Reset filters" button, or the expander's `aria-expanded`), because the header search is always
  visible. The mobile expander keeps a text node exactly "Filters" (the count is a separate
  badge); the reset button is named "Reset filters".
- Kept as they are: testids `vacancy-total`, `vacancy-card`, `vacancy-title`, `source-link`,
  `status-badge`, `filters`, and the empty text "No vacancies match these filters.".
- `visual.spec.ts` baselines are regenerated in #7.
- Source-link validation (Security requirements): the ticket that adds it moves the e2e and dev
  seed URLs (`backend/app/e2e.py`, `backend/app/seed.py`, now `example.com`) onto each source's
  configured host and updates the href assertions in `vacancy-actions.spec.ts`.

## Component map

The canvas's own classes are ported to `styles.scss` (`.card`, `.chip`, `.btn*`, `.field`, `.chk`,
`.tabs`, `.t`, `.state`, `.bar`, `.skel`, …) over native elements, so the app matches it 1:1.
Material is kept where it adds behaviour:

| Material / CDK | Used for |
|---|---|
| `mat-icon` (Material Symbols Outlined) | every icon |
| `mat-tooltip` | icon buttons |
| `mat-dialog` | new profile name, delete profile confirm |
| `mat-snack-bar` | "Saved", errors on actions |
| CDK `BreakpointObserver` | filter panel open by default on wide screens |
| CDK `DragDrop` | pipeline (later) |

## Design tokens

Material 3 theme from `mat.theme()` with `primary: mat.$azure-palette`, `tertiary:
mat.$blue-palette`, typography Roboto, density 0 (as in `frontend/src/styles.scss`). Follows the
system by default; `localStorage.theme` overrides (dark via `color-scheme: dark` on `body`). Use the
`--mat-sys-*` variables; the custom roles below are added as CSS variables in `styles.scss`.

| Role | Light | Dark | Use |
|---|---|---|---|
| primary / on-primary | `#005cbb` / `#fff` | `#abc7ff` / `#002f65` | filled buttons, active tab, focus ring |
| primary-container | `#d7e3ff` / `#001b3f` | `#00458f` / `#d7e3ff` | score ≥ 80 |
| secondary-container | `#dae2f9` / `#131c2b` | `#3e4759` / `#dae2f9` | MATCH chips, active nav, score 60–79 |
| surface / container-low / container-high | `#f9f9ff` / `#f3f3fa` / `#e7e8ee` | `#111318` / `#191c20` / `#282a2f` | page, nav, skeletons |
| on-surface / on-surface-variant | `#191c20` / `#44474e` | `#e2e2e9` / `#c4c6d0` | text, secondary text |
| outline / outline-variant | `#74777f` / `#c4c6d0` | `#8e9099` / `#44474e` | field borders, card borders |
| error-container (custom: mismatch) | `#ffdad6` / `#410002` | `#93000a` / `#ffdad6` | MISMATCH chips, error state |
| **warn-container** (custom: unverified) | `#ffe08a` / `#3d2f00` | `#574500` / `#ffe08a` | `unverified:` badges, health warnings |
| **ok-container** (custom: success) | `#c8efc9` / `#0b3d13` | `#1f4d26` / `#b7f0bb` | run success, `new`, `active` |

All text pairs above are ≥ 4.5:1. Chips also differ by icon (check / help / block), not colour
alone.

- **Type** (Roboto): headline 28/36 (22/28 on mobile), title 18/24 medium, title-small 16/24
  medium, body 14/20, label 12/16 medium.
- **Spacing**: 4 px grid; page padding 24×28 (14 on mobile); card padding 16; gaps 8/12/16/24.
- **Shape**: cards 12 px, chips 8 px, buttons and nav items fully rounded, fields 4 px.
- **Elevation**: level 0 outlined cards by default; level 1 for stat tiles and the active
  profile.
- **Focus**: 3 px primary outline, 2 px offset, on every interactive element.
- **Breakpoint**: 720 px (nav becomes a top bar, filter panel collapses, layouts stack).

## Accessibility

WCAG AA contrast in both themes; visible focus; everything reachable by keyboard (pipeline has a
keyboard path and button alternative); icon-only buttons have `aria-label`; toggles expose
`aria-pressed` / `role="switch"`; live regions for pipeline moves and source runs; the axe checks
in `e2e/specs/a11y.spec.ts` must pass in light and dark.
