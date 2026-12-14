import { Routes } from '@angular/router';

export const routes: Routes = [
  { path: '', pathMatch: 'full', redirectTo: 'vacancies' },
  {
    path: 'vacancies',
    title: 'Vacancies',
    loadComponent: () => import('./vacancies/vacancies.page').then((m) => m.VacanciesPage),
  },
  {
    path: 'vacancies/:id',
    title: 'Vacancy',
    loadComponent: () =>
      import('./vacancy-detail/vacancy-detail.page').then((m) => m.VacancyDetailPage),
  },
  {
    path: 'pipeline',
    title: 'Pipeline',
    loadComponent: () => import('./pipeline/pipeline.page').then((m) => m.PipelinePage),
  },
  {
    path: 'profiles',
    title: 'Filter profiles',
    loadComponent: () => import('./profiles/profiles.page').then((m) => m.ProfilesPage),
  },
  {
    path: 'sources',
    title: 'Sources',
    loadComponent: () => import('./sources/sources.page').then((m) => m.SourcesPage),
  },
  { path: '**', redirectTo: 'vacancies' },
];
