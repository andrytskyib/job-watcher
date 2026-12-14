import { BreakpointObserver } from '@angular/cdk/layout';
import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { of } from 'rxjs';
import { App } from './app';

@Component({ template: '' })
class Blank {}

describe('App', () => {
  beforeEach(() => localStorage.clear());

  async function render({ wide = true, systemDark = false } = {}) {
    TestBed.configureTestingModule({
      imports: [App],
      providers: [
        provideRouter([{ path: '**', component: Blank }]),
        {
          provide: BreakpointObserver,
          useValue: {
            observe: (q: string) => of({ matches: q.includes('dark') ? systemDark : wide }),
          },
        },
      ],
    });
    const fixture = TestBed.createComponent(App);
    await TestBed.inject(Router).navigateByUrl('/vacancies');
    fixture.detectChanges();
    TestBed.tick();
    await fixture.whenStable();
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const toggle = () => el.querySelector<HTMLButtonElement>('button[aria-label*="theme"]')!;
    return { fixture, el, toggle };
  }

  it('restores the saved theme', async () => {
    localStorage.setItem('theme', 'dark');
    const { toggle } = await render();
    expect(document.body.style.colorScheme).toBe('dark');
    expect(toggle().getAttribute('aria-label')).toBe('Switch to light theme');
  });

  it('toggles the theme and persists it', async () => {
    localStorage.setItem('theme', 'light');
    const { fixture, toggle } = await render();
    toggle().click();
    fixture.detectChanges();
    TestBed.tick();
    expect(document.body.style.colorScheme).toBe('dark');
    expect(localStorage.getItem('theme')).toBe('dark');
    expect(toggle().getAttribute('aria-label')).toBe('Switch to light theme');

    toggle().click();
    TestBed.tick();
    expect(localStorage.getItem('theme')).toBe('light');
  });

  it('follows the system theme until the user picks one; ignores junk in storage', async () => {
    localStorage.setItem('theme', 'foo');
    const { toggle } = await render({ systemDark: true });
    expect(document.body.style.colorScheme).toBe('light dark');
    expect(toggle().getAttribute('aria-label')).toBe('Switch to light theme');
  });

  for (const wide of [true, false]) {
    it(`marks the current page in the ${wide ? 'sidenav' : 'top bar'}`, async () => {
      const { el } = await render({ wide });
      const link = el.querySelector(wide ? 'mat-sidenav a' : 'mat-toolbar nav a')!;
      expect(link.getAttribute('href')).toBe('/vacancies');
      const links = el.querySelectorAll(wide ? 'mat-sidenav a' : 'mat-toolbar nav a');
      expect(links[1].getAttribute('href')).toBe('/profiles');
      expect(links[1].textContent).toContain('Filter profiles');
      expect(link.getAttribute('aria-current')).toBe('page');
      expect(el.querySelector('mat-toolbar') === null).toBe(wide);
    });
  }
});
