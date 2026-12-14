import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { Vacancy } from '../api.service';
import { VacanciesStore } from './vacancies.store';
import { VacancyCard, label, salary, scoreBand } from './vacancy-card';

const money = (extra = {}) => ({
  salary_min: null,
  salary_max: null,
  salary_currency: null,
  salary_usd_min: null,
  salary_usd_max: null,
  ...extra,
});

describe('salary', () => {
  it('formats ranges, single values and missing data', () => {
    expect(salary(money({ salary_min: 1000, salary_max: 2000, salary_currency: 'USD' }))).toBe(
      '1,000–2,000 USD',
    );
    expect(salary(money({ salary_min: 1500, salary_max: 1500 }))).toBe('1,500');
    expect(salary(money({ salary_max: 3000, salary_currency: 'EUR' }))).toBe('3,000 EUR');
    expect(salary(money())).toBeNull();
  });

  it('adds the USD value of another currency', () => {
    expect(
      salary(
        money({
          salary_min: 3000,
          salary_max: 4000,
          salary_currency: 'EUR',
          salary_usd_min: 3240,
          salary_usd_max: 4320,
        }),
      ),
    ).toBe('3,000–4,000 EUR (≈ $3,240–4,320 USD)');
  });
});

describe('card helpers', () => {
  it('names filters and bands scores', () => {
    expect(label('work_format')).toBe('work format');
    expect([scoreBand(80), scoreBand(79), scoreBand(60), scoreBand(59)]).toEqual([
      'high',
      'mid',
      'mid',
      'low',
    ]);
  });
});

describe('VacancyCard', () => {
  async function render(v: Partial<Vacancy>, filtered = false) {
    TestBed.configureTestingModule({
      imports: [VacancyCard],
      providers: [
        provideRouter([]),
        provideHttpClient(),
        provideHttpClientTesting(),
        VacanciesStore,
      ],
    });
    await TestBed.inject(Router).navigateByUrl('/?must=a&page=2');
    const fixture = TestBed.createComponent(VacancyCard);
    fixture.componentRef.setInput('vacancy', {
      id: 3,
      title: 'Dev',
      company: 'Acme',
      location: 'Kyiv',
      work_format: 'remote',
      status: 'new',
      url: 'https://dou.ua/3',
      source: 'dou',
      duplicates: [{ id: 4, source: 'djinni', url: 'https://djinni.co/4' }],
      salary_min: 3000,
      salary_max: null,
      salary_currency: 'EUR',
      salary_usd_min: 3240,
      salary_usd_max: null,
      score: 45,
      match_reasons: ['has a'],
      unverified: ['salary'],
      mismatch_reasons: ['too junior'],
      first_seen_at: '2026-12-01T00:00:00Z',
      ...v,
    } as Vacancy);
    fixture.componentRef.setInput('filtered', filtered);
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  it('shows score, meta, reasons, badges, actions and source links', async () => {
    const el = await render({});
    expect(el.querySelector('.score')!.className).toContain('low');
    expect(el.querySelector('.score')!.getAttribute('aria-label')).toBe('Score 45');
    expect(el.textContent).toContain('3,000 EUR (≈ $3,240 USD)');
    expect(el.textContent).toContain('new');
    expect(el.textContent).toContain('has a');
    expect(el.textContent).toContain('unverified: salary');
    expect(el.textContent).not.toContain('too junior');
    expect(el.querySelectorAll('button[aria-pressed]').length).toBe(3);
    const links = el.querySelectorAll<HTMLAnchorElement>('[data-testid="source-link"]');
    expect([...links].map((a) => a.rel)).toEqual(['noopener noreferrer', 'noopener noreferrer']);
    expect([...links].map((a) => a.textContent!.replace('open_in_new', '').trim())).toEqual([
      'Open on dou',
      'Open on djinni',
    ]);
    expect(el.querySelector('[data-testid="vacancy-title"]')!.getAttribute('href')).toBe(
      '/vacancies/3?must=a&page=2',
    );
    expect(el.querySelector('[data-testid="status-badge"]')).toBeNull();
  });

  it('on the Filtered out tab: HIDDEN, mismatch reasons, no actions', async () => {
    const el = await render({ score: null, status: 'saved' }, true);
    expect(el.textContent).toContain('HIDDEN');
    expect(el.textContent).toContain('too junior');
    expect(el.textContent).not.toContain('has a');
    expect(el.querySelector('button[aria-pressed]')).toBeNull();
    expect(el.querySelector('[data-testid="status-badge"]')!.textContent).toBe('saved');
  });
});
