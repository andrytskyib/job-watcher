import { Routes } from '@angular/router';

export const routes: Routes = [
  { path: '', pathMatch: 'full', redirectTo: 'vacancies' },
  {
    path: 'vacancies',
    title: 'Vacancies',
    loadComponent: () => import('./vacancies/vacancies.page').then((m) => m.VacanciesPage),
  },
  { path: '**', redirectTo: 'vacancies' },
];
