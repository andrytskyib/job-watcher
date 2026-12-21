# Product

Job Watcher is a small, invite-only app for a few people. It collects job vacancies from
configurable sources (DOU, Djinni, …) every 60 minutes, filters them on our side, and shows them
in an Angular UI. Everyone shares the sources and vacancies; each person keeps their own
statuses, notes, pipeline, filter profiles and Telegram chat
([ADR 0010](decisions/0010-multi-user.md); being built in #23–#28).

## Roles

- **admin**: everything a user can do, plus manages sources (enable/disable, run now), invites
  people, resets passwords, changes roles and deactivates accounts. The first admin is created
  from the CLI (`create-admin`).
- **user**: signs in with email + password (from an invite link), sees all shared vacancies and
  sources (read-only), and keeps their own statuses, notes, pipeline, filter profiles and
  Telegram chat.

There is no sign-up page and no "forgot password" email: the admin hands out invite and reset
links.

## Core principle

**Only drop a vacancy on an explicit mismatch. Missing or unknown data is NEVER a reason to drop.**

Each filter returns `MATCH`, `UNKNOWN` or `MISMATCH`. A vacancy is hidden only if at least one
hard filter returns `MISMATCH`. `UNKNOWN` stays visible with an `unverified: <field>` badge.
Full semantics: [FILTERS.md](FILTERS.md). Rationale: [ADR 0001](decisions/0001-unknown-means-keep.md).

## Goals

- Collect vacancies from sources declared in `config/sources.yaml`, hourly (plus jitter).
- Minimal source-side filtering: broad category only (e.g. DOU "Front End", Djinni
  "JavaScript"). No good match is lost at the source.
- All real filtering happens on our side, in the filter engine, against a `FilterProfile`.
- UI:
  - vacancy list with a filter form;
  - statuses: `new`, `saved`, `applied`, `interview`, `rejected`, `hidden`;
  - kanban pipeline over those statuses;
  - sources page (enable/disable, last run, last error);
  - dashboard (counts per source/status, recent runs).

## Non-goals

- Open sign-up, social login, password reset by email (no SMTP).
- Per-user sources: sources are shared and managed by admins.
- Scraping LinkedIn ([ADR 0003](decisions/0003-no-linkedin-scraping.md)).
- Auto-applying to vacancies.
- Mobile app.

## User stories

"The user" is any signed-in person; their statuses, notes and profiles are their own.

1. As the user, I see new vacancies from all enabled sources without opening each site.
2. As the user, I set a filter profile (categories, must-have skills, work format, seniority,
   salary, English, excluded domains…) once and only see vacancies that don't contradict it.
3. As the user, I still see a vacancy that doesn't mention salary, marked
   `unverified: salary`, instead of losing it.
4. As the user, I see one card per job even if it was posted on DOU and Djinni, with links to both.
5. As the user, I move a vacancy through `saved → applied → interview → rejected` on a kanban board.
6. As the user, I hide a vacancy and never see it again in the default list.
7. As the user, I add notes to a vacancy.
8. As an admin, I disable a source from the sources page without editing YAML.
9. As the user, I see when a source last ran and why it failed.
10. As the user, I search titles/descriptions (including Cyrillic) and sort by date or salary.
11. As the user, I can ask "why is this vacancy hidden/shown?" and get the per-filter decision trace.
12. As an admin, I invite someone by sending them a link, and I can reset their password or
    deactivate them.
13. As the user, I sign in with my email and password and change my password on my account page.

## Future features

- **CV parser** that fills a `FilterProfile` automatically from an uploaded CV.
- **Telegram notifications** per user and saved profile, batched per run (one message per run, not per vacancy).
- **Multiple saved profiles**, e.g. "Angular remote" and "Fullstack Kyiv hybrid".
- **"Filtered out" view** listing dropped vacancies with their `MISMATCH` reasons.
- **Repost detection**: same content under a new id keeps the original `first_seen_at`, when the
  original was last seen within 30 days; an older one counts as a new job.
- **Closed-vacancy tracking**: mark closed after missing from 2+ consecutive runs.
- **Source health warnings**: e.g. a source returning 0 items or failing repeatedly.
- **Re-evaluation** of stored vacancies when the profile changes, without re-scraping.
