import { provideHttpClient } from '@angular/common/http';
import {
  HttpTestingController,
  TestRequest,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { provideRouter } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { of } from 'rxjs';
import { Profile, VacancyDetail, FilterResult } from '../api.service';
import { AuthStore } from '../auth/auth.store';
import { toProfile } from '../vacancies/profile-params';
import { VacancyDetailPage } from './vacancy-detail.page';

const detail = (extra: Partial<VacancyDetail> = {}): VacancyDetail =>
  ({
    id: 7,
    title: 'Angular Developer',
    company: 'Acme',
    location: 'Kyiv',
    work_format: null,
    status: 'new',
    url: 'https://dou.ua/7',
    source: 'dou',
    duplicates: [{ id: 8, source: 'djinni', url: 'https://djinni.co/8' }],
    tags: ['angular'],
    description: '<b>Build</b> things',
    notes: '',
    first_seen_at: '2026-12-01T00:00:00Z',
    published_at: null,
    decision: {
      visible: true,
      score: 82,
      profile: 'Main',
      evaluated_at: '2026-12-01T10:00:00Z',
      results: [
        { filter: 'must_have', hard: true, verdict: 'MATCH', reason: 'has angular' },
        { filter: 'work_format', hard: true, verdict: 'UNKNOWN', reason: 'not stated' },
        { filter: 'nice_to_have', hard: false, verdict: 'MISMATCH', reason: 'no rxjs' },
      ],
    },
    ...extra,
  }) as VacancyDetail;
const profile = (id: number, q = {}): Profile => ({
  id,
  name: `P${id}`,
  is_active: false,
  notify: false,
  profile: toProfile(q),
});

describe('VacancyDetailPage', () => {
  async function render(url = '/vacancies/7', profiles: Profile[] = []) {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([{ path: 'vacancies/:id', component: VacancyDetailPage }]),
        provideHttpClient(),
        provideHttpClientTesting(),
      ],
    });
    const snack = vi.spyOn(TestBed.inject(MatSnackBar), 'open');
    const harness = await RouterTestingHarness.create(url);
    const http = TestBed.inject(HttpTestingController);
    TestBed.tick();
    http.expectOne('/api/profiles').flush(profiles);
    // A bad id never asks the API.
    const bad = !/^\/vacancies\/\d+/.test(url);
    if (bad) http.expectNone((r) => r.url.startsWith('/api/vacancies/'));
    const req: TestRequest | undefined = bad
      ? undefined
      : http.expectOne((r) => r.url === '/api/vacancies/7');
    const settle = async () => {
      await harness.fixture.whenStable();
      harness.fixture.detectChanges();
    };
    const el = harness.routeNativeElement!;
    const page = () => harness.routeDebugElement!.componentInstance as VacancyDetailPage;
    return { http, req, el, settle, snack, page };
  }

  it('shows the vacancy, the decision trace and the description as text', async () => {
    const { req, el, settle } = await render('/vacancies/7?must=angular&profile=1&tab=filtered', [
      profile(1, { must: ['angular'] }),
    ]);
    expect(req!.request.params.getAll('must')).toEqual(['angular']);
    expect(req!.request.params.has('tab')).toBe(false); // only the working copy is evaluated
    req!.flush(detail());
    await settle();
    expect(el.querySelector('h1')!.textContent).toBe('Angular Developer');
    expect(el.textContent).toContain('Why it is shown');
    expect(el.textContent).toContain('Visible · no hard MISMATCH');
    expect(el.textContent).toContain('Profile “Main”');
    expect(el.textContent).not.toContain('unsaved changes');
    const rows = [...el.querySelectorAll('tbody tr')].map((r) => r.textContent!.trim());
    expect(rows[0]).toContain('must have'); // named as on the card, not the raw key
    expect(el.querySelectorAll('tbody tr')[1].querySelector('.chip.unv')!.textContent).toBe(
      'UNKNOWN',
    );
    expect(rows[2]).toContain('score only');
    expect(el.querySelector('[data-testid="vacancy-description"]')!.textContent).toBe(
      '<b>Build</b> things',
    );
    expect(el.querySelectorAll('[data-testid="source-link"]').length).toBe(2);
    const open = el.querySelector<HTMLAnchorElement>('[data-testid="open-original"]')!;
    expect(open.textContent).toContain('Open original on');
    expect([open.target, open.rel]).toEqual(['_blank', 'noopener noreferrer']);
    expect(el.querySelector('a.back')!.getAttribute('href')).toBe(
      '/vacancies?must=angular&profile=1&tab=filtered',
    );
  });

  it('without profile params, explains the active profile and keeps the view params', async () => {
    const { req, el, settle } = await render('/vacancies/7?tab=filtered&page=2', [profile(1)]);
    expect(req!.request.params.keys()).toEqual([]);
    req!.flush(detail());
    await settle();
    expect(el.textContent).not.toContain('unsaved changes');
    expect(el.querySelector('a.back')!.getAttribute('href')).toBe('/vacancies?page=2&tab=filtered');
  });

  it('flags a working copy that differs from the base profile', async () => {
    const { req, el, settle } = await render('/vacancies/7?must=react&profile=1', [
      profile(1, { must: ['angular'] }),
    ]);
    req!.flush(detail({ decision: { ...detail().decision, visible: false, results: [] } }));
    await settle();
    expect(el.textContent).toContain('unsaved changes');
    expect(el.textContent).toContain('Why it is hidden');
    expect(el.textContent).toContain('HIDDEN');
    expect(el.textContent).toContain('No filters are configured');
  });

  it('shows the stored status in the status select', async () => {
    const { req, el, settle } = await render();
    req!.flush({ ...detail(), status: 'applied' });
    await settle();
    expect(el.querySelector<HTMLSelectElement>('#status')!.value).toBe('applied');
  });

  it('links only http(s) postings: no "Open original" for any other scheme', async () => {
    const { req, el, settle } = await render();
    req!.flush(
      detail({
        url: 'javascript:alert(1)',
        duplicates: [{ id: 9, source: 'djinni', url: 'https://djinni.co/9' }],
      }),
    );
    await settle();
    expect(el.querySelector('[data-testid="open-original"]')).toBeNull();
    const links = el.querySelectorAll('[data-testid="source-link"]');
    expect([...links].map((a) => a.getAttribute('href'))).toEqual(['https://djinni.co/9']);
  });

  it('names the hard filters that hide it', async () => {
    const { req, el, settle } = await render();
    const results: FilterResult[] = [
      { filter: 'salary', hard: true, verdict: 'MISMATCH', reason: 'too low' },
      { filter: 'work_format', hard: true, verdict: 'MISMATCH', reason: 'office' },
      { filter: 'nice_to_have', hard: false, verdict: 'MISMATCH', reason: 'no rxjs' },
    ];
    req!.flush(detail({ decision: { ...detail().decision, visible: false, results } }));
    await settle();
    expect(el.querySelector('.chip.miss')!.textContent).toContain(
      'hard MISMATCH on salary, work format',
    );
  });

  it('saves notes and status, keeping the decision', async () => {
    const { http, req, el, settle, snack } = await render();
    req!.flush(detail());
    await settle();
    el.querySelector<HTMLTextAreaElement>('textarea')!.value = 'call back';
    [...el.querySelectorAll<HTMLButtonElement>('button')]
      .find((b) => b.textContent!.includes('Save notes'))!
      .click();
    const patch = http.expectOne('/api/vacancies/7');
    expect(patch.request.body).toEqual({ notes: 'call back' });
    patch.flush({ ...detail(), notes: 'call back', decision: undefined });
    await vi.waitFor(() =>
      expect(snack).toHaveBeenCalledWith('Notes saved', 'OK', expect.anything()),
    );

    const save = el.querySelector<HTMLButtonElement>('button[aria-pressed]')!;
    expect(save.textContent).toContain('Save');
    save.click();
    http.expectOne('/api/vacancies/7').flush({ ...detail(), status: 'saved' });
    await settle();
    expect(save.getAttribute('aria-pressed')).toBe('true');
    expect(el.textContent).toContain('Why it is shown');

    save.click(); // a second click undoes it
    const undo = http.expectOne('/api/vacancies/7');
    expect(undo.request.body).toEqual({ status: 'new' });
    undo.flush('no', { status: 500, statusText: 'err' });
    await vi.waitFor(() =>
      expect(snack).toHaveBeenCalledWith('Could not update the vacancy', 'OK', expect.anything()),
    );
  });

  it('asks before leaving with an unsaved note, and a status change keeps the text', async () => {
    const { http, req, el, settle, page } = await render();
    TestBed.inject(AuthStore).me.set({ id: 1, email: 'ann@x.io', role: 'user' });
    req!.flush(detail());
    await settle();
    const closes = () => {
      const e = new Event('beforeunload', { cancelable: true });
      window.dispatchEvent(e);
      return e.defaultPrevented;
    };
    expect([await page().canLeave(), closes()]).toEqual([true, false]);

    const notes = el.querySelector<HTMLTextAreaElement>('textarea')!;
    notes.value = 'call back';
    el.querySelector<HTMLButtonElement>('button[aria-pressed]')!.click();
    http.expectOne('/api/vacancies/7').flush({ ...detail(), status: 'saved' });
    await settle();
    expect(notes.value).toBe('call back');
    expect(closes()).toBe(true);

    const answers = [undefined, true];
    const open = vi
      .spyOn(TestBed.inject(MatDialog), 'open')
      .mockImplementation(() => ({ afterClosed: () => of(answers.shift()) }) as never);
    expect([await page().canLeave(), await page().canLeave()]).toEqual([false, true]);
    expect(open).toHaveBeenCalledTimes(2);

    TestBed.inject(AuthStore).me.set(null); // signed out: nothing to save it with
    expect(await page().canLeave()).toBe(true);
  });

  it('a non-numeric id is not found without asking the API', async () => {
    const { el, settle } = await render('/vacancies/abc');
    await settle();
    expect(el.textContent).toContain('Vacancy not found');
  });

  it('says when the vacancy does not exist, and offers a retry on other errors', async () => {
    const a = await render();
    a.req!.flush('gone', { status: 404, statusText: 'Not Found' });
    await a.settle();
    expect(a.el.textContent).toContain('Vacancy not found');
    TestBed.resetTestingModule();

    const b = await render();
    b.req!.flush('boom', { status: 500, statusText: 'err' });
    await b.settle();
    expect(b.el.querySelector('[role="alert"]')!.textContent).toContain('Could not load');
    [...b.el.querySelectorAll<HTMLButtonElement>('button')]
      .find((x) => x.textContent!.includes('Retry'))!
      .click();
    TestBed.tick();
    b.http.expectOne((r) => r.url === '/api/vacancies/7');
  });
});
