import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { Profile, ScrapeRun, SourceStatus, Summary } from '../api.service';
import { DashboardPage, result, started } from './dashboard.page';

const summary = (over: Partial<Summary> = {}): Summary => ({
  by_source: { dou: 18, djinni: 6, linkedin: 1 },
  by_status: { new: 20, saved: 1, applied: 1, interview: 1, rejected: 0, hidden: 2 },
  new_24h: 22,
  ...over,
});
const src = (name: string, over: Partial<SourceStatus> = {}): SourceStatus => ({
  name,
  scraper: 'DouScraper',
  enabled: true,
  enabled_in_config: true,
  last_run_at: '2026-12-01T10:00:03',
  last_status: 'ok',
  last_error: null,
  ...over,
});
const run = (over: Partial<ScrapeRun> = {}): ScrapeRun => ({
  id: 1,
  source: 'dou-frontend',
  started_at: '2026-12-01T10:00:00',
  finished_at: '2026-12-01T10:00:14',
  found_count: 40,
  new_count: 3,
  error: null,
  ...over,
});
const profile = {
  id: 7,
  name: 'Angular remote',
  is_active: true,
  notify: false,
  profile: { must_have: { keywords: ['angular'], mode: 'any' } },
} as unknown as Profile;
const page = (matches: number, filtered: number) => ({
  items: [],
  total: matches,
  page: 1,
  page_size: 1,
  counts: { matches, filtered },
});

describe('DashboardPage', () => {
  async function render() {
    TestBed.configureTestingModule({
      imports: [DashboardPage],
      providers: [provideHttpClient(), provideHttpClientTesting(), provideRouter([])],
    });
    const fixture = TestBed.createComponent(DashboardPage);
    const http = TestBed.inject(HttpTestingController);
    const el = fixture.nativeElement as HTMLElement;
    const settle = async () => {
      await fixture.whenStable();
      fixture.detectChanges();
    };
    TestBed.tick();
    /** The four base requests, then the two list calls that wait on the profiles. */
    const load = async (
      sum: unknown,
      profiles: Profile[] = [],
      sources: SourceStatus[] = [],
      runs: ScrapeRun[] = [],
    ) => {
      const fail = { status: 500, statusText: 'err' };
      http.expectOne('/api/vacancies/summary').flush(sum as object, sum === 'x' ? fail : {});
      http.expectOne('/api/profiles').flush(profiles);
      http.expectOne('/api/sources').flush(sources);
      http.expectOne('/api/runs?limit=8').flush(runs);
      await new Promise((r) => setTimeout(r)); // the profiles reach the store a task later
      TestBed.tick();
      return http.match((r) => r.url === '/api/vacancies');
    };
    const group = (name: string) =>
      el.querySelector<HTMLElement>(`[role="group"][aria-label="${name}"]`)!;
    return { http, el, settle, group, load };
  }

  it('shows tiles, counts, links and recent runs', async () => {
    const { el, settle, group, load } = await render();
    expect(el.querySelector('[role="progressbar"]')).not.toBeNull();
    const lists = await load(
      summary(),
      [profile],
      [
        src('dou-frontend'),
        src('dou-backend', { last_status: 'error' }),
        src('off', { enabled: false, last_status: 'error' }),
      ],
      [run(), run({ id: 2, error: 'HTTP 500', found_count: 0, new_count: 0 })],
    );
    expect(lists.map((r) => r.request.params.toString())).toEqual([
      'profile=7&must=angular&page_size=1',
      'profile=7&must=angular&days=1&sort=-date&page_size=1',
    ]);
    lists[0].flush(page(19, 4));
    lists[1].flush(page(17, 5));
    await settle();

    expect(el.querySelector('[role="progressbar"]')).toBeNull();
    expect(group('New in 24h').textContent).toContain('22');
    expect(group('New in 24h').textContent).toContain('of them 17 match your profile');
    expect(group('New in 24h').querySelector('a')!.getAttribute('href')).toBe(
      '/vacancies?profile=7&must=angular&days=1&sort=-date',
    );
    const m = group('Matches · Angular remote');
    expect(m.textContent).toContain('19');
    expect(m.textContent).toContain('4 filtered out');
    expect(group('In pipeline').textContent).toContain('3');
    expect(group('In pipeline').textContent).toContain('1 saved · 1 applied · 1 interview');
    expect(group('Source health').textContent).toContain('1 / 2');
    expect(group('Source health').textContent).toContain('dou-backend failed last run');
    expect(group('dou').textContent).toContain('18');
    expect(group('dou').querySelector<HTMLElement>('.hbar i')!.style.width).toBe('72%');
    expect(group('linkedin').textContent).toContain('(email alerts)');
    expect(group('hidden').textContent).toContain('2');
    expect(group('saved').querySelector('a')!.getAttribute('href')).toBe('/vacancies?status=saved');
    const rows = el.querySelectorAll('tbody tr');
    expect(rows.length).toBe(2);
    expect(rows[0].textContent).toContain('14 s');
    expect(rows[0].textContent).toContain('40 / 3');
    expect(rows[0].textContent).toContain('success');
    expect(rows[1].textContent).toContain('HTTP 500');
  });

  it('without an active profile counts everything but hidden, and shows an empty state', async () => {
    const { el, settle, group, load } = await render();
    const lists = await load(summary({ by_source: {} }));
    expect(lists[0].request.params.toString()).toBe('page_size=1');
    lists.forEach((r) => r.flush(page(0, 0)));
    await settle();
    expect(el.textContent).toContain('Nothing collected yet');
    expect(el.querySelector('a.btn')!.getAttribute('href')).toBe('/sources');
    expect(group('New in 24h')).toBeNull();
    expect(el.textContent).not.toContain('match your profile');
  });

  it('shows an error state with retry', async () => {
    const { el, settle, load } = await render();
    (await load('x')).forEach((r) => r.flush(page(0, 0)));
    await settle();
    const alert = el.querySelector('[role="alert"]')!;
    expect(alert.textContent).toContain('Could not load the dashboard');
    alert.querySelector('button')!.click();
    TestBed.tick();
    const again = await load(summary());
    expect(again.length).toBe(2); // once, not again when the equal profiles arrive
    again.forEach((r) => r.flush(page(0, 0)));
    await settle();
    expect(el.querySelector('[role="alert"]')).toBeNull();
    expect(el.textContent).toContain('No runs yet');
  });

  it('labels a run and its start time', () => {
    expect(result(run({ finished_at: null })).label).toBe('running');
    expect(result(run({ found_count: 0 })).label).toBe('0 items found');
    // The API sends naive UTC; "today" is the viewer's local day.
    const at = '2026-11-01T10:00:00';
    const same = new Date(Date.parse(at + 'Z'));
    expect(started(at, same)).toMatch(/^Today /);
    expect(started(at, new Date(same.getTime() + 30 * 864e5))).toMatch(
      /^[A-Z][a-z]{2} \d+, \d\d:\d\d$/,
    );
  });
});
