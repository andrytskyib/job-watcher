import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { provideRouter } from '@angular/router';
import { of } from 'rxjs';
import { Profile } from '../api.service';
import { toProfile } from '../vacancies/profile-params';
import { ProfilesPage, summary } from './profiles.page';

const profile = (id: number, extra: Partial<Profile> = {}): Profile => ({
  id,
  name: `P${id}`,
  is_active: false,
  notify: false,
  profile: toProfile({}),
  stats: { matches: 4, filtered_out: 2, new_24h: 1 },
  ...extra,
});

describe('summary', () => {
  it('lists configured rules only', () => {
    expect(summary(toProfile({}))).toEqual([]);
    expect(summary(toProfile({ must: ['a', 'b'], remote_ok: true, office_ok: false }))).toEqual([
      'must: a, b',
      'remote, hybrid',
    ]);
    expect(
      summary(
        toProfile({
          categories: ['frontend'],
          must_mode: 'all',
          must: ['Angular'],
          nice: ['NgRx'],
          hybrid_ok: true,
          remote_ok: false,
          office_ok: false,
          locations: ['Kyiv'],
          seniority: ['senior'],
          employment_type: ['b2b'],
          salary_min: 4000,
          english: 'B2',
          exclude_kw: ['gambling'],
          blacklist: ['Shady'],
          whitelist: ['Good'],
          domains: ['crypto'],
          days: 14,
          agency: 'hide',
          relocation: 'hide',
        }),
      ),
    ).toEqual([
      'frontend',
      'must all: Angular',
      'nice: NgRx',
      'hybrid in Kyiv',
      'senior',
      'b2b',
      '≥ $4,000 / mo',
      'English B2',
      'excl. gambling',
      'block: Shady',
      'boost: Good',
      'no crypto',
      'max age 14 days',
      'agencies: hide',
      'no relocation',
    ]);
    expect(summary(toProfile({ salary_min: 100, currency: 'EUR', period: 'hour' }))).toEqual([
      '≥ 100 EUR / h',
    ]);
  });
});

describe('ProfilesPage', () => {
  async function render(dialogResult: unknown = undefined) {
    TestBed.configureTestingModule({
      imports: [ProfilesPage],
      providers: [
        provideRouter([]),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: MatDialog, useValue: { open: () => ({ afterClosed: () => of(dialogResult) }) } },
      ],
    });
    const snack = vi.spyOn(TestBed.inject(MatSnackBar), 'open');
    const fixture = TestBed.createComponent(ProfilesPage);
    const http = TestBed.inject(HttpTestingController);
    TestBed.tick();
    const el = fixture.nativeElement as HTMLElement;
    const settle = async () => {
      await fixture.whenStable();
      fixture.detectChanges();
    };
    const load = async (list: Profile[], telegram = true) => {
      for (const r of http.match('/api/profiles/telegram')) r.flush({ configured: telegram });
      http.expectOne('/api/profiles').flush(list);
      await settle();
    };
    const reload = async (list: Profile[]) => {
      const req = await vi.waitFor(() => {
        TestBed.tick();
        const r = http.match((x) => x.method === 'GET' && x.url === '/api/profiles')[0];
        if (!r) throw new Error('profiles not reloaded yet');
        return r;
      });
      req.flush(list);
      await settle();
    };
    const button = (text: string) =>
      [...el.querySelectorAll<HTMLElement>('button, a')].find(
        (b) => b.getAttribute('aria-label') === text || b.textContent!.trim().endsWith(text),
      )!;
    return { http, el, settle, load, reload, button, snack };
  }

  it('shows the Telegram notice only when the bot is not configured', async () => {
    for (const configured of [false, true]) {
      TestBed.resetTestingModule();
      const { el, load } = await render();
      await load([profile(1)], configured);
      const note = el.querySelector('[data-testid="telegram-off"]');
      expect(note === null).toBe(configured);
      if (note) expect(note.textContent).toContain('TELEGRAM_BOT_TOKEN');
    }
  });

  it('lists profiles with the active one checked, rules, stats and an Edit link', async () => {
    const { el, load } = await render();
    await load([
      profile(1, { is_active: true, profile: toProfile({ must: ['angular'] }) }),
      profile(2, { notify: true }),
    ]);
    const radios = el.querySelectorAll<HTMLInputElement>('input[type="radio"]');
    expect([...radios].map((r) => r.checked)).toEqual([true, false]);
    expect(radios[0].getAttribute('aria-label')).toBe('Make P1 active');
    expect(el.textContent).toContain('must: angular');
    expect(el.textContent).toContain('No rules: shows everything');
    expect(el.querySelector('section.card.elev h2')!.textContent).toBe('P1');
    expect(el.textContent).toContain('4 matches · 2 filtered out · 1 new in 24h');
    const edit = el.querySelector('a[aria-label="Edit P1"]')!;
    expect(edit.getAttribute('href')).toBe('/vacancies?profile=1&must=angular');
    const toggles = el.querySelectorAll<HTMLInputElement>('input[role="switch"]');
    expect(toggles[0].getAttribute('aria-label')).toBe('Telegram for P1, one message per run');
    expect([...toggles].map((t) => t.checked)).toEqual([false, true]);
  });

  it('activates, toggles Telegram and duplicates through the API', async () => {
    const { http, el, load, reload, button } = await render();
    const list = [profile(1, { is_active: true }), profile(2)];
    await load(list);

    el.querySelectorAll<HTMLInputElement>('input[type="radio"]')[1].click();
    const act = http.expectOne('/api/profiles/2');
    expect(act.request.body).toEqual({ is_active: true });
    act.flush(profile(2, { is_active: true }));
    await reload(list);

    el.querySelector<HTMLInputElement>('input[role="switch"]')!.click();
    const notify = http.expectOne('/api/profiles/1');
    expect(notify.request.body).toEqual({ notify: true });
    notify.flush(profile(1));
    await reload(list);

    button('Duplicate P1').click();
    const dup = http.expectOne((r) => r.method === 'POST');
    expect(dup.request.body).toEqual({ name: 'P1 copy', profile: list[0].profile });
    dup.flush(profile(3));
    await reload(list);
  });

  it('duplicates under the first free name', async () => {
    const { http, load, button } = await render();
    await load([profile(1), profile(2, { name: 'P1 copy' }), profile(3, { name: 'P1 copy 2' })]);
    button('Duplicate P1').click();
    const dup = http.expectOne((r) => r.method === 'POST');
    expect(dup.request.body.name).toBe('P1 copy 3');
    dup.flush(profile(4));
  });

  it('creates a profile named in the dialog', async () => {
    const { http, load, reload, button } = await render('Python jobs');
    await load([]);
    button('New profile').click();
    const req = await vi.waitFor(() => http.expectOne((r) => r.method === 'POST'));
    expect(req.request.body).toEqual({ name: 'Python jobs' });
    req.flush(profile(1));
    await reload([profile(1)]);
  });

  it('deletes after confirming; a failure says so', async () => {
    const a = await render(true);
    await a.load([profile(1)]);
    a.button('Delete P1').click();
    const del = await vi.waitFor(() => a.http.expectOne((r) => r.method === 'DELETE'));
    expect(del.request.url).toBe('/api/profiles/1');
    del.flush(null, { status: 204, statusText: 'No Content' });
    await a.reload([]);
    expect(a.el.textContent).toContain('No saved profiles');
    TestBed.resetTestingModule();

    const b = await render(undefined);
    await b.load([profile(1)]);
    b.button('Delete P1').click();
    await b.settle();
    b.http.expectNone((r) => r.method === 'DELETE');
    TestBed.resetTestingModule();

    const c = await render(true);
    await c.load([profile(1)]);
    c.button('Delete P1').click();
    (await vi.waitFor(() => c.http.expectOne((r) => r.method === 'DELETE'))).flush('no', {
      status: 500,
      statusText: 'err',
    });
    await vi.waitFor(() =>
      expect(c.snack).toHaveBeenCalledWith(
        'Could not update the profiles',
        'OK',
        expect.anything(),
      ),
    );
  });

  it('shows the error state and retries', async () => {
    const { http, el, settle, reload, button } = await render();
    http.expectOne('/api/profiles/telegram').flush({ configured: true });
    http.expectOne('/api/profiles').flush('boom', { status: 500, statusText: 'err' });
    await settle();
    expect(el.querySelector('[role="alert"]')!.textContent).toContain('Could not load');
    button('Retry').click();
    await reload([]);
    expect(el.textContent).toContain('No saved profiles');
    expect(button('Set filters').getAttribute('href')).toBe('/vacancies');
  });
});
