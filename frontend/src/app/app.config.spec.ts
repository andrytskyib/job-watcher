import { TestBed } from '@angular/core/testing';
import { MatSnackBar } from '@angular/material/snack-bar';
import { Router, provideRouter, withNavigationErrorHandler } from '@angular/router';
import { pageDidNotLoad } from './app.config';

it('says so when a page cannot be loaded', async () => {
  const loadComponent = () => Promise.reject(new TypeError('Failed to fetch'));
  TestBed.configureTestingModule({
    providers: [
      provideRouter([{ path: 'x', loadComponent }], withNavigationErrorHandler(pageDidNotLoad)),
    ],
  });
  const snack = vi.spyOn(TestBed.inject(MatSnackBar), 'open');
  await TestBed.inject(Router)
    .navigateByUrl('/x')
    .catch(() => null);
  expect(snack.mock.lastCall![0]).toContain('Could not open the page');
});
