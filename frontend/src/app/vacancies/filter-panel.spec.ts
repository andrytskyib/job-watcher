import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { FilterPanel } from './filter-panel';
import { VacanciesStore } from './vacancies.store';

const EMPTY = { items: [], total: 0, page: 1, page_size: 20, counts: { matches: 0, filtered: 0 } };

describe('FilterPanel', () => {
  async function render(url = '/') {
    TestBed.configureTestingModule({
      imports: [FilterPanel],
      providers: [
        provideRouter([]),
        provideHttpClient(),
        provideHttpClientTesting(),
        VacanciesStore,
      ],
    });
    const router = TestBed.inject(Router);
    await router.navigateByUrl(url);
    const fixture = TestBed.createComponent(FilterPanel);
    TestBed.tick();
    const http = TestBed.inject(HttpTestingController);
    http.expectOne('/api/profiles').flush([]);
    // Every URL change reloads the list: answer each one so the fixture can settle.
    const answer = setInterval(() =>
      http.match((r) => r.url === '/api/vacancies').forEach((r) => r.flush(EMPTY)),
    );
    onTestFinished(() => clearInterval(answer));
    await fixture.whenStable();
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const field = (label: string) =>
      [...el.querySelectorAll('mat-form-field')].find((f) =>
        f.querySelector('mat-label')!.textContent!.includes(label),
      )!;
    const input = (label: string) => field(label).querySelector('input')!;
    const checkbox = (label: string) =>
      [...el.querySelectorAll('mat-checkbox')]
        .find((c) => c.textContent!.includes(label))!
        .querySelector('input')!;
    const settle = async () => {
      await fixture.whenStable();
      fixture.detectChanges();
    };
    return { fixture, router, el, field, input, checkbox, settle };
  }

  it('shows the working copy from the URL', async () => {
    const { field, input, checkbox } = await render(
      '/?must=rxjs&must=signals&country=Ukraine&salary_min=3000&currency=EUR&remote_ok=1&office_ok=0',
    );
    const chips = [...field('Must have').querySelectorAll('mat-chip-row')].map((c) =>
      c.textContent!.replace('cancel', '').trim(),
    );
    expect(chips).toEqual(['rxjs', 'signals']);
    expect(input('My country').value).toBe('Ukraine');
    expect(input('Profile min salary (EUR)').value).toBe('3000');
    expect(checkbox('Remote OK').checked).toBe(true);
    expect(checkbox('Hybrid OK').checked).toBe(true); // unset flag = model default
    expect(checkbox('Office OK').checked).toBe(false);
  });

  it('adds keywords on Enter or comma, without duplicates, and removes them', async () => {
    const { router, input, field, settle } = await render('/?must=a');
    const must = input('Must have');
    must.value = ' b ';
    must.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', keyCode: 13 }));
    await vi.waitFor(() => expect(router.url).toBe('/?must=a&must=b'));
    await settle();

    must.value = 'a';
    must.dispatchEvent(new KeyboardEvent('keydown', { key: ',', keyCode: 188 }));
    await settle();
    expect(router.url).toBe('/?must=a&must=b');

    field('Must have').querySelector<HTMLButtonElement>('button[aria-label="Remove a"]')!.click();
    await vi.waitFor(() => expect(router.url).toBe('/?must=b'));
  });

  it('writes all three work format flags; all off with no place turns the filter off', async () => {
    const { router, checkbox, settle } = await render();
    expect(checkbox('Remote OK').checked).toBe(false); // not configured
    checkbox('Remote OK').click();
    await vi.waitFor(() => expect(router.url).toBe('/?remote_ok=1&hybrid_ok=0&office_ok=0'));
    await settle();
    checkbox('Remote OK').click();
    await vi.waitFor(() => expect(router.url).toBe('/'));
  });

  it('clamps numbers and trims text', async () => {
    const { router, input } = await render();
    const hours = input('Work from (h)');
    hours.value = '30';
    hours.dispatchEvent(new Event('change'));
    await vi.waitFor(() => expect(router.url).toBe('/?work_from=24'));

    const country = input('My country');
    country.value = '  ';
    country.dispatchEvent(new Event('change'));
    await vi.waitFor(() => expect(router.url).toBe('/?work_from=24'));

    const min = input('Profile min salary (USD)');
    min.value = '-5';
    min.dispatchEvent(new Event('change'));
    await vi.waitFor(() => expect(router.url).toBe('/?work_from=24&salary_min=0'));
  });

  it('labels each field "can hide" or "score only"', async () => {
    const { field } = await render('/?agency=penalize');
    expect(field('Must have').textContent).toContain('can hide');
    expect(field('Nice to have').textContent).toContain('score only');
    expect(field('Agencies').textContent).toContain('score only');
  });
});
