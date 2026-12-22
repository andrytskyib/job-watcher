import { formatDate } from '@angular/common';
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { MatSnackBar } from '@angular/material/snack-bar';
import { ScrapeRun, SourceStatus } from '../api.service';
import { authInterceptor } from '../auth/auth.interceptor';
import { AuthStore } from '../auth/auth.store';
import { utc } from '../vacancies/vacancy-card';
import { SourceRow } from './sources.store';
import { SourcesPage, duration, when } from './sources.page';

const src = (name: string, over: Partial<SourceStatus> = {}): SourceStatus => ({
  name,
  scraper: 'DouScraper',
  enabled: true,
  enabled_in_config: true,
  last_run_at: null,
  last_status: null,
  last_error: null,
  next_run_at: null,
  ...over,
});
let id = 0;
const run = (source: string, over: Partial<ScrapeRun> = {}): ScrapeRun => ({
  id: ++id,
  source,
  started_at: '2026-12-01T10:00:00',
  finished_at: '2026-12-01T10:00:03',
  found_count: 12,
  new_count: 2,
  error: null,
  ...over,
});
const summary = (errors: Record<string, string> = {}) => ({
  per_source: { ok: { found: 3, new: 1 } },
  errors,
});

describe('SourcesPage', () => {
  async function render(role: 'admin' | 'user' = 'admin') {
    TestBed.configureTestingModule({
      imports: [SourcesPage],
      providers: [
        provideHttpClient(withInterceptors([authInterceptor])),
        provideHttpClientTesting(),
      ],
    });
    TestBed.inject(AuthStore).me.set({ id: 1, email: 'ann@x.io', role });
    const snack = vi.spyOn(TestBed.inject(MatSnackBar), 'open');
    const fixture = TestBed.createComponent(SourcesPage);
    const http = TestBed.inject(HttpTestingController);
    const el = fixture.nativeElement as HTMLElement;
    const settle = async () => {
      await fixture.whenStable();
      fixture.detectChanges();
    };
    TestBed.tick();
    const load = async (sources: SourceStatus[], runs: ScrapeRun[] = []) => {
      await new Promise((r) => setTimeout(r)); // a run's `finally` reloads a tick later
      TestBed.tick();
      http.expectOne('/api/sources').flush(sources);
      http.expectOne((r) => r.url === '/api/runs' && r.method === 'GET').flush(runs);
      await settle();
    };
    const row = (name: string) =>
      [...el.querySelectorAll<HTMLElement>('tbody tr')].find(
        (r) => r.querySelector('.name')!.textContent === name,
      )!;
    const button = (name: string, text: string) =>
      [...row(name).querySelectorAll<HTMLButtonElement>('button')].find((b) =>
        b.textContent!.includes(text),
      )!;
    const runAll = () =>
      [...el.querySelectorAll<HTMLButtonElement>('button')].find((b) =>
        b.textContent!.includes('Run all'),
      )!;
    const toggle = (name: string) => row(name).querySelector<HTMLInputElement>('[role="switch"]')!;
    return { http, el, settle, load, row, button, runAll, toggle, snack };
  }

  it('a normal user sees the health but no controls', async () => {
    const { el, load, row } = await render('user');
    await load([src('ok', { last_status: 'ok' }), src('off', { enabled: false })], [run('ok')]);
    expect(el.querySelectorAll('button, input')).toHaveLength(0);
    const cells = (name: string) =>
      [...row(name).querySelectorAll('td')].map((c) => c.textContent!.trim());
    expect(cells('ok').slice(1)).toEqual(['12 / 2', 'Yes']);
    expect(cells('off').slice(1)).toEqual(['—', 'No']);
    expect(row('ok').textContent).toContain('success');
    expect(el.textContent).toContain('managed by your admin');
    expect(el.textContent).not.toContain('Action');
  });

  it('demoted while the page is open: says so and drops the controls', async () => {
    const { el, http, load, button, toggle, snack } = await render();
    await load([src('ok')]);
    const refuse = async (url: string) => {
      http
        .expectOne((r) => r.url === url && r.method !== 'GET')
        .flush({ detail: 'admin_required' }, { status: 403, statusText: 'x' });
      await new Promise((r) => setTimeout(r)); // not settle: a refused run reloads the lists
      expect(snack.mock.lastCall![0]).toBe('Admins only');
    };
    toggle('ok').click();
    await refuse('/api/sources/ok');
    button('ok', 'Run now').click();
    await refuse('/api/sources/ok/run');
    for (const r of http.match('/api/auth/me')) r.flush({ id: 1, email: 'ann@x.io', role: 'user' });
    await load([src('ok')]);
    expect(el.querySelectorAll('button, input')).toHaveLength(0);
  });

  it('a normal user with no sources is pointed to the admin', async () => {
    const { el, load } = await render('user');
    await load([]);
    expect(el.textContent).toContain('No sources yet.');
    expect(el.textContent).toContain('Your admin adds them.');
  });

  it('shows last run, health warnings and locks yaml-disabled sources', async () => {
    const { el, load, row, button, toggle } = await render();
    expect(el.querySelector('[role="progressbar"]')).not.toBeNull();
    await load(
      [
        src('ok', { last_run_at: '2026-12-01T10:00:03', last_status: 'ok' }),
        src('broken', {
          last_run_at: '2026-12-01T10:00:03',
          last_status: 'error',
          last_error: 'HTTP 500',
        }),
        src('empty', { last_run_at: '2026-12-01T10:00:03', last_status: 'ok' }),
        src('fresh'),
        src('off', { enabled: false, enabled_in_config: false }),
      ],
      [
        run('ok'),
        run('broken', { error: 'HTTP 500', found_count: 0 }),
        run('broken', { error: 'HTTP 500', found_count: 0 }),
        run('broken'),
        run('empty', { found_count: 0, new_count: 0 }),
      ],
    );
    expect(el.querySelector('[role="progressbar"]')).toBeNull();
    expect(row('ok').textContent).toContain('success');
    expect(row('ok').textContent).toContain('3 s');
    expect(row('ok').textContent).toContain('12 / 2');
    expect(row('broken').textContent).toContain('error');
    expect(row('broken').textContent).toContain('HTTP 500');
    expect(row('broken').textContent).toContain('failed 2 runs in a row');
    expect(row('broken').querySelector('code')!.textContent).toBe('HTTP 500');
    expect(row('broken').textContent).toContain('0 / 2'); // a failed run still shows its counts
    expect(row('fresh').textContent).toContain('—');
    expect(row('off').textContent).toContain('disabled in sources.yaml');
    expect(row('off').classList).toContain('off');
    expect(row('empty').textContent).toContain('0 items found');
    expect(row('fresh').textContent).toContain('never run');
    expect(toggle('off').disabled).toBe(true);
    expect(toggle('off').getAttribute('aria-describedby')).toBe('yaml-off');
    expect(toggle('ok').getAttribute('aria-describedby')).toBeNull();
    expect(button('off', 'Run now').disabled).toBe(true);
    expect(button('ok', 'Run now').disabled).toBe(false);
  });

  it('shows an error state with retry, and an empty state', async () => {
    const { http, el, settle } = await render();
    http.expectOne('/api/sources').flush('boom', { status: 500, statusText: 'err' });
    http.expectOne((r) => r.url === '/api/runs').flush([]);
    await settle();
    expect(el.querySelector('[role="alert"]')!.textContent).toContain('Could not load sources');
    el.querySelector<HTMLButtonElement>('[role="alert"] button')!.click();
    TestBed.tick();
    http.expectOne('/api/sources').flush([]);
    await settle();
    expect(el.textContent).toContain('No sources configured');
  });

  it('a failed run history shows an alert with retry', async () => {
    const { http, el, settle } = await render();
    http.expectOne('/api/sources').flush([src('ok')]);
    http.expectOne('/api/runs?limit=200').flush('x', { status: 500, statusText: 'err' });
    await settle();
    const alert = el.querySelector('[role="alert"]')!;
    expect(alert.textContent).toContain('Could not load the run history');
    alert.querySelector('button')!.click();
    TestBed.tick();
    http.expectOne('/api/runs?limit=200').flush([]);
    await settle();
    expect(el.querySelector('[role="alert"]')).toBeNull();
  });

  it('Run now marks the source running, then reloads and reports', async () => {
    const { http, load, settle, row, button, runAll, snack } = await render();
    await load([src('ok'), src('other')]);
    button('ok', 'Run now').click();
    await settle();
    expect(row('ok').textContent).toContain('running');
    expect(row('other').textContent).toContain('never run');
    expect(button('other', 'Run now').disabled).toBe(true);
    expect(runAll().disabled).toBe(true);
    http.expectOne({ url: '/api/sources/ok/run', method: 'POST' }).flush(summary());
    await settle();
    expect(snack).toHaveBeenCalledWith('Run finished · 1 new', 'OK', { duration: 5000 });
    await load(
      [src('ok', { last_status: 'ok', last_run_at: '2026-12-01T10:00:03' }), src('other')],
      [run('ok')],
    );
    expect(row('ok').textContent).toContain('success');
  });

  it('Run all runs enabled sources and reports failures', async () => {
    const { http, load, settle, row, runAll, snack } = await render();
    await load([src('a'), src('b'), src('c', { enabled: false })]);
    runAll().click();
    await settle();
    expect(row('a').textContent).toContain('running');
    expect(row('c').textContent).not.toContain('running');
    http.expectOne({ url: '/api/runs', method: 'POST' }).flush(summary({ b: 'HTTP 500' }));
    await settle();
    expect(snack).toHaveBeenCalledWith('1 of 2 failed · 1 new', 'OK', { duration: 5000 });
    await load([src('a'), src('b'), src('c', { enabled: false })]);
    expect(row('a').textContent).not.toContain('running');
  });

  it('a 409 shows the server reason, other failures a generic message', async () => {
    const { http, load, button, snack } = await render();
    await load([src('ok')]);
    button('ok', 'Run now').click();
    http
      .expectOne('/api/sources/ok/run')
      .flush({ detail: 'Source is disabled' }, { status: 409, statusText: 'Conflict' });
    await load([src('ok')]);
    expect(snack).toHaveBeenCalledWith('Source is disabled', 'OK', { duration: 5000 });
    button('ok', 'Run now').click();
    http.expectOne('/api/sources/ok/run').flush('x', { status: 500, statusText: 'err' });
    await load([src('ok')]);
    expect(snack).toHaveBeenCalledWith('The run failed', 'OK', { duration: 5000 });
  });

  it('the toggle saves, and rolls back when the save fails', async () => {
    const { http, el, load, settle, toggle, button, runAll, snack } = await render();
    await load([src('ok')]);
    toggle('ok').click();
    await settle();
    expect(button('ok', 'Run now').disabled).toBe(true);
    // Until the save lands: still focusable for keyboard users, but a click is ignored.
    expect(toggle('ok').disabled).toBe(false);
    expect(toggle('ok').getAttribute('aria-disabled')).toBe('true');
    expect(el.querySelector('[role="progressbar"]')!.getAttribute('aria-label')).toBe('Saving');
    toggle('ok').click();
    await settle();
    expect(toggle('ok').checked).toBe(false);
    expect(runAll().disabled).toBe(true); // a run must see the saved state
    const req = http.expectOne({ url: '/api/sources/ok', method: 'PATCH' });
    expect(req.request.body).toEqual({ enabled: false });
    req.flush(src('ok', { enabled: false }));
    await settle();
    expect(toggle('ok').getAttribute('aria-disabled')).toBeNull();
    expect(runAll().disabled).toBe(false);
    expect(snack).toHaveBeenCalledWith('ok disabled', 'OK', { duration: 3000 });

    toggle('ok').click();
    await settle();
    http.expectOne('/api/sources/ok').flush('x', { status: 500, statusText: 'err' });
    await settle();
    expect(toggle('ok').checked).toBe(false);
    expect(snack).toHaveBeenCalledWith('Could not save the toggle of ok', 'OK', { duration: 5000 });
  });
});

describe('duration', () => {
  it('formats seconds and minutes; an unfinished run has none', () => {
    expect(duration(run('x', { finished_at: '2026-12-01T10:02:05' }))).toBe('2 min 5 s');
    expect(duration(run('x', { finished_at: null }))).toBe('');
  });
});

describe('when', () => {
  const row = (over: Partial<SourceRow>) =>
    ({ ...src('x'), failedInARow: 0, running: false, saving: false, ...over }) as SourceRow;
  it('says Today for a run today, the date otherwise', () => {
    const at = '2026-12-01T10:00:03';
    const r = row({ last_run_at: at, last: run('x') });
    // `now` built from the run's own local instant, so the check holds in any time zone.
    const local = new Date(utc(at));
    const soon = new Date(local.getTime() + 60_000);
    const later = new Date(local);
    later.setDate(later.getDate() + 4);
    const time = formatDate(local, 'HH:mm', 'en-US');
    expect(when(r, soon)).toBe(`Today ${time} · 3 s`);
    expect(when(r, later)).toBe(`${formatDate(local, 'MMM d', 'en-US')}, ${time} · 3 s`);
    expect(when(row({ running: true }))).toBe('started just now');
    expect(when(row({}))).toBe('');
  });
});
