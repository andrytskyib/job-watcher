import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Router, convertToParamMap, provideRouter } from '@angular/router';
import { Page, Vacancy } from '../api.service';
import { VacanciesStore, parseQuery } from './vacancies.store';

const vacancy = (id: number, extra: Partial<Vacancy> = {}) =>
  ({ id, title: `V${id}`, status: 'new', duplicates: [], ...extra }) as Vacancy;
const page = (items: Vacancy[]): Page<Vacancy> => ({
  items,
  total: items.length,
  page: 1,
  page_size: 20,
});

async function setup(url = '/') {
  TestBed.configureTestingModule({
    providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting(), VacanciesStore],
  });
  const router = TestBed.inject(Router);
  await router.navigateByUrl(url);
  const store = TestBed.inject(VacanciesStore);
  const http = TestBed.inject(HttpTestingController);
  TestBed.tick();
  http.expectOne('/api/filters').flush([]);
  return { store, http, router };
}

describe('parseQuery', () => {
  it('types params and repeats lists', () => {
    const q = parseQuery(
      convertToParamMap({
        q: 'py',
        sources: ['dou', 'djinni'],
        remote: 'true',
        days: '3',
        page: 'x',
      }),
    );
    expect(q).toEqual({ q: 'py', sources: ['dou', 'djinni'], remote: true, days: 3 });
  });
});

describe('VacanciesStore', () => {
  it('requests vacancies with the filters from the URL', async () => {
    const { store, http } = await setup('/?q=py&sources=dou&sources=djinni&remote=true&page=2');
    const req = http.expectOne((r) => r.url === '/api/vacancies');
    expect(req.request.params.get('q')).toBe('py');
    expect(req.request.params.getAll('sources')).toEqual(['dou', 'djinni']);
    expect(req.request.params.get('remote')).toBe('true');
    expect(req.request.params.get('page')).toBe('2');
    req.flush(page([vacancy(1), vacancy(2)]));
    await TestBed.inject(Router).navigated;
    await vi.waitFor(() => expect(store.total()).toBe(2));
    expect(store.items().map((v) => v.id)).toEqual([1, 2]);
  });

  it('exposes errors from the API', async () => {
    const { store, http } = await setup();
    http
      .expectOne((r) => r.url === '/api/vacancies')
      .flush('boom', { status: 500, statusText: 'err' });
    await vi.waitFor(() => expect(store.page.error()).toBeTruthy());
    expect(store.items()).toEqual([]);
  });

  it('setFilters writes the URL, resets page and drops empty values', async () => {
    const { store, router } = await setup('/?page=3&sort=salary&q=old');
    store.setFilters({ q: '', sources: ['dou'], remote: true });
    await vi.waitFor(() => expect(router.url).toBe('/?sort=salary&sources=dou&remote=true'));
    expect(store.query()).toEqual({ sort: 'salary', sources: ['dou'], remote: true });
  });

  it('hiding a vacancy removes it from the list', async () => {
    const { store, http } = await setup();
    http.expectOne((r) => r.url === '/api/vacancies').flush(page([vacancy(1), vacancy(2)]));
    await vi.waitFor(() => expect(store.total()).toBe(2));

    const done = store.update(store.items()[0], { status: 'hidden' });
    const req = http.expectOne('/api/vacancies/1');
    expect(req.request.body).toEqual({ status: 'hidden' });
    req.flush(vacancy(1, { status: 'hidden' }));
    await done;
    expect(store.items().map((v) => v.id)).toEqual([2]);
    expect(store.total()).toBe(1);
  });

  it('saving a filter stores criteria without paging and sort', async () => {
    const { store, http } = await setup('/?q=py&page=2&sort=salary&page_size=50');
    const done = store.saveCurrentFilter('Py');
    const req = http.expectOne((r) => r.method === 'POST' && r.url === '/api/filters');
    expect(req.request.body).toEqual({ name: 'Py', criteria: { q: 'py' }, notify: false });
    req.flush({ id: 1, ...req.request.body });
    await done;
    TestBed.tick();
    http.expectOne('/api/filters').flush([]);
  });
});
