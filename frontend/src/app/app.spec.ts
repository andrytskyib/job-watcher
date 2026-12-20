import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { App } from './app';

@Component({ template: '' })
class Blank {}

describe('App', () => {
  beforeEach(() => localStorage.clear());

  async function render() {
    TestBed.configureTestingModule({
      imports: [App],
      providers: [
        provideRouter([{ path: '**', component: Blank }]),
        provideHttpClient(),
        provideHttpClientTesting(),
      ],
    });
    const fixture = TestBed.createComponent(App);
    await TestBed.inject(Router).navigateByUrl('/vacancies');
    fixture.detectChanges();
    TestBed.tick();
    await fixture.whenStable();
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const toggle = () => el.querySelector<HTMLButtonElement>('button.theme')!;
    const click = () => {
      toggle().click();
      fixture.detectChanges();
      TestBed.tick();
    };
    const sources = async (nextRuns: (string | null)[]) => {
      await new Promise((r) => setTimeout(r)); // the poll's first timer(0) tick
      TestBed.inject(HttpTestingController)
        .expectOne('/api/sources')
        .flush(nextRuns.map((next_run_at, i) => ({ name: `s${i}`, next_run_at })));
      await fixture.whenStable();
      fixture.detectChanges();
    };
    return { el, fixture, toggle, click, sources };
  }

  it('restores the saved theme', async () => {
    localStorage.setItem('theme', 'dark');
    const { toggle } = await render();
    expect(document.body.style.colorScheme).toBe('dark');
    expect(toggle().textContent).toContain('Theme: dark');
    expect(toggle().getAttribute('aria-label')).toBe('Theme: dark'); // icon-only on mobile
  });

  it('cycles system → light → dark → system and persists the choice', async () => {
    const { toggle, click } = await render();
    expect(document.body.style.colorScheme).toBe('light dark');
    expect(toggle().textContent).toContain('Theme: system');

    click();
    expect(document.body.style.colorScheme).toBe('light');
    expect(localStorage.getItem('theme')).toBe('light');
    click();
    expect(document.body.style.colorScheme).toBe('dark');
    expect(localStorage.getItem('theme')).toBe('dark');
    click();
    expect(document.body.style.colorScheme).toBe('light dark');
    expect(localStorage.getItem('theme')).toBeNull();
    expect(toggle().textContent).toContain('Theme: system');
  });

  it('system mode leaves the choice to the OS: "light dark", nothing stored', async () => {
    const { toggle } = await render();
    // light-dark() tokens follow body's color-scheme, so an OS switch after load applies with
    // no script, as long as nothing pins color-scheme to one theme.
    expect(document.body.style.colorScheme).toBe('light dark');
    expect(localStorage.getItem('theme')).toBeNull();
    expect(toggle().getAttribute('aria-label')).toBe('Theme: system');
  });

  it('the icon-only mobile button names the new theme after a click', async () => {
    const { toggle, click } = await render();
    click();
    expect(toggle().getAttribute('aria-label')).toBe('Theme: light');
    expect(toggle().title).toBe('Theme: light');
  });

  it('ignores junk in storage', async () => {
    localStorage.setItem('theme', 'foo');
    const { toggle } = await render();
    expect(document.body.style.colorScheme).toBe('light dark');
    expect(toggle().textContent).toContain('Theme: system');
  });

  it('lists the pages and marks the current one', async () => {
    const { el } = await render();
    const links = el.querySelectorAll('nav a.navitem');
    expect([...links].map((a) => a.getAttribute('href'))).toEqual([
      '/dashboard',
      '/vacancies',
      '/pipeline',
      '/profiles',
      '/sources',
    ]);
    expect(links[0].textContent).toContain('Dashboard');
    expect(links[3].textContent).toContain('Filter profiles');
    expect(links[4].textContent).toContain('Sources');
    expect(links[1].getAttribute('aria-current')).toBe('page');
    expect(links[0].getAttribute('aria-current')).toBeNull();
  });

  it('shows the earliest next run in whole minutes', async () => {
    const { el, sources } = await render();
    const in_ = (min: number) => new Date(Date.now() + min * 60000).toISOString();
    await sources([null, in_(42.5), in_(7.2)]);
    expect(el.querySelector('[data-testid="next-run"]')?.textContent).toBe('Next run in 8 min');
  });

  it('hides the next run when nothing is scheduled', async () => {
    const { el, sources } = await render();
    await sources([null, null]);
    expect(el.querySelector('[data-testid="next-run"]')).toBeNull();
  });

  it('shows "1 min" for an overdue run', async () => {
    const { el, sources } = await render();
    await sources([new Date(Date.now() - 5 * 60000).toISOString()]);
    expect(el.querySelector('[data-testid="next-run"]')?.textContent).toBe('Next run in 1 min');
  });

  it('hides the next run on an API error', async () => {
    const { el, fixture } = await render();
    await new Promise((r) => setTimeout(r));
    TestBed.inject(HttpTestingController)
      .expectOne('/api/sources')
      .flush('boom', { status: 500, statusText: 'Server Error' });
    await fixture.whenStable();
    fixture.detectChanges();
    expect(el.querySelector('[data-testid="next-run"]')).toBeNull();
  });
});
