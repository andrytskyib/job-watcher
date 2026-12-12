import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { FilterPanel } from './filter-panel';
import { VacanciesStore } from './vacancies.store';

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
    http.expectOne('/api/filters').flush([]);
    http.expectOne((r) => r.url === '/api/vacancies').flush({ items: [], total: 0 });
    await fixture.whenStable();
    return { fixture, router, el: fixture.nativeElement as HTMLElement };
  }

  it('shows filters from the URL', async () => {
    const { el } = await render('/?q=angular&include=rxjs&include=signals');
    const inputs = el.querySelectorAll<HTMLInputElement>('input');
    expect(inputs[0].value).toBe('angular');
    expect(inputs[1].value).toBe('rxjs, signals');
  });

  it('writes search, keywords and remote toggle to the URL', async () => {
    const { el, router } = await render();
    const [search, include] = el.querySelectorAll<HTMLInputElement>('input');
    search.value = 'python';
    search.dispatchEvent(new Event('change'));
    await vi.waitFor(() => expect(router.url).toBe('/?q=python'));

    include.value = ' fastapi, , django ';
    include.dispatchEvent(new Event('change'));
    await vi.waitFor(() => expect(router.url).toBe('/?q=python&include=fastapi&include=django'));

    el.querySelector<HTMLButtonElement>('mat-slide-toggle button')!.click();
    await vi.waitFor(() => expect(router.url).toContain('remote=true'));
  });
});
