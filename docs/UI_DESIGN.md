# UI design

The approved design for every page (issue #1). The UI tickets (#7, #8, #9, #10) build from it.

**Design:** https://claude.ai/artifact/SoGuz2AGGPKTqhqvvLfT8K (Claude Design canvas). Every desktop
artboard has *Theme* (light/dark) and *State* (ready/loading/empty/error) tweaks; mobile frames
and a states/tokens sheet sit in the bottom row.

Built with Angular Material (M3). The sections up to *Accessibility* were designed for a single user;
sign-in, roles and per-user settings are in *Multi-user* at the end (issue #19).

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
| `locations`, `country` | `work_format.my_locations`, `.my_countries` | text list (`country=Romania&country=Ukraine`; an old single `country` link still works) |
| `seniority` | `seniority` | `intern…principal` |
| `employment_type` | `employment_types` | `full-time,part-time,contract,b2b,freelance` |
| `salary_min`, `salary_max`, `currency`, `period` | `salary.*` | int; `USD`…; `hour` \| `month` \| `year` |
| `english` | `english_level` | `A1`…`C2` |
| `tz`, `work_from`, `work_to`, `overlap` | `timezone.*` | IANA tz; hours; hours |
| `blacklist` | `company_blacklist` | text list |
| `whitelist` | `company_whitelist` | text list |
| `domains` | `excluded_domains` | text list |
| `agency` | `agency_mode` | `show` \| `penalize` \| `hide` |
| `miltech` | `miltech_mode` | `show` \| `hide`; absent → `hide` (one checkbox, "Show miltech and military vacancies") |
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
- Not built yet (no API): the nav counts.

## Screens and states

Every screen has **loading** (`mat-progress-bar` + skeleton blocks), **empty** (icon, one
sentence, one action) and **error** (`role="alert"`, what failed, *Retry*) states, in both themes.

### 1. Vacancies (`/vacancies`)
- Header: title, active profile chip, *Switch* → `/profiles`.
- Search field, sort select, tabs **Matches** / **Filtered out**, each with a count badge
  (`role="tab"` links, `aria-selected`), driven by `tab`. Pager below the list: "a–b of N" with
  Previous / Next page (page size fixed at 20), which start at the top. A page past the end goes to
  the last one.
- Filter panel (left; on mobile a collapsed expander with the text "Filters" and a separate
  "N active" badge). Header buttons: *Reset filters*, *Save to profile*; then the
  explanation of "can hide" / "score only", ending in a *Clear all filters* link; then `<details>`
  sections (the last three start closed unless they hold a value): Role & keywords · Work format & location · Seniority & employment · Salary · English &
  time zone · Companies & domains · Freshness & view. Each **section** carries a "can hide" badge
  with a tooltip; soft fields say "(score only)" in their label (nice to have, company whitelist).
  Lists of fixed values (categories, seniority, employment, sources, status) are checkbox chips. The panel root keeps `data-testid="filters"`. Labels match the e2e specs ("Remote OK",
  "My locations", "My countries", "Must have", "Profile min salary (USD)", "Exclude keywords (profile)", "Company blacklist", …).
- "My countries" is a chip list like "My locations". It suggests European countries (a native
  `<datalist>`) and accepts any other text. Its help text says that a job has to fit one of them.
- Card (`.card`, `data-testid="vacancy-card"`): score badge (0–100, text + colour
  band ≥ 80 / 60–79 / < 60), title link → detail, `new` chip, company, location, work format,
  salary (when not USD, the converted value follows as "(≈ $3,200 USD)"), age; chips: MATCH reasons, `unverified:
  <field>` (UNKNOWN); actions Save / Mark applied / Hide (`aria-pressed`; a second click
  undoes it, back to `new`), *Why?* → detail;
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
- Leaving or signing out with an unsaved note asks first ("Leave without saving your note?").
- Empty = "Vacancy not found".

### 4. Filter profiles (`/profiles`)
- *New profile*; *From CV (later)* disabled.
- One card per profile: radio "active" (`radiogroup`), name, rule summary chips, stats (matches,
  filtered out, new in 24h: counted by the list endpoint, as on the dashboard), Telegram
  `mat-slide-toggle` ("one message per run"), Edit (→ `/vacancies` with the profile loaded), Duplicate, Delete (confirm dialog).
- Notice when the Telegram bot is not configured (`TELEGRAM_BOT_TOKEN` in
  `backend/.env`).
- *Ready-made profiles*, below the list and in the empty state: Ukraine (Ukraine; remote, hybrid,
  office), Europe (Romania, Ukraine; remote, hybrid, office), Worldwide (Romania, Ukraine; remote
  only). *Add* creates an ordinary profile: not active, Telegram off, and "Europe 2" if the name
  is taken. Nothing is added by itself.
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

## Multi-user (#19)

Approved by the user on 2026-12-21. The UI parts of #23, #25, #26 and #27 build from it. Architecture,
data model and auth rules: `docs/decisions/0010-multi-user.md`. The canvas also fixes the copy,
icons and layout; where it and this text differ, this text wins.

**Design:** the same canvas, rows *Multi-user (#19)* and *Multi-user · mobile* (artboards `Mu*`).
Each desktop artboard has *Theme* and *State* tweaks, plus *role* / *dialog* / *telegram* where the
screen differs. Two notes beside *Sign in* describe the sign-in redirect and the expired session.

Basis (user, 2026-12-21): email + password, server session in an httpOnly cookie; invite only;
roles `admin` and `user`; sources and vacancies shared, admin-managed; statuses, notes, pipeline,
filter profiles and Telegram chat per user. No sign-up page, no "forgot password" email (no SMTP).

### Decisions (user, 2026-12-21)

1. **One message for every dead link.** Expired, used, revoked and unknown invite or reset tokens
   all show "This link doesn't work" (the API gives them the same answer, #25), so a token can't
   be probed.
2. **Telegram lives on `/account`**: the user pastes their chat id. No automatic linking through
   the bot (that needs the backend to receive Telegram updates: an architecture change).
3. **The notify switch keeps working without a chat.** The choice is saved; the profile says
   "on, but no chat set" and links to *Account*.
4. **Role changes apply at once** (snackbar "Saved"); deactivate and reset password confirm first.
5. **Reset password reuses `/invite/:token`** with the heading "Set a new password".

### Routes

| Route | Screen | Who |
|---|---|---|
| `/login` | Sign in | signed out (signed in → redirect to a valid `next`, else `/vacancies`) |
| `/invite/:token` | Accept invite / set a new password | anyone |
| `/account` | Account: email, change password, Telegram | signed in |
| `/admin/users` | Users | admin (a user → redirect to `/vacancies`) |

Every other route needs a session (`authGuard`). Query params of `/login`:

- `next`: where to go after sign-in, the original path + query (URL-encoded). Checked after
  decoding: it must start with `/` followed by neither `/` nor `\`, and contain no backslash,
  whitespace or control character (browsers drop tab/CR/LF, so `/\t/evil.com` would become
  `//evil.com`). A `next` that fails, is missing, or starts with `/login` or `/invite/` →
  `/vacancies`. Navigate only with `Router.navigateByUrl`, never `window.location` or an `href`.
- `reason=expired`: shows the *session expired* note. Unknown values are ignored.

### App shell changes

- Nav items for everyone: Dashboard, Vacancies, Pipeline, Filter profiles, Sources. Admins also
  get an **Admin** label and **Users** (`group` icon); a user never sees them (hidden, not
  disabled). The "N pending" invite count on *Users* waits for an API, like the other nav counts.
- **Account button** at the bottom of the nav footer, under *Theme*: avatar initial, email
  (ellipsis), role; `aria-haspopup="menu"`, `aria-expanded`, `aria-label="Account: <email>, <role>"`.
  It opens a `mat-menu` (above the button; below on mobile) with a header (email, "Signed in as
  <role>"), **Account** → `/account` and **Sign out**. On `/account` the button has the active
  style. Mobile: the avatar only, at the end of the top bar; the *Admin* label is hidden.
- **Sign out** → `POST /api/auth/logout`, clear the auth store, go to `/login` (no notice).

### Screens and states

Same rules as above: loading, empty and error states, light and dark, desktop and mobile.

#### MU-1 · Sign in (`/login`)
- No nav. Centered: brand, a 400 px card (`h1` "Sign in"), *Theme* button below.
- Fields: Email (`type=email`, `autocomplete=username`), Password (`autocomplete=current-password`)
  with a show/hide icon button (`aria-pressed`), **Sign in** (full width; "Signing in…" with a
  spinner and disabled while submitting). Footnote: "Job Watcher is invite only. No account, or
  forgot your password? Ask your admin for a link."
- Messages, a banner above the form (`role="alert"`, linked by `aria-describedby`):
  - wrong credentials: "Email or password is incorrect." (never "no such user"; fields get
    `aria-invalid`);
  - rate limited (429): "Too many sign-in attempts. Try again in N minutes." (warn colours).
    N = ceil(`Retry-After` seconds / 60), at least 1; without the header "Try again later."
    The same rule applies to every 429 banner below;
  - deactivated: "This account is deactivated. Ask your admin to reactivate it." Shown only after
    a correct password, so it reveals nothing about which emails exist;
  - network / 5xx: "Could not reach the server. Check your connection and try again."
- Session expired (`reason=expired`): a `role="status"` note "Your session expired. Sign in to go
  back to <page name>." The page name is the route's own title (Pipeline, Vacancies, …) looked
  up from the validated `next` path, else "your page"; the raw param is never shown.
- Loading: progress bar + skeleton card while `GET /api/auth/me` runs at startup.
- After success: navigate to `next` (rules above), else `/vacancies`.

#### MU-2 · Accept invite / reset (`/invite/:token`)
- Same layout as sign-in. The page reads the token from the route and looks it up with
  `POST /api/invites/lookup {token}` first (loading: progress bar + skeleton); submitting is
  `POST /api/invites/accept {token, password}`.
- Invite: `h1` "Set up your account", "You were invited to Job Watcher as a <role>." Reset: `h1`
  "Set a new password", "Your admin issued this reset link…".
- Email (read-only, `readonly` not `disabled`), New password, Confirm password
  (`autocomplete=new-password`). Rules list (`aria-describedby` of the new password) updates as
  you type: "12 to 128 characters (N now)", "Both fields match", "A long phrase is fine; no symbol
  or digit rules." On submit with a mismatch: "Passwords don't match." under Confirm
  (`role="alert"`).
- Button: "Create account and sign in" / "Set password and sign in". Success signs in and goes to
  `/vacancies`.
- Dead link (decision 1): icon `link_off`, `h1` "This link doesn't work", "It may have expired,
  been used already, or been replaced by a newer link. Ask your admin for a new one.", *Go to
  sign in*.
- Rate limited (429, on load or submit): warn banner "Too many attempts. Try again in N minutes."
  (from `Retry-After`), as on sign-in; not the dead-link page.
- Error: banner "Could not set your password…", the form keeps its values.
- The token stays in the route so a reload works; see *Security requirements* for how it is kept
  out of logs and `Referer`.

#### MU-3 · App shell
See *App shell changes*. Component artboard `MuNav` (tweaks: role, menu open, active item).

#### MU-4 · Users (`/admin/users`, admin)
- Header: "Users", **Invite user**. Intro: invite only, links shown once, no email sent; what is
  shared and what is per person.
- `.t` table (scrolls on mobile), one row per account or pending invite: **User** (email, a "you"
  chip on your row) · **Role** (native `select` admin / user, `aria-label="Role for <email>"`;
  plain text for a pending invite) · **Status** (chip: `active` ok colours, `deactivated` neutral
  with the row tinted `--sc-low`, `invite pending` warn colours + "link expires <date>",
  `invite expired` neutral + "expired <date>", same actions as pending) · **Last
  sign-in** ("—" if never) · **Actions** (text buttons, `aria-label` "<action> for <email>"):
  - active user: *Reset password*, *Deactivate*;
  - deactivated: *Reactivate*;
  - pending or expired invite: *New link* (revokes the old link, shows the new one), *Revoke*;
  - your own row: *Deactivate* only (change your password on `/account`).
- Guard rail: when you are the last active admin, your role select and *Deactivate* are disabled,
  and the status cell says "Only active admin: can't demote or deactivate" (`aria-describedby`).
  The API enforces it too (#25).
- Dialogs (`mat-dialog`, 28 px radius, `--sc-high`):
  - **Invite user**: Email, Role (radios with one-line descriptions: User / Admin), *Cancel*,
    *Create invite link*. Errors under Email: "<email> already has an active account." /
    "<email> has a deactivated account. Reactivate it instead." (the API rejects both).
  - **Invite / reset link**: "Invite link for <email>" or "Reset link for <email>", read-only
    monospace field with the link, **Copy link** (→ "Copied", `role="status"` "Link copied to the
    clipboard."), a warn note "Expires <date, time> (in 7 days) and works once. This is the only
    time the link is shown…", *Done*.
  - **Reset password?** (`alertdialog`): "They are signed out everywhere now, and you get a
    single-use link…" → *Reset and create link* opens the link dialog. Unlike the canvas, the text
    also says that the old password works until they set a new one: the admin must know that a
    reset alone doesn't lock anyone out.
  - **Deactivate <email>?** (`alertdialog`): signed out at once, data kept, Telegram stops,
    *Deactivate* in error-container colours.
- Role change: applies on select (decision 4), snackbar "Saved"; on error the select reverts and
  the snackbar names the reason.
- Empty (only you): "Only you so far. Invite someone to share the sources…", *Invite user*.

#### MU-5 · Sources for a normal user (`/sources`)
- Admin: today's page (screen 6), unchanged.
- User: no *Run all enabled*, no *Action* column; *Enabled* shows "Yes" / "No" text instead of
  the switch. Intro: "Shared by every user and managed by your admin…". Disabled rows tinted as
  for the admin. Empty: "No sources yet. Your admin adds them." Any other run button (dashboard)
  is hidden for users the same way. Unlike the canvas, the intro says "on a schedule", not
  "every 60 min": the interval is configurable.

#### MU-6 · Telegram per user
- **On `/account`** (decision 2), section *Telegram notifications*:
  - status line (`role="status"`): chip **Connected** "Messages go to chat <id>." / **Not set**
    "No messages are sent until you add your chat id.";
  - steps: open the bot (its name from the API) and press *Start*; find your chat id (a bot such
    as @userinfobot replies with it); paste it below;
  - **Chat id** field (`inputmode=numeric`, hint "A number; group chats start with -."; invalid →
    the hint turns into the error "A chat id is a number, like 418552907…"), *Save*, *Remove*
    (when set). Snackbar "Telegram chat saved.";
  - bot not configured on the server: a warn note "Telegram is not set up on this server, so no
    messages are sent. Ask your admin to set the bot token." and no field;
  - a line linking to *Filter profiles* for which profiles notify.
- **On `/profiles`** (screen 4 changes, artboard *MU-6 · Profiles*): each user sees only their
  profiles. The notify switch stays enabled (decision 3). Its sub-line: "one message per run"
  (chat set) / "on, but no chat set" or "on, but Telegram is off" (warn colours) when it is on
  and nothing can be sent. The bottom notice becomes: chat set → "Telegram messages go to your
  chat <id>." + *Change on Account*; not set → "Your Telegram chat is not set…" + *Set chat on
  Account*; no bot → for an admin the env-var hint (`TELEGRAM_BOT_TOKEN` in `backend/.env`), for a
  user "Telegram is not set up on this server… Ask your admin." `TELEGRAM_CHAT_ID` is no longer
  mentioned.

#### MU-7 · Account (`/account`)
- `h1` "Account"; cards, max 720 px wide:
  - **Profile**: Email (read-only), Role chip + "Set by your admin."
  - **Change password**: Current password, New password, Confirm (two columns, stacked on
    mobile), rules "12 to 128 characters…" and "Your other sessions are signed out; this one
    stays.", *Change password*. Errors under the field: "Current password is incorrect.",
    "Passwords don't match." Unlike the canvas, which has one fixed line here, the rules update
    as you type, as on the invite page (one shared component). Rate limited (429): warn banner
    "Too many attempts. Try again in N minutes." Success snackbar: "Password changed. Your other
    sessions were signed out."
  - **Telegram notifications** (MU-6).
- Loading (skeleton cards) and error (*Retry*) states; there is no empty state.

#### MU-8 · Session expired
- `/login` and `/invite/*` call no authenticated API (only `GET /api/auth/me` at startup, whose
  401 just means "signed out"), and the interceptor never redirects from them, so an invite
  token is never copied into `next`.
- Any API reply 401 while the app thinks it is signed in: the interceptor clears the auth store
  and navigates to `/login?next=<current URL>&reason=expired` with `replaceUrl`. One redirect even
  when several requests fail together. Exceptions: `/api/auth/login` is excluded from the
  interceptor (its generic 401 is the "incorrect" message), and a wrong *current* password on
  `POST /api/auth/password` is a 400/422 field error, never 401, so it can't sign you out.
- Unsaved filter edits survive: the working copy is in the URL (`next`). Unsaved notes text is
  lost (acceptable; notes save on *Save notes*).
- 403 is not a sign-out. With `detail: "admin_required"` it means the role changed (an admin
  demoted you): re-fetch `GET /api/auth/me` so the nav and controls follow the new role,
  snackbar "Admins only", and on an admin-only route navigate to `/vacancies`. Any other 403
  (e.g. the CSRF check) shows the action's usual error snackbar.

### Component map additions

| Material / CDK | Used for |
|---|---|
| `mat-menu` | account menu |
| `mat-dialog` | invite, link, reset confirm, deactivate confirm |
| `mat-snack-bar` | "Saved", "Password changed…", "Telegram chat saved.", errors |
| CDK `Clipboard` | *Copy link* |

New CSS (ported from the artboards to `styles.scss`): `.acct` / `.av` (account button),
`.note.info|warn|err` (banners), `.auth` / `.authcard` (signed-out layout), `.dlg` (dialog body
spacing), `.rules` (password rules), `.ferr` (field error). No new colour roles.

### API the design needs (for #23, #25, #27)

- `GET /api/auth/me` → id, email, role (account button, guards).
- `POST /api/auth/login`: wrong credentials → generic 401 (as in #23); deactivated → 403 with
  `detail: "account_deactivated"`, only after a correct password; rate limited → 429 with
  `Retry-After`.
- `POST /api/auth/password`: a wrong current password is a field error (400/422), never 401;
  rate-limited per user (429 + `Retry-After`).
- Admin-only routes answer a `user` with 403 `detail: "admin_required"`.
- `POST /api/invites/lookup {token}` → email, kind (`invite` | `reset`) and role;
  `POST /api/invites/accept {token, password}` signs in. Every dead token gets the same answer
  (decision 1); both are rate-limited (429 + `Retry-After`). This replaces
  `GET/POST /api/invites/{token}` in #20 and #25.
- Users list: email, role, is_active, last_login_at, invites (pending or expired) with expiry.
- *New link*: renew an invite (revokes the old token, returns the new link once), e.g.
  `POST /api/admin/invites/{id}/renew`; inviting an email with a pending invite does the same.
- Telegram state: bot configured, the bot's `@username`, the user's chat id.

### Security requirements (multi-user)

The *Security requirements* above still hold; ADR 0010 (#20) fixes the details. The minimum:

- Session cookie `HttpOnly`, `SameSite=Lax`, `Secure` outside dev. Only POST / PATCH / DELETE
  change state, and every one of them passes the strict `Origin` check above, with no exemption
  and no CSRF token ([ADR 0010](decisions/0010-multi-user.md) §4).
  CORS, if any, lists exact origins with credentials, never `*`.
- Roles are enforced by the API: every admin action (users, invites, resets, role changes,
  source toggles and runs) returns 403 for a `user`. Hiding controls is convenience only.
  Per-user data (statuses, notes, pipeline, profiles, chat id) is scoped to the session user,
  never to a user id sent by the client.
- Sessions are server-side: a new session id on every sign-in (login, invite accept, reset),
  idle and absolute expiry, role and `is_active` read from the DB on every request (so decision
  4 and "deactivate signs out at once" hold). Deactivate and reset delete all of the user's
  sessions; a password change deletes every other session and rotates the current session id.
- Rate limits: login keyed on (IP, email) plus a looser per-IP limit, so nobody can lock a
  known user out from one address; token lookup / accept per IP; password change per user.
- At most one live token per email: a new invite, *New link* or reset revokes the earlier ones;
  deactivate, password change and any successful accept delete the user's outstanding tokens;
  accept for a deactivated account gets the dead-link answer.
- Invite and reset tokens are bearer secrets: at least 256 random bits
  (`secrets.token_urlsafe(32)`), stored only as a SHA-256 hash and looked up by it, single use,
  7-day expiry. No API route carries a token in its path or query (body only). `/invite/*` is
  served with `Referrer-Policy: no-referrer` and loads no third-party resources; access logs
  redact `/invite/*`.
- Passwords are stored with the stdlib's scrypt ([ADR 0010](decisions/0010-multi-user.md) §2),
  and a login for an unknown email runs a dummy verify so timing doesn't reveal which emails exist.
- Exposure ([ADR 0010](decisions/0010-multi-user.md) §8, [DEPLOY.md](DEPLOY.md)): the app port
  stays on loopback; other people reach it only over TLS through the proxy, with the exact `Host` /
  `Origin` names. On any non-loopback deployment `Secure` is mandatory.
- The chat id is validated as a signed integer on the server (#27). No test message on save
  (decision 4 of the single-user design). Saving someone else's chat id is an accepted risk
  (invite-only users; the bot can only write to chats that started it); verification through the
  bot can come if it ever receives updates.
