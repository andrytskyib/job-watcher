import { By } from '@angular/platform-browser';
import { MatSelect } from '@angular/material/select';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { Vacancy } from '../api.service';
import { VacanciesPage, salary } from './vacancies.page';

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
    ...extra,
  }) as Vacancy;

describe('salary', () => {
  it('formats ranges, single values and missing data', () => {
    expect(salary(vacancy(1, { salary_min: 1000, salary_max: 2000, salary_currency: 'USD' }))).toBe(
      '1000–2000 USD',
    );
    expect(salary(vacancy(1, { salary_min: 1500, salary_max: 1500 }))).toBe('1500');
    expect(salary(vacancy(1, { salary_max: 3000, salary_currency: 'EUR' }))).toBe('3000 EUR');
    expect(salary(vacancy(1))).toBeNull();
  });
});

describe('VacanciesPage', () => {
  afterEach(() => TestBed.inject(HttpTestingController).verify());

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
    const el = fixture.nativeElement as HTMLElement;
    const settle = async () => {
      await fixture.whenStable();
      fixture.detectChanges();
    };
    return { fixture, router, http, el, settle };
  }

  it('lists vacancies and saves one with a click', async () => {
    const { http, el, settle } = await render();
    http
      .expectOne((r) => r.url === '/api/vacancies')
      .flush({
        items: [vacancy(1), vacancy(2)],
        total: 2,
        page: 1,
        page_size: 20,
        counts: { matches: 2, filtered: 0 },
      });
    await settle();
    expect(el.querySelectorAll('mat-card').length).toBe(2);
    expect(el.textContent).toContain('2 vacancies');

    el.querySelector<HTMLButtonElement>('button[aria-label="Save"]')!.click();
    const req = http.expectOne('/api/vacancies/1');
    expect(req.request.method).toBe('PATCH');
    expect(req.request.body).toEqual({ status: 'saved' });
    req.flush(vacancy(1, { status: 'saved' }));
    await settle();
    expect(el.querySelector('mat-card')!.textContent).toContain('saved');
  });

  it('sorts by best match unless a sort is chosen', async () => {
    const { http, fixture, settle } = await render();
    http
      .expectOne((r) => r.url === '/api/vacancies')
      .flush({ items: [], total: 0, page: 1, page_size: 20, counts: { matches: 0, filtered: 0 } });
    await settle();
    const select = fixture.debugElement.query(By.css('.sort mat-select'))
      .componentInstance as MatSelect;
    expect(select.value).toBe('-score');
    expect(select.options.map((o) => o.viewValue)).toContain('Best match');
  });

  it('opens the detail drawer and saves notes', async () => {
    const { http, el, settle } = await render();
    http
      .expectOne((r) => r.url === '/api/vacancies')
      .flush({ items: [vacancy(7, { description: 'Build things' })], total: 1 });
    await settle();

    el.querySelector<HTMLAnchorElement>('mat-card-title a')!.click();
    await settle();
    expect(el.querySelector('.drawer h2')!.textContent).toBe('V7');
    expect(el.querySelector('.description')!.textContent).toContain('Build things');

    el.querySelector<HTMLTextAreaElement>('.drawer textarea')!.value = 'call back';
    const saveNotes = [...el.querySelectorAll<HTMLButtonElement>('.drawer button')].find((b) =>
      b.textContent!.includes('Save notes'),
    )!;
    saveNotes.click();
    const req = http.expectOne('/api/vacancies/7');
    expect(req.request.body).toEqual({ notes: 'call back' });
    req.flush(vacancy(7, { notes: 'call back' }));
  });

  it('shows the error state and retries', async () => {
    const { http, el, settle } = await render();
    http
      .expectOne((r) => r.url === '/api/vacancies')
      .flush('boom', { status: 500, statusText: 'err' });
    await settle();
    expect(el.textContent).toContain('Could not load vacancies');

    [...el.querySelectorAll<HTMLButtonElement>('button')]
      .find((b) => b.textContent!.includes('Retry'))!
      .click();
    TestBed.tick();
    http.expectOne((r) => r.url === '/api/vacancies');
  });

  it('empty state resets filters but keeps sort', async () => {
    const { http, el, router, settle } = await render('/?q=nothing&sort=salary');
    http.expectOne((r) => r.url === '/api/vacancies').flush({ items: [], total: 0 });
    await settle();
    expect(el.textContent).toContain('No vacancies match these filters.');

    [...el.querySelectorAll<HTMLButtonElement>('button')]
      .find((b) => b.textContent!.includes('Reset filters'))!
      .click();
    await vi.waitFor(() => expect(router.url).toBe('/?sort=salary'));
    // The list reloads with the filters dropped and the sort kept.
    TestBed.tick();
    const reload = await vi.waitFor(() => http.expectOne((r) => r.url === '/api/vacancies'));
    expect(reload.request.params.keys()).toEqual(['sort']);
    expect(reload.request.params.get('sort')).toBe('salary');
    reload.flush({ items: [], total: 0 });
  });
});
