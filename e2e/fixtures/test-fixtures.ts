import {
  test as base,
  expect,
  type APIRequestContext,
  type BrowserContext,
} from '@playwright/test';
import { DashboardPage } from '../pages/dashboard-page';
import { FilterPanel } from '../pages/filter-panel';
import { PipelinePage } from '../pages/pipeline-page';
import { SourcesPage } from '../pages/sources-page';
import { VacanciesPage } from '../pages/vacancies-page';

export interface SeedData {
  vacancies?: Record<string, unknown>[];
  sources?: Record<string, unknown>[];
}

export interface NewUser {
  email: string;
  role?: 'admin' | 'user';
  /** At least 12 characters; without one the user can't use the sign-in form. */
  password?: string;
}

/** A session cookie, as contexts and storageState take it. */
type Session = Awaited<ReturnType<BrowserContext['cookies']>>[number];

/** Every request of `context` to the app goes to this worker's database. */
async function useWorker(context: BrowserContext, baseURL: string, worker: string): Promise<void> {
  // A route on our origin only: extraHTTPHeaders would also go to any other origin.
  await context.route(`${baseURL}/**`, async (route) =>
    route.continue({
      headers: { ...(await route.request().allHeaders()), 'x-e2e-worker': worker },
    }),
  );
}

/** Test-only backend API (backend/app/e2e.py). Every call carries this worker's DB header. */
export class TestApi {
  constructor(
    readonly request: APIRequestContext,
    /** The session of the admin that `request` and `page` are signed in as. */
    readonly admin?: Session,
  ) {}

  async reset(): Promise<void> {
    expect((await this.request.post('/__test__/reset')).ok()).toBe(true);
  }

  /** `seed('base')` loads e2e/fixtures/seed/base.json; an object is inserted as-is. */
  async seed(fileOrData: string | SeedData): Promise<void> {
    const data = typeof fileOrData === 'string' ? { file: fileOrData } : fileOrData;
    const res = await this.request.post('/__test__/seed', { data });
    expect(res.ok(), await res.text()).toBe(true);
  }

  /** Creates a user who is already signed in: `context.addCookies([await api.createUser(…)])`. */
  async createUser(user: NewUser): Promise<Session> {
    const res = await this.request.post('/__test__/user', { data: user });
    expect(res.ok(), await res.text()).toBe(true);
    const { cookie } = await res.json();
    return {
      ...cookie,
      domain: '127.0.0.1',
      path: '/',
      expires: -1,
      httpOnly: true,
      secure: false,
      sameSite: 'Lax',
    };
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
  /** false: `page` starts signed out (test.use). */
  signedIn: boolean;
  /** A browser context of its own on this worker's database, signed out. */
  newContext: () => Promise<BrowserContext>;
  api: TestApi;
  seeded: void;
  vacancies: VacanciesPage;
  filters: FilterPanel;
  pipeline: PipelinePage;
  sources: SourcesPage;
  dashboard: DashboardPage;
}

export const test = base.extend<Fixtures>({
  // One Postgres DB per worker, picked by the x-e2e-worker header.
  context: async ({ context, baseURL }, use, testInfo) => {
    await useWorker(context, baseURL!, String(testInfo.workerIndex));
    await use(context);
  },
  api: async ({ playwright, baseURL }, use, testInfo) => {
    // Origin: the API refuses writes without one (ADR 0010 §4).
    const extraHTTPHeaders = {
      'x-e2e-worker': String(testInfo.workerIndex),
      Origin: baseURL!,
    };
    const bare = await playwright.request.newContext({ baseURL, extraHTTPHeaders });
    const setup = new TestApi(bare);
    await setup.reset();
    const admin = await setup.createUser({ email: ADMIN, role: 'admin' });
    const request = await playwright.request.newContext({
      baseURL,
      extraHTTPHeaders,
      storageState: { cookies: [admin], origins: [] },
    });
    await use(new TestApi(request, admin));
    await request.dispose();
    await bare.dispose();
  },
  signedIn: [true, { option: true }],
  newContext: async ({ browser, baseURL }, use, testInfo) => {
    const open: BrowserContext[] = [];
    await use(async () => {
      const context = await browser.newContext({ baseURL });
      open.push(context);
      await useWorker(context, baseURL!, String(testInfo.workerIndex));
      return context;
    });
    for (const c of open) await c.close();
  },
  seeded: [
    async ({ api, context, signedIn }, use) => {
      await api.seed('base');
      if (signedIn) await context.addCookies([api.admin!]);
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

export const ADMIN = 'admin@example.com';

/** Counts in e2e/fixtures/seed/base.json (keep in sync when editing the seed). */
export const BASE = {
  /** Not hidden, one card per duplicate group: 25 rows - 1 hidden - 1 duplicate. */
  visibleTotal: 23,
  pageSize: 20,
  fakeNow: '2026-12-01T10:00:00Z',
} as const;
