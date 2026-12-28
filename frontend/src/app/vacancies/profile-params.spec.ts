import { convertToParamMap } from '@angular/router';
import {
  activeCount,
  fromProfile,
  hasProfileParams,
  hasRetired,
  parseQuery,
  profileParams,
  sameProfile,
  toParams,
  toProfile,
} from './profile-params';

const map = (o: Record<string, string | string[]>) => convertToParamMap(o);

describe('parseQuery', () => {
  it('drops enum values and numbers the API would reject (no 422 from a hand-edited link)', () => {
    const q = parseQuery(
      map({
        tab: 'foo',
        sort: 'random',
        must_mode: 'some',
        agency: 'hide',
        english: 'B2',
        page: '-1',
        page_size: '500',
        days: '2.5',
        overlap: '24',
        salary_min: '1e3',
      }),
    );
    expect(q).toEqual({ agency: 'hide', english: 'B2', overlap: 24, salary_min: 1000 });
  });

  it('types params, repeats lists and drops blanks and junk', () => {
    const q = parseQuery(
      map({
        q: 'py',
        sources: ['dou', 'djinni'],
        must: ['a', ' '],
        remote_ok: '1',
        office_ok: '0',
        show_duplicates: 'true',
        days: '3',
        page: 'x',
        country: '',
      }),
    );
    expect(q).toEqual({
      q: 'py',
      sources: ['dou', 'djinni'],
      must: ['a'],
      remote_ok: true,
      office_ok: false,
      show_duplicates: true,
      days: 3,
    });
  });

  it('maps retired params to the new names', () => {
    expect(
      parseQuery(
        map({
          include: ['a', 'b'],
          exclude: 'gambling',
          exclude_companies: 'Shady',
          location: 'Kyiv',
          remote: 'true',
        }),
      ),
    ).toEqual({
      must: ['a', 'b'],
      must_mode: 'any',
      exclude_kw: ['gambling'],
      blacklist: ['Shady'],
      locations: ['Kyiv'],
      remote_ok: true,
      hybrid_ok: false,
      office_ok: false,
    });
  });

  it('prefers new params over retired ones; remote=false means no filter', () => {
    expect(parseQuery(map({ must: 'x', include: 'y', remote: 'false' }))).toEqual({ must: ['x'] });
    expect(parseQuery(map({ remote: 'true', hybrid_ok: '1' }))).toEqual({ hybrid_ok: true });
    expect(parseQuery(map({ remote: '1' }))).toMatchObject({ remote_ok: true, office_ok: false });
  });
});

describe('URL predicates', () => {
  it('tells profile, retired and view params apart', () => {
    expect(hasProfileParams(map({ q: 'x', tab: 'filtered' }))).toBe(false);
    expect(hasProfileParams(map({ profile: '1' }))).toBe(true);
    expect(hasProfileParams(map({ location: 'Kyiv' }))).toBe(true);
    expect(hasRetired(map({ must: 'x' }))).toBe(false);
    expect(hasRetired(map({ exclude: 'x' }))).toBe(true);
  });
});

describe('toParams / profileParams', () => {
  it('writes booleans as 1/0 and leaves empties out', () => {
    expect(toParams({ remote_ok: true, office_ok: false, q: '', must: [], days: 3 })).toEqual({
      remote_ok: '1',
      office_ok: '0',
      days: 3,
    });
  });

  it('keeps only profile params', () => {
    expect(profileParams({ q: 'x', page: 2, must: ['a'], profile: 4 })).toEqual({
      must: ['a'],
      profile: 4,
    });
  });
});

describe('toProfile / fromProfile', () => {
  it('builds an empty profile from no params', () => {
    const p = toProfile({});
    expect(p.work_format).toBeNull();
    expect(p.salary).toBeNull();
    expect(p.timezone).toBeNull();
    expect(fromProfile(p)).toEqual({});
  });

  it('round-trips every field', () => {
    const q = {
      categories: ['frontend' as const],
      must: ['angular'],
      must_mode: 'all' as const,
      nice: ['rxjs'],
      exclude_kw: ['gambling'],
      remote_ok: true,
      hybrid_ok: false,
      office_ok: false,
      locations: ['Kyiv'],
      country: ['Romania', 'Ukraine'],
      seniority: ['senior' as const],
      employment_type: ['b2b' as const],
      salary_min: 3000,
      salary_max: 5000,
      currency: 'EUR',
      period: 'year' as const,
      english: 'B2' as const,
      tz: 'Europe/Kyiv',
      work_from: 10,
      work_to: 19,
      overlap: 3,
      blacklist: ['Evil'],
      whitelist: ['Good'],
      domains: ['crypto'],
      agency: 'hide' as const,
      miltech: 'show' as const,
      relocation: 'hide' as const,
      days: 7,
    };
    expect(fromProfile(toProfile(q))).toEqual(q);
  });

  it('fills defaults the way the backend does', () => {
    const p = toProfile({ locations: ['Kyiv'], salary_min: 100, currency: 'usd', tz: 'UTC' });
    expect(p.work_format).toMatchObject({ remote_ok: true, hybrid_ok: true, office_ok: true });
    expect(p.salary).toEqual({ min: 100, max: null, currency: 'USD', period: 'month' });
    expect(p.timezone).toEqual({ tz: 'UTC', work_hours: [9, 18], min_overlap_hours: 4 });
    // Defaults are not written back, so equal profiles give equal URLs.
    expect(fromProfile(p)).toEqual({
      remote_ok: true,
      hybrid_ok: true,
      office_ok: true,
      locations: ['Kyiv'],
      salary_min: 100,
      tz: 'UTC',
    });
  });

  it('sameProfile ignores how the URL spells defaults', () => {
    const base = toProfile({ must: ['a'], salary_min: 1 });
    expect(sameProfile({ must: ['a'], salary_min: 1, currency: 'USD', profile: 3 }, base)).toBe(
      true,
    );
    expect(sameProfile({ must: ['a'] }, base)).toBe(false);
    expect(sameProfile({ miltech: 'hide' }, toProfile({}))).toBe(true);
    expect(sameProfile({ miltech: 'show' }, toProfile({}))).toBe(false);
  });

  it('reads one country (an old link) or several, in the URL and in a saved profile', () => {
    expect(parseQuery(map({ country: 'Ukraine' }))).toEqual({ country: ['Ukraine'] });
    const q = parseQuery(map({ country: ['Romania', 'Ukraine'] }));
    expect(q).toEqual({ country: ['Romania', 'Ukraine'] });
    expect(toParams(q)).toEqual({ country: ['Romania', 'Ukraine'] });
    expect(toProfile(q).work_format!.my_countries).toEqual(['Romania', 'Ukraine']);
    expect(toProfile({ country: [] }).work_format).toBeNull();

    // Saved with the old single country: the API returns a list of one. Loading it into the URL
    // and reading it back must not look like an unsaved change.
    const saved = toProfile({});
    saved.work_format = {
      remote_ok: true,
      hybrid_ok: true,
      office_ok: true,
      my_locations: [],
      my_countries: ['Ukraine'],
    };
    const url = toParams(fromProfile(saved)) as Record<string, string | string[]>;
    expect(sameProfile(parseQuery(map(url)), saved)).toBe(true);
    expect(sameProfile({ country: ['Ukraine'] }, saved)).toBe(true);
    expect(sameProfile({ country: ['Romania', 'Ukraine'] }, saved)).toBe(false);
  });

  it('counts configured filters', () => {
    expect(activeCount({})).toBe(0);
    expect(activeCount({ must: ['a', 'b'], remote_ok: true, agency: 'show', profile: 1 })).toBe(2);
    expect(activeCount({ country: ['Romania', 'Ukraine'] })).toBe(1);
    expect(activeCount({ miltech: 'hide' })).toBe(0); // the default
    expect(activeCount({ miltech: 'show' })).toBe(1);
    expect(activeCount({ agency: 'penalize', relocation: 'hide', days: 1 })).toBe(3);
  });
});
