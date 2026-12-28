import type { ParamMap } from '@angular/router';
import type { FilterProfile, VacancyQuery } from '../api.service';

/**
 * The working copy of a FilterProfile lives in the URL (docs/UI_DESIGN.md, *URL query params*).
 * Absent = filter not configured (miltech: hidden). Lists repeat the key (`must=a&must=b`), as the API takes them.
 */
const LISTS = [
  'categories',
  'must',
  'nice',
  'exclude_kw',
  'locations',
  'seniority',
  'employment_type',
  'blacklist',
  'whitelist',
  'domains',
  'sources',
  'status',
] as const;
const NUMS = [
  'profile',
  'salary_min',
  'salary_max',
  'work_from',
  'work_to',
  'overlap',
  'days',
  'page',
  'page_size',
] as const;
/** Inclusive integer ranges, as the API validates them (backend/app/schemas.py). */
const RANGES: Record<(typeof NUMS)[number], [number, number]> = {
  profile: [1, Number.MAX_SAFE_INTEGER],
  salary_min: [0, 10_000_000],
  salary_max: [0, 10_000_000],
  work_from: [0, 24],
  work_to: [0, 24],
  overlap: [0, 24],
  days: [1, 3650],
  page: [1, Number.MAX_SAFE_INTEGER],
  page_size: [1, 100],
};
const BOOLS = ['remote_ok', 'hybrid_ok', 'office_ok', 'show_duplicates'] as const;
const STRS = [
  'must_mode',
  'country',
  'currency',
  'period',
  'english',
  'tz',
  'agency',
  'miltech',
  'relocation',
  'q',
  'tab',
  'sort',
] as const;

/** The allowed values of enum params, as the API validates them (backend/app/schemas.py). */
const ENUMS: Partial<Record<(typeof STRS)[number], readonly string[]>> = {
  must_mode: ['any', 'all'],
  period: ['hour', 'month', 'year'],
  english: ['A1', 'A2', 'B1', 'B2', 'C1', 'C2'],
  agency: ['show', 'penalize', 'hide'],
  miltech: ['show', 'hide'],
  relocation: ['hide'],
  tab: ['matches', 'filtered'],
  sort: ['-score', 'date', '-date', 'salary', '-salary'],
};

/** Every param that belongs to the profile (`profile` included); the rest are view params. */
export const PROFILE_KEYS = [
  'profile',
  'categories',
  'must',
  'must_mode',
  'nice',
  'exclude_kw',
  'remote_ok',
  'hybrid_ok',
  'office_ok',
  'locations',
  'country',
  'seniority',
  'employment_type',
  'salary_min',
  'salary_max',
  'currency',
  'period',
  'english',
  'tz',
  'work_from',
  'work_to',
  'overlap',
  'blacklist',
  'whitelist',
  'domains',
  'agency',
  'miltech',
  'relocation',
  'days',
] as const;
export type ProfileKey = (typeof PROFILE_KEYS)[number];
export type ProfileParams = Pick<VacancyQuery, ProfileKey>;

const RETIRED = ['include', 'exclude', 'exclude_companies', 'location', 'remote'] as const;

export const hasRetired = (p: ParamMap) => RETIRED.some((k) => p.has(k));
export const hasProfileParams = (p: ParamMap) =>
  PROFILE_KEYS.some((k) => p.has(k)) || hasRetired(p);

/** As the backend reads a bool param. */
const truthy = (v: string | null) => ['1', 'true', 'yes', 'on'].includes(v?.toLowerCase() ?? '');

/**
 * URL -> typed query; retired params are mapped to their new names (never merged with a profile).
 * A number out of range or an enum value the API does not know is dropped, so a hand-edited link
 * (`?tab=foo`, `?page=-1`) falls back to the default instead of making the API answer 422.
 */
export function parseQuery(p: ParamMap): VacancyQuery {
  const q: Record<string, unknown> = {};
  for (const k of LISTS) if (p.has(k)) q[k] = p.getAll(k).filter((s) => s.trim());
  for (const k of NUMS) {
    const n = Number(p.get(k) || NaN);
    const [lo, hi] = RANGES[k];
    if (Number.isInteger(n) && n >= lo && n <= hi) q[k] = n;
  }
  for (const k of BOOLS) if (p.has(k)) q[k] = truthy(p.get(k));
  for (const k of STRS) {
    const v = p.get(k);
    if (v && (ENUMS[k]?.includes(v) ?? true)) q[k] = v;
  }
  const r = q as VacancyQuery;
  // Retired (docs/UI_DESIGN.md, *Retired and changed params*): same rules as the backend.
  if (!r.must?.length && p.getAll('include').length) {
    r.must = p.getAll('include');
    r.must_mode = 'any';
  }
  if (!r.exclude_kw?.length && p.has('exclude')) r.exclude_kw = p.getAll('exclude');
  if (!r.blacklist?.length && p.has('exclude_companies'))
    r.blacklist = p.getAll('exclude_companies');
  if (!r.locations?.length && p.get('location')) r.locations = [p.get('location')!];
  const flags = r.remote_ok ?? r.hybrid_ok ?? r.office_ok;
  if (truthy(p.get('remote')) && flags === undefined)
    Object.assign(r, { remote_ok: true, hybrid_ok: false, office_ok: false });
  return compact(r);
}

/** Query -> what the URL and the API get: booleans as 1/0, no empty values. */
export function toParams(q: VacancyQuery): Record<string, string | number | string[]> {
  return Object.fromEntries(
    Object.entries(compact(q)).map(([k, v]) => [k, typeof v === 'boolean' ? (v ? '1' : '0') : v]),
  ) as Record<string, string | number | string[]>;
}

export function profileParams(q: VacancyQuery): ProfileParams {
  return Object.fromEntries(
    PROFILE_KEYS.filter((k) => q[k] !== undefined).map((k) => [k, q[k]]),
  ) as ProfileParams;
}

/** Mirror of the backend's ProfileQuery.to_profile (backend/app/schemas.py). */
export function toProfile(q: ProfileParams): FilterProfile {
  const flags = [q.remote_ok, q.hybrid_ok, q.office_ok];
  const wf = flags.some((f) => f !== undefined) || q.locations?.length || q.country;
  return {
    name: 'default',
    notify: false,
    categories: q.categories ?? [],
    must_have: { keywords: q.must ?? [], mode: q.must_mode ?? 'any' },
    nice_to_have: q.nice ?? [],
    exclude_keywords: q.exclude_kw ?? [],
    work_format: wf
      ? {
          remote_ok: q.remote_ok !== false,
          hybrid_ok: q.hybrid_ok !== false,
          office_ok: q.office_ok !== false,
          my_locations: q.locations ?? [],
          my_country: q.country ?? null,
        }
      : null,
    seniority: q.seniority ?? [],
    employment_types: q.employment_type ?? [],
    salary:
      q.salary_min == null
        ? null
        : {
            min: q.salary_min,
            max: q.salary_max ?? null,
            currency: (q.currency ?? 'USD').toUpperCase(),
            period: q.period ?? 'month',
          },
    english_level: q.english ?? null,
    timezone:
      q.tz == null
        ? null
        : {
            tz: q.tz,
            work_hours: [q.work_from ?? 9, q.work_to ?? 18],
            min_overlap_hours: q.overlap ?? 4,
          },
    company_blacklist: q.blacklist ?? [],
    company_whitelist: q.whitelist ?? [],
    excluded_domains: q.domains ?? [],
    agency_mode: q.agency ?? 'show',
    miltech_mode: q.miltech ?? 'hide',
    accept_relocation: q.relocation ? false : null,
    max_age_days: q.days ?? null,
  };
}

/** A stored profile -> its URL params (defaults left out, so equal profiles give equal params). */
export function fromProfile(p: FilterProfile): ProfileParams {
  const wf = p.work_format;
  const s = p.salary;
  const tz = p.timezone;
  return compact({
    categories: p.categories,
    must: p.must_have.keywords,
    must_mode: p.must_have.keywords.length && p.must_have.mode === 'all' ? 'all' : undefined,
    nice: p.nice_to_have,
    exclude_kw: p.exclude_keywords,
    remote_ok: wf?.remote_ok,
    hybrid_ok: wf?.hybrid_ok,
    office_ok: wf?.office_ok,
    locations: wf?.my_locations,
    country: wf?.my_country ?? undefined,
    seniority: p.seniority,
    employment_type: p.employment_types,
    salary_min: s?.min,
    salary_max: s?.max ?? undefined,
    currency: s && s.currency !== 'USD' ? s.currency : undefined,
    period: s && s.period !== 'month' ? s.period : undefined,
    english: p.english_level ?? undefined,
    tz: tz?.tz,
    work_from: tz && tz.work_hours[0] !== 9 ? tz.work_hours[0] : undefined,
    work_to: tz && tz.work_hours[1] !== 18 ? tz.work_hours[1] : undefined,
    overlap: tz && tz.min_overlap_hours !== 4 ? tz.min_overlap_hours : undefined,
    blacklist: p.company_blacklist,
    whitelist: p.company_whitelist,
    domains: p.excluded_domains,
    agency: p.agency_mode !== 'show' ? p.agency_mode : undefined,
    miltech: p.miltech_mode === 'show' ? 'show' : undefined,
    relocation: p.accept_relocation === false ? 'hide' : undefined,
    days: p.max_age_days ?? undefined,
  });
}

/** Two working copies that evaluate the same (the "unsaved changes" check). */
export const sameProfile = (a: ProfileParams, b: FilterProfile) =>
  JSON.stringify(fromProfile(toProfile(a))) === JSON.stringify(fromProfile(b));

/** Configured filters, for the mobile "N active" badge. */
export function activeCount(q: ProfileParams): number {
  const p = toProfile(q);
  return [
    p.categories.length,
    p.must_have.keywords.length,
    p.nice_to_have.length,
    p.exclude_keywords.length,
    p.work_format,
    p.seniority.length,
    p.employment_types.length,
    p.salary,
    p.english_level,
    p.timezone,
    p.company_blacklist.length,
    p.company_whitelist.length,
    p.excluded_domains.length,
    p.agency_mode !== 'show',
    p.miltech_mode === 'show',
    p.accept_relocation === false,
    p.max_age_days,
  ].filter(Boolean).length;
}

/** Drops empty values so they don't end up as `?q=` in requests and URLs. */
export function compact<T extends object>(o: T): T {
  return Object.fromEntries(
    Object.entries(o).filter(
      ([, v]) => v !== undefined && v !== null && v !== '' && !(Array.isArray(v) && !v.length),
    ),
  ) as T;
}
