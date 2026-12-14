import { label, salary, scoreBand } from './vacancy-card';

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
