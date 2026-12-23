import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { Router, provideRouter } from '@angular/router';
import { of } from 'rxjs';
import { Profile, Vacancy, VacancyPage } from '../api.service';
import { toProfile } from './profile-params';
import { VacanciesStore } from './vacancies.store';

const vacancy = (id: number, extra: Partial<Vacancy> = {}) =>
  ({ id, title: `V${id}`, status: 'new', duplicates: [], score: 70, ...extra }) as Vacancy;
const page = (items: Vacancy[]): VacancyPage => ({
  items,
  total: items.length,
  page: 1,
  page_size: 20,
  counts: { matches: items.length, filtered: 0 },
});
const profile = (id: number, extra: Partial<Profile> = {}): Profile => ({
  id,
  name: `P${id}`,
  is_active: false,
  notify: false,
  profile: toProfile({}),
  ...extra,
});

async function setup(url = '/', profiles: Profile[] | 'error' = [], dialogResult?: string) {
  TestBed.configureTestingModule({
    providers: [
      provideRouter([]),
      provideHttpClient(),
      provideHttpClientTesting(),
      VacanciesStore,
      { provide: MatDialog, useValue: { open: () => ({ afterClosed: () => of(dialogResult) }) } },
    ],
  });
  const router = TestBed.inject(Router);
  await router.navigateByUrl(url);
  const snack = vi.spyOn(TestBed.inject(MatSnackBar), 'open');
  const store = TestBed.inject(VacanciesStore);
  const http = TestBed.inject(HttpTestingController);
  TestBed.tick();
  if (profiles === 'error')
    http.expectOne('/api/profiles').flush('x', { status: 500, statusText: 'err' });
  else http.expectOne('/api/profiles').flush(profiles);
  await vi.waitFor(() => expect(store.profiles.hasValue() || !!store.profiles.error()).toBe(true));
  TestBed.tick();
  const list = () => vi.waitFor(() => http.expectOne((r) => r.url === '/api/vacancies'));
  return { store, http, router, list, snack };
}

async function reloaded(http: HttpTestingController, profiles: Profile[]) {
  const req = await vi.waitFor(() => {
    TestBed.tick();
    return http.expectOne('/api/profiles');
  });
  req.flush(profiles);
}

describe('VacanciesStore', () => {
  it('requests vacancies with the working copy from the URL', async () => {
    const { store, list } = await setup('/?q=py&sources=dou&sources=djinni&remote_ok=1&page=2');
    const req = await list();
    expect(req.request.params.get('q')).toBe('py');
    expect(req.request.params.getAll('sources')).toEqual(['dou', 'djinni']);
    expect(req.request.params.get('remote_ok')).toBe('1');
    expect(req.request.params.get('page')).toBe('2');
    req.flush(page([vacancy(1), vacancy(2)]));
    await vi.waitFor(() => expect(store.total()).toBe(2));
    expect(store.items().map((v) => v.id)).toEqual([1, 2]);
    expect(store.counts()).toEqual({ matches: 2, filtered: 0 });
  });

  it('a bare URL loads the active profile into the URL', async () => {
    const active = profile(5, { is_active: true, profile: toProfile({ must: ['angular'] }) });
    const { router, list } = await setup('/?q=x', [profile(4), active]);
    await vi.waitFor(() => expect(router.url).toBe('/?q=x&profile=5&must=angular'));
    (await list()).flush(page([]));
  });

  it('a bare URL without an active profile is an empty working copy', async () => {
    const { router, list } = await setup('/', [profile(4)]);
    (await list()).flush(page([]));
    expect(router.url).toBe('/');
  });

  it('rewrites retired params once, without merging the active profile', async () => {
    const active = profile(5, { is_active: true, profile: toProfile({ must: ['angular'] }) });
    const { router, list } = await setup('/?exclude=gambling&remote=true', [active]);
    await vi.waitFor(() =>
      expect(router.url).toBe(
        '/?exclude_kw=gambling&remote_ok=1&hybrid_ok=0&office_ok=0&profile=5',
      ),
    );
    (await list()).flush(page([]));
  });

  it('a retired link with an unknown profile id still does not merge the active one', async () => {
    const active = profile(5, { is_active: true, profile: toProfile({ must: ['angular'] }) });
    const { router, list, snack } = await setup('/?remote=false&profile=999', [active]);
    await vi.waitFor(() => expect(router.url).toBe('/?profile=5'));
    expect(snack).toHaveBeenCalledWith('Profile not found; using "P5"', 'OK', { duration: 4000 });
    (await list()).flush(page([]));
  });

  it('replaces an unknown profile id with the active one', async () => {
    const active = profile(5, { is_active: true, profile: toProfile({ must: ['angular'] }) });
    const a = await setup('/?profile=99&nice=x', [active]);
    await vi.waitFor(() => expect(a.router.url).toBe('/?nice=x&profile=5'));
    (await a.list()).flush(page([]));
    TestBed.resetTestingModule();

    const b = await setup('/?profile=99', [active]);
    await vi.waitFor(() => expect(b.router.url).toBe('/?profile=5&must=angular'));
    (await b.list()).flush(page([]));
    TestBed.resetTestingModule();

    const c = await setup('/?profile=99&nice=x');
    await vi.waitFor(() => expect(c.router.url).toBe('/?nice=x'));
    (await c.list()).flush(page([]));
  });

  it('the filtered tab has no score sort', async () => {
    const { router, store, list } = await setup('/?tab=filtered&sort=-score&nice=x');
    await vi.waitFor(() => expect(router.url).toBe('/?nice=x&tab=filtered&sort=-date'));
    (await list()).flush(page([]));
    expect(store.tab()).toBe('filtered');
    expect(store.tabParams('matches')).toEqual({ nice: ['x'] });
    expect(store.tabParams('filtered')).toEqual({ nice: ['x'], tab: 'filtered' });
  });

  it('works without profiles when they fail to load, keeping the profile id', async () => {
    const { router, snack, list } = await setup('/?profile=5&must=x', 'error');
    const req = await list();
    expect(req.request.params.get('profile')).toBe('5');
    req.flush(page([]));
    expect(router.url).toBe('/?profile=5&must=x');
    expect(snack).not.toHaveBeenCalled();
  });

  it('an old link whose params map to nothing is an empty working copy, not the active one', async () => {
    const active = profile(5, { is_active: true, profile: toProfile({ must: ['angular'] }) });
    const { router, list } = await setup('/?remote=false&q=x', [active]);
    await vi.waitFor(() => expect(router.url).toBe('/?q=x&profile=5'));
    const req = await list();
    expect(req.request.params.has('must')).toBe(false);
    req.flush(page([]));
    expect(router.url).toBe('/?q=x&profile=5');
  });

  it('after an old link, clearing filters stays an empty working copy', async () => {
    const active = profile(5, { is_active: true, profile: toProfile({ must: ['angular'] }) });
    const { store, router, list } = await setup('/?exclude=x', [active]);
    await vi.waitFor(() => expect(router.url).toBe('/?exclude_kw=x&profile=5'));
    (await list()).flush(page([]));
    store.clearFilters();
    await vi.waitFor(() => expect(router.url).toBe('/?profile=5'));
    (await list()).flush(page([]));
    expect(router.url).toBe('/?profile=5');
  });

  it('does not create a profile when the Save target only failed to load', async () => {
    const { store, http, snack, list } = await setup('/?profile=5&must=x', 'error');
    (await list()).flush(page([]));
    await store.saveToProfile();
    expect(snack).toHaveBeenCalledWith('Could not load profiles', 'Retry', expect.anything());
    http.expectNone((r) => r.url.startsWith('/api/profiles'));
  });

  it('keeps the last page on screen while the next one loads', async () => {
    const { store, list } = await setup();
    (await list()).flush(page([vacancy(1)]));
    await vi.waitFor(() => expect(store.total()).toBe(1));
    store.setFilters({ q: 'x' });
    const next = await list();
    expect(store.page.isLoading()).toBe(true);
    expect(store.items().map((v) => v.id)).toEqual([1]);
    next.flush(page([]));
    await vi.waitFor(() => expect(store.items()).toEqual([]));
  });

  it('exposes errors from the API', async () => {
    const { store, list } = await setup();
    (await list()).flush('boom', { status: 500, statusText: 'err' });
    await vi.waitFor(() => expect(store.page.error()).toBeTruthy());
    expect(store.items()).toEqual([]);
  });

  it('setFilters writes the URL, resets page and drops empty values', async () => {
    const { store, router, list } = await setup('/?page=3&sort=salary&q=old');
    (await list()).flush(page([]));
    store.setFilters({ q: '', sources: ['dou'], remote_ok: true });
    await vi.waitFor(() => expect(router.url).toBe('/?sort=salary&sources=dou&remote_ok=1'));
    (await list()).flush(page([]));
    store.setSort('-date');
    await vi.waitFor(() => expect(router.url).toContain('sort=-date'));
    (await list()).flush(page([]));
    store.setPage(2);
    await vi.waitFor(() => expect(router.url).toContain('page=2'));
    (await list()).flush(page([]));
    store.setPage(1);
    await vi.waitFor(() => expect(router.url).not.toContain('page='));
    (await list()).flush(page([]));
  });

  it('reset loads the base profile; clear keeps only its id', async () => {
    const base = profile(5, { profile: toProfile({ must: ['angular'] }) });
    const { store, router, list } = await setup('/?profile=5&nice=x&q=y&sort=date', [base]);
    (await list()).flush(page([]));
    expect(store.activeFilters()).toBe(1);

    store.resetFilters();
    await vi.waitFor(() => expect(router.url).toBe('/?sort=date&profile=5&must=angular'));
    (await list()).flush(page([]));

    store.clearFilters();
    await vi.waitFor(() => expect(router.url).toBe('/?sort=date&profile=5'));
    (await list()).flush(page([]));
  });

  it('reset without a base profile clears', async () => {
    const { store, router, list } = await setup('/?nice=x&q=y');
    (await list()).flush(page([]));
    store.resetFilters();
    await vi.waitFor(() => expect(router.url).toBe('/'));
    (await list()).flush(page([]));
  });

  it('saves the working copy to the base profile', async () => {
    const { store, http, list } = await setup('/?profile=5&must=py', [profile(5)]);
    (await list()).flush(page([]));
    const done = store.saveToProfile();
    const req = http.expectOne('/api/profiles/5');
    expect(req.request.method).toBe('PATCH');
    expect(req.request.body.profile.must_have.keywords).toEqual(['py']);
    req.flush(profile(5));
    await done;
    await reloaded(http, [profile(5)]);
  });

  it('without a base profile, saves a new one named in the dialog', async () => {
    const { store, http, router, list } = await setup('/?must=py', [], 'Python jobs');
    (await list()).flush(page([]));
    const done = store.saveToProfile();
    const req = await vi.waitFor(() => http.expectOne('/api/profiles'));
    expect(req.request.method).toBe('POST');
    expect(req.request.body.name).toBe('Python jobs');
    req.flush(profile(8, { name: 'Python jobs' }));
    await done;
    await vi.waitFor(() => expect(router.url).toBe('/?must=py&profile=8'));
    await reloaded(http, [profile(8)]);
    (await list()).flush(page([]));
  });

  it('a cancelled dialog saves nothing; a failed save says so', async () => {
    const { store, http, list } = await setup('/?must=py');
    (await list()).flush(page([]));
    await store.saveToProfile();
    http.expectNone('/api/profiles');
    TestBed.resetTestingModule();

    const b = await setup('/?profile=5', [profile(5)]);
    (await b.list()).flush(page([]));
    const done = b.store.saveToProfile();
    b.http.expectOne('/api/profiles/5').flush('no', { status: 500, statusText: 'err' });
    await done;
    expect(b.snack).toHaveBeenCalledWith('Could not save the profile', 'OK', expect.anything());
    TestBed.tick();
    b.http.expectNone('/api/profiles');
    TestBed.resetTestingModule();

    const c = await setup('/?must=py', [], 'One more');
    (await c.list()).flush(page([]));
    const full = c.store.saveToProfile();
    const detail = 'At most 20 profiles: delete one first';
    const post = await vi.waitFor(() => c.http.expectOne('/api/profiles'));
    post.flush({ detail }, { status: 409, statusText: 'Conflict' });
    await full;
    expect(c.snack).toHaveBeenCalledWith(detail, 'OK', expect.anything());
  });

  it('a status change keeps the evaluated fields; hiding removes the card', async () => {
    const { store, http, list, snack } = await setup();
    (await list()).flush(page([vacancy(1, { match_reasons: ['m'] }), vacancy(2)]));
    await vi.waitFor(() => expect(store.total()).toBe(2));

    const saved = store.update(store.items()[0], { status: 'saved' });
    http.expectOne('/api/vacancies/1').flush(vacancy(1, { status: 'saved', match_reasons: [] }));
    await saved;
    expect(store.items()[0]).toMatchObject({ status: 'saved', match_reasons: ['m'] });

    const hidden = store.update(store.items()[0], { status: 'hidden' });
    const req = http.expectOne('/api/vacancies/1');
    expect(req.request.body).toEqual({ status: 'hidden' });
    req.flush(vacancy(1, { status: 'hidden' }));
    await hidden;
    expect(store.items().map((v) => v.id)).toEqual([2]);
    expect(store.total()).toBe(1);
    expect(store.counts().matches).toBe(1);

    const failed = store.update(store.items()[0], { status: 'saved' });
    http.expectOne('/api/vacancies/2').flush('no', { status: 500, statusText: 'err' });
    await failed;
    expect(store.items()[0].status).toBe('new');
    expect(snack).toHaveBeenCalledWith('Could not update the vacancy', 'OK', expect.anything());
  });

  it('un-hiding takes the vacancy out of a list of hidden ones', async () => {
    const { store, http, list } = await setup('/?status=hidden');
    const v = vacancy(1, { status: 'hidden' });
    (await list()).flush(page([v, vacancy(2, { status: 'hidden' })]));
    await vi.waitFor(() => expect(store.total()).toBe(2));
    const done = store.update(v, { status: 'new' });
    http.expectOne('/api/vacancies/1').flush(vacancy(1));
    await done;
    expect(store.items().map((x) => x.id)).toEqual([2]);
    expect(store.total()).toBe(1);
  });

  it('a page past the end goes to the last one', async () => {
    const { list, router } = await setup('/?page=99');
    (await list()).flush({ ...page([]), total: 45, page: 99 });
    await vi.waitFor(() => {
      TestBed.tick();
      expect(router.url).toBe('/?page=3');
    });
    (await list()).flush({ ...page([vacancy(1)]), total: 45, page: 3 });
  });

  it('hiding the last vacancy of the last page goes one page back', async () => {
    const { store, http, list, router } = await setup('/?page=2');
    (await list()).flush({ ...page([vacancy(21)]), total: 21, page: 2 });
    await vi.waitFor(() => expect(store.items().length).toBe(1));
    void store.update(vacancy(21), { status: 'hidden' });
    http.expectOne('/api/vacancies/21').flush(vacancy(21, { status: 'hidden' }));
    await vi.waitFor(() => {
      TestBed.tick();
      expect(router.url).toBe('/');
    });
    (await list()).flush(page([vacancy(1)]));
  });

  it('only a page change scrolls to the top', async () => {
    const { store, list, router } = await setup();
    (await list()).flush(page([vacancy(1)]));
    const go = vi.spyOn(router, 'navigate');
    store.setPage(2);
    expect(go.mock.lastCall![1]!.scroll).toBe('after-transition');
    store.resetFilters();
    expect(go.mock.lastCall![1]!.scroll).toBe('manual');
  });
});
