import { test as base, expect, type APIRequestContext } from '@playwright/test';
import { DashboardPage } from '../pages/dashboard-page';
import { FilterPanel } from '../pages/filter-panel';
import { PipelinePage } from '../pages/pipeline-page';
import { SourcesPage } from '../pages/sources-page';
import { VacanciesPage } from '../pages/vacancies-page';

export interface SeedData {
  vacancies?: Record<string, unknown>[];
  sources?: Record<string, unknown>[];
}

/** Test-only backend API (backend/app/e2e.py). Every call carries this worker's DB header. */
export class TestApi {
  constructor(readonly request: APIRequestContext) {}

  async reset(): Promise<void> {
    expect((await this.request.post('/__test__/reset')).ok()).toBe(true);
  }

  /** `seed('base')` loads e2e/fixtures/seed/base.json; an object is inserted as-is. */
  async seed(fileOrData: string | SeedData): Promise<void> {
    const data = typeof fileOrData === 'string' ? { file: fileOrData } : fileOrData;
    const res = await this.request.post('/__test__/seed', { data });
    expect(res.ok(), await res.text()).toBe(true);
  }

  async setClock(iso: string | null): Promise<void> {
    expect((await this.request.post('/__test__/clock', { data: { now: iso } })).ok()).toBe(true);
  }

  /** Make /__fake_sources__/<path> answer `status`; 200 restores it. */
  async failSource(path: string, status = 500): Promise<void> {
    const res = await this.request.post('/__test__/fake-source', { data: { path, status } });
    expect(res.ok()).toBe(true);
  }
}

interface Fixtures {
  api: TestApi;
  seeded: void;
  vacancies: VacanciesPage;
  filters: FilterPanel;
  pipeline: PipelinePage;
  sources: SourcesPage;
  dashboard: DashboardPage;
}

export const test = base.extend<Fixtures>({
  // One Postgres DB per worker, picked by the x-e2e-worker header. Page requests get it via a
  // route on our origin only: a global extraHTTPHeaders would also hit fonts.gstatic.com and
  // break its CORS preflight (icons then render as ligature text).
  context: async ({ context, baseURL }, use, testInfo) => {
    const worker = String(testInfo.workerIndex);
    await context.route(`${baseURL}/**`, (route) =>
      route.continue({ headers: { ...route.request().headers(), 'x-e2e-worker': worker } }),
    );
    await use(context);
  },
  api: async ({ playwright, baseURL }, use, testInfo) => {
    const request = await playwright.request.newContext({
      baseURL,
      extraHTTPHeaders: { 'x-e2e-worker': String(testInfo.workerIndex) },
    });
    await use(new TestApi(request));
    await request.dispose();
  },
  seeded: [
    async ({ api }, use) => {
      await api.reset();
      await api.seed('base');
      await use();
    },
    { auto: true },
  ],
  vacancies: async ({ page }, use) => {
    await use(new VacanciesPage(page));
  },
  filters: async ({ page }, use) => {
    await use(new FilterPanel(page));
  },
  pipeline: async ({ page }, use) => {
    await use(new PipelinePage(page));
  },
  sources: async ({ page }, use) => {
    await use(new SourcesPage(page));
  },
  dashboard: async ({ page }, use) => {
    await use(new DashboardPage(page));
  },
});

export { expect };

/** Counts in e2e/fixtures/seed/base.json (keep in sync when editing the seed). */
export const BASE = {
  /** Not hidden, one card per duplicate group: 25 rows - 1 hidden - 1 duplicate. */
  visibleTotal: 23,
  pageSize: 20,
  fakeNow: '2026-12-01T10:00:00Z',
} as const;
