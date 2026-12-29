# 0010: Multi-user: accounts, sessions and per-user data

- Status: accepted (user, 2026-12-21; #20)
- Context: Job Watcher was a personal, single-user app with no auth, safe only because it listens
  on loopback. A few invited people should share one instance: the same sources and vacancies,
  their own statuses, notes, pipeline, filter profiles and Telegram chat. Basis (user,
  2026-12-21): email + password, invite only, roles `admin` and `user`, the first admin from the
  CLI, sources/runs/vacancies shared and admin-managed. The UI is designed in
  `docs/UI_DESIGN.md` → *Multi-user* (#19); this ADR matches its *Security requirements
  (multi-user)*. Database: [ADR 0011](0011-postgres.md) (Postgres, so partial unique indexes
  and `CHECK`s below are available).

## Decision

### 1. Data model

New tables (all datetimes naive UTC, as everywhere; enums as strings):

**`users`**

| Column | Type | Notes |
|---|---|---|
| id | int PK | |
| email | str(320), unique | trimmed + lower case, `CHECK (email = lower(email))`: the unique index is case-insensitive |
| password_hash | str(255) | self-describing string, see *Passwords* |
| role | `admin` \| `user` | |
| is_active | bool | default true; false = deactivated: no sign-in, no sessions, no Telegram |
| created_at | datetime | |
| last_login_at | datetime \| null | |
| telegram_chat_id | bigint \| null | validated as a signed integer; null = no messages |

**`sessions`**

| Column | Type | Notes |
|---|---|---|
| id | char(64) PK | SHA-256 hex of the cookie token; the token itself is never stored |
| user_id | FK → users, indexed | cascade on delete |
| created_at | datetime | absolute expiry counts from here |
| expires_at | datetime | `created_at + 30 days` (absolute) |
| last_seen_at | datetime | idle expiry counts from here |
| user_agent | str(300) \| null | truncated; for a future "your sessions" list only |

**`invites`** (invite and reset links)

| Column | Type | Notes |
|---|---|---|
| id | int PK | the admin's handle for *New link* / *Revoke* |
| token_hash | char(64), unique | SHA-256 hex of the token |
| kind | `invite` \| `reset` | |
| email | str(320) | lower case, as in `users` |
| role | `admin` \| `user` \| null | invites only |
| user_id | FK → users \| null | resets only; cascade on delete |
| created_by | FK → users \| null | `SET NULL` on delete |
| created_at, expires_at | datetime | 7 days |
| used_at | datetime \| null | set on accept |

Partial unique index on `email WHERE used_at IS NULL`: at most one outstanding token per email,
enforced by the database. A new invite, *New link* or reset deletes the earlier unused row
first; *Revoke* deletes it. Expired unused invites stay, so *Users* can show "invite expired".

**`user_vacancy_state`**

| Column | Type | Notes |
|---|---|---|
| user_id | FK → users, PK | cascade on delete |
| vacancy_id | FK → vacancies, PK | cascade on delete |
| status | `Status` | as today: `new`/`saved`/`applied`/`interview`/`rejected`/`hidden` |
| notes | text | default `""` |
| status_changed_at | datetime \| null | as today |

Index `(user_id, status)`. **A vacancy with no row is `new` with no notes for that user**; reads
`LEFT JOIN` the row for the session user and `coalesce(status, 'new')`. A row is written on the
first PATCH of a status or notes.

**Changed:** `vacancies.status`, `notes` and `status_changed_at` move into `user_vacancy_state`
and are dropped from `vacancies`. `filter_profiles.user_id` FK → users, not null, cascade.
"One active profile" becomes **one per user**: a partial unique index on
`user_id WHERE is_active`, plus today's clear-the-others in `PATCH`. `filter_decisions` is
unchanged (its profile already implies the user).

**Unchanged and shared:** `vacancies` (minus the moved columns), `sources`, `scrape_runs`.
The decision cache ([ADR 0007](0007-evaluate-list-on-the-fly.md)) stays keyed by DB, day and
profile JSON: a decision does not depend on who asks or on status, so two users with the same
profile share an entry.

### 2. Passwords

- **stdlib `hashlib.scrypt`**, no new dependency. Parameters N = 2¹⁷, r = 8, p = 1 (OWASP's
  scrypt minimum; 128 MiB, ~0.1–0.3 s), 16-byte random salt, 32-byte key. Stored as
  `scrypt$N$r$p$<salt b64>$<key b64>`, so the parameters can rise later: on a successful sign-in
  with older parameters the hash is replaced.
- Why not argon2id (`pwdlib[argon2]`): argon2id is the first choice for new systems, but scrypt
  is also memory-hard and on OWASP's list, is OpenSSL-backed in the stdlib, and needs no native
  wheel. With invite-only accounts, a 12-character minimum and rate limits, the gap does not
  justify a dependency. The prefix leaves room to add argon2id later and rehash on sign-in.
- Rules: 12–128 characters (the cap bounds hashing cost), no composition rules; checked on
  accept, reset and change.
- Verify with `hmac.compare_digest`. A sign-in for an unknown email (or a user without a usable
  hash) verifies against a fixed dummy hash, so timing doesn't reveal which emails exist.
- Every call passes `maxmem=256 MiB` explicitly: the parameters need 128 MiB and OpenSSL's
  default cap is 32 MiB, which would make every call fail.
- Hashing is CPU- and memory-bound: the routes that hash are sync `def` (FastAPI's thread pool),
  never `async def`. **At most 2 hashes run at once** (a process-wide semaphore around every
  hash and verify, the dummy verify included), so parallel unauthenticated logins can't pin
  40 × 128 MiB. A request that waits more than 2 s for a slot gets 503 with `Retry-After: 5`.
  Rate limits are checked before a slot is taken (§7). **Accepted risk:** a flood from many
  addresses can keep both slots busy, so sign-ins and password changes answer 503 while it lasts.
  It never locks an account and ends with the flood.

### 3. Sessions

- Sign-in creates a session: token `secrets.token_urlsafe(32)` in the cookie, its SHA-256 in
  `sessions.id`. **A new session on every sign-in** (login, invite accept, reset accept); a
  token from before sign-in is never reused, and the session of any cookie the request
  presents is deleted first.
- Cookie `__Host-jw_session` in `prod` (the prefix forces `Secure`, `Path=/` and no `Domain`,
  so a sibling subdomain can't plant one), `jw_session` in `dev` and `e2e`: `HttpOnly`,
  `SameSite=Lax`, `Path=/`, no `Domain`, `Max-Age` = time to the absolute expiry. `Secure`
  whenever `APP_ENV=prod`, off in `dev` and `e2e` (plain HTTP on loopback). The app (#23)
  refuses to start when `ALLOWED_HOSTS` holds any name other than `localhost`, `127.0.0.1`,
  `[::1]` (the spelling of `UI_DESIGN.md`; the Host check parses bracketed IPv6) and
  `testserver` (the TestClient) and `APP_ENV` is not `prod`, so a dev-mode instance can't serve
  cookies over plain HTTP to the network. Today's local Docker run (`prod` over
  `http://localhost`) works in Chrome and Firefox: browsers treat `localhost` as a secure
  origin. On any non-loopback deployment it is mandatory (§8).
- Expiry: **idle 7 days** (since `last_seen_at`), **absolute 30 days** (`expires_at`). Every
  authenticated request loads the session joined to its user in one query; expired, unknown or
  inactive → 401 and the row is deleted. `last_seen_at` is bumped at most once an hour (no write
  per request). Expired rows are purged opportunistically on sign-in.
- **Role and `is_active` are read from the DB on every request**, so a role change applies at
  once and deactivation signs out at once.
- `POST /api/auth/logout` deletes the session row and clears the cookie (204 even without a
  session).
- Deactivation and an admin reset delete **all** of the user's sessions. A password change
  deletes every **other** session and rotates the current one (new token, new row, new cookie).

### 4. CSRF: strict `Origin` check, no token

Cookie auth makes every mutating route CSRF-sensitive. Today's `same_origin_or_allowed`
(`app/api/runs.py`) is extended and hardened:

- It runs on **every request whose method is not GET, HEAD or OPTIONS, on every path** (one
  app-level check, not per route), login, logout and invite accept included (login CSRF).
- `Origin` must be present and equal one of the allowed origins: `CORS_ORIGINS` plus the app's
  own origin (scheme + `Host`, where `Host` is already on the `ALLOWED_HOSTS` list). Missing or
  `null` → 403. The "no `Origin` is allowed" exception goes: every client of the API is a browser
  or a test client that sets the header.
- A request with a body must be `application/json` (no form posts).
- GET/HEAD/OPTIONS never change state. The only path exemption is `/__test__/*`, and only in
  `APP_ENV=e2e`, where it exists at all.

Why not a token: every browser this app targets sends `Origin` on non-GET requests, and with
`SameSite=Lax` the cookie is not sent on cross-site subresource or POST requests anyway. A
token would add a cookie, a header and an interceptor for no extra protection here. CORS, if
any, lists exact origins with credentials, never `*`.

### 5. Authorization

- Every `/api` route needs a session (`current_user` as a router-level dependency on every
  router), except: `POST /api/auth/login`, `POST /api/auth/logout`,
  `POST /api/invites/lookup`, `POST /api/invites/accept`, `GET /api/health`. A test walks
  `app.routes` and fails when a new `/api` route has neither the dependency nor an explicit
  exemption.
- **Admin only** (`require_admin` → 403 `{"detail": "admin_required"}`): `PATCH
  /api/sources/{name}` (toggle), `POST /api/runs`, `POST /api/sources/{name}/run`, everything
  under `/api/admin/` (users, invites, resets, role changes, deactivate/reactivate). Reading
  sources and runs (`GET /api/sources`, `GET /api/runs`) is open to every user.
- Guard rail: the API refuses to demote or deactivate the last active admin (409). The count
  and the change run in one transaction that locks the active admin rows
  (`SELECT … FOR UPDATE`), so two admins demoting each other at once can't leave none.
- **Scoped to the session user**, never to a user id from the client: statuses, notes, pipeline,
  filter profiles (and their decisions), the Telegram chat. Every query on a per-user
  table filters by the current user; **a foreign id returns 404**, not 403, so ids can't be
  probed. Vacancies are shared, so a vacancy id is never foreign; its status and notes are
  always the caller's own.
- `GET /api/vacancies/summary`: `by_source` stays global (since ADR 0005, decision 15, without
  expired jobs the caller hasn't touched), `by_status` and the pipeline are the
  caller's.

### 6. Error contract (as the design assumes)

- Login: wrong email or password → 401, one generic message. Deactivated → 403
  `{"detail": "account_deactivated"}`, **only after a correct password**. Rate limited → 429
  with `Retry-After` (seconds).
- No/expired session → 401 on every protected route. A user on an admin route → 403
  `admin_required`. CSRF failure → 403 with another detail.
- `POST /api/auth/password` with a wrong current password → 400 (a field error, never 401).
- Invite lookup/accept: every dead token (unknown, expired, used, revoked, or a reset for a
  deactivated account) gets the **same** 404 body; rate limited → 429 + `Retry-After`.
- Login, invite accept and password change: no free hashing slot within 2 s (§2) → 503 with
  `Retry-After: 5`. The frontend shows each page's existing error state: sign-in (MU-1)
  "Could not reach the server…", accept (MU-2) "Could not set your password…", password
  change (MU-7) the usual error snackbar (MU-8). A dedicated message can come
  with the design if needed.

### 7. Invites, resets and rate limits

- Tokens: `secrets.token_urlsafe(32)` (256 bits), stored only as SHA-256 and looked up by it,
  single use, 7-day expiry. Link `/invite/<token>`; the API takes the token **in the body
  only**: `POST /api/invites/lookup {token}` → email, kind, role; `POST /api/invites/accept
  {token, password}` → validates the password first (an invalid one is a 422 and burns
  nothing), then consumes the token atomically (`UPDATE invites SET used_at = now WHERE
  token_hash = :h AND used_at IS NULL AND expires_at > now RETURNING …`; no row back = dead
  link, so two concurrent accepts can't both win; a reset whose user is inactive rolls the
  transaction back and gets the same dead-link 404; so does an invite whose email got an
  account after it was issued, e.g. via `create-admin`: the unique violation on
  `users.email` rolls back to the dead-link 404, never a 500, with a test), creates the user
  (invite) or sets the password (reset), deletes the user's other outstanding tokens and
  (reset) all their sessions, then signs in. No API route carries a token in its path or
  query (this replaces the `GET/POST /api/invites/{token}` first planned in #20, as the
  design asks). Every response carries `Referrer-Policy: no-referrer` and `index.html` has
  the matching `<meta name="referrer">`, so a client-side route to `/invite/*` can't leak the
  token either; the page loads no third-party resources (#23 self-hosts the Roboto and
  Material Symbols fonts that `index.html` loads from Google today), and the access log redacts
  `/invite/*` paths. The token stays in the address bar so a reload works (design MU-2); it is
  single use and expires in 7 days.
- Inviting an email with an active account → 409; with a deactivated account → 409 with another
  detail ("reactivate instead"). Inviting an email with a pending invite renews it. Two
  concurrent invites or renewals for one email: the loser hits the partial unique index and
  gets 409, never a 500.
- Deactivate, password change and accept delete the user's outstanding tokens.
- Demoting or deactivating an admin also deletes every unused link they created (decided by the
  user, 2026-12-22): an invite could still make an admin, a reset link take over another
  account. For the same reason so does a password change or a reset of the admin's own
  password (#25 security review): whoever knew the old one may have planted links. Every admin
  change to accounts and links first locks the active admin rows and checks that the caller is
  still one and still signed in, so a request that was waiting can't leave a link behind.
- `POST /api/admin/users/{id}/reset` refuses the caller's own id (409 `own_account`): it would
  skip the current-password check and its rate limit.
- **Rate limits** (in process, fixed windows of 15 minutes, `Retry-After` = seconds to the
  window's end). An attempt is counted **before** the hash runs, so a burst of parallel
  requests can't slip past the limit; emails are keyed trimmed and lower case, IPv6 clients
  by their /64 prefix (one host can hold a whole /64):
  - login: 5 attempts per (IP, email), plus 50 per IP; a success clears the (IP, email) counter;
  - invite lookup + accept: 20 per IP;
  - password change: 5 attempts per user; a success clears it.
  The per-IP limit is checked first, and a rejected request creates no key. Counters whose
  window has ended are dropped on access, and the table is capped at 10,000 keys of any kind.
  When a new key would exceed the cap, every expired counter is swept first (cheap at 10k);
  only if the table is still full does the request count against one shared overflow bucket
  for login and one for token calls, sized like their per-IP limits (50 and 20 per window;
  password-change keys are bounded by the number of users and never overflow), so random
  emails or addresses can't grow memory or dodge the limit. A flood that keeps the table full
  can slow everyone's sign-in to that shared budget for a window or two: an **accepted risk**
  (a denial of service, never an account lock; it ends once the flood stops).
  Per (IP, email) rather than per email alone, so nobody can lock a known user out from one
  address. Distributed guessing against one email from many IPs is an **accepted risk** (the
  12-character minimum and the slow hash); an account is never locked.
  `# ponytail:` in-memory counters: lost on restart and per process; a shared store if the app
  ever runs more than one process.
- Client IP = the socket peer: uvicorn runs with `--no-proxy-headers` (by default it believes
  `X-Forwarded-For` from loopback). Behind the reverse proxy (#28) it trusts
  `X-Forwarded-For` from that proxy only (`--proxy-headers --forwarded-allow-ips=<proxy>`).

### 8. Exposure

- Until #28 ships, the app keeps today's loopback binding (`127.0.0.1` in `compose.yaml`) and
  the exact-name `Host` allow-list.
- Off loopback, only behind a TLS-terminating reverse proxy on the same host (#28): the app port
  is not published; `ALLOWED_HOSTS` is exactly the public host name; the allowed origin is
  exactly `https://<that host>` (same origin, so no CORS); HTTP only redirects to HTTPS; the
  cookie is `Secure`. #28 makes the app refuse to start in `APP_ENV=prod` with an empty
  `ALLOWED_HOSTS` or a wildcard in it.
- The proxy's access log redacts `/invite/*` paths too (they hold bearer tokens); #28 shows
  the config in `DEPLOY.md`.
- In `APP_ENV=prod` FastAPI's `/docs`, `/redoc` and `/openapi.json` are off (#23); a test
  builds the app with `APP_ENV=prod` and expects 404 from all three. `make openapi` builds
  the schema without the server.
- Every response (from #23) carries `Content-Security-Policy: frame-ancestors 'none'`,
  `X-Content-Type-Options: nosniff` and `Referrer-Policy: no-referrer`; #28 adds HSTS and the
  full CSP. No framing, so admin actions can't be clickjacked.

### 9. Notifier

- One bot for the instance: `TELEGRAM_BOT_TOKEN` from env. `TELEGRAM_CHAT_ID` goes away; each
  user sets their own `telegram_chat_id` on `/account`.
- After a run: for each **active** user with a chat id, for each of their `notify` profiles,
  one message (today's per-profile rules and dedupe, unchanged). A user without a chat id or a
  deactivated user gets nothing; one failed send never stops the others.
- The notify switch saves even without a chat id (design decision 3). The chat id is checked
  as a signed integer on the server; no test message on save. Saving someone else's chat id is
  an accepted risk (invite-only users; the bot only writes to chats that started it).
- Upgrade note: whoever used `TELEGRAM_CHAT_ID` pastes it on `/account` once after #27.

### 10. Migration of existing data

- #23 adds `users` (every column in §1, `telegram_chat_id` included, so later tickets add no
  `users` column before #24 needs one), `sessions`, the CLI `uv run python -m app.cli
  create-admin EMAIL` and the `make create-admin EMAIL=…` target (#25 adds `invites`). It
  prompts for the password (never in argv or shell history) and inserts with a Core
  `insert()` naming only #23's columns, never the ORM model, so it works at the #23 revision
  whatever the code version.
- #24's migration moves `vacancies.status/notes/status_changed_at` into `user_vacancy_state`
  (rows only where status ≠ `new` or notes ≠ `""` or `status_changed_at` is set) and sets
  `filter_profiles.user_id`, **all for the first admin** (lowest-id admin). With no admin and
  data to move (statuses, notes or profiles), it stops with "run `create-admin` first"; with
  no data it just proceeds. Downgrade moves that admin's rows back; other users' states and
  profiles are dropped (lossy once a second user exists).
- So that this stop can't roll back #23 too (one `upgrade head` is one transaction today),
  `alembic/env.py` sets `transaction_per_migration=True` (#21): the `users` table stays and
  `create-admin` can run. Operator steps for an existing install: `make migrate` (stops at
  #24 with the message), `make create-admin EMAIL=…`, `make migrate` again. In Docker the
  entrypoint's `alembic upgrade head` fails the same way and the container keeps restarting
  with that message until `docker compose run --rm app python -m app.cli create-admin EMAIL`;
  the next start completes the upgrade. `DEPLOY.md` (#28) and the #22 import steps say so.
  #24 has a test: migrate to the #23 revision, run `create-admin`, upgrade to head.

### 11. e2e

- `/__test__/user` (exists only with `APP_ENV=e2e`) creates a user in the worker's database
  (email, role, password optional) and returns a session cookie, skipping the hash when no
  password is given.
- The Playwright fixture creates one admin per worker after `/__test__/reset` and stores its
  cookie as the context's `storageState`, so existing specs run signed in without changes.
  Every API request context sends `Origin: <baseURL>` (extra HTTP header).
- `auth.spec.ts` and the user/role specs use fresh contexts without that state.

## Consequences

- Every route, the e2e harness, the frontend (guard, interceptor, sign-in) and the notifier
  change; the work is split into #23 (sign-in), #24 (per-user data), #25 (users and invites),
  #26 (admin-only sources and runs), #27 (per-user Telegram), #28 (deploy over HTTPS).
- Tools that called the API without a browser (curl) now need a session and an `Origin`
  header; there are none in the repo besides tests.
- Status filters and counts join `user_vacancy_state`; the shared vacancy rows stay as they
  are, so scraping, dedupe and the filter engine do not change.
- Rate-limit counters and the decision cache are per process: running more than one app
  process needs a shared store first (and the scheduler must run once, #28).
- No email: invite and reset links are copied by the admin. A "forgot password" flow needs SMTP
  and a new ADR.
