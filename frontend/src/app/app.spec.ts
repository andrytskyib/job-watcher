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
      providers: [provideRouter([{ path: '**', component: Blank }])],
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
    return { el, toggle, click };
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
});
