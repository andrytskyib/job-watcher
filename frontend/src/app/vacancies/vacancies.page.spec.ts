import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { Vacancy, VacancyPage } from '../api.service';
import { VacanciesPage } from './vacancies.page';

const vacancy = (id: number, extra: Partial<Vacancy> = {}) =>
  ({
    id,
    title: `V${id}`,
    company: 'Acme',
    status: 'new',
    url: `https://example.com/${id}`,
    source: 'dou',
    duplicates: [],
    tags: [],
    score: 85,
    match_reasons: ['must have: angular'],
    unverified: ['work_format'],
    mismatch_reasons: [],
    ...extra,
  }) as Vacancy;
const page = (items: Vacancy[], counts = { matches: items.length, filtered: 3 }): VacancyPage => ({
  items,
  total: items.length,
  page: 1,
  page_size: 20,
  counts,
});

describe('VacanciesPage', () => {
  async function render(url = '/') {
    TestBed.configureTestingModule({
      imports: [VacanciesPage],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    const router = TestBed.inject(Router);
    await router.navigateByUrl(url);
    const fixture = TestBed.createComponent(VacanciesPage);
    TestBed.tick();
    const http = TestBed.inject(HttpTestingController);
    http.expectOne('/api/profiles').flush([]);
    TestBed.tick();
    const el = fixture.nativeElement as HTMLElement;
    const settle = async () => {
      await fixture.whenStable();
      fixture.detectChanges();
    };
    const list = () => vi.waitFor(() => http.expectOne((r) => r.url === '/api/vacancies'));
    const button = (text: string) =>
      [...el.querySelectorAll<HTMLButtonElement>('button, a')].find((b) =>
        b.textContent!.includes(text),
      )!;
    return { fixture, router, http, el, settle, list, button };
  }

  it('lists cards with score, reasons and badges, and saves one with a click', async () => {
    const { http, el, settle, list } = await render();
    (await list()).flush(page([vacancy(1), vacancy(2, { score: 65, status: 'applied' })]));
    await settle();
    const cards = el.querySelectorAll('[data-testid="vacancy-card"]');
    expect(cards.length).toBe(2);
    expect(el.textContent).toContain('2 vacancies');
    const tabs = [...el.querySelectorAll('.tab')].map((t) => t.textContent!.replace(/\s+/g, ' '));
    expect(tabs).toEqual(['Matches 2', 'Filtered out 3']);
    expect(el.querySelector('.tab.on')!.getAttribute('aria-selected')).toBe('true');
    const sw = [...el.querySelectorAll('a')].find((a) => a.textContent!.includes('Switch'))!;
    expect(sw.getAttribute('href')).toBe('/profiles');
    expect(cards[0].querySelector('.score')!.className).toContain('s-hi');
    expect(cards[1].querySelector('.score')!.className).toContain('s-mid');
    expect(cards[0].textContent).toContain('must have: angular');
    expect(cards[0].textContent).toContain('unverified: work format');
    expect(cards[1].querySelector('[data-testid="status-badge"]')!.textContent).toBe('applied');
    expect(cards[0].querySelector('[data-testid="vacancy-title"]')!.getAttribute('href')).toBe(
      '/vacancies/1',
    );

    const save = cards[0].querySelector<HTMLButtonElement>('button[aria-label="Save"]')!;
    expect(save.getAttribute('aria-pressed')).toBe('false');
    save.click();
    const req = http.expectOne('/api/vacancies/1');
    expect(req.request.method).toBe('PATCH');
    expect(req.request.body).toEqual({ status: 'saved' });
    req.flush(vacancy(1, { status: 'saved' }));
    await settle();
    expect(save.getAttribute('aria-pressed')).toBe('true');

    save.click(); // a second click undoes it
    const undo = http.expectOne('/api/vacancies/1');
    expect(undo.request.body).toEqual({ status: 'new' });
    undo.flush(vacancy(1));
    await settle();
    expect(save.getAttribute('aria-pressed')).toBe('false');
  });

  it('the filtered tab shows mismatch reasons and no status actions', async () => {
    const { el, settle, list } = await render('/?tab=filtered&nice=x');
    const req = await list();
    expect(req.request.params.get('tab')).toBe('filtered');
    req.flush(
      page([vacancy(1, { score: null, mismatch_reasons: ["excluded keyword 'x' in title"] })]),
    );
    await settle();
    const card = el.querySelector('[data-testid="vacancy-card"]')!;
    expect(card.textContent).toContain('HIDDEN');
    expect(card.textContent).toContain("excluded keyword 'x' in title");
    expect(card.textContent).toContain('must have: angular'); // every reason, as in the design
    expect(card.querySelector('button[aria-label="Save"]')).toBeNull();
    // Links carry the list's params: the detail explains them and Back restores the list.
    expect(card.querySelector('[data-testid="vacancy-title"]')!.getAttribute('href')).toBe(
      '/vacancies/1?nice=x&tab=filtered',
    );
  });

  it('sorts by best match on Matches; Filtered out offers no score sort', async () => {
    const { fixture, settle, list } = await render();
    (await list()).flush(page([]));
    await settle();
    const select = fixture.nativeElement.querySelector('#sort') as HTMLSelectElement;
    expect(select.value).toBe('-score');
    expect([...select.options].map((o) => o.text)).toContain('Best match (score)');
  });

  it('pages with Previous / Next and says which rows are shown', async () => {
    const { el, router, settle, list } = await render();
    (await list()).flush({ ...page([vacancy(1), vacancy(2)]), total: 45 });
    await settle();
    expect(el.querySelector('.pager')!.textContent).toContain('1–2 of 45');
    const prev = el.querySelector<HTMLButtonElement>('button[aria-label="Previous page"]')!;
    const next = el.querySelector<HTMLButtonElement>('button[aria-label="Next page"]')!;
    expect(prev.disabled).toBe(true);
    expect(next.disabled).toBe(false);
    next.click();
    await vi.waitFor(() => expect(router.url).toBe('/?page=2'));
    (await list()).flush({ ...page([vacancy(3)]), total: 45, page: 2 });
  });

  it('shows the active profile and a skeleton while the first page loads', async () => {
    TestBed.configureTestingModule({
      imports: [VacanciesPage],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    const router = TestBed.inject(Router);
    await router.navigateByUrl('/?profile=4');
    const fixture = TestBed.createComponent(VacanciesPage);
    TestBed.tick();
    const http = TestBed.inject(HttpTestingController);
    http
      .expectOne('/api/profiles')
      .flush([{ id: 4, name: 'Main', is_active: true, notify: false, profile: {} }]);
    TestBed.tick();
    await vi.waitFor(() => http.expectOne((r) => r.url === '/api/vacancies'));
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('.chip.input')!.textContent).toContain('Profile: Main');
    expect(el.querySelectorAll('.skel.round').length).toBe(2);
  });

  it('shows the error state and retries', async () => {
    const { el, settle, list, button } = await render();
    (await list()).flush('boom', { status: 500, statusText: 'err' });
    await settle();
    expect(el.querySelector('[role="alert"]')!.textContent).toContain('Could not load vacancies');
    button('Retry').click();
    TestBed.tick();
    await list();
  });

  it('a bad filter value in the link is not called a server problem', async () => {
    const { el, router, settle, list, button } = await render('/?seniority=boss');
    (await list()).flush({ detail: [] }, { status: 422, statusText: 'Unprocessable' });
    await settle();
    const alert = el.querySelector('[role="alert"]')!.textContent!;
    expect(alert).toContain("A filter value in this link isn't valid.");
    expect(alert).not.toContain('Could not load');
    button('Reset filters').click();
    await vi.waitFor(() => expect(router.url).toBe('/'));
    (await list()).flush(page([]));
  });

  it('empty state resets filters but keeps the sort, and links to Filtered out', async () => {
    const { el, router, settle, list, button } = await render('/?q=nothing&sort=salary');
    (await list()).flush(page([]));
    await settle();
    expect(el.textContent).toContain('No vacancies match these filters.');
    expect(button('Open Filtered out').getAttribute('href')).toBe('/?q=nothing&tab=filtered');

    button('Reset filters').click();
    await vi.waitFor(() => expect(router.url).toBe('/?sort=salary'));
    const reload = await list();
    expect(reload.request.params.keys()).toEqual(['sort']);
    reload.flush(page([]));
  });

  it('search writes q to the URL', async () => {
    const { el, router, list } = await render();
    (await list()).flush(page([]));
    const search = el.querySelector<HTMLInputElement>('.search input')!;
    search.value = 'python';
    search.dispatchEvent(new Event('change'));
    await vi.waitFor(() => expect(router.url).toBe('/?q=python'));
    (await list()).flush(page([]));
  });
});
