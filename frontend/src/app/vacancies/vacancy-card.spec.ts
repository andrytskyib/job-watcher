import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { Vacancy } from '../api.service';
import { VacanciesStore } from './vacancies.store';
import { VacancyCard, ago, label, salary, scoreBand, sourceName } from './vacancy-card';

const money = (extra = {}) => ({
  salary_min: null,
  salary_max: null,
  salary_currency: null,
  salary_usd_min: null,
  salary_usd_max: null,
  ...extra,
});

it('names sources the way they name themselves', () => {
  const ids = ['dou', 'happymonday', 'himalayas', 'jobicy', 'other'];
  const names = ['DOU', 'Happy Monday', 'Himalayas', 'Jobicy', 'other'];
  expect(ids.map(sourceName)).toEqual(names);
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
      's-hi',
      's-mid',
      's-mid',
      's-lo',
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
    const el = await render({ mismatch_reasons: [] });
    expect(el.querySelector('.score')!.className).toContain('s-lo');
    expect(el.querySelector('.score')!.getAttribute('aria-label')).toBe('Score 45 of 100');
    expect(el.querySelector('.meta')!.textContent).toContain('3,000 EUR (≈ $3,240 USD)');
    expect(el.querySelector('.meta')!.textContent).toContain('Remote');
    expect(el.querySelector('.meta')!.textContent).toMatch(/\d+ d ago/);
    expect(el.querySelector('.chip.ok')!.textContent).toBe('new');
    expect(el.querySelector('.chip.match')!.textContent).toContain('has a');
    expect(el.querySelector('.chip.unv')!.textContent).toContain('unverified: salary');
    expect(el.querySelector('.chip.miss')).toBeNull();
    expect(el.querySelectorAll('button[aria-pressed]').length).toBe(3);
    const links = el.querySelectorAll<HTMLAnchorElement>('[data-testid="source-link"]');
    expect([...links].map((a) => a.rel)).toEqual(['noopener noreferrer', 'noopener noreferrer']);
    expect([...links].map((a) => a.textContent!.replace('open_in_new', '').trim())).toEqual([
      'DOU',
      'Djinni',
    ]);
    expect(links[0].getAttribute('aria-label')).toBe('Open on DOU (new tab)');
    expect(el.querySelector('[data-testid="vacancy-title"]')!.getAttribute('href')).toBe(
      '/vacancies/3?must=a&page=2',
    );
    expect(el.querySelector('[data-testid="status-badge"]')).toBeNull();
  });

  it('links only http(s) postings', async () => {
    const el = await render({
      duplicates: [
        { id: 4, source: 'djinni', url: 'javascript:alert(1)' },
        { id: 5, source: 'djinni', url: 'not a url' },
      ],
    });
    const links = el.querySelectorAll<HTMLAnchorElement>('[data-testid="source-link"]');
    expect([...links].map((a) => a.getAttribute('href'))).toEqual(['https://dou.ua/3']);
  });

  it('marks a saved card pressed and shows its status; a hidden one is dimmed', async () => {
    const el = await render({ status: 'saved', location: null, work_format: null });
    expect(el.querySelector('button[aria-label="Save"]')!.className).toContain('on');
    expect(el.querySelector('[data-testid="status-badge"]')!.textContent).toBe('saved');
    expect(el.querySelector('.meta')!.textContent).toContain('Not stated');
    TestBed.resetTestingModule();
    const hidden = await render({ status: 'hidden' });
    expect((hidden as HTMLElement).classList).toContain('dimmed');
    expect((hidden as HTMLElement).style.opacity).toBe(''); // tokens, not opacity (AA contrast)
  });

  it('on the Filtered out tab: HIDDEN, every reason, no actions', async () => {
    const el = await render({ score: null, status: 'saved' }, true);
    expect(el.textContent).toContain('HIDDEN');
    expect(el.querySelector('.chip.miss')!.textContent).toContain('too junior');
    expect(el.querySelector('.chip.match')!.textContent).toContain('has a');
    expect(el.querySelector('button[aria-pressed]')).toBeNull();
    expect(el.querySelector('[data-testid="status-badge"]')).toBeNull();
  });
});

describe('ago', () => {
  it('says minutes, hours or days', () => {
    const now = Date.parse('2026-12-14T12:00:00Z');
    expect(ago('2026-12-14T11:55:00Z', now)).toBe('5 min ago');
    expect(ago('2026-12-14T11:59:50Z', now)).toBe('just now');
    expect(ago('2026-12-14T10:00:00Z', now)).toBe('2 h ago');
    expect(ago('2026-12-11T12:00:00Z', now)).toBe('3 d ago');
    // The API sends naive UTC; offsets are honoured.
    expect(ago('2026-12-14T10:00:00', now)).toBe('2 h ago');
    expect(ago('2026-12-14T13:00:00+02:00', now)).toBe('1 h ago');
  });
});
