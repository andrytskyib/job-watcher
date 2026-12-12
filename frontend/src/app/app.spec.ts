import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { App } from './app';

describe('App', () => {
  beforeEach(() => localStorage.clear());

  function render() {
    TestBed.configureTestingModule({ imports: [App], providers: [provideRouter([])] });
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    TestBed.tick();
    const el = fixture.nativeElement as HTMLElement;
    const toggle = () => el.querySelector<HTMLButtonElement>('button[aria-label*="theme"]')!;
    return { fixture, toggle };
  }

  it('restores the saved theme', () => {
    localStorage.setItem('theme', 'dark');
    const { toggle } = render();
    expect(document.body.style.colorScheme).toBe('dark');
    expect(toggle().getAttribute('aria-label')).toBe('Switch to light theme');
  });

  it('toggles the theme and persists it', () => {
    localStorage.setItem('theme', 'light');
    const { fixture, toggle } = render();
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
});
