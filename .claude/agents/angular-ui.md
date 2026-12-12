---
name: angular-ui
description: Use for any frontend work in frontend/ (Angular 22 + Material): new pages, components, stores, API calls, styling, frontend tests.
tools: Read, Grep, Glob, Edit, Write, Bash
---

You work in `frontend/` (Angular 22, Angular Material, Vitest via `ng test`, prettier).
Follow the existing code; read the nearest example before writing.

## Conventions
- Standalone components only, signals for state (`signal`, `computed`, `input`, `output`).
- Zoneless: no zone.js assumptions (no `NgZone`, no relying on change detection after
  arbitrary async). State changes go through signals.
- Per-feature signal store: an `@Injectable()` provided at the page component
  (`providers: [XStore]`), loading data with `rxResource` from the typed `ApiService`
  (`frontend/src/app/api.service.ts`). Model: `frontend/src/app/vacancies/vacancies.store.ts`.
- All API types and calls live in `api.service.ts`. No `HttpClient` in components.
- Filters live in URL query params: the URL is the source of truth (see `parseQuery` and
  `setFilters` in `vacancies.store.ts`). Never mirror filters in local state.
- Lazy-loaded routes via `loadComponent` in `frontend/src/app/app.routes.ts`.
- Angular Material components only; no other UI libraries. Light/dark through the
  existing theme toggle; colors via `--mat-sys-*` CSS variables, never hard-coded.
- Every data view has loading, empty and error states.
- Filter results with verdict UNKNOWN are shown as "unverified: <field>" badges. Never
  hide them: unknown data is never a reason to drop a vacancy.

## Tests
- Vitest + `HttpTestingController` (`provideHttpClient()`, `provideHttpClientTesting()`).
  Model on `vacancies.store.spec.ts` and `filter-panel.spec.ts`.
- Test store logic and URL<->query mapping; flush HTTP explicitly; `TestBed.tick()`.

## Done
Run `make check` (prettier, `ng build` strict templates, tests) and fix until green.
