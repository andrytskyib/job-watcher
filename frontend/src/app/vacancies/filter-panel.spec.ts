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
    /** The labelled control: <label for> → its input or select. */
    const input = (label: string) => {
      const l = [...el.querySelectorAll('label[for]')].find((x) =>
        x.textContent!.includes(label),
      ) as HTMLLabelElement;
      return el.querySelector<HTMLInputElement>('#' + l.htmlFor)!;
    };
    const keywords = (label: string) =>
      [...el.querySelectorAll('app-keywords')].find((k) =>
        k.querySelector('label')!.textContent!.includes(label),
      )!;
    const checkbox = (label: string) =>
      [...el.querySelectorAll('label.chk')]
        .find((c) => c.textContent!.trim() === label)!
        .querySelector('input')!;
    const section = (title: string) =>
      [...el.querySelectorAll('details')].find((d) =>
        d.querySelector('summary')!.textContent!.includes(title),
      )!;
    const settle = async () => {
      await fixture.whenStable();
      fixture.detectChanges();
    };
    return { fixture, router, el, input, keywords, checkbox, section, settle };
  }

  it('explains every "can hide" badge to screen readers through its focusable summary', async () => {
    const { el } = await render();
    const badges = el.querySelectorAll('summary .hard');
    expect(badges.length).toBeGreaterThan(0);
    for (const b of badges) {
      const id = b.closest('summary')!.getAttribute('aria-describedby')!;
      expect(el.querySelector('#' + id)!.textContent).toContain('missing data never');
    }
  });

  it('shows the working copy from the URL', async () => {
    const { keywords, input, checkbox } = await render(
      '/?must=rxjs&must=signals&country=Ukraine&salary_min=3000&currency=EUR&english=B2&remote_ok=1&office_ok=0&seniority=senior',
    );
    const chips = [...keywords('Must have').querySelectorAll('.kw')].map((c) => c.textContent);
    expect(chips).toEqual(['rxjs', 'signals']);
    expect(keywords('My countries').querySelector('.kw')!.textContent).toBe('Ukraine');
    expect(input('Currency').value).toBe('EUR');
    expect(input('My English level').value).toBe('B2');
    expect(input('Profile min salary (EUR)').value).toBe('3000');
    expect(checkbox('Remote OK').checked).toBe(true);
    expect(checkbox('Hybrid OK').checked).toBe(true); // unset flag = model default
    expect(checkbox('Office OK').checked).toBe(false);
    expect(checkbox('senior').checked).toBe(true);
    expect(checkbox('lead').checked).toBe(false);
  });

  it('checkbox chips add and remove list values', async () => {
    const { router, checkbox, settle } = await render('/?seniority=senior');
    checkbox('lead').click();
    await vi.waitFor(() => expect(router.url).toBe('/?seniority=senior&seniority=lead'));
    await settle();
    checkbox('senior').click();
    await vi.waitFor(() => expect(router.url).toBe('/?seniority=lead'));
    await settle();
    checkbox('lead').click();
    await vi.waitFor(() => expect(router.url).toBe('/'));
  });

  it('miltech is hidden until its checkbox is ticked', async () => {
    const { router, checkbox, section, settle } = await render();
    const label = 'Show miltech and military vacancies';
    expect(checkbox(label).checked).toBe(false);
    checkbox(label).click();
    await vi.waitFor(() => expect(router.url).toBe('/?miltech=show'));
    await settle();
    expect(checkbox(label).checked).toBe(true);
    expect(section('Companies').open).toBe(true);
    checkbox(label).click();
    await vi.waitFor(() => expect(router.url).toBe('/'));
  });

  it('adds keywords on Enter or comma, without duplicates, and removes them', async () => {
    const { router, input, keywords, settle } = await render('/?must=a');
    const must = input('Must have');
    must.value = ' b ';
    must.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', keyCode: 13 }));
    await vi.waitFor(() => expect(router.url).toBe('/?must=a&must=b'));
    await settle();

    must.value = 'a';
    must.dispatchEvent(new KeyboardEvent('keydown', { key: ',', keyCode: 188 }));
    await settle();
    expect(router.url).toBe('/?must=a&must=b');

    keywords('Must have')
      .querySelector<HTMLButtonElement>('button[aria-label="Remove a"]')!
      .click();
    await vi.waitFor(() => expect(router.url).toBe('/?must=b'));
  });

  it('leaving the field adds the keyword; a pointer press first lets its click land', async () => {
    const { router, input, settle } = await render('/');
    const must = input('Must have');
    must.value = 'a';
    must.dispatchEvent(new FocusEvent('blur')); // Tab away: added at once
    await vi.waitFor(() => expect(router.url).toBe('/?must=a'));
    await settle();

    document.dispatchEvent(new PointerEvent('pointerdown'));
    must.value = 'b';
    must.dispatchEvent(new FocusEvent('blur'));
    await new Promise((r) => setTimeout(r, 20));
    expect(router.url).toBe('/?must=a'); // nothing moves while the button is down
    document.dispatchEvent(new PointerEvent('pointerup'));
    await vi.waitFor(() => expect(router.url).toBe('/?must=a&must=b'));
    await settle();

    // A touch scroll ends in pointercancel: it releases too, and the next Tab adds at once.
    document.dispatchEvent(new PointerEvent('pointerdown'));
    must.value = 'c';
    must.dispatchEvent(new FocusEvent('blur'));
    document.dispatchEvent(new PointerEvent('pointercancel'));
    await vi.waitFor(() => expect(router.url).toBe('/?must=a&must=b&must=c'));
    await settle();
    must.value = 'd';
    must.dispatchEvent(new FocusEvent('blur'));
    await vi.waitFor(() => expect(router.url).toBe('/?must=a&must=b&must=c&must=d'));
  });

  it('refocusing the field before the release keeps what is typed there', async () => {
    const { router, input } = await render('/');
    const must = input('Must have');
    document.dispatchEvent(new PointerEvent('pointerdown'));
    must.value = 'x';
    must.dispatchEvent(new FocusEvent('blur'));
    must.dispatchEvent(new FocusEvent('focus'));
    document.dispatchEvent(new PointerEvent('pointerup'));
    await new Promise((r) => setTimeout(r, 20));
    expect(router.url).toBe('/');
    expect(must.value).toBe('x');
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

  it('takes several countries: suggested or any other text', async () => {
    const { el, router, input, keywords, settle } = await render('/?country=Ukraine');
    const field = input('My countries');
    const list = el.querySelector('#' + field.getAttribute('list'))!;
    const suggested = () => [...list.querySelectorAll('option')].map((o) => o.value);
    expect(suggested()).toContain('Romania');
    expect(suggested()).not.toContain('Ukraine'); // already chosen
    const hint = el.querySelector('#' + field.getAttribute('aria-describedby'))!;
    expect(hint.textContent).toContain('A job has to fit one of these');

    for (const [name, url] of [
      ['Romania', '/?country=Ukraine&country=Romania'],
      ['Narnia', '/?country=Ukraine&country=Romania&country=Narnia'],
    ]) {
      field.value = name;
      field.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }));
      await vi.waitFor(() => expect(router.url).toBe(url));
      await settle();
    }
    expect(suggested()).not.toContain('Romania');
    keywords('My countries')
      .querySelector<HTMLButtonElement>('button[aria-label="Remove Ukraine"]')!
      .click();
    await vi.waitFor(() => expect(router.url).toBe('/?country=Romania&country=Narnia'));
    // Fields without suggestions or a hint get neither attribute.
    expect(input('Must have').hasAttribute('list')).toBe(false);
    expect(input('Must have').hasAttribute('aria-describedby')).toBe(false);
  });

  it('all formats off keeps the filter while a country is set', async () => {
    const { router, checkbox } = await render(
      '/?remote_ok=1&hybrid_ok=0&office_ok=0&country=Ukraine',
    );
    checkbox('Remote OK').click();
    await vi.waitFor(() =>
      expect(router.url).toBe('/?country=Ukraine&remote_ok=0&hybrid_ok=0&office_ok=0'),
    );
  });

  it('clamps numbers and trims text', async () => {
    const { router, input } = await render();
    const hours = input('Work from');
    hours.value = '30';
    hours.dispatchEvent(new Event('change'));
    await vi.waitFor(() => expect(router.url).toBe('/?work_from=24'));

    const tz = input('Time zone');
    tz.value = '  ';
    tz.dispatchEvent(new Event('change'));
    await vi.waitFor(() => expect(router.url).toBe('/?work_from=24'));

    const min = input('Profile min salary (USD)');
    min.value = '-5';
    min.dispatchEvent(new Event('change'));
    await vi.waitFor(() => expect(router.url).toBe('/?work_from=24&salary_min=0'));
  });

  it('badges each section "can hide"; score-only fields say so', async () => {
    const { section, keywords } = await render();
    expect(section('Role & keywords').querySelector('summary')!.textContent).toContain('can hide');
    expect(section('Salary').querySelector('summary')!.textContent).toContain('can hide when set');
    expect(section('Freshness').querySelector('summary')!.textContent).not.toContain('can hide');
    expect(keywords('Nice to have').textContent).toContain('(score only)');
    expect(keywords('Company whitelist').textContent).toContain('(score only · boost)');
  });

  it('opens the later sections only when they hold a value', async () => {
    const a = await render();
    expect(a.section('Companies').open).toBe(false);
    TestBed.resetTestingModule();
    const b = await render('/?blacklist=X');
    expect(b.section('Companies').open).toBe(true);
    expect(b.section('Role & keywords').open).toBe(true);
  });
});
