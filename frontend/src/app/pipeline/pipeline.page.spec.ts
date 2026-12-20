import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { Vacancy } from '../api.service';
import { PipelinePage } from './pipeline.page';

const vacancy = (id: number, status: string, score: number | null = 70) =>
  ({ id, title: `V${id}`, company: 'Acme', source: 'dou', status, score }) as Vacancy;
const board = (items: Vacancy[], total = items.length) => ({
  items,
  total,
  page: 1,
  page_size: 100,
  counts: { matches: items.length, filtered: 0 },
});

describe('PipelinePage', () => {
  async function render() {
    TestBed.configureTestingModule({
      imports: [PipelinePage],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    const fixture = TestBed.createComponent(PipelinePage);
    document.body.appendChild(fixture.nativeElement);
    const http = TestBed.inject(HttpTestingController);
    const el = fixture.nativeElement as HTMLElement;
    const settle = async () => {
      await fixture.whenStable();
      fixture.detectChanges();
    };
    TestBed.tick();
    const load = () => http.expectOne((r) => r.url === '/api/vacancies');
    const col = (s: string) =>
      el.querySelector<HTMLElement>(`section[aria-labelledby="col-${s}"]`)!;
    const titles = (s: string) =>
      [...col(s).querySelectorAll('li.kc')].map((li) => li.querySelector('strong')!.textContent);
    const live = () => el.querySelector('[role="status"]')!.textContent!.trim();
    const press = (target: HTMLElement, key: string) =>
      target.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true }));
    return { fixture, http, el, settle, load, col, titles, live, press };
  }

  afterEach(() => document.body.replaceChildren());

  it('shows when a card entered its column; no line without a time', async () => {
    const { load, settle, col } = await render();
    const twoDays = new Date(Date.now() - 2 * 86400000).toISOString();
    load().flush(
      board([{ ...vacancy(1, 'saved'), status_changed_at: twoDays }, vacancy(2, 'applied')]),
    );
    await settle();
    expect(col('saved').querySelector('[data-testid="moved"]')!.textContent).toBe('saved 2 d ago');
    expect(col('applied').querySelector('[data-testid="moved"]')).toBeNull();
  });

  it('a move shows "just now" at once', async () => {
    const { http, load, settle, col } = await render();
    load().flush(board([vacancy(1, 'saved')]));
    await settle();
    col('saved').querySelector<HTMLButtonElement>('[aria-label="Move to applied"]')!.click();
    await settle();
    expect(col('applied').querySelector('[data-testid="moved"]')!.textContent).toBe(
      'applied just now',
    );
    http.expectOne((r) => r.method === 'PATCH').flush({});
  });

  it('asks only for board statuses and groups cards into four columns', async () => {
    const { load, settle, titles, el, col } = await render();
    expect(el.querySelector('[role="progressbar"]')).not.toBeNull();
    const req = load();
    expect(req.request.params.getAll('status')).toEqual([
      'saved',
      'applied',
      'interview',
      'rejected',
    ]);
    expect(req.request.params.get('page_size')).toBe('100');
    expect(req.request.params.get('show_duplicates')).toBe('1');
    req.flush(board([vacancy(1, 'saved'), vacancy(2, 'applied', 85), vacancy(3, 'applied', null)]));
    await settle();
    expect(titles('saved')).toEqual(['V1']);
    expect(titles('applied')).toEqual(['V2', 'V3']);
    expect(titles('interview')).toEqual([]);
    expect(col('interview').textContent).toContain('Drop a card here');
    expect(col('applied').querySelector('h2')!.getAttribute('aria-label')).toBe('applied, 2 cards');
    expect(col('saved').querySelector('h2')!.getAttribute('aria-label')).toBe('saved, 1 card');
    expect(col('saved').textContent).toContain('Acme · DOU');
    expect(el.querySelector('.score.s-hi')!.getAttribute('aria-label')).toBe('Score 85 of 100');
  });

  it('moves a card with the arrow buttons, persists and announces it', async () => {
    const { http, load, settle, titles, col, live } = await render();
    load().flush(board([vacancy(1, 'saved')]));
    await settle();
    const right = col('saved').querySelector<HTMLButtonElement>('[aria-label="Move to applied"]')!;
    expect(
      col('saved').querySelector<HTMLButtonElement>('[aria-label="Already first"]')!.disabled,
    ).toBe(true);
    right.click();
    await settle();
    expect(titles('applied')).toEqual(['V1']);
    expect(live()).toBe('V1 moved to applied');
    const patch = http.expectOne('/api/vacancies/1');
    expect(patch.request.method).toBe('PATCH');
    expect(patch.request.body).toEqual({ status: 'applied' });
    patch.flush({});
  });

  it('moves with the keyboard: Space, arrows, Space; Esc cancels', async () => {
    const { http, el, load, settle, titles, col, live, press } = await render();
    load().flush(board([vacancy(1, 'saved'), vacancy(2, 'saved')]));
    await settle();
    const card = () => el.querySelector<HTMLElement>('#card-1')!;

    press(card(), 'ArrowRight'); // not picked up: nothing happens
    press(card(), ' ');
    await settle();
    expect(live()).toContain('Picked up V1');
    press(card(), 'ArrowLeft'); // already first: stays, and says so
    await settle();
    expect(live()).toBe('Already over saved, the first column');
    const raw = () => el.querySelector('[role="status"]')!.textContent;
    const before = raw();
    press(card(), 'ArrowLeft'); // the same message again still changes the text
    await settle();
    expect(raw()).not.toBe(before);
    press(card(), 'ArrowRight');
    press(card(), 'ArrowRight');
    await settle();
    expect(live()).toBe('Over interview');
    press(card(), 'ArrowRight');
    press(card(), 'ArrowRight'); // already last: stays, and says so
    await settle();
    expect(live()).toBe('Already over rejected, the last column');
    press(card(), 'ArrowLeft');
    await settle();
    expect(col('interview').classList).toContain('target');
    press(card(), ' ');
    await settle();
    expect(titles('interview')).toEqual(['V1']);
    http.expectOne('/api/vacancies/1').flush({});
    await vi.waitFor(() => expect(document.activeElement).toBe(card()));

    const other = el.querySelector<HTMLElement>('#card-2')!;
    press(other, ' ');
    press(other, 'ArrowRight');
    press(other, 'Escape');
    await settle();
    expect(live()).toBe('Move cancelled; V2 stays in saved');
    press(other, ' ');
    press(other, ' ');
    await settle();
    expect(live()).toBe('V2 dropped back in saved');
    expect(titles('saved')).toEqual(['V2']);
    http.expectNone('/api/vacancies/2');
  });

  it('ignores keys pressed on the card buttons', async () => {
    const { load, settle, col, live, press } = await render();
    load().flush(board([vacancy(1, 'saved')]));
    await settle();
    press(col('saved').querySelector<HTMLElement>('button')!, ' ');
    await settle();
    expect(live()).toBe('');
  });

  it('a drop on another column moves the card; a drop in place does nothing', async () => {
    const { fixture, http, load, settle, titles } = await render();
    load().flush(board([vacancy(1, 'saved')]));
    await settle();
    const page = fixture.componentInstance as unknown as {
      dropped(e: object): void;
    };
    const saved = { data: 'saved' };
    const item = { data: vacancy(1, 'saved') };
    page.dropped({ item, container: saved, previousContainer: saved });
    http.expectNone('/api/vacancies/1');
    page.dropped({ item, container: { data: 'rejected' }, previousContainer: saved });
    await settle();
    expect(titles('rejected')).toEqual(['V1']);
    http.expectOne('/api/vacancies/1').flush({});
  });

  it('reloads the board from the server when a save fails', async () => {
    const { http, load, settle, titles, col, live } = await render();
    load().flush(board([vacancy(1, 'saved')]));
    await settle();
    col('saved').querySelector<HTMLButtonElement>('[aria-label="Move to applied"]')!.click();
    await settle();
    col('applied').querySelector<HTMLButtonElement>('[aria-label="Move to interview"]')!.click();
    await settle();
    const [first, second] = http.match('/api/vacancies/1');
    second.flush({});
    first.flush('no', { status: 500, statusText: 'Server Error' });
    await settle();
    expect(live()).toBe('Could not save the move of V1; reloading the board');
    load().flush(board([vacancy(1, 'interview')]));
    await settle();
    expect(titles('interview')).toEqual(['V1']);
  });

  it('only the picked-up card answers keys; leaving it cancels the pick-up', async () => {
    const { http, el, load, settle, titles, col, live, press } = await render();
    load().flush(board([vacancy(1, 'saved'), vacancy(2, 'saved')]));
    await settle();
    const one = el.querySelector<HTMLElement>('#card-1')!;
    const two = el.querySelector<HTMLElement>('#card-2')!;
    one.focus();
    press(one, ' ');
    press(one, 'ArrowRight');
    press(two, ' ');
    press(two, 'Escape');
    await settle();
    expect(live()).toBe('Over applied');
    two.focus(); // blurs card 1
    await settle();
    expect(live()).toBe('Move cancelled; V1 stays in saved');
    expect(col('applied').classList).not.toContain('target');
    expect(titles('saved')).toEqual(['V1', 'V2']);
    http.expectNone('/api/vacancies/1');
    http.expectNone('/api/vacancies/2');
  });

  it('shows only what the source states on the card meta line', async () => {
    const { load, settle, el } = await render();
    load().flush(
      board([
        {
          ...vacancy(1, 'saved'),
          work_format: 'remote',
          location: 'Remote',
          salary_min: 3800,
          salary_max: 5200,
          salary_currency: 'USD',
        } as Vacancy,
        { ...vacancy(2, 'saved'), work_format: null, location: 'Kyiv' } as Vacancy,
      ]),
    );
    await settle();
    const metas = [...el.querySelectorAll('li.kc .small')].map((m) => m.textContent!.trim());
    expect(metas).toEqual(['Acme · DOU · Remote · 3,800–5,200 USD', 'Acme · DOU · Kyiv']);
  });

  it('says when the board holds only part of the pipeline', async () => {
    const { load, settle, el } = await render();
    load().flush(board([vacancy(1, 'saved')], 130));
    await settle();
    expect(el.textContent).toContain('Showing 1 of 130');
  });

  it('shows the empty state', async () => {
    const { load, settle, el } = await render();
    load().flush(board([]));
    await settle();
    expect(el.textContent).toContain('Your pipeline is empty.');
    expect(el.querySelector('a[href="/vacancies"]')).not.toBeNull();
  });

  it('shows the error state and retries', async () => {
    const { load, settle, el } = await render();
    load().flush('no', { status: 500, statusText: 'Server Error' });
    await settle();
    expect(el.querySelector('[role="alert"]')!.textContent).toContain(
      'Could not load the pipeline.',
    );
    expect(el.querySelector('[role="alert"]')!.textContent).toContain(
      'Moves you already made are saved; retry to see the current board.',
    );
    el.querySelector<HTMLButtonElement>('[role="alert"] button')!.click();
    TestBed.tick();
    load().flush(board([vacancy(1, 'saved')]));
    await settle();
    expect(el.querySelector('[role="alert"]')).toBeNull();
  });
});
